'''
Write a list-cleaning hand-off payload onto the rows of an uploaded list.

What this must not do, in order of how quietly it would go wrong:

* **Put a tag on the wrong row, or on the wrong list.** The two sides number
  rows differently; see `contract.ROW_NUMBER_OFFSET`. Alignment is checked in
  both directions and the payload's `list_id` is checked against the list, so
  a hand-off built for another list of the same length is refused rather than
  written wholesale. A payload that does not line up is refused outright
  rather than applied to the rows it happens to match.

* **Undo a moderator.** Ingest owns only tags it applied (`source=AUTOMATED`)
  and never touches a moderator's. It refuses to run once a moderator has
  started overriding on this list, and both sides take the same lock first
  (see `locking.lock_list`), so a moderator committing an override while the
  ingest is deciding cannot slip past the check.

* **Un-flag a row by accident.** A retired catalog entry keeps the tags
  already applied to rows - that is what `is_active=False` promises - so the
  clear-and-rewrite step deliberately does not touch tags whose entry has
  since been retired.

* **Pass off an unjudged row as clean.** A row whose batch never came back
  carries the rules layer's verdict only. That is recorded on the item so
  guided moderation can show it and v2 can refuse to auto-approve it.

The catalog is authoritative for what an error *means*: whether it holds a
row back is `ListErrorTag.is_critical`, never anything in the payload. The
payload's severity is therefore cross-checked against the catalog and any
disagreement is reported - it means the two have drifted - but it is not
stored, because the applied tag has no severity of its own to store it in.

Every malformed payload leaves this module as `IngestError`. A caller that
reports a bad hand-off should not have to catch `KeyError` as well.
'''

import json
from dataclasses import dataclass, field as dataclass_field

from django.db import transaction

from api.models import (
    FacilityListItem,
    FacilityListItemErrorTag,
    ListErrorTag,
    ListModerationOverride,
)

from .list_state import closed_reason
from .locking import lock_list
from .contract import (
    SEVERITY_FROM_PIPELINE,
    SUPPORTED_CONTRACT_VERSION,
    row_index_for,
)

# `FacilityListItemErrorTag.field` is a CharField(max_length=100). bulk_create
# runs no validation, so an over-long value would reach Postgres as a DataError
# that aborts the transaction well away from the row that caused it.
MAX_FIELD_LENGTH = 100

# Rows per bulk_create batch. An uploaded list can carry tens of thousands of
# rows and several tags each.
BATCH_SIZE = 1000


class IngestError(Exception):
    '''The payload cannot be applied to this list.'''


@dataclass
class IngestReport:
    rows: int = 0
    tags_created: int = 0
    tags_removed: int = 0
    incomplete_rows: int = 0
    skipped_codes: list = dataclass_field(default_factory=list)
    # Codes whose severity in the payload disagrees with the catalog, or is
    # not a severity this OS Hub knows. The catalog wins either way; this is
    # the signal that the two have drifted apart.
    severity_mismatches: list = dataclass_field(default_factory=list)
    # Tags the payload carries that a moderator had already applied by hand.
    # Left as the moderator's rather than duplicated.
    collided_with_moderator: int = 0
    # Tags the payload carries that a moderator had deleted from that row.
    # Not re-created: the run has no way of knowing they decided otherwise.
    withheld_from_moderator: int = 0


def _require(condition, message):
    if not condition:
        raise IngestError(message)


def _catalog():
    return {
        tag.code: tag
        for tag in ListErrorTag.objects.filter(is_active=True)
    }


def _validate_payload(source, payload):
    _require(isinstance(payload, dict), 'payload is not an object')

    version = payload.get('contract_version')
    _require(
        version == SUPPORTED_CONTRACT_VERSION,
        f'unsupported contract_version {version!r}; this OS Hub understands '
        f'{SUPPORTED_CONTRACT_VERSION}',
    )

    rows = payload.get('rows')
    _require(rows is not None, 'payload has no rows')
    _require(isinstance(rows, list), 'payload rows is not a list')

    _check_list_id(source, payload.get('list_id'))
    return rows


