'''
Asking a person to look at a held row, and answering.

Step 5 of v2, and the reason the rest of v2 can be trusted: automatic
approval lets an error tag decide on its own that a row stays off OS Hub,
so there has to be a way to say "that is wrong, look at it". A contributor
whose address genuinely is not a PO box otherwise has no recourse but to
keep editing a row that was always correct.

Three rules, each of which is a decision rather than a detail:

**Only a held row can be asked about.** A row that went out needs no
advocate, and a row a moderator removed by hand has already had the person
this request is asking for. The rows worth asking about are exactly the
ones no human has looked at, which is what pending means.

**Asking does not release the row.** A request is not an appeal that
suspends the verdict. The row stays off OS Hub until the tag holding it is
gone; all the request changes is that a person is now expected to decide.
Publishing the row while someone looked at it would put up exactly the
data the checks flagged.

**The answer is whatever happened to the row, not a separate claim about
it.** A moderator who deletes the tag has released the row, so the request
is answered RELEASED by the same code that does the releasing, rather than
by a second call that could disagree with it. That is why `close_for` is
called from `pending.reconcile` and not from a view: every path that
releases a row closes its request, including the contributor fixing the
row themselves while they waited, which is answered FIXED.

What is deliberately not here: notifying anybody. A moderator finds these
in the queue and a contributor sees the answer on their list, because who
gets emailed and when is the v2 decision the spec leaves open.
'''

from django.db import IntegrityError, transaction
from django.utils import timezone

from api.models import FacilityListItem, ListRowReviewRequest

MAX_MESSAGE_LENGTH = 2000
MAX_RESPONSE_LENGTH = 2000


class ReviewRequestError(Exception):
    '''This request cannot be raised or answered.'''


def _critical_codes(item):
    '''
    The critical codes on this row right now, sorted.

    Snapshotted onto the request because a request is answered by the row
    being released, and a row is released once these are gone - so by the
    time anyone counts what was disputed, the evidence has been deleted.
    '''
    return sorted({
        applied.error_tag.code
        for applied in item.error_tags.all()
        if applied.error_tag.is_critical
    })


def open_request_for(item):
    '''The request waiting on this row, or None.'''
    return (
        ListRowReviewRequest.objects
        .filter(facility_list_item=item, outcome='')
        .first()
    )


def open_requests(source):
    '''
    Every request on this list nobody has answered, oldest first.

    Oldest first because the number that matters about this queue is how
    long a contributor has been waiting, so the longest wait belongs at the
    top rather than the newest arrival.

    Restricted to rows that are still held. A row can leave the hold by
    routes that never pass through `reconcile` - a contributor removing it
    themselves through the existing per-row remove, a list deactivated
    under it - and a request against a row that is gone asks a moderator to
    decide something no longer decidable. Filtering here means the queue is
    right whatever route the row took, rather than relying on every present
    and future exit from pending remembering to tidy up after itself.
    '''
    return (
        ListRowReviewRequest.objects
        .filter(
            facility_list_item__source=source,
            facility_list_item__status=FacilityListItem.ITEM_PENDING,
            outcome='',
        )
        .select_related('facility_list_item', 'created_by')
        .order_by('created_at', 'id')
    )


@transaction.atomic
def raise_request(item, contributor_user, message):
    '''
    Ask for a person to look at `item`.

    Returns `(request, created)`. Asking again while a request is already
    open returns that one with `created=False` rather than queueing the row
    twice: a moderator answering the same row twice is wasted work, and a
    contributor clicking twice should not cause it.
    '''
    message = (message or '').strip()
    if not message:
        raise ReviewRequestError(
            'Say what is wrong with this row. A request with no explanation '
            'tells the moderator nothing the error tag did not.'
        )
    if len(message) > MAX_MESSAGE_LENGTH:
        raise ReviewRequestError(
            f'That message is longer than {MAX_MESSAGE_LENGTH} characters.'
        )

    # Locked, so the row cannot be released by a hand-off committing
    # alongside this and leave a request open on a row that has gone out.
    locked = (
        FacilityListItem.objects
        .select_for_update()
        .filter(pk=item.pk)
        .first()
    )
    if locked is None:
        raise ReviewRequestError('That row is not on this list.')
    if locked.status != FacilityListItem.ITEM_PENDING:
        raise ReviewRequestError(
            'This row is not waiting, so there is nothing for a moderator '
            'to decide about it.'
        )

    existing = open_request_for(locked)
    if existing is not None:
        # Asking again while one is open does not queue the row twice, but
        # the new message is not thrown away either: a contributor sending
        # the evidence a moderator asked for would otherwise get a success
        # response while the moderator went on seeing only the first text.
        # Appended rather than replacing, because what they said first is
        # part of the record.
        if message != existing.message and message not in existing.message:
            existing.message = f'{existing.message}\n\n---\n{message}'
            if len(existing.message) > MAX_MESSAGE_LENGTH:
                raise ReviewRequestError(
                    'Adding that would make this request longer than '
                    f'{MAX_MESSAGE_LENGTH} characters. Wait for an answer '
                    'to the request already waiting.'
                )
            existing.save(update_fields=['message'])
        return existing, False

    try:
        request = ListRowReviewRequest.objects.create(
            facility_list_item=locked,
            message=message,
            created_by=contributor_user,
            disputed_codes=_critical_codes(locked),
        )
    except IntegrityError as exc:
        # The partial unique constraint caught a second request racing this
        # one. The other is as good as this, so report it rather than fail.
        raise ReviewRequestError(
            'A request for this row is already waiting for a moderator.'
        ) from exc
    return request, True


