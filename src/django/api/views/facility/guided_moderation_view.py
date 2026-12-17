'''
The moderator's page for a submitted list, as an API.

A submitted list opens already split in two: "to remove" is every row still
carrying a critical error, "to approve" is everything else. Neither section is
stored - both are derived from the row's current tags - so adding or deleting
a tag is the only thing that moves a row, and the two can never disagree.
'''

import json

from django.db import transaction
from oar.settings import DEBUG
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import NotFound
from rest_framework.response import Response

from api.list_automation.decision import DecisionError, decide
from api.list_automation.feedback_email import build_draft
from api.list_automation.list_state import still_releasing
from api.list_automation.moderation import (
    ModerationError,
    add_tag,
    moderation_queryset,
    remove_tag,
    split_sections,
)
from api.aws_batch import submit_jobs
from api.mail import send_guided_moderation_feedback_email
from api.models import (
    FacilityList,
    FacilityListItem,
    ListErrorTag,
    Source,
)
from api.permissions import IsSuperuser

# Mirror the columns these values are written to. `note` is a TextField with
# no database limit, so its bound is only there to keep a pasted document out
# of the override log.
MAX_CODE_LENGTH = 100
MAX_FIELD_LENGTH = 100
MAX_NOTE_LENGTH = 2000

# Guided moderation renders a whole list at once, because the two sections
# only mean anything against the whole list. The page puts that list in a
# scrolling box, which settles the layout but not the size: an uploaded list
# can carry tens of thousands of rows, each with its submitted columns and its
# tags, and every one of them is serialized into this response and turned into
# DOM. Above this the response is refused rather than built, because a page
# that hangs the browser is worse than one that says it cannot open this list
# yet. Windowing the scrolling box so only the visible rows are rendered is
# the fix, and is not in this prototype.
MAX_MODERATION_ROWS = 2000


def _row_columns(item):
    '''
    Every column the contributor submitted, as submitted.

    `raw_json` is what the upload actually contained, so the page shows the
    contributor's own columns rather than only the fields OS Hub parses into
    model attributes - a moderator judging "is this address complete enough"
    needs the cell they wrote.
    '''
    raw = item.raw_json
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            raw = {}
    return raw if isinstance(raw, dict) else {}


def _serialize_tag(applied):
    entry = applied.error_tag
    return {
        'id': applied.id,
        'code': entry.code,
        'label': entry.label,
        'is_critical': entry.is_critical,
        'field': applied.field,
        'note': applied.note,
        'source': applied.source,
    }


def _serialize_item(item):
    return {
        'id': item.id,
        'row_index': item.row_index,
        'name': item.name,
        'address': item.address,
        'country_code': item.country_code,
        'status': item.status,
        'columns': _row_columns(item),
        'automated_check_incomplete': item.automated_check_incomplete,
        # Sorted so the same row renders the same way twice running; the
        # applied-tag table has no ordering of its own.
        'tags': sorted(
            (_serialize_tag(tag) for tag in item.error_tags.all()),
            key=lambda tag: (tag['code'], tag['field']),
        ),
    }


def _too_large_response(source):
    '''A refusal when the list is bigger than one response should carry.'''
    rows = FacilityListItem.objects.filter(source=source).count()
    if rows <= MAX_MODERATION_ROWS:
        return None
    return Response(
        {
            'detail': (
                f'This list has {rows} rows. Guided moderation renders a '
                f'whole list at once and does not paginate yet, so it will '
                f'not open lists over {MAX_MODERATION_ROWS} rows.'
            )
        },
        status=status.HTTP_400_BAD_REQUEST,
    )


def _serialize_list(facility_list, source):
    return {
        'id': facility_list.id,
        'name': facility_list.name,
        'status': facility_list.status,
        'contributor': (
            source.contributor.name if source.contributor else None
        ),
        # True for a v2 list: approved, but still holding rows that a
        # moderator may act on. Without it the page has only the status to
        # go on, reads APPROVED as finished, and disables the tag controls
        # on exactly the rows the server would still accept changes to -
        # leaving no way to release a held row.
        'still_releasing': still_releasing(facility_list, source),
    }


def _serialize_counts(items, to_remove, to_approve):
    return {
        'total': len(items),
        'to_remove': len(to_remove),
        'to_approve': len(to_approve),
        'incomplete_checks': len(
            [i for i in items if i.automated_check_incomplete]
        ),
        # Rows being held for their contributor. Zero on a v1 list, where a
        # flagged row waits for a decision rather than for a fix.
        'waiting': len(
            [i for i in items if i.status == FacilityListItem.ITEM_PENDING]
        ),
    }


def _get_list_and_source(pk):
    try:
        facility_list = FacilityList.objects.get(pk=pk)
    except FacilityList.DoesNotExist as exc:
        raise NotFound() from exc
    try:
        source = facility_list.source
    except Source.DoesNotExist as exc:
        raise NotFound('This list has no source.') from exc
    return facility_list, source


