'''
The moderator's "send feedback to contributor" on a list that was approved
automatically and is still holding rows.
'''

from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from api.list_automation.feature import require_enabled
from api.list_automation.held_rows_feedback import (
    HeldRowsFeedbackError,
    build_held_rows_draft,
    send_held_rows_feedback,
)
from api.mail import make_oshub_url, send_guided_moderation_feedback_email
from api.permissions import IsSuperuser

from .guided_moderation_view import (
    MAX_BODY_LENGTH,
    MAX_SUBJECT_LENGTH,
    _get_list_and_source,
)


def _held_rows_url(request, facility_list):
    return f'{make_oshub_url(request)}/lists/{facility_list.pk}/held-rows'


@api_view(['GET', 'POST'])
@permission_classes([IsSuperuser])
def held_rows_feedback(request, pk):
    '''
    GET  /api/facility-lists/{id}/guided-moderation/held-rows-feedback/
    POST the same, with `subject` and `body`.

    GET returns the email as it would be written, for the moderator to read
    and edit. POST sends what they confirmed to the list's contributor.
    Neither changes the list or any row on it.
    '''
    require_enabled()
    facility_list, source = _get_list_and_source(pk)
    url = _held_rows_url(request, facility_list)

    if request.method == 'GET':
        try:
            draft = build_held_rows_draft(facility_list, source, url)
        except HeldRowsFeedbackError as exc:
            return Response(
                {'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST
            )
        return Response({
            'subject': draft.subject,
            'body': draft.body,
            'rows_held': draft.rows_not_approved,
            'codes_without_wording': draft.codes_without_wording,
        })

    if not isinstance(request.data, dict):
        return Response(
            {'detail': 'The request body must be a JSON object.'},
            status=status.HTTP_400_BAD_REQUEST,
        )
    subject = request.data.get('subject')
    body = request.data.get('body')
    for name, value, limit in (
        ('subject', subject, MAX_SUBJECT_LENGTH),
        ('body', body, MAX_BODY_LENGTH),
    ):
        if not isinstance(value, str) or not value.strip():
            return Response(
                {'detail': f'{name} is required and must be a string.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if len(value) > limit:
            return Response(
                {'detail': f'{name} is longer than {limit} characters.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

    try:
        record = send_held_rows_feedback(
            facility_list, source, request.user, subject, body, url,
            send=send_guided_moderation_feedback_email,
        )
    except HeldRowsFeedbackError as exc:
        return Response(
            {'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST
        )
    return Response({
        'sent': True,
        'recipient': record.recipient,
        'rows_held': record.rows_not_approved,
    })
