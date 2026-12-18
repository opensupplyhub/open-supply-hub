'''
Telling a contributor that rows of their approved list are still held.

A list approved without a moderator sends no email: nobody decided
anything, so there was no decision to write about. That leaves a
contributor with rows held back and nothing that tells them so unless they
happen to open the list. This is the moderator saying it, when they choose
to: what is held, why, and where to fix it.

It is not a decision. The list is already approved, nothing about any row
changes when this is sent, and it can be sent again after the contributor
has fixed some rows and others remain.
'''

from django.db import transaction
from django.utils import timezone

from api.models import ListFeedbackEmail

from .feedback_email import FeedbackEmailDraft, _collect, _rows_phrase
from .list_state import still_releasing
from .pending import pending_queryset


class HeldRowsFeedbackError(Exception):
    '''This email cannot be drafted or sent for this list.'''


def _held_items(source):
    return list(
        pending_queryset(source).prefetch_related('error_tags__error_tag')
    )


def build_held_rows_draft(facility_list, source, held_rows_url):
    '''
    The email as it would be sent, for the moderator to read and edit.

    Built from the tags on the rows still held, so it describes the list as
    it is now and not as it was when it was approved.
    '''
    if not still_releasing(facility_list, source):
        raise HeldRowsFeedbackError(
            'This list has no rows waiting for its contributor, so there '
            'is nothing to tell them.'
        )
    items = _held_items(source)
    groups, _, without_wording, _ = _collect(items)
    held = len(items)
    rows = 'row is' if held == 1 else 'rows are'
    lines = [
        f'Thank you for submitting "{facility_list.name}" to Open Supply '
        f'Hub.',
        '',
        f'Most of your list is published. {held} {rows} not on Open Supply '
        f'Hub yet, for the reasons below.',
        '',
    ]
    for group in groups:
        lines += [
            group.label,
            f'{_rows_phrase(group)}.',
            group.feedback_text,
            '',
        ]
    lines += [
        'You can correct these rows on Open Supply Hub, without uploading '
        'your list again:',
        held_rows_url,
        '',
        'A member of the Open Supply Hub team checks each correction '
        'before the row is published. If you think a row is already '
        'right, you can ask us to look at it from the same page.',
        '',
        'Thank you,',
        'The Open Supply Hub team',
    ]
    return FeedbackEmailDraft(
        subject=(
            f'Rows waiting on your Open Supply Hub list: '
            f'{facility_list.name}'
        ),
        body='\n'.join(lines),
        groups=groups,
        rows_not_approved=held,
        codes_without_wording=without_wording,
    )


def _recipient(source):
    contributor = source.contributor
    if contributor is None or contributor.admin is None:
        return ''
    return contributor.admin.email


@transaction.atomic
def send_held_rows_feedback(facility_list, source, moderator, subject, body,
                            held_rows_url, send):
    '''
    Send the email the moderator confirmed, and keep a record of it.

    The record is written before the send and marked sent after it, so a
    delivery that fails leaves a record saying it did not go.
    '''
    draft = build_held_rows_draft(facility_list, source, held_rows_url)
    recipient = _recipient(source)
    if not recipient:
        raise HeldRowsFeedbackError(
            'This list has no contributor account to send the email to.'
        )
    record = ListFeedbackEmail.objects.create(
        facility_list=facility_list,
        # The list was approved; this is the email about what is still
        # held on it, sent after that approval.
        decision=ListFeedbackEmail.Decision.APPROVED,
        subject=subject,
        body=body,
        generated_subject=draft.subject,
        generated_body=draft.body,
        rows_not_approved=draft.rows_not_approved,
        recipient=recipient,
        sent_by=moderator,
    )
    send(recipient, subject, body)
    record.sent_at = timezone.now()
    record.save(update_fields=['sent_at'])
    return record