@api_view(['GET'])
@permission_classes([IsSuperuser])
def guided_moderation(request, pk):
    '''
    GET /api/facility-lists/{id}/guided-moderation/

    The whole list in one response, split into the two sections, with the
    active tag catalog so the page can offer the tag picker without a second
    round trip.
    '''
    facility_list, source = _get_list_and_source(pk)
    too_large = _too_large_response(source)
    if too_large is not None:
        return too_large

    items = list(moderation_queryset(source))
    to_remove, to_approve = split_sections(items)

    return Response({
        'list': _serialize_list(facility_list, source),
        # The header as uploaded, so the page can show the contributor's
        # columns in their original order rather than dict order.
        'columns': [
            column.strip()
            for column in (facility_list.header or '').split(',')
            if column.strip()
        ],
        'counts': _serialize_counts(items, to_remove, to_approve),
        'to_remove': [_serialize_item(item) for item in to_remove],
        'to_approve': [_serialize_item(item) for item in to_approve],
        'catalog': [
            {
                'code': tag.code,
                'label': tag.label,
                'is_critical': tag.is_critical,
                'description': tag.description,
            }
            for tag in ListErrorTag.objects.filter(is_active=True)
        ],
    })


def _override_request(request, pk, apply):
    facility_list, source = _get_list_and_source(pk)
    too_large = _too_large_response(source)
    if too_large is not None:
        return too_large

    # DRF hands back a list for a top-level JSON array, so `.get` would raise
    # AttributeError and turn a malformed body into a 500.
    if not isinstance(request.data, dict):
        return Response(
            {'detail': 'The request body must be a JSON object.'},
            status=status.HTTP_400_BAD_REQUEST,
        )

    item_ids = request.data.get('item_ids')
    if not isinstance(item_ids, list) or not item_ids:
        return Response(
            {'detail': 'item_ids must be a non-empty list.'},
            status=status.HTTP_400_BAD_REQUEST,
        )
    if not all(isinstance(i, int) and not isinstance(i, bool)
               for i in item_ids):
        return Response(
            {'detail': 'item_ids must be integers.'},
            status=status.HTTP_400_BAD_REQUEST,
        )

    code = request.data.get('code')
    if not code or not isinstance(code, str):
        return Response(
            {'detail': 'code is required and must be a string.'},
            status=status.HTTP_400_BAD_REQUEST,
        )

    # Length-check before the ORM sees these, so an over-long value is a 400
    # like every other malformed body rather than a DataError 500 that aborts
    # the transaction.
    for name, value, limit in (
        ('code', code, MAX_CODE_LENGTH),
        ('field', request.data.get('field') or '', MAX_FIELD_LENGTH),
        ('note', request.data.get('note') or '', MAX_NOTE_LENGTH),
    ):
        if not isinstance(value, str):
            return Response(
                {'detail': f'{name} must be a string.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if len(value) > limit:
            return Response(
                {'detail': f'{name} is longer than {limit} characters.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

    try:
        with transaction.atomic():
            result = apply(source, item_ids, code, request.user)
            # A moderator clearing the last critical error from a held row is
            # what releases it, so the list has to be handed on for the row to
            # reach OS Hub. On commit, like every other hand-off: a worker
            # started while the release was uncommitted would read the row as
            # still held and skip it.
            if result.released and not DEBUG:
                transaction.on_commit(
                    lambda: submit_jobs(facility_list)
                )
    except ModerationError as exc:
        return Response(
            {'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST
        )

    # The sections after the change, so the page re-renders from the server's
    # view rather than guessing which rows moved.
    items = list(moderation_queryset(source))
    to_remove, to_approve = split_sections(items)
    return Response({
        'changed': result.changed,
        'unchanged': result.unchanged,
        'released': result.released,
        # The list block too, not only the sections: releasing the last held
        # row is itself a tag change, and a page left holding the old block
        # would go on offering a mode the server has just left behind.
        'list': _serialize_list(facility_list, source),
        'counts': _serialize_counts(items, to_remove, to_approve),
        'to_remove': [_serialize_item(item) for item in to_remove],
        'to_approve': [_serialize_item(item) for item in to_approve],
    })


@api_view(['POST'])
@permission_classes([IsSuperuser])
def add_error_tag(request, pk):
    '''
    POST /api/facility-lists/{id}/guided-moderation/add-tag/

        {"item_ids": [1, 2], "code": "address_po_box", "field": "address"}

    Adding a critical tag to a row in "to approve" moves it to "to remove".
    Rows that already carry the tag are reported as unchanged and write no
    override, so re-submitting does not inflate the evidence log.
    '''
    def apply(source, item_ids, code, user):
        return add_tag(
            source,
            item_ids,
            code,
            user,
            field=request.data.get('field') or '',
            note=request.data.get('note') or '',
        )

    return _override_request(request, pk, apply)


@api_view(['POST'])
@permission_classes([IsSuperuser])
def remove_error_tag(request, pk):
    '''
    POST /api/facility-lists/{id}/guided-moderation/remove-tag/

        {"item_ids": [1, 2], "code": "address_po_box"}

    Deleting every critical tag from a row in "to remove" moves it to
    "to approve". Omitting `field` clears the code from the row whatever
    column it was raised against, which is what clearing an error means.
    '''
    def apply(source, item_ids, code, user):
        # Absent is not the same as empty: absent clears the code from every
        # column, empty clears only the row-level tag.
        has_field = 'field' in request.data
        return remove_tag(
            source,
            item_ids,
            code,
            user,
            field=request.data.get('field') if has_field else None,
        )

    return _override_request(request, pk, apply)


@api_view(['GET'])
@permission_classes([IsSuperuser])
def feedback_email_draft(request, pk):
    '''
    GET /api/facility-lists/{id}/guided-moderation/feedback-email/

    The email as the sender would write it, for the moderator to read and
    edit before confirming. Nothing is sent or stored here - this is a draft,
    and it is rebuilt from the tags each time it is asked for, so it always
    describes the list as the moderator is looking at it now.
    '''
    facility_list, source = _get_list_and_source(pk)
    too_large = _too_large_response(source)
    if too_large is not None:
        return too_large

    # Which button the moderator is about to press changes what the email can
    # truthfully say, so the draft is asked for per decision rather than
    # written once and reused for both.
    decision = request.query_params.get('decision', 'approve')
    if decision not in ('approve', 'reject'):
        return Response(
            {'detail': "decision must be 'approve' or 'reject'."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    draft = build_draft(
        facility_list,
        moderation_queryset(source),
        approved=decision == 'approve',
    )

    return Response({
        'subject': draft.subject,
        'body': draft.body,
        'decision': decision,
        'rows_not_approved': draft.rows_not_approved,
        'groups': [
            {
                'code': group.code,
                'label': group.label,
                'feedback_text': group.feedback_text,
                'row_numbers': group.row_numbers,
                'row_count': group.row_count,
            }
            for group in draft.groups
        ],
        # Named so a catalog entry nobody wrote contributor wording for is
        # visible to the moderator rather than quietly missing from the email.
        'codes_without_wording': draft.codes_without_wording,
    })


MAX_SUBJECT_LENGTH = 300
MAX_BODY_LENGTH = 50000


def _decision_request(request, pk, approve):
    facility_list, source = _get_list_and_source(pk)
    too_large = _too_large_response(source)
    if too_large is not None:
        return too_large

    if not isinstance(request.data, dict):
        return Response(
            {'detail': 'The request body must be a JSON object.'},
            status=status.HTTP_400_BAD_REQUEST,
        )

    # The moderator's wording, not the generated draft's. Falling back to
    # the draft here would send an email nobody read, which is the one thing
    # step 7 of the process exists to prevent.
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
        decided, removed, email = decide(
            facility_list,
            source,
            request.user,
            approve=approve,
            subject=subject,
            body=body,
            send=send_guided_moderation_feedback_email,
            # DEBUG means no AWS Batch to hand the list to, which is the
            # same guard the existing approve action uses.
            submit=None if DEBUG else submit_jobs,
        )
    except DecisionError as exc:
        return Response(
            {'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST
        )

    return Response({
        'list': {
            'id': decided.id,
            'name': decided.name,
            'status': decided.status,
        },
        'removed_item_ids': removed,
        'feedback_email': {
            'id': email.id,
            'decision': email.decision,
            'recipient': email.recipient,
            # Not "sent": this response is built before the decision
            # commits, and the email only leaves afterwards. Whether it
            # actually went is `sent_at` on the record, read later.
            'will_send': bool(email.recipient),
            'was_edited': email.was_edited,
            'rows_not_approved': email.rows_not_approved,
        },
    })


@api_view(['POST'])
@permission_classes([IsSuperuser])
def approve_moderated_list(request, pk):
    '''
    POST /api/facility-lists/{id}/guided-moderation/approve/

        {"subject": "...", "body": "..."}

    Rows in "to remove" are removed, the rest go on to be loaded, and the
    moderator's email is sent. A moderator clicks this even when "to remove"
    is empty: with lists as OS Hub stores them, approving is the step that
    removes rows, so it is also the last point at which the automated checks
    can be overruled.
    '''
    return _decision_request(request, pk, approve=True)


@api_view(['POST'])
@permission_classes([IsSuperuser])
def reject_moderated_list(request, pk):
    '''
    POST /api/facility-lists/{id}/guided-moderation/reject/

        {"subject": "...", "body": "..."}

    No rows are loaded, and the moderator's email is sent.
    '''
    return _decision_request(request, pk, approve=False)
