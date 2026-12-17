'''
The one lock that orders automated ingest against moderator overrides.

Ingest and guided moderation write to the same rows from different
directions: ingest replaces the automated tags of a whole list, a moderator
adds or deletes one tag at a time. Ingest refuses to run once a moderator has
started, but that check is only worth something if a moderator cannot commit
an override between the check and ingest's own writes.

Locking the rows each side touches would not do it - they are different rows,
and two transactions holding row locks on different rows do not wait for each
other. So both sides take the same single lock, on the list itself, and the
lock is held for the rest of the transaction.
'''

from api.models import FacilityList, Source


def lock_list(source):
    '''
    Block until no other ingest or moderator action is mid-transaction on
    this list, and keep it that way until this transaction ends.

    Must be called inside a transaction, before reading anything whose value
    the caller then acts on. A source with no list (an API or single-row
    submission) locks the source instead, so the call is always meaningful.

    Returns the locked `FacilityList`, or None when there is no list, so a
    caller that needs the list's status reads it under the lock rather than
    from a copy fetched before it.
    '''
    if source.facility_list_id is not None:
        return FacilityList.objects.select_for_update().filter(
            pk=source.facility_list_id
        ).first()

    Source.objects.select_for_update().filter(pk=source.pk).first()
    return None
