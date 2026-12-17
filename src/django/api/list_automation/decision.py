'''
What Approve and Reject do to a list that was moderated here.

Approve removes the rows still carrying a critical error, loads the rest, and
sends the contributor the email. Reject loads nothing and sends the email. A
moderator clicks one of the two on every list, even when there is nothing to
remove - with lists as OS Hub stores them today a row can only be kept back
by removing it, and removing it only happens as part of approving the list,
so the moderator's decision is the last point at which the automated checks
can be overruled.

Two things this module will not do.

* **Decide a second time.** A list already approved or rejected is refused.
  The rows of an approved list have gone to matching and the contributor has
  the email; approving again would send a second email describing a list that
  has moved on.

* **Send an email nobody checked.** The subject and body are the moderator's,
  passed in from the page they edited them on. What was sent and what the
  sender generated are both recorded, because the difference between them is
  what says whether this wording is ready to go out unread in v2.
'''

from hashlib import sha256

from django.db import transaction
from django.utils import timezone

from api.constants import ProcessingAction
from api.models import (
    FacilityList,
    FacilityListItem,
    ListFeedbackEmail,
)

from .feedback_email import build_draft
from .locking import lock_list
from .moderation import moderation_queryset, split_sections


class DecisionError(Exception):
    """The list cannot be approved or rejected as asked."""


class StaleDecisionError(DecisionError):
    """
    The list changed between the draft being opened and confirmed.

    The moderator reads a generated email, edits it, and confirms some time
    later. The decision acts on the list as it is at that moment, not as it
    was when the draft was built, so anything that moved in between - a tag
    another moderator deleted, a row released - makes the email describe a
    list that is no longer the one being decided. The contributor would be
    told a row could not be accepted while the same decision publishes it.

    Raised instead of deciding, so the moderator is shown the new draft and
    chooses again.
    """


def moderation_revision(source):
    """
    What the draft was built from, as one opaque string.

    Covers exactly what `build_draft` reads: which rows there are, what
    state each is in, and every tag on them - tag id and field, because a
    tag moved from one column to another changes the email. Sorted before
    hashing so the value does not depend on the order rows come back in.

    Opaque on purpose. It is compared, never parsed, and a caller that
    tried to read meaning out of it would be depending on how the draft is
    assembled.
    """
    rows = []
    for item in moderation_queryset(source):
        tags = sorted(
            (tag.error_tag_id, tag.field)
            for tag in item.error_tags.all()
        )
        rows.append((item.pk, item.status, tags))
    rows.sort()
    return sha256(repr(rows).encode()).hexdigest()


def _check_decidable(facility_list):
    if facility_list.status != FacilityList.PENDING:
        raise DecisionError(
            f'This list is already {facility_list.status.lower()}. A list is '
            f'decided once: its rows have gone on and the contributor has '
            f'the email.'
        )


def _remove_flagged(items, moderator):
    '''
    Take the flagged rows out of the list.

    `ITEM_REMOVED` is the same status the existing per-row remove sets, so a
    row removed here looks to everything downstream exactly like a row a
    moderator removed by hand - which is what it is.
    '''
    removed = []
    now = str(timezone.now())
    for item in items:
        # A row that already failed processing, or that was removed by hand,
        # is finished with. Rewriting its status would erase why it never
        # went out and give it a second removal in its own history.
        if (item.status in FacilityListItem.ERROR_STATUSES
                or item.status == FacilityListItem.ITEM_REMOVED):
            continue

        item.processing_results.append({
            'action': ProcessingAction.ITEM_REMOVED,
            'started_at': now,
            'error': False,
            'finished_at': now,
        })
        item.status = FacilityListItem.ITEM_REMOVED
        item.save()
        removed.append(item.pk)
    return removed


def _record_email(facility_list, decision, subject, body, draft, moderator,
                  recipient, sent_at):
    return ListFeedbackEmail.objects.create(
        facility_list=facility_list,
        decision=decision,
        subject=subject,
        body=body,
        generated_subject=draft.subject,
        generated_body=draft.body,
        rows_not_approved=draft.rows_not_approved,
        recipient=recipient,
        sent_at=sent_at,
        sent_by=moderator,
    )


