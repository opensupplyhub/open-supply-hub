'''
A moderator supplying the verdict the automated checks failed to give.

A row whose judgment batch never came back carries `automated_check_incomplete`
and, usually, no tags at all. That is a dead end, and the dead end is the
point of this module.

On a list still being moderated it is a soft one: the row sits in "Checks did
not finish" and the list-wide Approve eventually decides it along with
everything else. On a list that is already releasing it is a hard one. Such a
row is *held* - `reconcile` holds an unjudged row exactly as it holds a
flagged one - and the only ways out of the hold are clearing a critical tag,
which an unjudged row does not have, or a recheck coming back clean. If the
pipeline keeps failing, nothing on the page can ever free it. The row is on
nobody's list, invisible to the contributor as anything actionable, and
waiting for an event that may never arrive.

So a moderator can judge it themselves, which is what the checks were going
to do anyway. Two decisions, and they are deliberately the only two:

`JUDGED_CLEAN` says a person looked and found nothing. It clears
`automated_check_incomplete` and lets the row take its chances on its tags
exactly as a judged row does - so a row that also carries a critical error
stays held on that error, and clearing it is still the tag path. This is not
"publish regardless", and there is deliberately no such decision here: a row
held by a critical error is a different conversation with a different audit
trail, and merging the two would let one button bypass the error machinery.

`REMOVED` takes the row off. `ITEM_REMOVED` is final and already means
exactly this everywhere else in OS Hub.

Both are written into the row's own `processing_results`, next to the
`item_pending` and `item_released` entries `reconcile` writes, because that
is where "why is this row where it is" is answered from. They are
deliberately *not* written to `ListModerationOverride`: that log is the
evidence base for how often a moderator disagreed with a given error code,
and a decision about a row carrying no code has no code to be filed under.
Counting these there would put rows with no verdict into a tally of verdicts
that were disagreed with.
'''

from django.db import transaction
from django.utils import timezone

from api.constants import ProcessingAction
from api.models import FacilityListItem

from .list_state import closed_reason
from .locking import lock_list
from .pending import reconcile
from .removal import mark_removed


class RowDecisionError(Exception):
    '''A decision that cannot be taken on this row as it stands.'''


class Decision:
    JUDGED_CLEAN = 'judged_clean'
    REMOVED = 'removed'

    ALL = (JUDGED_CLEAN, REMOVED)


def _note(item, action, reason):
    item.processing_results.append({
        'action': action,
        'started_at': str(timezone.now()),
        'error': False,
        'finished_at': str(timezone.now()),
        'reason': reason,
    })


def _who(moderator):
    if moderator is None:
        return 'A moderator'
    return f'A moderator ({moderator.email})'


@transaction.atomic
def decide_unjudged_row(source, item_id, decision, moderator=None, note=''):
    '''
    Record a moderator's verdict on a row the automated checks never judged.

    Takes the list lock first, like every other writer here, so a hand-off
    landing mid-decision cannot rewrite the row between the check and the
    write.

    Only a row that is actually unjudged can be decided this way. A row the
    checks did judge has a verdict already, and letting this overwrite one
    would make a moderator's click look the same in the history as a check
    that ran - which is the distinction the whole of v2 rests on.

    Returns the row as it now stands. Raises `RowDecisionError` with
    wording meant for a moderator to read.
    '''
    if decision not in Decision.ALL:
        raise RowDecisionError(
            f'"{decision}" is not a decision this page can record.'
        )

    facility_list = lock_list(source)

    reason = closed_reason(facility_list, source)
    if reason is not None:
        raise RowDecisionError(reason)

    try:
        item = (
            FacilityListItem.objects
            .select_for_update()
            .get(pk=item_id, source=source)
        )
    except FacilityListItem.DoesNotExist as exc:
        raise RowDecisionError(
            'That row is not on this list.'
        ) from exc

    if not item.automated_check_incomplete:
        raise RowDecisionError(
            'The automated checks finished on this row, so it has a verdict '
            'already. Change its error tags instead.'
        )

    if decision == Decision.REMOVED:
        return _remove(item, moderator, note)
    return _judge_clean(facility_list, source, item, moderator, note)


def _remove(item, moderator, note):
    item.status = FacilityListItem.ITEM_REMOVED
    _note(
        item,
        ProcessingAction.ITEM_REMOVED,
        (
            f'{_who(moderator)} removed this row. The automated checks '
            f'never finished on it.'
            + (f' Their note: {note}' if note else '')
        ),
    )
    item.save(update_fields=['status', 'processing_results'])
    return item