def _check_list_id(source, list_id):
    '''
    Refuse a hand-off built for a different list.

    Without this the only thing tying a payload to a list is that the row
    counts happen to agree, so a mix-up upstream writes one list's tags onto
    another's rows and every alignment check passes.

    Either identifier the pipeline may have been handed is accepted: the
    list's primary key or its uuid.
    '''
    _require(list_id is not None, 'payload has no list_id')

    facility_list = source.facility_list
    if facility_list is None:
        return

    accepted = {str(facility_list.pk), str(facility_list.uuid)}
    _require(
        str(list_id) in accepted,
        f'payload list_id {str(list_id)!r} is not this list '
        f'(id {facility_list.pk}, uuid {facility_list.uuid}); the hand-off '
        f'was built for a different list',
    )


def _resolve_items(source, rows, scope=None):
    '''Map every payload row to a list item, or refuse.

    Both directions are checked. A payload row with no item means the two are
    out of step; an item with no payload row means the run did not cover what
    it was supposed to. Either way the tags would describe a different list.

    `scope` is the set of `row_index` a partial run was asked to cover - a
    recheck of the rows that had no verdict. With one, both checks are made
    against that set instead of the whole list: a payload row outside it is
    refused as firmly as one belonging to another list, because the rows
    outside the scope keep tags this run never looked at and writing to them
    would replace a verdict with nothing.
    '''
    rows_on_list = FacilityListItem.objects.filter(source=source)
    if scope is not None:
        rows_on_list = rows_on_list.filter(row_index__in=scope)
    items = {
        item.row_index: item
        for item in rows_on_list.only('id', 'row_index')
    }

    resolved, missing, seen_rows = {}, [], set()
    for row in rows:
        _require(isinstance(row, dict), 'payload row is not an object')
        number = row.get('row')
        _require(number is not None, 'payload row has no row number')
        _require(
            isinstance(number, int) and not isinstance(number, bool),
            f'payload row number {number!r} is not an integer',
        )
        _require(
            number not in seen_rows,
            f'row {number} appears more than once in the payload',
        )
        seen_rows.add(number)

        item = items.get(row_index_for(number))
        if item is None:
            missing.append(number)
        else:
            resolved[number] = item

    # Not `_require`: these messages read the collection, and that helper
    # builds its message whether or not the condition holds.
    if missing:
        where = 'this run was asked for' if scope is not None else 'this list'
        raise IngestError(
            f'{len(missing)} payload row(s) have no matching list item '
            f'(first: row {missing[0]}, which would be row_index '
            f'{row_index_for(missing[0])}); the payload does not belong to '
            f'{where}, or the two disagree about row numbering'
        )

    uncovered = set(items) - {item.row_index for item in resolved.values()}
    if uncovered:
        what = (
            'the rows it was asked for' if scope is not None
            else 'the whole list'
        )
        raise IngestError(
            f'{len(uncovered)} list item(s) are not in the payload (first '
            f'row_index: {min(uncovered)}); the run did not cover {what}'
        )
    return resolved


def _tags_a_moderator_deleted(source):
    '''
    (item_id, code, field) of every tag a moderator deleted on this list.

    A re-ingest must not put these back. The moderator looked at the row and
    disagreed with the automated verdict; the checks have no way of knowing
    that and would tag it again on the next run, which would both undo their
    decision and leave the override log describing something that no longer
    holds.

    This used to refuse the whole hand-off whenever any override existed on
    the list, which is one row's decision blocking every other row. On a
    list that was auto-approved, releasing one held row would then stop the
    contributor's repair of a different row from ever being ingested, and
    that row would stay held for good. The protection is per-row, so the
    check is too.

    Keyed on the denormalised `error_tag_code` rather than the FK, which is
    nullable: purging a catalog entry sets it to NULL, and re-creating the
    entry under the same code would give it a new id. The code is what the
    payload carries, so it is what matches.

    A moderator who deleted a tag and then applied it again by hand has a
    `MODERATOR`-sourced tag on the row now, and `_existing_moderator_keys`
    already stops the payload colliding with it.
    '''
    return {
        (item_id, code, name)
        for item_id, code, name in ListModerationOverride.objects
        .filter(
            facility_list_item__source=source,
            action=ListModerationOverride.Action.DELETED,
        )
        .values_list('facility_list_item_id', 'error_tag_code', 'field')
    }


