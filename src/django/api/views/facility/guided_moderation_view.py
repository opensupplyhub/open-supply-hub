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

from api.list_automation.decision import (
    DecisionError,
    StaleDecisionError,
    decide,
    moderation_revision,
)
from api.list_automation.feedback_email import build_draft
from api.list_automation.row_decision import (
    HeldDecision,
    RowDecisionError,
    decide_held_row,
    decide_unjudged_row,
)
from api.list_automation.list_state import (
    publication_state,
    still_releasing,
)
from api.list_automation.pending import pending_queryset
from api.list_automation.recheck import latest_recheck
from api.list_automation.review_handoff import CONTRIBUTOR_EDITED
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
from api.list_automation.feature import require_enabled
from .list_recheck_view import serialize_recheck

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
        # The contributor changed the flagged value in their review and
        # nothing has checked the new one. Said on the row so a moderator
        # does not have to open it to find out.
        'contributor_edited': CONTRIBUTOR_EDITED in (applied.note or ''),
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


# How many of the rows already on OS Hub the page is sent. The whole point
# of sending only the held rows is that an unbounded render made a long
# list refuse to open, which left its held rows with nothing able to
# release them - so the rows that went out come back as a bounded sample
# with their true count beside it, never as the whole set.
MAX_PUBLISHED_SHOWN = 50


def _published_items(source):
    '''
    The rows of this list that are on Open Supply Hub, newest-first.

    "Published" is read as "not held and not removed": a row that is
    waiting has not gone out, a row a moderator removed never will, and
    everything else is either live or on its way there through geocoding
    and matching. Reading it as an explicit list of the good statuses
    would need updating every time one is added, and would quietly drop a
    row from the count when somebody forgot.
    '''
    return (
        FacilityListItem.objects
        .filter(source=source)
        .exclude(status__in=(
            FacilityListItem.ITEM_PENDING,
            FacilityListItem.ITEM_REMOVED,
            # Never loaded at all: an exact duplicate of another row, or
            # a row that could not be read. Counting them as published
            # tells a moderator more of the list went out than did.
            FacilityListItem.DUPLICATE,
            FacilityListItem.ERROR_PARSING,
        ))
        .order_by('row_index')
    )


def _serialize_published(source):
    '''
    A bounded sample of the rows that already went out, and how many there
    are.

    Read-only on the page, and sent without their tags: a tag on a row
    that is already on OS Hub cannot be changed from here, and rendering
    one beside the editable rows above would invite a moderator to try.
    '''
    rows = _published_items(source)
    total = rows.count()
    return {
        'total': total,
        'shown': min(total, MAX_PUBLISHED_SHOWN),
        'rows': [
            {
                'id': item.id,
                'row_index': item.row_index,
                'name': item.name,
                'address': item.address,
                'country_code': item.country_code,
                'status': item.status,
                'columns': _row_columns(item),
            }
            for item in rows[:MAX_PUBLISHED_SHOWN]
        ],
    }


def _items_to_show(facility_list, source, releasing=None):
    '''
    The rows guided moderation works on.

    While a list is still being moderated that is all of them: the decision
    is about the list as a whole and the moderator is choosing what to
    remove from it.

    Once a list is releasing it is only the held rows. The rest went to OS
    Hub when it was approved, and nothing on this page can act on them -
    the page already refuses to offer a checkbox on one. Sending them
    anyway made a long list unopenable at exactly the moment a moderator
    needed it: a 2,001-row list auto-approved with one row held would be
    over the limit below, so the page would not open and the tag could not
    be removed, leaving that row held with nothing able to release it.

    `releasing` overrides the state read here. The one caller that passes
    it is the tag change, which has to answer about the same rows it was
    asked about: releasing the last held row ends the releasing state, and
    reading it afresh afterwards would answer a one-row request with the
    whole two thousand.
    '''
    if releasing is None:
        releasing = still_releasing(facility_list, source)
    if releasing:
        return (
            pending_queryset(source)
            .prefetch_related('error_tags__error_tag')
        )
    return moderation_queryset(source)


