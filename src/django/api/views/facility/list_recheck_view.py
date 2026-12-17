'''
Asking for the rows with no verdict to be checked again, and taking the
answer.

Two doors, and they are deliberately different shapes.

`request_recheck` is a moderator pressing a button: it records *which rows*
are to be looked at and nothing else. It does not run the checks, because
nothing in OS Hub can - the list-cleaning pipeline runs outside it and calls
in. What it produces is a durable record a dispatcher can pick up and report
back through, which is the part that was missing: a run held only in the
memory of the process that started it is a run that is lost when that process
restarts.

`ingest_recheck_result` is that answer coming back, quoting the token. It is
separate from the hand-off door next to it because the two promise opposite
things. A hand-off covers the whole list and replaces every automated tag on
it; a recheck covers the rows it was asked for and must leave every other row
exactly as it was. Sharing one door would mean one body deciding at runtime
which of those two it meant, and the failure mode of getting that wrong is a
list silently losing its tags.
'''

from django.core.exceptions import ValidationError
from oar.settings import DEBUG
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import NotFound
from rest_framework.response import Response

from api.aws_batch import submit_jobs
from api.list_automation import IngestError
from api.list_automation.auto_approval import is_enabled
from api.list_automation.feature import require_enabled
from api.list_automation.list_state import still_releasing
from api.list_automation.pending import release_fixed_rows
from api.list_automation.recheck import (
    MAX_ATTEMPTS,
    RecheckError,
    apply_recheck,
    latest_recheck,
    request_recheck,
)
from api.models import FacilityList, ListRowRecheck, Source
from api.permissions import IsSuperuser

from .list_automation_handoff_view import _too_large_response


def serialize_recheck(recheck):
    '''
    What the moderation page shows about the last recheck on a list.

    `None` for a list that has never been asked, which is what the page
    reads to decide whether to say anything at all.

    The finished ones are serialized too, not only the open one. "I pressed
    that button, what happened?" is a fair question, and a recheck that
    failed or that came back having changed nothing would otherwise leave
    the page looking exactly as it did before it was pressed.
    '''
    if recheck is None:
        return None
    return {
        'status': recheck.status,
        'is_open': recheck.is_open,
        'rows': recheck.row_count,
        'requested_at': recheck.created_at,
        'attempts': recheck.attempts,
        'max_attempts': MAX_ATTEMPTS,
        # Shown to the moderator, so they can tell "nothing has happened
        # yet" from "this keeps failing" without reading a log.
        'last_error': recheck.last_error,
    }


def _get_source(pk):
    try:
        facility_list = FacilityList.objects.get(pk=pk)
    except FacilityList.DoesNotExist as exc:
        raise NotFound() from exc
    try:
        return facility_list, facility_list.source
    except Source.DoesNotExist as exc:
        raise NotFound('This list has no source.') from exc


@api_view(['POST'])
@permission_classes([IsSuperuser])
def request_row_recheck(request, pk):
    '''
    POST /api/facility-lists/{id}/guided-moderation/recheck/

    Ask for the rows whose checks did not finish to be run again. Takes no
    body: which rows those are is the server's to decide, and a client
    naming them would be naming a set that has moved since it last loaded
    the page.

    Pressing twice is asking once. The reply says whether this request
    created the record or found one already waiting, so the page can tell a
    moderator "asked" from "already asked".
    '''
    require_enabled()
    facility_list, source = _get_source(pk)

    before = latest_recheck(source)
    try:
        recheck = request_recheck(source, request.user)
    except RecheckError as exc:
        return Response(
            {'detail': str(exc)}, status=status.HTTP_409_CONFLICT
        )

    body = serialize_recheck(recheck)
    body['created'] = before is None or before.pk != recheck.pk
    return Response(body, status=status.HTTP_201_CREATED)


@api_view(['POST'])
@permission_classes([IsSuperuser])
def ingest_recheck_result(request, pk, token):
    '''
    POST /api/facility-lists/{id}/list-automation/recheck/{token}/

    The result of a recheck, in the same hand-off shape as a full run but
    covering only the rows that run was asked for. A payload covering any
    other row is refused whole: the rows outside it carry verdicts this run
    never looked at, and writing to them would replace a verdict with
    nothing.

    The token is the record, not the list. A result for a recheck that has
    already been applied, or that was given up on, lands on a closed record
    and is refused rather than rewriting those rows a second time.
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
        recheck = ListRowRecheck.objects.get(token=token, source=source)
    except (ListRowRecheck.DoesNotExist, ValueError, ValidationError) as exc:
        # Not found rather than a validation error: a token that is not this
        # list's is not a request this door knows about, and saying which of
        # the two it failed on would say whether the token exists elsewhere.
        raise NotFound('No recheck on this list has that token.') from exc

    try:
        recheck, report = apply_recheck(recheck, request.data)
    except RecheckError as exc:
        return Response(
            {'detail': str(exc)}, status=status.HTTP_409_CONFLICT
        )
    except IngestError as exc:
        return Response(
            {'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST
        )

    return Response({
        'list': {'id': facility_list.id, 'name': facility_list.name},
        'recheck': serialize_recheck(recheck),
        'rows_released': _release_if_waiting(facility_list, source),
        'rows': report.rows,
        'tags_created': report.tags_created,
        'tags_removed': report.tags_removed,
        'rows_without_a_verdict': report.incomplete_rows,
        'skipped_codes': report.skipped_codes,
        'severity_mismatches': report.severity_mismatches,
        'tags_left_to_a_moderator': report.collided_with_moderator,
        'tags_a_moderator_had_deleted': report.withheld_from_moderator,
    })


def _would_strand_pending_rows(facility_list, source):
    '''
    Refuse a result for a list whose pending rows nothing can release.

    The same guard the hand-off door keeps, for the same reason: with
    automatic approval turned off, the code that lets a row go never runs,
    so a recheck would rewrite the tags of rows that are waiting and leave
    them waiting for good. Checked before the ingest, because by then the
    tags have already been rewritten.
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


def _release_if_waiting(facility_list, source):
    '''
    Let go of any waiting row this result has just cleared.

    A recheck is the one place a row with no verdict gets one, and on an
    approved list such a row is already being held - `reconcile` holds a row
    the checks never finished for exactly as it holds a flagged one. So
    without this the recheck does the useful half and not the half the
    moderator pressed the button for: the row gets its verdict and stays
    held anyway, with nothing else that would ever lift it.

    A list still being moderated has no waiting rows, so there is nothing
    to do for one.
    '''
    if not still_releasing(facility_list, source):
        return 0
    return release_fixed_rows(
        facility_list, source, submit=None if DEBUG else submit_jobs
    )