def _existing_moderator_keys(source):
    '''(item_id, tag_id, field) of every tag a moderator applied by hand.

    Those survive the clear below, so the payload must not try to create them
    again - the unique constraint would turn it into an IntegrityError.
    '''
    return {
        (item_id, tag_id, name)
        for item_id, tag_id, name in FacilityListItemErrorTag.objects
        .filter(
            facility_list_item__source=source,
            source=FacilityListItemErrorTag.Source.MODERATOR,
        )
        .values_list('facility_list_item_id', 'error_tag_id', 'field')
    }


def _clear_owned_tags(source, item_ids=None):
    '''
    Remove the tags this ingest owns, so a re-run after the contributor fixed
    a row does not leave the old tag behind.

    Scoped to entries that are still active. A retired entry's tags are left
    alone: `is_active=False` stops a code being ingested, and the catalog
    promises tags already applied keep resolving, so clearing them here would
    silently un-flag every row carrying a code that was retired after the
    first ingest.

    `item_ids` narrows it to the rows a partial run covered. Without that
    narrowing a recheck of three rows would clear the automated tags of every
    other row on the list and write back only its own three, which would
    silently un-flag the rest - the single worst thing this file could do,
    since it looks exactly like a clean list.
    '''
    owned = FacilityListItemErrorTag.objects.filter(
        facility_list_item__source=source,
        source=FacilityListItemErrorTag.Source.AUTOMATED,
        error_tag__is_active=True,
    )
    if item_ids is not None:
        owned = owned.filter(facility_list_item_id__in=item_ids)
    removed, _ = owned.delete()
    return removed


def _tag_rows(rows, resolved, catalog, moderator_keys, deleted_keys, report):
    to_create = []
    incomplete = []
    skipped = set()
    mismatched = set()
    # Keyed across the whole run, not per payload row: the same (item, code,
    # field) reached twice in any way must collapse rather than collide.
    seen = set(moderator_keys)

    for row in rows:
        item = resolved[row['row']]
        if row.get('needs_review'):
            incomplete.append(item.pk)

        tags = row.get('tags') or []
        _require(
            isinstance(tags, list),
            f'row {row["row"]}: tags is not a list',
        )
        for tag in tags:
            _require(
                isinstance(tag, dict),
                f'row {row["row"]}: tag is not an object',
            )
            code = tag.get('code')
            _require(
                code is not None, f'row {row["row"]}: tag has no code'
            )
            # A code that is not a string cannot be looked up (an unhashable
            # one raises) and cannot be sorted alongside the others when the
            # report names what was skipped. Refusing here keeps every
            # malformed payload an IngestError, which is what callers catch.
            _require(
                isinstance(code, str),
                f'row {row["row"]}: tag code {code!r} is not a string',
            )

            entry = catalog.get(code)
            if entry is None:
                skipped.add(code)
                continue

            # The catalog decides what this error means; the payload's
            # severity is only cross-checked. A disagreement is reported
            # rather than raised, because it changes nothing about how the
            # row is treated.
            severity = tag.get('severity')
            _require(
                severity is None or isinstance(severity, str),
                f'row {row["row"]}: tag severity {severity!r} is not a '
                f'string',
            )
            translated = SEVERITY_FROM_PIPELINE.get(severity)
            if translated is None or translated != entry.severity:
                mismatched.add(code)

            name = tag.get('field') or ''
            _require(
                isinstance(name, str),
                f'row {row["row"]}: tag field {name!r} is not a string',
            )
            _require(
                len(name) <= MAX_FIELD_LENGTH,
                f'row {row["row"]}: tag field is {len(name)} characters, '
                f'over the {MAX_FIELD_LENGTH} this column stores',
            )

            # The moderator looked at this row and took this tag off it.
            # Putting it back would overrule them from a run that has no
            # idea they decided anything.
            if (item.pk, code, name) in deleted_keys:
                report.withheld_from_moderator += 1
                continue

            key = (item.pk, entry.pk, name)
            if key in seen:
                if key in moderator_keys:
                    report.collided_with_moderator += 1
                continue
            seen.add(key)

            note = tag.get('note') or ''
            _require(
                isinstance(note, str),
                f'row {row["row"]}: tag note is not a string',
            )
            to_create.append(FacilityListItemErrorTag(
                facility_list_item=item,
                error_tag=entry,
                field=name,
                note=note,
                source=FacilityListItemErrorTag.Source.AUTOMATED,
            ))

    report.skipped_codes = sorted(skipped)
    report.severity_mismatches = sorted(mismatched)
    return to_create, incomplete


