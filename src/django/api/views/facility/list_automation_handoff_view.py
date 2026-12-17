'''
Where a finished automated-checks run arrives.

The checks run outside OS Hub, on the list-cleaning pipeline. This is the one
door their results come in by: the pipeline posts a hand-off describing every
row it judged, and the tags on the list are made to match it.

Posting again re-runs the checks for this list, which is what step 3 of
guided moderation asks for - after a contributor submits, the checks are run
again over the rows they added or changed. The ingest is idempotent for that
reason: it owns the tags it applied and rewrites them, so a row the
contributor fixed loses its tag rather than keeping a stale one. It refuses
outright once a moderator has started overriding, because a re-run would
otherwise put back the tags they had deleted and leave the override log
describing decisions that no longer hold.
'''

from django.db import transaction
from oar.settings import DEBUG
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import NotFound
from rest_framework.response import Response

from api.aws_batch import submit_jobs
from api.list_automation import IngestError, ingest_handoff
from api.list_automation.auto_approval import (
    AutoApprovalError,
    auto_approve,
    is_enabled,
)
from api.list_automation.list_state import still_releasing
from api.list_automation.locking import lock_list
from api.list_automation.pending import pending_queryset, reconcile
from api.models import FacilityList, Source
from api.permissions import IsSuperuser
from api.list_automation.feature import require_enabled

# A whole list's verdicts arrive in one body: a row carries its submitted
# columns and its tags, so a large list is a large payload. Django reads the
# body into memory before anything here runs, and its own
# DATA_UPLOAD_MAX_MEMORY_SIZE default would reject an oversized one with a
# bare 400 carrying no reason at all - so the size is checked from the
# declared length, before `request.data` is touched.
MAX_PAYLOAD_BYTES = 25 * 1024 * 1024


def _too_large_response(request):
    '''A refusal that says so, before the body is read into memory.'''
    try:
        declared = int(request.META.get('CONTENT_LENGTH') or 0)
    except (TypeError, ValueError):
        return None
    if declared <= MAX_PAYLOAD_BYTES:
        return None
    return Response(
        {
            'detail': (
                f'This hand-off is {declared} bytes, over the '
                f'{MAX_PAYLOAD_BYTES} accepted in one request. Split the '
                f'run, or raise the limit on both sides together.'
            )
        },
        status=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
    )


def _get_source(pk):
    try:
        facility_list = FacilityList.objects.get(pk=pk)
    except FacilityList.DoesNotExist as exc:
        raise NotFound() from exc
    try:
        return facility_list, facility_list.source
    except Source.DoesNotExist as exc:
        raise NotFound() from exc


@api_view(['POST'])
@permission_classes([IsSuperuser])
def ingest_list_handoff(request, pk):
    '''
    POST /api/facility-lists/{id}/list-automation/handoff/

    The body is the hand-off the list-cleaning pipeline produces. The reply
    says what was applied, and names anything the ingest could not use rather
    than dropping it silently: codes this OS Hub does not have or has
    retired, severities that disagree with the catalog, and rows a moderator
    had already tagged by hand.

    Nothing is applied unless all of it can be: a payload that does not line
    up with the list is refused whole, so a mis-numbered run cannot leave
    half a list tagged.
    '''
    require_enabled()
    facility_list, source = _get_source(pk)

    too_large = _too_large_response(request)
    if too_large is not None:
        return too_large

    if not isinstance(request.data, dict):
        return Response(
            {'detail': 'The request body must be a JSON object.'},
            status=status.HTTP_400_BAD_REQUEST,
        )

    stranded = _would_strand_pending_rows(facility_list, source)
    if stranded is not None:
        return stranded

    try:
        report = ingest_handoff(source, request.data)
    except IngestError as exc:
        # Every malformed payload leaves the ingest as an IngestError, so a
        # bad hand-off is a 400 naming what was wrong with it rather than a
        # 500 the pipeline cannot act on.
        return Response(
            {'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST
        )

    body = {
        'list': {'id': facility_list.id, 'name': facility_list.name},
        'rows': report.rows,
        'tags_created': report.tags_created,
        'tags_removed': report.tags_removed,
        'rows_without_a_verdict': report.incomplete_rows,
        'skipped_codes': report.skipped_codes,
        'severity_mismatches': report.severity_mismatches,
        'tags_left_to_a_moderator': report.collided_with_moderator,
        'tags_a_moderator_had_deleted': report.withheld_from_moderator,
    }
    body['auto_approval'] = _auto_approve(facility_list, source, report.rows)
    return Response(body)


def _would_strand_pending_rows(facility_list, source):
    '''
    Refuse a hand-off for a list whose pending rows nothing can release.

    The switch is meant to be a kill-switch, and without this it is not one.
    Turning it off while approved lists still hold rows would leave those
    hand-offs accepted and their tags rewritten, while the code that lets a
    row go never runs - so a row the contributor had just fixed would lose
    its tag and stay held for good, with nothing left to release it.

    Checked before the ingest rather than after, because by then the tags
    have already been rewritten.
    '''
    if is_enabled():
        return None
    if not still_releasing(facility_list, source):
        return None
    return Response(
        {
            'detail': (
                'This list was approved automatically and still has rows '
                'waiting, but automatic approval is now turned off, so '
                'nothing would release them. Turn the switch back on, or '
                'have a moderator decide the waiting rows.'
            )
        },
        status=status.HTTP_409_CONFLICT,
    )


def _auto_approve(facility_list, source, checked_rows):
    '''
    Approve the list without a moderator, if that is turned on.

    Reported rather than raised: the tags are applied either way, and a list
    that cannot be approved automatically is not a failed hand-off - it is a
    list that needs a person, which is a normal outcome and the one a
    moderator's queue is for.
    '''
    if not is_enabled():
        return {'ran': False, 'reason': 'Automatic approval is turned off.'}

    facility_list.refresh_from_db()
    if still_releasing(facility_list, source):
        # Already approved, and this run was the contributor's fixes. The
        # ingest has rewritten the tags; reconciling turns a row that no
        # longer carries a critical error back into one geocoding will
        # pick up.
        released = _release_fixed_rows(facility_list, source)
        return {
            'ran': False,
            'reason': 'This list was already approved.',
            'rows_released': released,
        }

    try:
        result = auto_approve(
            facility_list,
            source,
            checked_rows,
            submit=None if DEBUG else submit_jobs,
        )
    except AutoApprovalError as exc:
        return {'ran': False, 'reason': str(exc)}

    return {
        'ran': True,
        'approved_rows': result.approved_rows,
        'pending_rows': result.pending_rows,
        'rows_released': 0,
    }


@transaction.atomic
def _release_fixed_rows(facility_list, source):
    '''
    Let go of pending rows the contributor has fixed.

    The released rows go back to `PARSED`, which is what geocoding picks
    rows up by, and the list is handed to the worker on commit so it is not
    started while they are still uncommitted.

    Only the pending rows are reconciled, never the whole list. The rows
    that are not pending are already out with the geocode and match worker,
    which writes each row back after it runs; holding one here would be a
    write that worker then overwrites from its own copy, and the row would
    go out anyway having looked held in between. A row that has gone out and
    should not have is a moderator's to deal with, not something to take
    back from under a running job.
    '''
    lock_list(source)
    report = reconcile(pending_queryset(source))

    if report.released and not DEBUG:
        transaction.on_commit(lambda: submit_jobs(facility_list))

    return len(report.released)
