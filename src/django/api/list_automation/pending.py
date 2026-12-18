'''
Rows that are waiting for their contributor.

In v1 a moderator decides every list, and a flagged row is removed. In v2 a
list is approved without one: the rows with no critical error load straight
away, and the flagged rows become *pending* - not on OS Hub, not removed,
waiting for the contributor to fix them. A fixed row is approved.

So pending is not a verdict, it is the absence of one. That makes the rule
for being in it a derived one, exactly as "to remove" and "to approve" are
in guided moderation: a row is pending while it carries a critical error,
and stops being pending when it no longer does. `reconcile` is the one place
that turns that rule into the stored status the rest of OS Hub reads.

Why a stored status at all, when guided moderation derives its two sections
from the tags: geocoding picks rows up by `status == PARSED`. A row whose
pendingness lived only in its tags would be loaded by the next worker that
came along, which is the one thing a pending row must not be.

Rows this module will not touch:

- a row that already failed processing (`ERROR_STATUSES`), because the
  reason it never went out is written in its status and would be erased;
- a row a moderator removed by hand (`ITEM_REMOVED`), which is final;
- a row that has already been matched or loaded, because making it pending
  would claim it is waiting for a fix when it is already on OS Hub. A
  critical error found on such a row after the fact is a moderator's problem
  to act on, not something to resolve by quietly taking the row back.
'''

from dataclasses import dataclass

from django.db import transaction
from django.utils import timezone

from api.constants import ProcessingAction
from api.models import FacilityListItem

from .locking import lock_list
from .review_requests import close_for

# Where a row can go into pending from. A row further down the pipeline has
# already been loaded, and one in an error status never will be.
RELEASABLE_FROM = (FacilityListItem.PARSED,)


@dataclass
class PendingReport:
    '''What one reconciliation did.'''
    made_pending: list
    released: list
    unchanged: int = 0


def _note(item, action, detail):
    item.processing_results.append({
        'action': action,
        'started_at': detail['at'],
        'error': False,
        'finished_at': detail['at'],
        'reason': detail['reason'],
    })


def reconcile(items, moderator=None):
    '''
    Bring the stored status of each row into line with its critical tags.

    `items` should come from a queryset that has prefetched
    `error_tags__error_tag`, since `is_flagged` reads the row's tags.

    A row is held when it carries a critical error, and also when the checks
    never finished for it: without a verdict there is no basis for letting it
    through, and treating "we do not know" as "it is fine" is how an error
    nobody looked at reaches the site.

    A row that becomes pending is recorded as such in its processing results,
    and so is one released from pending - a contributor asking why their row
    took two days to appear is answered from that history.

    A released row's open request, if it had one, is closed here. This is
    the one place a row leaves the hold, so closing them anywhere else
    would mean some release path eventually forgot to - and a request
    queued against a row already on OS Hub asks a moderator to decide
    something that has been decided.

    Returns a `PendingReport`. Releasing a row does not itself load it: it
    returns the row to `PARSED`, and the caller decides when to hand the
    released rows to geocoding, because that must happen after the
    transaction commits.
    '''
    now = str(timezone.now())
    made_pending, released = [], []
    unchanged = 0

    for item in items:
        flagged = _must_be_held(item)

        if flagged and item.status in RELEASABLE_FROM:
            item.status = FacilityListItem.ITEM_PENDING
            _note(item, ProcessingAction.ITEM_PENDING, {
                'at': now,
                'reason': _reason(item, moderator),
            })
            item.save(update_fields=['status', 'processing_results'])
            made_pending.append(item.pk)
            continue

        if not flagged and item.status == FacilityListItem.ITEM_PENDING:
            item.status = FacilityListItem.PARSED
            _note(item, ProcessingAction.ITEM_RELEASED, {
                'at': now,
                'reason': (
                    'Every error and note on this row has been resolved.'
                ),
            })
            item.save(update_fields=['status', 'processing_results'])
            released.append(item.pk)
            continue

        unchanged += 1

    close_for(released, moderator=moderator)

    return PendingReport(
        made_pending=made_pending, released=released, unchanged=unchanged
    )


def _must_be_held(item):
    '''
    Whether this row must not go on OS Hub as it stands.

    A critical error is one reason. The other is that the checks never
    finished for this row: without a verdict there is no basis for letting
    it through, and treating "we do not know" as "it is fine" is how an
    error nobody looked at reaches the site.
    '''
    return (
        item.is_flagged
        or item.automated_check_incomplete
        or _has_a_note(item)
    )


def _has_a_note(item):
    '''
    Whether anything at all is tagged on this row.

    A tag that is not critical is a note: something the checks, or a
    moderator, noticed without calling it an error. On a list a moderator
    decides, a note is for them to read and the row goes out. On a list
    approved with no moderator nobody has read it, so the row waits until
    someone has - a moderator clearing the note is what lets it go.

    Reads `error_tags.all()` so a prefetched row costs no query.
    '''
    return any(True for _ in item.error_tags.all())


def _reason(item, moderator):
    if not item.is_flagged and item.automated_check_incomplete:
        return (
            'The automated checks did not finish for this row, so it is '
            'waiting rather than going on OS Hub unchecked.'
        )
    if not item.is_flagged:
        codes = sorted({tag.error_tag.code for tag in item.error_tags.all()})
        return (
            'This row carries a note nobody has reviewed, so it is waiting '
            f"for a moderator: {', '.join(codes)}."
        )
    codes = sorted({tag.error_tag.code for tag in item.critical_error_tags})
    who = (
        'A moderator' if moderator is not None else 'The automated checks'
    )
    return (
        f"{who} flagged this row and it is waiting for the contributor to "
        f"fix it: {', '.join(codes)}."
    )


def pending_queryset(source):
    '''The rows of this list that are waiting for their contributor.'''
    return FacilityListItem.objects.filter(
        source=source, status=FacilityListItem.ITEM_PENDING
    ).order_by('row_index')


@transaction.atomic
def release_fixed_rows(facility_list, source, submit=None):
    '''
    Let go of pending rows whose critical errors have been resolved.

    Every door that rewrites the tags of an approved list has to call this,
    or a row the checks have just cleared keeps its hold with nothing left
    to lift it. Two doors do: the hand-off, when a re-run arrives for a list
    already approved, and a recheck of the rows nothing finished judging.

    The released rows go back to `PARSED`, which is what geocoding picks
    rows up by, and `submit` is called with the list on commit - not before,
    so the worker is not started while the released rows are uncommitted.
    Callers pass `None` where there is no worker to hand them to.

    Only the pending rows are reconciled, never the whole list. The rows
    that are not pending are already out with the geocode and match worker,
    which writes each row back after it runs; holding one here would be a
    write that worker then overwrites from its own copy, and the row would
    go out anyway having looked held in between. A row that has gone out and
    should not have is a moderator's to deal with, not something to take
    back from under a running job.

    Returns how many rows were released.
    '''
    lock_list(source)
    report = reconcile(pending_queryset(source))

    if report.released and submit is not None:
        transaction.on_commit(lambda: submit(facility_list))

    return len(report.released)
