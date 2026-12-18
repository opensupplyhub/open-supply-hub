'''
Taking a row out of a list on a moderator's decision, and saying why.

Two things remove a row: approving a list a moderator decides as a whole,
which takes out every row still carrying a tag, and a moderator removing
one held row by itself. Both leave the same record on the row, so the
contributor's page can show what was removed and why without caring which
of the two it was.

The reason is what was tagged on the row. A moderator removing a row has
already said why by leaving its tags in place, so they are not asked to
type it again - though the single-row removal lets them reword it.
'''
from django.utils import timezone

from api.constants import ProcessingAction
from api.models import FacilityListItem

REMOVED_BY_MODERATOR = 'moderator'
NO_REASON = 'A moderator removed this row.'


def tag_reason(item):
    '''
    Why this row is being removed, read off its tags: one line per tag,
    the label and then the note written against it, if there is one.
    '''
    lines = []
    for applied in item.error_tags.all():
        line = applied.error_tag.label
        if applied.field:
            line = f'{line} ({applied.field})'
        if applied.note:
            line = f'{line}: {applied.note}'
        if line not in lines:
            lines.append(line)
    return '\n'.join(lines)


def mark_removed(item, reason=''):
    '''
    Set the row to removed and record that a moderator did it and why.
    The caller saves.
    '''
    now = str(timezone.now())
    reason = (reason or '').strip() or tag_reason(item) or NO_REASON
    item.processing_results.append({
        'action': ProcessingAction.ITEM_REMOVED,
        'started_at': now,
        'error': False,
        'finished_at': now,
        'removed_by': REMOVED_BY_MODERATOR,
        'reason': reason,
    })
    item.status = FacilityListItem.ITEM_REMOVED
    return reason


def moderator_removal(item):
    '''
    The record `mark_removed` left on a removed row, or None when the row
    was removed some other way - by its contributor, say.
    '''
    if item.status != FacilityListItem.ITEM_REMOVED:
        return None
    for result in reversed(item.processing_results or []):
        if result.get('action') != ProcessingAction.ITEM_REMOVED:
            continue
        if result.get('removed_by') == REMOVED_BY_MODERATOR:
            return result
        return None
    return None
