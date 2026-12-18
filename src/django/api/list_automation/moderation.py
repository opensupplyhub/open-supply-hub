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

from dataclasses import dataclass, field as dataclass_field

from django.db import transaction

from api.models import (
    FacilityListItem,
    FacilityListItemErrorTag,
    ListErrorTag,
    ListModerationOverride,
)

from .list_state import closed_reason, pending_only
from .locking import lock_list
from .pending import reconcile


class ModerationError(Exception):
    '''The requested override cannot be applied.'''


@dataclass
class OverrideResult:
    changed: list
    unchanged: list
    # Rows this override let go of: pending rows whose last critical tag the
    # moderator deleted. Empty whenever the list is still being moderated,
    # where no row is pending in the first place.
    released: list = dataclass_field(default_factory=list)

    @property
    def changed_count(self):
        return len(self.changed)


def _items_for(source, item_ids, pending_rows_only=False):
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
    if pending_rows_only:
        # The list has been decided, so the rows that went out are on OS Hub
        # already. Tagging one of those now would move nothing and be acted
        # on by nobody; the rows still waiting are the live part of the list.
        gone = [
            item.pk for item in items
            if item.status != FacilityListItem.ITEM_PENDING
        ]
        if gone:
            raise ModerationError(
                f'{len(gone)} row(s) of this list are no longer waiting, so '
                f'their error tags cannot be changed: {sorted(gone)[:5]}'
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


def _check_still_open(facility_list, source):
    '''
    Refuse an override on a list that is finished with, and say whether only
    its pending rows may still change.

    A decided list with no rows waiting is finished: its rows have been
    removed or handed on, so a tag added now moves nothing and writes an
    override into a log meant to record judgements made while the list was
    being moderated. A decided list that still has pending rows is halfway
    through, and those rows are exactly what a moderator may still act on.
    '''
    reason = closed_reason(facility_list, source)
    if reason is not None:
        raise ModerationError(reason)
    return pending_only(facility_list)


def _settle(items, pending_rows_only, moderator):
    '''
    Put the rows this override touched back into the right status.

    Only on a list already approved, where a row is held in `ITEM_PENDING`
    and a moderator deleting its last critical tag is what lets it go. The
    rows are restricted to the pending ones before they get here, so this
    can release a row but never hold one: a row already on OS Hub is not
    taken back by a tag.

    While a list is still being moderated this does nothing at all, and must
    not - there a flagged row stays `PARSED` until the moderator approves
    the list, and holding it here would take it out of the removal step the
    approval runs.
    '''
    if not pending_rows_only:
        return []
    # Re-read rather than reuse the rows the tags were just written through.
    # Whether `item.error_tags.all()` still describes the row afterwards
    # depends on whether that caller happened to prefetch, and a release that
    # silently stopped working the day someone added a prefetch is not a
    # dependency worth having.
    fresh = (
        FacilityListItem.objects
        .filter(pk__in=[item.pk for item in items])
        .prefetch_related('error_tags__error_tag')
    )
    return reconcile(fresh, moderator=moderator).released


@transaction.atomic
def add_tag(source, item_ids, code, moderator, field='', note=''):
    '''
    Put `code` on every row in `item_ids`. A row in "to approve" that gains a
    critical tag moves to "to remove".

    Rows that already carry the tag are left alone and reported as unchanged,
    so re-submitting the same action does not inflate the override log.
    '''
    pending_rows_only = _check_still_open(lock_list(source), source)
    entry = _catalog_entry(code)
    items = _items_for(source, item_ids, pending_rows_only)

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

    return OverrideResult(
        changed=changed,
        unchanged=unchanged,
        released=_settle(items, pending_rows_only, moderator),
    )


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
    pending_rows_only = _check_still_open(lock_list(source), source)
    entry = _catalog_entry(code, require_active=False)
    items = _items_for(source, item_ids, pending_rows_only)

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

    return OverrideResult(
        changed=changed,
        unchanged=unchanged,
        released=_settle(items, pending_rows_only, moderator),
    )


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


def split_sections(items, releasing=False):
    '''
    The two sections guided moderation opens with.

    On a list a moderator is still deciding, any tag puts a row in "to
    remove": approving the list takes out every row that still carries
    one, note or critical error alike, so the section shows exactly what
    Approve will remove. Deleting a row's tags is how a moderator accepts
    it.

    On a list already approved and still holding rows, every row shown is
    held and nothing is removed in bulk, so the split is only a way of
    reading them: critical errors first, notes after.
    '''
    to_remove, to_approve = [], []
    for item in items:
        if releasing:
            flagged = item.is_flagged
        else:
            flagged = len(item.error_tags.all()) > 0
        (to_remove if flagged else to_approve).append(item)
    return to_remove, to_approve
