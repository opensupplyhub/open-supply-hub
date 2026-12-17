'''
Whether a list can still be changed.

Both the automated checks and a moderator write to the same rows, and both
have to stop at the same point. Finding that point took two goes.

The first rule was "stop once the list is decided". That is right for v1,
where a decision is the end: the flagged rows have been removed, the rest
handed on, and a hand-off redelivered afterwards would rewrite the tags of
rows that have already gone.

It is wrong for v2. There a list is approved early, without a moderator,
and its flagged rows stay behind as *pending* - the whole point being that
the contributor then fixes them and the checks run again. Under the first
rule that second run would be refused and a pending row could never be
released.

So the rule is: a list is closed when it has been decided *and* has nothing
still waiting. An *approved* list with pending rows is not finished with; it
is halfway through, and the only rows that may still change are the pending
ones. `pending_only` says when that restriction applies.

"Approved" is meant narrowly, and the narrowness is the point. A rejected
list, or one whose contributor has deactivated it, can be left holding
pending rows too - neither the legacy reject endpoint nor the deactivation
service clears them - and those rows must stay shut. Reading "not pending"
as "approved" would let a hand-off release the rows of a list that was
refused or withdrawn and put them on OS Hub, which is the one thing a
rejection is for.

The reason is returned rather than raised because the callers raise
different exceptions - the pipeline is told its hand-off was refused, a
moderator is told their override was - and both want the same wording.
'''

from api.models import FacilityList, FacilityListItem


class PublicationState:
    '''
    What has actually reached Open Supply Hub from this list.

    Deliberately a different question from `FacilityList.status`, which is
    a *workflow* field: it says what was decided, not what went out. For a
    v1 list the two agree, which is why nothing needed this before. For a
    v2 list they come apart - the list is APPROVED and most of its rows are
    live while some are still held - and every caller that wants to tell a
    person what state the list is in wants this answer, not that one.

    This is the single place that question is answered. Both the moderation
    page and the list summaries read it rather than each deciding for
    itself from `status` and a row count, so there is one definition to
    change rather than several to find. If a real status column is added
    later, only the body of `publication_state` moves.
    '''

    # Nobody has decided it yet; nothing from it is on OS Hub.
    WORKING = 'working'
    # Approved, and some rows are live while others are still held.
    PARTIALLY_PUBLISHED = 'partially_published'
    # Approved with nothing waiting: all of it that was going out has gone.
    PUBLISHED = 'published'
    # Approved once, then deactivated by its contributor. Its rows have
    # come off OS Hub, so it is not "published" and never will be again.
    WITHDRAWN = 'withdrawn'
    # Rejected. Nothing from it went out and nothing will.
    NOT_PUBLISHED = 'not_published'


def publication_state(facility_list, source):
    '''
    Which `PublicationState` this list is in, or None if it is not a list.

    `None` for a source with no list - an API or single-row submission -
    because there is no upload whose publication a person could ask about.

    The order of the checks matters. Deactivation is read before the row
    count, because a withdrawn list can be left holding pending rows and
    reading those as "partially published" would say some of it is live
    when none of it is.
    '''
    if facility_list is None:
        return None
    if facility_list.status == FacilityList.PENDING:
        return PublicationState.WORKING
    if facility_list.status != FacilityList.APPROVED:
        return PublicationState.NOT_PUBLISHED
    if not source.is_active:
        return PublicationState.WITHDRAWN
    if _has_pending_rows(source):
        return PublicationState.PARTIALLY_PUBLISHED
    return PublicationState.PUBLISHED


def _has_pending_rows(source):
    return FacilityListItem.objects.filter(
        source=source, status=FacilityListItem.ITEM_PENDING
    ).exists()


def still_releasing(facility_list, source):
    '''
    Whether this list is an approved one with rows still waiting.

    Three things have to hold, and each rules out a different way a row
    could be published that nobody meant to publish: the list was approved
    rather than refused, its source is still live rather than withdrawn by
    its contributor, and it has rows in hand to release.
    '''
    if facility_list is None:
        return False
    return (
        facility_list.status == FacilityList.APPROVED
        and source.is_active
        and _has_pending_rows(source)
    )


def closed_reason(facility_list, source):
    '''
    Why this list can no longer be changed, or None if it still can.

    `None` for a source with no list (an API or single-row submission):
    there is no decision to have been made.
    '''
    if facility_list is None:
        return None
    if facility_list.status == FacilityList.PENDING:
        return None
    if still_releasing(facility_list, source):
        return None
    if facility_list.status == FacilityList.APPROVED and not source.is_active:
        return (
            'This list has been deactivated, so its rows are no longer on '
            'Open Supply Hub and its error tags can no longer be changed.'
        )
    if facility_list.status != FacilityList.APPROVED:
        return (
            f'This list has been {facility_list.status.lower()}, so its '
            f'rows will not go on Open Supply Hub and its error tags can no '
            f'longer be changed. Any rows still waiting stay where they '
            f'are.'
        )
    return (
        'This list is already approved and has no rows waiting. Its rows '
        'have been removed or handed on, so its error tags can no longer '
        'be changed.'
    )


def pending_only(facility_list):
    '''
    Whether only the pending rows of this list may still change.

    True once the list has been decided: the rows that went out are on OS
    Hub, and a tag put on one of those now would move nothing and be acted
    on by nobody. The rows still waiting are the live part of the list.

    Only reached for a list `closed_reason` let through, so a decided list
    here is an approved one that still has rows waiting.
    '''
    return (
        facility_list is not None
        and facility_list.status != FacilityList.PENDING
    )
