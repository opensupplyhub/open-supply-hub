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

from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import NotFound
from rest_framework.response import Response

from api.list_automation import IngestError, ingest_handoff
from api.models import FacilityList, Source
from api.permissions import IsSuperuser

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
    facility_list, source = _get_source(pk)

    too_large = _too_large_response(request)
    if too_large is not None:
        return too_large

    if not isinstance(request.data, dict):
        return Response(
            {'detail': 'The request body must be a JSON object.'},
            status=status.HTTP_400_BAD_REQUEST,
        )

    try:
        report = ingest_handoff(source, request.data)
    except IngestError as exc:
        # Every malformed payload leaves the ingest as an IngestError, so a
        # bad hand-off is a 400 naming what was wrong with it rather than a
        # 500 the pipeline cannot act on.
        return Response(
            {'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST
        )

    return Response({
        'list': {'id': facility_list.id, 'name': facility_list.name},
        'rows': report.rows,
        'tags_created': report.tags_created,
        'tags_removed': report.tags_removed,
        'rows_without_a_verdict': report.incomplete_rows,
        'skipped_codes': report.skipped_codes,
        'severity_mismatches': report.severity_mismatches,
        'tags_left_to_a_moderator': report.collided_with_moderator,
    })