@transaction.atomic
def answer_keeping_the_row(item, moderator, response, request_id=None):
    '''
    Answer a request by leaving the row where it is.

    The moderator read it and the error stands. The row is untouched - it
    was already held, and this does not change that - but the request is
    closed, because a contributor waiting on an answer is owed one even
    when the answer is no.

    `request_id` is the request the moderator was shown. The lock below
    protects the row, not the identity of what is open on it: a request
    can be closed by a release and a fresh one raised in its place while
    the moderator is writing, and their reasoning would then be filed
    against something they never read. Given one, a mismatch is refused
    rather than applied. `None` skips the check, for callers with no
    screen behind them.
    '''
    response = (response or '').strip()
    if not response:
        raise ReviewRequestError(
            'Say why the row is staying as it is. This is what the '
            'contributor reads, and "no" with no reason leaves them with '
            'nothing to act on.'
        )
    if len(response) > MAX_RESPONSE_LENGTH:
        raise ReviewRequestError(
            f'That response is longer than {MAX_RESPONSE_LENGTH} characters.'
        )

    # Locked and re-read, like raising one: a hand-off releasing this row
    # alongside the answer would otherwise leave it recorded as KEPT on a
    # row that in fact went out, which is the log saying the opposite of
    # what happened.
    locked = (
        FacilityListItem.objects
        .select_for_update()
        .filter(pk=item.pk)
        .first()
    )
    if locked is None:
        raise ReviewRequestError('That row is not on this list.')
    if locked.status != FacilityListItem.ITEM_PENDING:
        raise ReviewRequestError(
            'This row is no longer waiting, so it cannot be kept waiting.'
        )

    request = open_request_for(locked)
    if request is None:
        raise ReviewRequestError(
            'There is no request waiting on this row.'
        )
    if request_id is not None and request.pk != request_id:
        raise ReviewRequestError(
            'The request waiting on this row is not the one you were '
            'shown; reload the queue and read it before answering.'
        )

    request.outcome = ListRowReviewRequest.Outcome.KEPT
    request.response = response
    request.resolved_by = moderator
    request.resolved_at = timezone.now()
    request.save(
        update_fields=['outcome', 'response', 'resolved_by', 'resolved_at']
    )
    return request


def withdraw_for(item_ids):
    '''
    Close the open requests on rows that have been removed.

    A removed row is final, so a request against it can never be answered
    either way. Called from the per-row remove, which takes a row out of
    the hold without going through `reconcile` - without this the request
    would stay open forever against a row that no longer exists to anyone.
    '''
    if not item_ids:
        return []
    return _close(
        item_ids, ListRowReviewRequest.Outcome.WITHDRAWN, moderator=None
    )


def close_for(item_ids, moderator=None):
    '''
    Close the open requests on rows that have just been released.

    Called from `pending.reconcile`, which is the one place a row leaves
    the hold, so no release can leave a request open behind it - a request
    still queued against a row already on OS Hub is a moderator asked to
    decide something that has been decided.

    The outcome says who ended it: a moderator deleting the tag is
    RELEASED, and a contributor fixing the row while they waited is FIXED.
    Both are a yes to the contributor; only the first is a moderator
    agreeing with them, and a report that could not tell the two apart
    would overstate how often the checks are overruled.
    '''
    if not item_ids:
        return []

    outcome = (
        ListRowReviewRequest.Outcome.RELEASED if moderator is not None
        else ListRowReviewRequest.Outcome.FIXED
    )
    return _close(item_ids, outcome, moderator)


def _close(item_ids, outcome, moderator):
    requests = list(
        ListRowReviewRequest.objects
        .filter(facility_list_item_id__in=item_ids, outcome='')
    )
    if not requests:
        return []

    now = timezone.now()
    for request in requests:
        request.outcome = outcome
        request.resolved_by = moderator
        request.resolved_at = now
    ListRowReviewRequest.objects.bulk_update(
        requests, ['outcome', 'resolved_by', 'resolved_at']
    )
    return [request.pk for request in requests]
