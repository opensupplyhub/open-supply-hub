'''
Asking for the automated checks to be run again over the rows with no verdict.

A row whose batch never came back from the judgment pass carries the
deterministic rules' findings and nothing else. `automated_check_incomplete`
records that, guided moderation shows it, and v2 refuses to approve such a
list automatically - but until now there was no way to *get* the verdict. The
only ways out were a moderator judging the row unaided, or re-running the
whole list, which costs the whole list and is refused outright on a list that
has been decided.

Three things this is built not to do.

**Write a verdict onto a row the run never looked at.** The rows are
snapshotted on the record when it is created, and the result is applied to
exactly those rows (`ingest_handoff`'s `scope`). The set of unfinished rows
moves while a run is out - a moderator tags one, a contributor fixes one -
and applying the result to whatever is unfinished when it lands would be
writing one row's verdict onto another.

**Un-flag the rest of the list.** A full hand-off clears every automated tag
and writes the payload's back. A recheck covering three rows must clear three
rows' tags, or the other ninety-seven lose theirs and the list reads as
clean. That narrowing is `_clear_owned_tags`' `item_ids`, and it is the one
thing here worth testing twice.

**Lose a run.** The record is the retry: a dispatch that fails leaves it
PENDING with the reason on it, so asking again picks up the same record over
the same rows rather than starting a second run racing the first. One open
recheck per list is a database constraint, not a check in a view.

What is deliberately *not* here is the dispatch itself. Nothing in OS Hub
sends work to the list-cleaning pipeline today - the pipeline calls in - so
`mark_dispatched` and `record_failure` are the seam a dispatcher reports
through, and the only thing that fulfils a recheck right now is the local
`check_list_locally --recheck` stand-in. That gap is named rather than
papered over.
'''

from django.db import transaction
from django.utils import timezone

from api.models import FacilityListItem, ListRowRecheck

from .ingest import IngestError, ingest_handoff
from .list_state import closed_reason, pending_only
from .locking import lock_list

# How many failed attempts before a recheck is given up on. A dispatcher
# that cannot place the work after this many tries is not going to, and a
# record that retries for ever is one nobody is told about.
MAX_ATTEMPTS = 5


class RecheckError(Exception):
    '''The recheck cannot be asked for, or the result cannot be applied.'''


def rows_without_a_verdict(source, facility_list=None):
    '''
    The rows a recheck would cover, as a queryset.

    On a list that is still releasing, only the rows still waiting are
    included. The rest have gone out to the geocode and match worker, which
    writes each row back after it runs; re-checking one would be a write that
    worker then overwrites, and the row would go on OS Hub anyway having
    looked re-checked in between.
    '''
    rows = FacilityListItem.objects.filter(
        source=source, automated_check_incomplete=True
    )
    if pending_only(facility_list):
        rows = rows.filter(status=FacilityListItem.ITEM_PENDING)
    return rows.order_by('row_index')


@transaction.atomic
def request_recheck(source, user=None) -> ListRowRecheck:
    '''
    Ask for the rows with no verdict to be checked again.

    Returns the open recheck, which may be one that already existed: pressing
    the button twice is asking for the same thing, not asking for two runs.
    Callers tell the two apart by `created_at`, or by the record being
    PENDING with `attempts` of 0.

    Raises `RecheckError` when the list can no longer be changed, or when
    nothing is waiting for a verdict.
    '''
    facility_list = lock_list(source)

    reason = closed_reason(facility_list, source)
    if reason is not None:
        raise RecheckError(reason)

    # Read under the same lock the ingest takes, so a hand-off landing
    # mid-request cannot change what is unfinished between this read and the
    # snapshot written from it.
    existing = open_recheck(source)
    if existing is not None:
        return existing

    row_indexes = list(
        rows_without_a_verdict(source, facility_list)
        .values_list('row_index', flat=True)
    )
    if not row_indexes:
        raise RecheckError(
            'Every row on this list has a verdict from the automated '
            'checks, so there is nothing to run again.'
        )

    return ListRowRecheck.objects.create(
        source=source,
        row_indexes=row_indexes,
        requested_by=user,
    )


