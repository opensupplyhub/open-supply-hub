'''
The contributor's side of speaking to a human.

Two endpoints, both for the contributor who owns the list rather than for a
moderator: see which of my rows are being held and why, and ask a person to
look at one.

Reaching these through the list rather than through a bare row id is
deliberate. A row id is a global sequence, so a contributor who guessed one
would otherwise be probing other contributors' data; going through the list
means ownership is checked once, at the top, against something they already
have.
'''

from api.list_automation.removal import moderator_removal
from api.list_automation.contributor_fix import (
    ContributorFixError,
    editable_columns,
    fix_held_row,
)
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import NotFound
from rest_framework.response import Response

from api.list_automation.contract import row_number_for
from api.list_automation.pending import pending_queryset
from api.list_automation.review_requests import (
    MAX_MESSAGE_LENGTH,
    ReviewRequestError,
    raise_request,
)
from api.models import FacilityList, FacilityListItem, Source
from api.permissions import IsRegisteredAndConfirmed
from api.list_automation.feature import require_enabled

# A contributor reads this page to see what is holding their list up, so it
# is bounded the same way guided moderation is: a list whose held rows do
# not fit in one response needs paging, which is work this does not do yet.
MAX_HELD_ROWS = 2000


def _list_for_contributor(request, pk):
    '''
    The list, if this user may see it.

    A superuser is allowed through so that support can reproduce what a
    contributor is seeing. Everyone else must own the list, and a list
    someone else owns is a 404 rather than a 403: a 403 would confirm the
    list exists to someone with no business knowing it does.
    '''
    try:
        facility_list = FacilityList.objects.get(pk=pk)
    except FacilityList.DoesNotExist as exc:
        raise NotFound() from exc
    try:
        source = facility_list.source
    except Source.DoesNotExist as exc:
        raise NotFound() from exc

    if request.user.is_superuser:
        return facility_list, source
    if not request.user.has_contributor:
        raise NotFound()
    if request.user.contributor != source.contributor:
        raise NotFound()
    return facility_list, source


def _serialize_request(review_request):
    return {
        'id': review_request.id,
        'message': review_request.message,
        'created_at': review_request.created_at,
        'outcome': review_request.outcome or None,
        'response': review_request.response or None,
        'resolved_at': review_request.resolved_at,
    }


def _prefetched_latest_request(item):
    '''
    The most recent request on this row, answered or not.

    The latest rather than only the open one, because an answered request
    is the one thing the contributor most needs to see: a moderator who
    answers KEPT has to write a reason, and that reason is written for the
    contributor to read. Showing only open requests would make a row that
    was asked about and answered look identical to one nobody ever asked
    about, leaving re-asking as the contributor's only visible move - and
    putting the same row back in front of the moderator who just answered
    it.

    Read from the prefetched set: `open_request_for` would cost a query per
    row rendered, which is what the prefetch is there to avoid.
    '''
    latest = None
    for review_request in item.review_requests.all():
        if latest is None or (
            review_request.created_at,
            review_request.id,
        ) > (latest.created_at, latest.id):
            latest = review_request
    return latest


def _why_held(item):
    '''
    What is keeping this row off OS Hub, in the contributor's own terms.

    A critical error is the usual reason, but not the only one: a row whose
    automated checks did not finish is held too, and carries no tag at all.
    Listing only tags would show such a row as held with nothing stated to
    fix, which is exactly the "no recourse" this page exists to end.

    A tag whose catalog entry has no contributor wording is left out.
    Blank `feedback_text` marks a tag not meant to reach a contributor, and
    the feedback email already skips those; passing the raw code through
    here would put an internal label in front of them with nothing they
    could act on. The caller sends any row this leaves empty to a person
    instead, so leaving one out never loses the row.
    '''
    errors = []
    for applied in item.error_tags.all():
        if not applied.error_tag.is_critical:
            continue
        if not applied.error_tag.feedback_text:
            continue
        errors.append({
            'code': applied.error_tag.code,
            'field': applied.field or None,
            'what_to_do': applied.error_tag.feedback_text,
        })
    return errors


def _serialize_held_row(item):
    latest_request = _prefetched_latest_request(item)
    errors = _why_held(item)
    return {
        'id': item.id,
        'row_number': row_number_for(item.row_index),
        'name': item.name,
        'address': item.address,
        # The row as uploaded, column by column, for correcting it here.
        'columns': editable_columns(item),
        'country_code': item.country_code,
        'errors': errors,
        # A row held for a reason this page cannot spell out still has to
        # say so. The test is simply that nothing was listed to act on,
        # not that we know which of the ways that happened: a tag with no
        # contributor wording is one, and a row left pending after its tag
        # stopped being critical is another, since `reconcile` runs on
        # ingest and on a decision rather than when the catalog is edited.
        # Narrowing this to the first case would render such a row with no
        # error list and no note at all - a row held with nothing stated
        # and no route out, which is the dead end this page exists to end.
        'needs_a_moderator': (
            bool(item.automated_check_incomplete) or not errors
        ),
        'checks_did_not_finish': bool(item.automated_check_incomplete),
        'review_request': (
            _serialize_request(latest_request)
            if latest_request is not None else None
        ),
    }