def _send_and_mark(send, feedback_email, subject, body):
    '''
    Deliver the email and record that it went.

    A failure here leaves `sent_at` null, which is what the field means: the
    decision stands and is recorded, and the email did not leave. Better a
    record that says so than one that claims a delivery that never happened.
    '''
    send(feedback_email.recipient, subject, body)
    feedback_email.sent_at = timezone.now()
    feedback_email.save(update_fields=['sent_at'])


def _recipient(source):
    contributor = source.contributor
    if contributor is None or contributor.admin is None:
        return ''
    return contributor.admin.email


@transaction.atomic
def decide(facility_list, source, moderator, approve, subject, body,
           send=None, submit=None, revision=None):
    '''
    Approve or reject `facility_list`, and record the email that went with it.

    `send` is the callable that actually delivers the email, taking
    (recipient, subject, body). It is passed in rather than imported so a
    caller that must not send - a dry run, a test - simply does not provide
    one, and the record then carries `sent_at=None` rather than claiming an
    email that never left.

    `submit` is what puts the approved rows through geocoding and matching,
    taking the list. It runs on commit rather than here: it hands the list to
    a worker outside this transaction, and a worker that started before the
    removals committed would process rows this decision had just taken out.

    `revision` is the `moderation_revision` the draft was built from. When
    given it is compared under the lock and a `StaleDecisionError` is
    raised if the list has moved since, rather than sending wording that
    describes a list nobody is deciding. `None` skips the check, which is
    for callers with no draft step - a management command, a test.

    Returns (facility_list, removed_item_ids, feedback_email).
    '''
    lock_list(source)
    # Re-read under the lock. The caller fetched this row before the lock
    # existed, so two moderators clicking Approve at the same moment would
    # both have seen PENDING, and the second would decide the list again:
    # a second email, a second removal, a second hand-off to the worker.
    facility_list.refresh_from_db()
    _check_decidable(facility_list)

    # Under the lock, so what is compared is what this decision is about to
    # act on. Checked before anything moves: refusing afterwards would mean
    # the rows had already gone.
    if revision is not None and moderation_revision(source) != revision:
        raise StaleDecisionError(
            'this list changed after the email was drafted, so the wording '
            'may no longer describe it; reopen the draft and check it '
            'before deciding'
        )

    # Built before anything moves, so the email describes the list the
    # moderator decided on rather than the list as it is afterwards: once the
    # flagged rows are removed their tags would still be there, but the row
    # counts in the email would be about a list nobody saw.
    items = list(moderation_queryset(source))
    draft = build_draft(facility_list, items, approved=approve)
    to_remove, _ = split_sections(items)

    removed = []
    if approve:
        removed = _remove_flagged(to_remove, moderator)
        facility_list.status = FacilityList.APPROVED
        # The list this one replaces stops being the live one. Without this
        # both lists' matches show at once, which is what replacement exists
        # to prevent.
        if facility_list.replaces_id:
            replaced_source = facility_list.replaces.source
            replaced_source.is_active = False
            replaced_source.save()
    else:
        facility_list.status = FacilityList.REJECTED
        # Let go of the list this one was replacing. Upload refuses a second
        # replacement of the same list, so leaving the link would stop the
        # contributor ever re-uploading the fix this email asks them for.
        facility_list.replaces = None

    facility_list.status_change_by = moderator
    facility_list.status_change_reason = (
        f'Guided moderation: {len(removed)} row(s) removed.'
        if approve
        else 'Guided moderation: list rejected.'
    )
    facility_list.save()

    if not approve:
        # A rejected list loads nothing, so its source stops being the live
        # one - the same thing the existing reject does.
        source.is_active = False
        source.save()

    if approve and submit is not None:
        transaction.on_commit(lambda: submit(facility_list))

    recipient = _recipient(source)
    feedback_email = _record_email(
        facility_list,
        (
            ListFeedbackEmail.Decision.APPROVED if approve
            else ListFeedbackEmail.Decision.REJECTED
        ),
        subject,
        body,
        draft,
        moderator,
        recipient,
        sent_at=None,
    )

    # Recorded first and sent on commit, never the other way round. Sending
    # inside the transaction would hand the contributor an email about a
    # decision that could still roll back - and the moderator, seeing a
    # still-pending list, would decide again and send a second one. It also
    # keeps a blocking SMTP call out of the window where this transaction
    # holds the lock on the list.
    if send is not None and recipient:
        transaction.on_commit(
            lambda: _send_and_mark(send, feedback_email, subject, body)
        )

    return facility_list, removed, feedback_email