def open_recheck(source):
    '''The recheck still waiting on this list, or None.'''
    return (
        ListRowRecheck.objects
        .filter(source=source, status__in=ListRowRecheck.OPEN_STATUSES)
        .order_by('-created_at', '-id')
        .first()
    )


def latest_recheck(source):
    '''
    The most recent recheck on this list, open or finished, or None.

    The finished ones matter to a moderator too: a recheck that failed, or
    that came back and changed nothing, is the answer to "I pressed that
    button, what happened?" - and without it the page would go back to
    looking exactly as it did before they pressed it.
    '''
    return ListRowRecheck.objects.filter(source=source).first()


def mark_dispatched(recheck) -> ListRowRecheck:
    '''Record that the checks have this run.'''
    _require_open(recheck)
    recheck.status = ListRowRecheck.Status.DISPATCHED
    recheck.attempts += 1
    recheck.dispatched_at = timezone.now()
    recheck.save(update_fields=['status', 'attempts', 'dispatched_at'])
    return recheck


def record_failure(recheck, message) -> ListRowRecheck:
    '''
    Record that handing this run to the checks failed.

    It stays open, and askable again, until `MAX_ATTEMPTS`. The message is
    kept whichever way it goes: on a record that later succeeds it is the
    only sign the run was not clean.

    An attempt is counted only when the dispatch itself never got through.
    A run that was dispatched and came back wrong was already counted by
    `mark_dispatched`, and counting it twice would halve the number of
    tries the field promises - each cycle still advances by exactly one.
    '''
    _require_open(recheck)
    if recheck.status == ListRowRecheck.Status.PENDING:
        recheck.attempts += 1
    recheck.last_error = str(message)[:2000]
    if recheck.attempts >= MAX_ATTEMPTS:
        recheck.status = ListRowRecheck.Status.FAILED
        recheck.completed_at = timezone.now()
    else:
        recheck.status = ListRowRecheck.Status.PENDING
    recheck.save(
        update_fields=['status', 'attempts', 'last_error', 'completed_at']
    )
    return recheck


def _require_open(recheck):
    if not recheck.is_open:
        raise RecheckError(
            f'This recheck is {recheck.status}, so it is no longer waiting '
            f'for the automated checks.'
        )


@transaction.atomic
def apply_recheck(recheck, payload):
    '''
    Apply a finished recheck's result to the rows it was asked for.

    The record is re-read for update, so two deliveries of the same result
    cannot both get past the open check and rewrite the rows twice.

    The list is locked *before* that read, which is the order
    `request_recheck` takes them in. Taken the other way round these two
    deadlock: a result landing holds the record and waits for the list,
    while a moderator pressing the button holds the list and waits to
    insert a record the open-recheck constraint will not let past until the
    first one commits.

    Returns `(recheck, report)`. Raises `RecheckError` if the record is no
    longer open, and lets `IngestError` out as it is: a payload that does
    not cover the rows asked for is the caller's to fix, and it reads the
    same whether it arrived here or at the hand-off door.
    '''
    lock_list(recheck.source)
    locked = (
        ListRowRecheck.objects.select_for_update()
        .select_related('source')
        .get(pk=recheck.pk)
    )
    _require_open(locked)

    scope = set(locked.row_indexes or [])
    report = ingest_handoff(locked.source, payload, scope=scope)

    locked.status = ListRowRecheck.Status.DONE
    locked.completed_at = timezone.now()
    locked.save(update_fields=['status', 'completed_at'])
    return locked, report


__all__ = [
    'MAX_ATTEMPTS',
    'IngestError',
    'RecheckError',
    'apply_recheck',
    'latest_recheck',
    'mark_dispatched',
    'open_recheck',
    'record_failure',
    'request_recheck',
    'rows_without_a_verdict',
]
