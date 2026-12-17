'''
The moderator's side of speaking to a human.

Two endpoints: the rows of a list whose contributor has asked for a person,
and the answer that leaves a row where it is.

There is no "release it" endpoint here, and deliberately so. A moderator
who agrees with the contributor deletes the error tag through guided
moderation, which releases the row and closes the request as a consequence
of what actually happened to it. A second endpoint that released a row by
answering a request would be a way to publish a row without deleting the
tag holding it - two sources of truth about whether the row may go out,
which is the thing this whole feature has been built to avoid.
'''

from django.db import transaction
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import NotFound
from rest_framework.response import Response

from api.list_automation.contract import row_number_for
from api.list_automation.review_requests import (
    MAX_RESPONSE_LENGTH,
    ReviewRequestError,
    answer_keeping_the_row,
    open_requests,
)
from api.models import FacilityList, FacilityListItem, Source
from api.permissions import IsSuperuser
from api.list_automation.feature import require_enabled


def _get_source(pk):
    try:
        facility_list = FacilityList.objects.get(pk=pk)
    except FacilityList.DoesNotExist as exc:
        raise NotFound() from exc
    try:
        return facility_list, facility_list.source
    except Source.DoesNotExist as exc:
        raise NotFound('This list has no source.') from exc


def _serialize(review_request):
    item = review_request.facility_list_item
    return {
        'id': review_request.id,
        'item_id': item.id,
        'row_number': row_number_for(item.row_index),
        'name': item.name,
        'address': item.address,
        'country_code': item.country_code,
        'message': review_request.message,
        'created_at': review_request.created_at,
        'asked_by': (
            review_request.created_by.email
            if review_request.created_by is not None else None
        ),
        'codes': sorted({
            applied.error_tag.code
            for applied in item.error_tags.all()
            if applied.error_tag.is_critical
        }),
    }


@api_view(['GET'])
@permission_classes([IsSuperuser])
def row_review_queue(request, pk):
    '''
    GET /api/facility-lists/{id}/guided-moderation/review-requests/

    Rows of this list whose contributor has asked for a person, oldest
    first: the number that matters here is how long someone has waited.
    '''
    require_enabled()
    facility_list, source = _get_source(pk)
    requests = list(
        open_requests(source).prefetch_related(
            'facility_list_item__error_tags__error_tag'
        )
    )
    return Response({
        'list': {'id': facility_list.id, 'name': facility_list.name},
        'count': len(requests),
        'review_requests': [_serialize(item) for item in requests],
    })


@api_view(['POST'])
@permission_classes([IsSuperuser])
def keep_row_waiting(request, pk):
    '''
    POST /api/facility-lists/{id}/guided-moderation/review-requests/keep/

    Answer a request by leaving the row where it is. The row does not
    move - it was already held - but the contributor gets an answer, which
    they are owed even when the answer is no.

    To agree with the contributor instead, delete the error tag through
    guided moderation: that releases the row and closes the request as a
    result of the row actually moving.
    '''
    require_enabled()
    _, source = _get_source(pk)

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

    # Which request the moderator was looking at. The queue is read in one
    # call and answered in another, so between the two a release can close
    # what was open and the contributor can raise a fresh one. Required, so
    # that an answer which cannot say what it is answering is refused
    # rather than filed against whatever happens to be open.
    request_id = request.data.get('request_id')
    if not isinstance(request_id, int) or isinstance(request_id, bool):
        return Response(
            {'detail': 'request_id is required and must be an integer.'},
            status=status.HTTP_400_BAD_REQUEST,
        )

    response_text = request.data.get('response')
    if response_text is not None and not isinstance(response_text, str):
        return Response(
            {'detail': 'response must be a string.'},
            status=status.HTTP_400_BAD_REQUEST,
        )
    if response_text is not None and len(response_text) > MAX_RESPONSE_LENGTH:
        return Response(
            {
                'detail': (
                    f'response is longer than {MAX_RESPONSE_LENGTH} '
                    f'characters.'
                )
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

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
        with transaction.atomic():
            answered = answer_keeping_the_row(
                item, request.user, response_text, request_id=request_id
            )
    except ReviewRequestError as exc:
        return Response(
            {'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST
        )

    # Nothing emails the contributor: who is notified and when is still an
    # open v2 decision. The answer waits on their held-rows page.
    return Response({
        'item_id': item.id,
        'request_id': answered.id,
        'outcome': answered.outcome,
        'response': answered.response,
        'resolved_at': answered.resolved_at,
        'open_requests': open_requests(source).count(),
    })