def _judge_clean(facility_list, source, item, moderator, note):
    '''
    A person looked where the checks did not, and found nothing.

    The row stops being unjudged, and from there is treated exactly as a
    row the checks judged: `reconcile` decides what that means, so a row
    also carrying a critical error stays held on that error rather than
    being let out by this.

    Reconciled only on a releasing list. On one still being moderated no
    row is held yet, and the list-wide decision is what moves them.
    '''
    item.automated_check_incomplete = False
    _note(
        item,
        ProcessingAction.ITEM_RELEASED,
        (
            f'{_who(moderator)} judged this row themselves, because the '
            f'automated checks never finished on it.'
            + (f' Their note: {note}' if note else '')
        ),
    )
    item.save(
        update_fields=['automated_check_incomplete', 'processing_results']
    )

    if item.status == FacilityListItem.ITEM_PENDING:
        # Re-read through the queryset `reconcile` expects, so the tags it
        # reads are the prefetched ones rather than a query per tag.
        reconcile(
            FacilityListItem.objects
            .filter(pk=item.pk)
            .prefetch_related('error_tags__error_tag'),
            moderator=moderator,
        )
        item.refresh_from_db()

    return item


class HeldDecision:
    APPROVED = 'approved'
    REMOVED = 'removed'

    ALL = (APPROVED, REMOVED)


@transaction.atomic
def decide_held_row(source, item_id, decision, moderator=None, note=''):
    '''
    A moderator's own verdict on a row that is being held.

    A held row carries what the checks found, and until now the only thing
    a moderator could do with it was edit those findings: delete every tag
    to let the row out, or leave it. Refusing a row meant adding a critical
    error to it, which says something the moderator did not mean - that the
    row has a particular fault - when what they meant was "not this one".

    So the two verdicts are named for what they are.

    **Approved** lets the row out. Every tag on it is deleted through the
    same override path a moderator deleting them one at a time would use, so
    the log records each finding they overruled, and the row is released
    because nothing is left holding it.

    **Removed** takes the row out for good. Its tags are left as they were:
    they are why it was held, and the history of a removed row should still
    say so. Any request a contributor had open on it is closed, since it
    can no longer be answered either way.

    Returns the row as it now stands.
    '''
    # Imported here because `moderation` builds on this package's other
    # modules and importing it at the top would be circular.
    from .moderation import ModerationError, remove_tag
    from .review_requests import withdraw_for

    if decision not in HeldDecision.ALL:
        raise RowDecisionError(
            f'"{decision}" is not a decision this page can record.'
        )

    facility_list = lock_list(source)
    reason = closed_reason(facility_list, source)
    if reason is not None:
        raise RowDecisionError(reason)

    try:
        item = (
            FacilityListItem.objects
            .select_for_update()
            .get(pk=item_id, source=source)
        )
    except FacilityListItem.DoesNotExist as exc:
        raise RowDecisionError('That row is not on this list.') from exc

    if item.status != FacilityListItem.ITEM_PENDING:
        raise RowDecisionError(
            'This row is not being held, so there is nothing to decide '
            'about it here.'
        )

    if decision == HeldDecision.REMOVED:
        # The reason is the moderator's wording, or what is tagged on the
        # row when they gave none.
        mark_removed(item, note)
        item.save(update_fields=['status', 'processing_results'])
        withdraw_for([item.pk])
        return item

    if item.automated_check_incomplete:
        item.automated_check_incomplete = False
        item.save(update_fields=['automated_check_incomplete'])
    codes = sorted({tag.error_tag.code for tag in item.error_tags.all()})
    try:
        for code in codes:
            remove_tag(source, [item.pk], code, moderator)
    except ModerationError as exc:
        raise RowDecisionError(str(exc)) from exc
    # A row held with no tag at all (only an unfinished check) has nothing
    # for `remove_tag` to settle, so it is reconciled here.
    reconcile(
        FacilityListItem.objects
        .filter(pk=item.pk, status=FacilityListItem.ITEM_PENDING)
        .prefetch_related('error_tags__error_tag'),
        moderator=moderator,
    )
    item.refresh_from_db()
    _note(
        item,
        ProcessingAction.ITEM_RELEASED,
        f'{_who(moderator)} approved this row.'
        + (f' They overruled: {", ".join(codes)}.' if codes else '')
        + (f' Their note: {note}' if note else ''),
    )
    item.save(update_fields=['processing_results'])
    return item