def _removed_rows(source):
    rows = []
    removed = (
        FacilityListItem.objects
        .filter(source=source, status=FacilityListItem.ITEM_REMOVED)
        .order_by('row_index')[:MAX_HELD_ROWS]
    )
    for item in removed:
        record = moderator_removal(item)
        if record is None:
            continue
        rows.append({
            'id': item.id,
            'row_number': row_number_for(item.row_index),
            'name': item.name,
            'address': item.address,
            'reason': record.get('reason') or '',
        })
    return rows


@api_view(['GET'])
@permission_classes([IsRegisteredAndConfirmed])
def held_rows(request, pk):
    '''
    GET /api/facility-lists/{id}/held-rows/

    The rows of this list that are waiting, each with what is holding it
    and whether a moderator has already been asked about it.
    '''
    require_enabled()
    facility_list, source = _list_for_contributor(request, pk)

    items = list(
        pending_queryset(source)
        .prefetch_related('error_tags__error_tag', 'review_requests')[
            :MAX_HELD_ROWS + 1
        ]
    )
    if len(items) > MAX_HELD_ROWS:
        return Response(
            {
                'detail': (
                    f'This list has more than {MAX_HELD_ROWS} rows waiting, '
                    f'which is more than this page can show at once.'
                )
            },
            status=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )

    return Response({
        'list': {
            'id': facility_list.id,
            'name': facility_list.name,
            'status': facility_list.status,
        },
        'held_rows': [_serialize_held_row(item) for item in items],
        # What a moderator took out, and why, so a row does not simply
        # vanish from this page with nothing said.
        'removed_rows': _removed_rows(source),
    })


@api_view(['POST'])
@permission_classes([IsRegisteredAndConfirmed])
def request_row_review(request, pk):
    '''
    POST /api/facility-lists/{id}/held-rows/request-review/

    The row is named in the body as `item_id` rather than in the path, so
    that it is checked against this list's source before anything is read
    from it.

    Ask a moderator to look at a held row. The row stays held: asking is
    not an appeal that suspends the verdict, and the row goes on OS Hub
    only once the tag holding it is gone.
    '''
    require_enabled()
    _, source = _list_for_contributor(request, pk)

    if not isinstance(request.data, dict):
        return Response(
            {'detail': 'The request body must be a JSON object.'},
            status=status.HTTP_400_BAD_REQUEST,
        )

    item_id = request.data.get('item_id')
    if not isinstance(item_id, int) or isinstance(item_id, bool):
        return Response(
            {'detail': 'item_id is required and must be an integer.'},
            status=status.HTTP_400_BAD_REQUEST,
        )

    message = request.data.get('message')
    if message is not None and not isinstance(message, str):
        return Response(
            {'detail': 'message must be a string.'},
            status=status.HTTP_400_BAD_REQUEST,
        )
    if message is not None and len(message) > MAX_MESSAGE_LENGTH:
        return Response(
            {
                'detail': (
                    f'message is longer than {MAX_MESSAGE_LENGTH} '
                    f'characters.'
                )
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    # Scoped to this list's source, so an id belonging to someone else's
    # list is not found rather than acted on.
    item = (
        FacilityListItem.objects
        .filter(source=source, pk=item_id)
        .first()
    )
    if item is None:
        return Response(
            {'detail': 'That row is not on this list.'},
            status=status.HTTP_404_NOT_FOUND,
        )

    try:
        review_request, created = raise_request(item, request.user, message)
    except ReviewRequestError as exc:
        return Response(
            {'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST
        )

    return Response(
        {
            'created': created,
            'review_request': _serialize_request(review_request),
        },
        status=(
            status.HTTP_201_CREATED if created else status.HTTP_200_OK
        ),
    )


@api_view(['POST'])
@permission_classes([IsRegisteredAndConfirmed])
def fix_held_row_view(request, pk):
    '''
    POST /api/facility-lists/{id}/held-rows/fix/

    Body: `item_id`, and `values` mapping a column of the row to its new
    text. The edit is saved and a moderator is asked to look at the row.
    The row stays held: the check that flagged it has not been run on the
    new value, so only a moderator can say it is fixed.
    '''
    require_enabled()
    _, source = _list_for_contributor(request, pk)

    if not isinstance(request.data, dict):
        return Response(
            {'detail': 'The request body must be a JSON object.'},
            status=status.HTTP_400_BAD_REQUEST,
        )
    item_id = request.data.get('item_id')
    if not isinstance(item_id, int) or isinstance(item_id, bool):
        return Response(
            {'detail': 'item_id is required and must be an integer.'},
            status=status.HTTP_400_BAD_REQUEST,
        )

    try:
        item, review_request, changes, still_found = fix_held_row(
            source, item_id, request.data.get('values'), request.user
        )
    except ContributorFixError as exc:
        return Response(
            {'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST
        )

    item = (
        FacilityListItem.objects
        .prefetch_related('error_tags__error_tag', 'review_requests')
        .get(pk=item.pk)
    )
    return Response({
        'row': _serialize_held_row(item),
        # False when the built-in rules still find a problem: the edit
        # is saved, and the contributor is told what is left.
        'sent': review_request is not None,
        'still_found': still_found,
        'review_request': (
            _serialize_request(review_request)
            if review_request is not None else None
        ),
        'changes': [
            {'field': field, 'old': old, 'new': new}
            for field, old, new in changes
        ],
    })
