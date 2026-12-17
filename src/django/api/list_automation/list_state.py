'''
Whether a list can still be changed.

Both the automated checks and a moderator write to the same rows, and both
have to stop at the same point: the moment the list is decided. After that
its flagged rows have been removed and the rest handed on to geocoding and
matching, so a tag written afterwards moves a row between sections that no
longer mean anything, and nothing will act on it.

The reason is returned rather than raised because the two callers raise
different exceptions - the pipeline is told its hand-off was refused, a
moderator is told their override was - and both want the same wording.
'''

from api.models import FacilityList


def decided_reason(facility_list):
    '''
    Why this list can no longer be changed, or None if it still can.

    `None` for a source with no list (an API or single-row submission): there
    is no decision to have been made.
    '''
    if facility_list is None:
        return None
    if facility_list.status == FacilityList.PENDING:
        return None
    return (
        f'This list is already {facility_list.status.lower()}. Its rows have '
        f'been removed or handed on, so its error tags can no longer be '
        f'changed.'
    )
