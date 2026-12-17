'''
What a moderator does on the guided moderation page: add a critical error tag
to a row the automated checks cleared, or delete one from a row they flagged.

Both are overrides of the automated verdict, and both are the evidence phase 2
rests on, so recording them is not a side effect of this module - it is the
point of it. Two rules follow:

* **Every real change writes exactly one override row.** Adding a tag a row
  already carries, or deleting one it does not, changes nothing and so records
  nothing. Logging a no-op would read later as a moderator disagreeing with
  the checks when they did not, and the whole value of the log is that the
  rate of disagreement per code is trustworthy.

* **The override is written from the catalog as it stands now.** `was_critical`
  and `error_tag_code` are snapshotted at this moment, because the catalog is
  expected to change between v1 and v2 and an override of a then-critical tag
  is not comparable to one of a then-suggestion.

Which section a row is in is never stored, so moving a row between "to remove"
and "to approve" is not a separate step: it follows from the tags this module
writes.

Both entry points take `locking.lock_list` first, the same lock ingest takes.
Locking only the rows each side writes would not order them against each
other, and ingest's "has a moderator started?" check is only meaningful if a
moderator cannot commit an override alongside it.
'''

from dataclasses import dataclass

from django.db import transaction

from api.models import (
    FacilityList,
    FacilityListItem,
    FacilityListItemErrorTag,
    ListErrorTag,
    ListModerationOverride,
)

from .locking import lock_list


class ModerationError(Exception):
    '''The requested override cannot be applied.'''


@dataclass
class OverrideResult:
    changed: list
    unchanged: list

    @property
    def changed_count(self):
        return len(self.changed)


def _items_for(source, item_ids):
    items = list(
        FacilityListItem.objects
        .filter(source=source, pk__in=item_ids)
        .select_for_update()
    )
    found = {item.pk for item in items}
    missing = [pk for pk in item_ids if pk not in found]
    if missing:
        raise ModerationError(
            f'{len(missing)} row(s) are not on this list: '
            f'{sorted(missing)[:5]}'
        )
    return items


def _catalog_entry(code, require_active=True):
    '''
    The catalog entry for `code`.

    Adding a tag requires an active entry - a retired code should not be
    applied to anything new. Deleting one does not, because rows tagged
    before the code was retired keep that tag (ingest preserves them, and
    `is_flagged` still counts them), and refusing to delete it would strand
    those rows in "to remove" with no way out.
    '''
    try:
        entry = ListErrorTag.objects.get(code=code)
    except ListErrorTag.DoesNotExist as exc:
        raise ModerationError(f'{code!r} is not an error tag') from exc

    if require_active and not entry.is_active:
        raise ModerationError(f'{code!r} is not an active error tag')
    return entry


def _record(item, entry, action, field, moderator):
    ListModerationOverride.objects.create(
        facility_list_item=item,
        error_tag=entry,
        error_tag_code=entry.code,
        was_critical=entry.is_critical,
        action=action,
        field=field,
        moderator=moderator,
    )


def _check_still_open(facility_list):
    '''
    Refuse an override on a list whose decision has already been made.

    Its rows have been removed or handed on to matching, so a tag added now
    moves a row between sections that no longer mean anything - and writes an
    override into the log that is meant to measure how far the automated
    checks can be trusted at the moment a moderator judged the list.
    '''
    if facility_list is None:
        return
    if facility_list.status != FacilityList.PENDING:
        raise ModerationError(
            f'This list is already {facility_list.status.lower()}, so its '
            f'error tags can no longer be changed.'
        )


@transaction.atomic
def add_tag(source, item_ids, code, moderator, field='', note=''):
    '''
    Put `code` on every row in `item_ids`. A row in "to approve" that gains a
    critical tag moves to "to remove".

    Rows that already carry the tag are left alone and reported as unchanged,
    so re-submitting the same action does not inflate the override log.
    '''
    _check_still_open(lock_list(source))
    entry = _catalog_entry(code)
    items = _items_for(source, item_ids)

    existing = set(
        FacilityListItemErrorTag.objects
        .filter(
            facility_list_item__in=items, error_tag=entry, field=field
        )
        .values_list('facility_list_item_id', flat=True)
    )

    changed, unchanged = [], []
    for item in items:
        if item.pk in existing:
            unchanged.append(item.pk)
            continue
        FacilityListItemErrorTag.objects.create(
            facility_list_item=item,
            error_tag=entry,
            field=field,
            note=note,
            source=FacilityListItemErrorTag.Source.MODERATOR,
            created_by=moderator,
        )
        _record(
            item, entry, ListModerationOverride.Action.ADDED, field, moderator
        )
        changed.append(item.pk)

    return OverrideResult(changed=changed, unchanged=unchanged)


@transaction.atomic
def remove_tag(source, item_ids, code, moderator, field=None):
    '''
    Delete `code` from every row in `item_ids`. A row in "to remove" that
    loses its last critical tag moves to "to approve".

    `field=None` deletes the code from the row whatever column it was raised
    against - which is what a moderator clearing an error means. Pass a
    specific field to delete only that one.

    Whether the tag came from the automated checks or from another moderator
    makes no difference: overruling the checks is the whole purpose, and the
    override log records who did it either way. A retired code can be deleted
    too, because rows tagged before it was retired still carry it.
    '''
    _check_still_open(lock_list(source))
    entry = _catalog_entry(code, require_active=False)
    items = _items_for(source, item_ids)

    applied = FacilityListItemErrorTag.objects.filter(
        facility_list_item__in=items, error_tag=entry
    )
    if field is not None:
        applied = applied.filter(field=field)

    by_item = {}
    for tag in applied:
        by_item.setdefault(tag.facility_list_item_id, []).append(tag)

    changed, unchanged = [], []
    for item in items:
        tags = by_item.get(item.pk)
        if not tags:
            unchanged.append(item.pk)
            continue
        for tag in tags:
            _record(
                item,
                entry,
                ListModerationOverride.Action.DELETED,
                tag.field,
                moderator,
            )
        FacilityListItemErrorTag.objects.filter(
            pk__in=[tag.pk for tag in tags]
        ).delete()
        changed.append(item.pk)

    return OverrideResult(changed=changed, unchanged=unchanged)


def moderation_queryset(source):
    '''
    The list items for guided moderation, with everything the page reads
    already loaded.

    The nested `error_tags__error_tag` is load-bearing, not an optimisation:
    `FacilityListItem.is_flagged` walks from each applied tag to its catalog
    entry, so prefetching only `error_tags` still issues a query per tag, and
    the page renders the whole list at once.
    '''
    return (
        FacilityListItem.objects
        .filter(source=source)
        .prefetch_related('error_tags__error_tag')
        .order_by('row_index')
    )


def split_sections(items):
    '''The two sections guided moderation opens with.'''
    to_remove, to_approve = [], []
    for item in items:
        (to_remove if item.is_flagged else to_approve).append(item)
    return to_remove, to_approve