def _too_large_response(facility_list, source):
    '''A refusal when the list is bigger than one response should carry.'''
    rows = _items_to_show(facility_list, source).count()
    if rows <= MAX_MODERATION_ROWS:
        return None
    return Response(
        {
            'detail': (
                f'This list has {rows} rows to moderate. Guided moderation '
                f'renders them all at once and does not paginate yet, so it '
                f'will not open more than {MAX_MODERATION_ROWS} rows.'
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
        # What has actually reached OS Hub from this list, which for a v2
        # list is not what `status` says. One named answer from one place,
        # so the page and the list summaries cannot drift apart on it.
        'publication_state': publication_state(facility_list, source),
    }


def _serialize_counts(source, items, to_remove, to_approve):
    '''
    What the sections hold, and what the list holds.

    `to_remove`, `to_approve` and `shown` describe the rows in this
    response. `total`, `incomplete_checks` and `waiting` are counted over
    the whole list, because a releasing list only sends its held rows and
    a moderator reading "6 rows" about a list of two thousand would be
    told something false about the list rather than something true about
    the page.
    '''
    rows = FacilityListItem.objects.filter(source=source)
    return {
        'total': rows.count(),
        'shown': len(items),
        'to_remove': len(to_remove),
        'to_approve': len(to_approve),
        'incomplete_checks': rows.filter(
            automated_check_incomplete=True
        ).count(),
        # Rows being held for their contributor. Zero on a v1 list, where a
        # flagged row waits for a decision rather than for a fix.
        'waiting': rows.filter(
            status=FacilityListItem.ITEM_PENDING
        ).count(),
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
    require_enabled()
    facility_list, source = _get_list_and_source(pk)
    too_large = _too_large_response(facility_list, source)
    if too_large is not None:
        return too_large

    releasing = still_releasing(facility_list, source)
    items = list(_items_to_show(facility_list, source))
    to_remove, to_approve = split_sections(items, releasing=releasing)

    return Response({
        'list': _serialize_list(facility_list, source),
        # The header as uploaded, so the page can show the contributor's
        # columns in their original order rather than dict order.
        'columns': [
            column.strip()
            for column in (facility_list.header or '').split(',')
            if column.strip()
        ],
        'counts': _serialize_counts(source, items, to_remove, to_approve),
        # What became of the last request to re-run the checks on the rows
        # that came back without a verdict, or None if there has not been
        # one. Sent with the list rather than fetched separately: it is
        # read beside the rows it is about, and a second request would make
        # the two able to disagree.
        'recheck': serialize_recheck(latest_recheck(source)),
        # The rows that already went out, for a list that is only partly
        # published. Sent only then: while a moderator is still deciding,
        # nothing has gone out and every row is above, so the section
        # would be an empty box on every v1 list.
        'published': (
            _serialize_published(source)
            if still_releasing(facility_list, source)
            else None
        ),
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
    # Read before the change, and used again after it. Releasing the last
    # held row ends the releasing state, so re-reading it below would turn
    # a reply about one row into the whole list.
    releasing = still_releasing(facility_list, source)
    too_large = _too_large_response(facility_list, source)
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
    items = list(_items_to_show(facility_list, source, releasing=releasing))
    to_remove, to_approve = split_sections(items, releasing=releasing)
    return Response({
        'changed': result.changed,
        'unchanged': result.unchanged,
        'released': result.released,
        # The list block too, not only the sections: releasing the last held
        # row is itself a tag change, and a page left holding the old block
        # would go on offering a mode the server has just left behind.
        'list': _serialize_list(facility_list, source),
        'counts': _serialize_counts(source, items, to_remove, to_approve),
        'to_remove': [_serialize_item(item) for item in to_remove],
        'to_approve': [_serialize_item(item) for item in to_approve],
    })


MAX_DECISION_NOTE_LENGTH = 500


@api_view(['POST'])
@permission_classes([IsSuperuser])
def decide_row(request, pk):
    '''
    POST /api/facility-lists/{id}/guided-moderation/decide-row/

        {"item_id": 7, "decision": "judged_clean", "note": "checked by hand"}

    A moderator supplying the verdict the automated checks never gave.

    This is the only way out for a row held on an unfinished check: it
    carries no critical tag, so there is no tag to clear, and the only
    other escape is a recheck coming back - which, if the pipeline keeps
    failing, it never does.

    `judged_clean` does not mean "publish regardless". The row stops being
    unjudged and is then treated on its tags like any other, so one that
    also carries a critical error stays held on that error.
    '''
    require_enabled()
    facility_list, source = _get_list_and_source(pk)
    releasing = still_releasing(facility_list, source)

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

    note = request.data.get('note') or ''
    if not isinstance(note, str):
        return Response(
            {'detail': 'note must be a string.'},
            status=status.HTTP_400_BAD_REQUEST,
        )
    if len(note) > MAX_DECISION_NOTE_LENGTH:
        return Response(
            {
                'detail': (
                    f'note is longer than {MAX_DECISION_NOTE_LENGTH} '
                    f'characters.'
                )
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    # `approved` and `removed` are a moderator's own verdict on a held
    # row; the other two supply the verdict an unfinished check never gave.
    decision = request.data.get('decision')
    decide = (
        decide_held_row if decision in HeldDecision.ALL
        else decide_unjudged_row
    )
    try:
        item = decide(
            source,
            item_id,
            decision,
            moderator=request.user,
            note=note,
        )
    except RowDecisionError as exc:
        return Response(
            {'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST
        )

    # A row judged clean on a releasing list is released there and then, so
    # the list has to be handed on for it to reach OS Hub - on commit, like
    # every other hand-off.
    if (
        releasing
        and item.status == FacilityListItem.PARSED
        and not DEBUG
    ):
        transaction.on_commit(lambda: submit_jobs(facility_list))

    items = list(_items_to_show(facility_list, source, releasing=releasing))
    to_remove, to_approve = split_sections(items, releasing=releasing)
    return Response({
        'decided': item.id,
        'status': item.status,
        'list': _serialize_list(facility_list, source),
        'counts': _serialize_counts(source, items, to_remove, to_approve),
        'published': (
            _serialize_published(source) if releasing else None
        ),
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
    require_enabled()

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
    require_enabled()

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
    require_enabled()
    facility_list, source = _get_list_and_source(pk)
    too_large = _too_large_response(facility_list, source)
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
        # What this draft describes. Sent back with the decision so that a
        # list which moved while the moderator was reading is refused
        # rather than decided with wording that no longer fits it.
        'revision': moderation_revision(source),
    })


MAX_SUBJECT_LENGTH = 300
MAX_BODY_LENGTH = 50000


def _decision_request(request, pk, approve):
    facility_list, source = _get_list_and_source(pk)
    too_large = _too_large_response(facility_list, source)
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
    # Which draft this wording came from. Required rather than optional: a
    # decision that cannot say what it was drafted against is exactly the
    # case this guards, so letting it through unchecked would leave the
    # hole open for anything that did not bother to send one.
    revision = request.data.get('revision')
    if not isinstance(revision, str) or not revision.strip():
        return Response(
            {'detail': 'revision is required; it comes from the draft.'},
            status=status.HTTP_400_BAD_REQUEST,
        )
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
            revision=revision,
        )
    except StaleDecisionError as exc:
        # 409, not 400: nothing about the request is wrong, the list simply
        # moved under it. The page reopens the draft on this.
        return Response(
            {'detail': str(exc)}, status=status.HTTP_409_CONFLICT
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
    require_enabled()
    return _decision_request(request, pk, approve=True)


@api_view(['POST'])
@permission_classes([IsSuperuser])
def reject_moderated_list(request, pk):
    '''
    POST /api/facility-lists/{id}/guided-moderation/reject/

        {"subject": "...", "body": "..."}

    No rows are loaded, and the moderator's email is sent.
    '''
    require_enabled()
    return _decision_request(request, pk, approve=False)