@transaction.atomic
def ingest_handoff(source, payload, scope=None) -> IngestReport:
    '''
    Apply `payload` to the list items of `source`. All or nothing.

    `scope` is a set of `row_index` when this is a partial run - a recheck of
    the rows that came back without a verdict. The payload must then cover
    exactly those rows, and nothing outside them is read or written: their
    tags, their `automated_check_incomplete`, and no other row's. A full
    hand-off passes no scope and covers the whole list, as before.
    '''
    # A list that has been decided and has no rows still waiting is finished
    # with, whether or not a moderator overrode anything: agreeing with every
    # automated tag and pressing Approve writes no override at all, so the
    # per-row check below would not on its own stop a redelivered hand-off
    # rewriting the tags of rows that had already gone. This is what does.
    #
    # A decided list that still has pending rows is a different thing. It was
    # approved without a moderator, its flagged rows are waiting for their
    # contributor, and running the checks again over what they fixed is the
    # step that releases them.
    reason = closed_reason(lock_list(source), source)
    _require(reason is None, reason or '')
    rows = _validate_payload(source, payload)
    resolved = _resolve_items(source, rows, scope)

    report = IngestReport(rows=len(rows))
    moderator_keys = _existing_moderator_keys(source)
    deleted_keys = _tags_a_moderator_deleted(source)
    to_create, incomplete = _tag_rows(
        rows, resolved, _catalog(), moderator_keys, deleted_keys, report
    )

    # The rows this run is answerable for. `None` outside a partial run, so
    # the clear and the flag reset cover the list, which is what a full
    # hand-off means.
    covered = (
        None if scope is None else [item.pk for item in resolved.values()]
    )
    report.tags_removed = _clear_owned_tags(source, covered)
    FacilityListItemErrorTag.objects.bulk_create(
        to_create, batch_size=BATCH_SIZE
    )
    report.tags_created = len(to_create)

    cleared = FacilityListItem.objects.filter(source=source)
    if covered is not None:
        cleared = cleared.filter(pk__in=covered)
    cleared.update(automated_check_incomplete=False)
    if incomplete:
        FacilityListItem.objects.filter(pk__in=incomplete).update(
            automated_check_incomplete=True
        )
    report.incomplete_rows = len(incomplete)
    return report


def load_payload(path):
    '''
    Read a hand-off from a file.

    Lives beside the ingest rather than in the view that calls it, so the
    command-line path does not drag the whole view layer in with it: a local
    ingest is what you reach for when the web stack is unhealthy.
    '''
    with open(path, encoding='utf-8') as handle:
        payload = json.load(handle)
    _require(
        isinstance(payload, dict),
        'The hand-off file must hold a JSON object.',
    )
    return payload
