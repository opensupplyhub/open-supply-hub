"""
Guided moderation (phase 1) and auto-approval with pending rows
(phase 2) for contributor lists.

Runs beside the existing list flow, behind its own switches:

`enable_guided_moderation`   the moderator's page: the list split into
                             "to remove" and "to approve" from the
                             error tags, tag overrides, one Approve or
                             Reject, and the feedback email built from
                             the tags.
`enable_list_auto_approval`  after the contributor submits, rows with
                             no critical tag load with no moderator and
                             flagged rows are held as pending.

seed_tags       -> turn what the automated checks left unresolved into
                   tags on rows. Idempotent: a tag a moderator deleted
                   is not put back.
moderation_payload -> the whole list in one response.
set_tags        -> add or delete a tag on many rows; every change is
                   kept on record.
build_email / decide -> the email from the tags, then the decision.
auto_approve    -> phase 2, called when a list-cleaning run closes.
fix_pending_row / ask_moderator / keep_pending / release -> the life
                   of a pending row.
report          -> what happened, for staff.

No model is called from here. Re-checking a fixed pending row uses the
deterministic rules only, so these two phases add nothing to the cost
per row of the automated checks.
"""
import csv
import io
import logging
import re

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Count, F, Q
from django.utils import timezone
from django.utils.html import escape
from waffle import switch_is_active

from api.constants import ProcessingAction
from api.facility_history import create_dissociate_match_change_reason
from api.models.facility.facility_list import FacilityList
from api.models.facility.facility_list_item import FacilityListItem
from api.models.facility.facility_match import FacilityMatch
from api.models.facility.list_cleaning_run import (
    ListCleaningRun,
    ListCleaningSuggestion,
)
from api.models.facility.list_moderation import (
    ListEmailTemplate,
    ListFeedbackEmail,
    ListErrorTag,
    ListItemTag,
    ListModeration,
    ListPendingRow,
    ListRecheck,
)
from api.services import list_cleaning
from api.services.list_cleaning import service as cleaning_service
from api.services.list_cleaning.stub import run_rules

log = logging.getLogger(__name__)

GUIDED_SWITCH = 'enable_guided_moderation'
AUTO_SWITCH = 'enable_list_auto_approval'
ROW_OFFSET = cleaning_service.ROW_OFFSET

ROW_NOT_READ = 'row_not_read'
POSSIBLE_DUPLICATE = 'possible_duplicate'
EXACT_DUPLICATE = 'exact_duplicate'

# The four parts of a list as a moderator sees it. Only "approve" rows
# go onto OS Hub. "review" rows carry a note or a tag that is not
# critical: they wait for a moderator, like rows with a critical tag.
SECTION_UNREAD = 'unread'
SECTION_REMOVE = 'remove'
SECTION_REVIEW = 'review'
SECTION_APPROVE = 'approve'

# The most times the automated checks can be run again over one list.
# Each one is another full run of the checks, at the same cost per row.
MAX_RECHECKS = getattr(settings, 'LIST_MODERATION_MAX_RECHECKS', 2)

STATE_READY = 'ready'
STATE_REVIEW_OPEN = 'review_open'
STATE_DECIDED = 'decided'

# How many rows the email names under each error before "and N more".
EMAIL_EXAMPLES = 5

HELD_ACTION = 'list_moderation_pending'
FIX_ACTION = 'list_moderation_fix'
FIX_IN_REVIEW = 'review'
FIX_WHILE_PENDING = 'pending'
RELEASED_ACTION = 'list_moderation_released'

# The tag a moderator's "Remove" puts on a row. It is an ordinary
# critical tag, so the row is left off OS Hub and the email explains it.
# The tag a moderator's "Approve" puts on a row in "to review": they
# have read its notes and the row is fine. Not critical, never emailed.
REVIEWED_TAG = 'reviewed_by_moderator'
REVIEWED_TAG_DEFAULTS = {
    'label': 'Reviewed by a moderator',
    'is_critical': False,
    'auto_flag': False,
    'locked': False,
    'email_text': '',
    'sort_order': 1010,
}

REMOVED_TAG = 'removed_by_moderator'
REMOVED_TAG_DEFAULTS = {
    'label': 'Removed by a moderator',
    'is_critical': True,
    'auto_flag': False,
    'locked': False,
    'sort_order': 990,
    'email_text': ('These rows were taken out by one of our moderators. '
                   'Reply to this email and we will explain.'),
}
SPECIAL_TAGS = {REMOVED_TAG: REMOVED_TAG_DEFAULTS,
                REVIEWED_TAG: REVIEWED_TAG_DEFAULTS}


class ModerationError(ValueError):
    """Something the caller asked for that the list's state forbids."""


def guided_enabled():
    return switch_is_active(GUIDED_SWITCH)


def auto_enabled():
    return switch_is_active(AUTO_SWITCH)


# ---- tags -------------------------------------------------------------

def serialize_tag(tag):
    return {
        'code': tag.code,
        'label': tag.label,
        'is_critical': tag.is_critical,
        'auto_flag': tag.auto_flag,
        'locked': tag.locked,
        'email_text': tag.email_text,
        'field': tag.field,
        'is_active': tag.is_active,
        'sort_order': tag.sort_order,
    }


def serialize_template(template):
    return {
        'key': template.key,
        'label': template.get_key_display(),
        'subject': template.subject,
        'intro': template.intro,
        'closing': template.closing,
    }


def catalog():
    return [serialize_tag(t) for t in ListErrorTag.objects.all()]


def config():
    return {
        'guided_enabled': guided_enabled(),
        'auto_enabled': auto_enabled(),
        'tags': catalog(),
        'templates': [serialize_template(t)
                      for t in ListEmailTemplate.objects.all()],
    }


def save_tag(data):
    """Create or update one tag from the moderation page."""
    code = str(data.get('code') or '').strip().lower().replace(' ', '_')
    if not code:
        raise ModerationError('A tag needs a code.')
    label = str(data.get('label') or '').strip()
    tag = ListErrorTag.objects.filter(code=code).first()
    if tag is None:
        if not label:
            raise ModerationError('A new tag needs a label.')
        tag = ListErrorTag(code=code, sort_order=500)
    if label:
        tag.label = label
    for field in ('is_critical', 'auto_flag', 'is_active'):
        if field in data:
            setattr(tag, field, bool(data[field]))
    if 'email_text' in data:
        tag.email_text = str(data['email_text'] or '')
    if 'field' in data:
        tag.field = str(data['field'] or '')[:200]
    if 'sort_order' in data:
        tag.sort_order = int(data['sort_order'])
    tag.save()
    return tag


def save_template(data):
    key = data.get('key')
    if key not in dict(ListEmailTemplate.KEY_CHOICES):
        raise ModerationError('Unknown email template.')
    template, _ = ListEmailTemplate.objects.get_or_create(
        key=key, defaults={'subject': '', 'intro': ''})
    for field in ('subject', 'intro', 'closing'):
        if field in data:
            setattr(template, field, str(data[field] or ''))
    template.save()
    return template


def _codes(code):
    return [c.strip() for c in (code or '').split('+') if c.strip()]


# Several tags are kept once per column (spelling_name, spelling_address
# and so on). The automated checks may name only the kind of error and
# the column it is in, so the two are joined to find the tag.
FIELD_SUFFIXES = {
    'name': 'name',
    'address': 'address',
    'parent_company': 'parent_company',
    'sector_product_type': 'spt',
    'facility_type_processing_type': 'ftpt',
    'number_of_workers': 'now',
}


def _tag_code(code, field, known):
    """The code of the tag for a finding: its own if there is a tag
    with that code, else the tag of that kind for the finding's
    column, else the code unchanged."""
    if code in known:
        return code
    suffix = FIELD_SUFFIXES.get(field or '')
    if suffix and f'{code}_{suffix}' in known:
        return f'{code}_{suffix}'
    return code


def _known_codes():
    return set(ListErrorTag.objects.values_list('code', flat=True))


def _latest_run(facility_list):
    return facility_list.cleaning_runs.first()


def _settled_run(facility_list):
    return list_cleaning.settle_run(_latest_run(facility_list))


def _review_open(run):
    return run is not None and list_cleaning.window_open(run)


def _unresolved(suggestion, item, held=False):
    """Whether an automated finding still stands on the row. A finding
    stands until a moderator clears it, even when the contributor
    edited the value in their review: the checks are not run again on
    an edit, so nothing has confirmed the new value. Only removing the
    row settles it."""
    S = ListCleaningSuggestion
    if item is None:
        return False
    # A pending row is held, not removed: its findings still stand.
    if item.status in cleaning_service.REMOVED_STATUSES and not held:
        return False
    if suggestion.kind == S.CORRECTION:
        return False
    if suggestion.kind == S.REMOVAL:
        return not suggestion.applied
    return True


def _finding_note(suggestion):
    """The note on a finding's tag. An edit the contributor made in
    their review is spelled out, so the moderator can judge it."""
    note = suggestion.note or ''
    if (suggestion.applied
            and suggestion.decision == ListCleaningSuggestion.EDITED):
        note = (f'{note} The contributor changed this in their review: '
                f'"{suggestion.original_value}" to '
                f'"{suggestion.decided_value}". It has not been checked '
                'again.').strip()
    return note


def _items(facility_list):
    return list(
        FacilityListItem.objects
        .filter(source=facility_list.source)
        .order_by('row_index'))


@transaction.atomic
def _finding_tag(tags, code):
    """
    The tag for a finding of the automated checks. Every finding is a
    tag: one whose code is not in the standard list yet is added to it
    as a tag that is not critical, for staff to reword or make critical.
    """
    tag = tags.get(code)
    if tag is None:
        tag, _ = ListErrorTag.objects.get_or_create(code=code, defaults={
            'label': code.replace('_', ' ').capitalize(),
            'is_critical': False,
            'auto_flag': True,
            'locked': False,
            'email_text': '',
            'sort_order': 500,
        })
        tags[code] = tag
    return tag if tag.is_active else None


COMPANY_WORDS = re.compile(
    r'\b(ltd|limited|co|company|pvt|private|inc|llc|plc)\b')


def _squash(value):
    return re.sub(r'[^a-z0-9]+', '', str(value or '').lower())


def _duplicate_key(item):
    """Name and address with case, spacing, punctuation and words like
    "Ltd" taken out: rows that agree on both look like one location."""
    raw = item.raw_json or {}
    name = re.sub(r'[.,]', ' ', str(raw.get('name') or item.name or '')
                  .lower())
    name = _squash(COMPANY_WORDS.sub(' ', name))
    address = _squash(raw.get('address') or item.address)
    if not name or not address:
        return None
    return (name, address)


def possible_duplicates(items):
    """{item id: [row numbers of the rows it looks the same as]} for
    the rows that are still in the list. A plain comparison, with no
    model call."""
    groups = {}
    for item in items:
        if item.status in (FacilityListItem.ERROR_PARSING,
                           FacilityListItem.DUPLICATE,
                           FacilityListItem.ITEM_REMOVED):
            continue
        key = _duplicate_key(item)
        if key is not None:
            groups.setdefault(key, []).append(item)
    found = {}
    for group in groups.values():
        if len(group) < 2:
            continue
        for item in group:
            found[item.id] = sorted(
                other.row_index + ROW_OFFSET
                for other in group if other.id != item.id)
    return found


def seed_tags(facility_list):
    """
    Put the starting tags on the list's rows: one for every unresolved
    finding of the automated checks, critical or not, plus the locked
    tags for rows OS Hub could not read or dropped as exact duplicates.
    Safe to call again: a row keeps at most one automatic tag of each
    kind, and one a moderator deleted stays deleted. On a list already
    approved automatically only its pending rows are touched.
    """
    tags = {t.code: t for t in ListErrorTag.objects.all()}
    items = _items(facility_list)
    by_id = {i.id: i for i in items}
    held = set(
        ListPendingRow.objects
        .filter(facility_list_item__in=by_id.keys(),
                state=ListPendingRow.PENDING)
        .values_list('facility_list_item_id', flat=True))
    awaiting = facility_list.status == FacilityList.PENDING
    existing = set(
        ListItemTag.objects
        .filter(facility_list_item__in=by_id.keys())
        .exclude(source=ListItemTag.MODERATOR)
        .values_list('facility_list_item_id', 'tag__code'))
    new = []

    def add(item, code, source, suggestion=None, note=''):
        code = _tag_code(
            code, suggestion.field if suggestion else '', tags)
        if (item.id, code) in existing:
            return
        tag = _finding_tag(tags, code)
        if tag is None:
            return
        existing.add((item.id, code))
        new.append(ListItemTag(
            facility_list_item=item, tag=tag, source=source,
            suggestion=suggestion, note=note or '',
            field=(suggestion.field if suggestion else '') or ''))

    if awaiting:
        for item in items:
            if item.status == FacilityListItem.ERROR_PARSING:
                add(item, ROW_NOT_READ, ListItemTag.SYSTEM)
            elif item.status == FacilityListItem.DUPLICATE:
                add(item, EXACT_DUPLICATE, ListItemTag.SYSTEM)
        # Rows that look like one location are held for a moderator,
        # who picks the one to keep.
        for item_id, others in possible_duplicates(items).items():
            numbers = ', '.join(str(n) for n in others)
            add(by_id[item_id], POSSIBLE_DUPLICATE, ListItemTag.SYSTEM,
                note=f'Looks like the same location as row {numbers}. '
                     'Approve the one to keep and remove the other.')

    run = _latest_run(facility_list)
    if run is not None:
        for s in run.suggestions.exclude(
                kind=ListCleaningSuggestion.CORRECTION):
            item = by_id.get(s.facility_list_item_id)
            if item is None or not (awaiting or item.id in held):
                continue
            if not _unresolved(s, item, item.id in held):
                continue
            for code in _codes(s.code):
                add(item, code, ListItemTag.LISTBOT, suggestion=s,
                    note=_finding_note(s))
    if new:
        ListItemTag.objects.bulk_create(new)
    return len(new)


# ---- the list as the moderator sees it ---------------------------------

def _columns(facility_list, items):
    header = facility_list.header or ''
    columns = []
    if header:
        try:
            cells = next(csv.reader(io.StringIO(header)))
            columns = [c.strip() for c in cells]
        except (csv.Error, StopIteration):
            columns = []
    seen = set(columns)
    for item in items:
        for key in (item.raw_json or {}):
            if key not in seen:
                seen.add(key)
                columns.append(key)
    return [c for c in columns if c]


def _values(item, columns):
    raw = item.raw_json or {}
    if raw:
        return {c: '' if raw.get(c) is None else str(raw.get(c))
                for c in columns}
    # A row that never parsed has no key-value form: read the line.
    try:
        cells = next(csv.reader(io.StringIO(item.raw_data or '')))
    except (csv.Error, StopIteration):
        cells = []
    return {c: (cells[i] if i < len(cells) else '')
            for i, c in enumerate(columns)}


def _user_label(user):
    if user is None:
        return None
    return getattr(user, 'email', None) or str(user)


def _serialize_row_tag(row_tag):
    return {
        'id': row_tag.id,
        'code': row_tag.tag.code,
        'label': row_tag.tag.label,
        'is_critical': row_tag.tag.is_critical,
        'locked': row_tag.tag.locked,
        'email_text': row_tag.tag.email_text,
        'source': row_tag.source,
        'added_by': _user_label(row_tag.added_by),
        'added_at': row_tag.added_at,
        'note': row_tag.note,
        'field': (row_tag.field
                  or (row_tag.suggestion.field
                      if row_tag.suggestion_id else '')
                  or row_tag.tag.field),
    }


def _serialize_pending(pending):
    if pending is None:
        return None
    return {
        'state': pending.state,
        'asked_at': pending.asked_at,
        'ask_note': pending.ask_note,
        'reviewed_at': pending.reviewed_at,
        'review_outcome': pending.review_outcome,
        'released_at': pending.released_at,
        'released_how': pending.released_how,
    }


def _locked_reason(item, pending):
    if item.status == FacilityListItem.ERROR_PARSING:
        return 'OS Hub could not read this row.'
    if item.status == FacilityListItem.DUPLICATE:
        return 'Exact duplicate of another row in this list.'
    if item.status == FacilityListItem.ITEM_REMOVED:
        # A pending row, or one a moderator took out of the pending
        # rows, which can still be put back.
        if pending is not None and pending.state in (
                ListPendingRow.PENDING, ListPendingRow.REMOVED):
            return ''
        return 'Removed.'
    return ''


def _section(item, locked, tags, notes):
    # Rows the upload itself set aside: ones it could not read, and
    # exact copies of an earlier row (the first copy carries on). They
    # are not errors a moderator decides on, so they sit apart.
    if item.status in (FacilityListItem.ERROR_PARSING,
                       FacilityListItem.DUPLICATE):
        return SECTION_UNREAD
    if locked or any(t['is_critical'] for t in tags):
        return SECTION_REMOVE
    codes = {t['code'] for t in tags}
    if REVIEWED_TAG in codes:
        return SECTION_APPROVE
    if notes or codes:
        return SECTION_REVIEW
    return SECTION_APPROVE


class _ListView:
    """Everything needed to describe the rows of one list, read once."""

    def __init__(self, facility_list, item_ids=None):
        self.facility_list = facility_list
        self.all_items = _items(facility_list)
        self.columns = _columns(facility_list, self.all_items)
        self.items = (self.all_items if item_ids is None else
                      [i for i in self.all_items if i.id in set(item_ids)])
        ids = [i.id for i in self.items]
        self.tags = {}
        for row_tag in (ListItemTag.objects
                        .filter(facility_list_item__in=ids,
                                removed_at__isnull=True)
                        .select_related('tag', 'added_by', 'suggestion')):
            self.tags.setdefault(
                row_tag.facility_list_item_id, []).append(row_tag)
        # A finding whose tag a moderator has deleted is settled: it
        # must not come back as a note and hold the row in "to review".
        self.settled = set(
            ListItemTag.objects
            .filter(facility_list_item__in=ids, removed_at__isnull=False)
            .values_list('facility_list_item_id', 'tag__code'))
        self.pending = {
            p.facility_list_item_id: p
            for p in ListPendingRow.objects.filter(
                facility_list_item__in=ids)}
        self.labels = dict(
            ListErrorTag.objects.values_list('code', 'label'))
        self.notes = {}
        self.changed = {}
        # What the contributor edited by hand, per row and column: the
        # value as uploaded and the value now.
        self.edits = {}
        self.recheck = _last_recheck(facility_list)
        # (item id, code) for everything the re-check found, and the
        # rows it looked at: a tag from the first checks is marked as
        # still there or no longer found.
        self.rechecked = set()
        self.refound = set()
        by_id = {i.id: i for i in self.items}
        run = _latest_run(facility_list)
        if run is not None:
            for s in run.suggestions.filter(
                    facility_list_item__in=ids).order_by('id'):
                item = by_id.get(s.facility_list_item_id)
                if (s.applied and s.field
                        and s.kind != ListCleaningSuggestion.REMOVAL):
                    self.changed.setdefault(item.id, set()).add(s.field)
                    if s.decision == ListCleaningSuggestion.EDITED:
                        self._edit(item.id, s.field, s.original_value,
                                   s.decided_value, FIX_IN_REVIEW)
                    if s.kind != ListCleaningSuggestion.ISSUE:
                        continue
                if (self.recheck is None
                        and s.kind == ListCleaningSuggestion.ISSUE
                        and _unresolved(s, item, self._held(item))):
                    self._note(item.id, s.code, s.field, s.note)
        if self.recheck is not None:
            self.rechecked = set(self.recheck.summary.get('item_ids') or [])
            for f in self.recheck.findings:
                self.refound.add((f['item_id'], _tag_code(
                    f['code'], f.get('field', ''), self.labels)))
                if f['item_id'] in by_id:
                    self._note(f['item_id'], f['code'], f.get('field', ''),
                               f.get('note', ''))

    def _edit(self, item_id, field, old, new, where):
        """Record an edit: the first old value and the last new one."""
        entry = self.edits.setdefault(item_id, {}).setdefault(
            field, {'field': field, 'old': old or '', 'where': where})
        entry['new'] = new or ''
        entry['where'] = where
        self.changed.setdefault(item_id, set()).add(field)

    def _fixes(self, item):
        """Edits the contributor made on the pending rows page."""
        for result in item.processing_results or []:
            if result.get('action') != FIX_ACTION:
                continue
            for change in result.get('changes') or []:
                self._edit(item.id, change.get('field'),
                           change.get('old'), change.get('new'),
                           FIX_WHILE_PENDING)

    def _held(self, item):
        pending = self.pending.get(item.id)
        return (pending is not None
                and pending.state == ListPendingRow.PENDING)

    def _note(self, item_id, code, field, note):
        for one in _codes(code):
            one = _tag_code(one, field, self.labels)
            self.notes.setdefault(item_id, []).append({
                'code': one,
                'label': self.labels.get(one, one.replace('_', ' ')),
                'field': field,
                'note': note,
            })

    def _recheck_state(self, item, row_tag):
        """Whether the re-check still found what this tag is for."""
        if (row_tag.source != ListItemTag.LISTBOT
                or item.id not in self.rechecked):
            return ''
        if (item.id, row_tag.tag.code) in self.refound:
            return 'remains'
        return 'cleared'

    def row(self, item):
        pending = self.pending.get(item.id)
        self._fixes(item)
        tags = [{**_serialize_row_tag(t),
                 'recheck': self._recheck_state(item, t)}
                for t in self.tags.get(item.id, [])]
        reason = _locked_reason(item, pending)
        locked = bool(reason)
        tagged = {t['code'] for t in tags}
        notes = [n for n in self.notes.get(item.id, [])
                 if n['code'] not in tagged
                 and (item.id, n['code']) not in self.settled]
        return {
            'removed': REMOVED_TAG in tagged,
            'reviewed': REVIEWED_TAG in tagged,
            'id': item.id,
            'row': item.row_index + ROW_OFFSET,
            'status': item.status,
            'values': _values(item, self.columns),
            'changed': sorted(self.changed.get(item.id, ())),
            'edits': [e for e in self.edits.get(item.id, {}).values()
                      if e['old'] != e['new']],
            'tags': tags,
            'notes': notes,
            'section': _section(item, locked, tags, notes),
            'locked': locked,
            'locked_reason': reason,
            'pending': _serialize_pending(pending),
        }

    def rows(self):
        return [self.row(item) for item in self.items]


def override_log(facility_list, limit=500):
    """Every time a moderator overruled the checks on this list: a tag
    they added, or a tag they deleted. Newest first."""
    entries = []
    row_tags = (ListItemTag.objects
                .filter(facility_list_item__source=facility_list.source)
                .filter(Q(source=ListItemTag.MODERATOR)
                        | Q(removed_reason='moderator'))
                .select_related('tag', 'added_by', 'removed_by',
                                'facility_list_item'))
    for row_tag in row_tags:
        item = row_tag.facility_list_item
        base = {
            'code': row_tag.tag.code,
            'label': row_tag.tag.label,
            'row': item.row_index + ROW_OFFSET,
            'name': item.name,
        }
        if row_tag.source == ListItemTag.MODERATOR:
            entries.append({**base, 'action': 'added',
                            'at': row_tag.added_at,
                            'by': _user_label(row_tag.added_by)})
        if row_tag.removed_reason == 'moderator' and row_tag.removed_at:
            entries.append({**base, 'action': 'deleted',
                            'at': row_tag.removed_at,
                            'by': _user_label(row_tag.removed_by)})
    entries.sort(key=lambda e: e['at'], reverse=True)
    return entries[:limit]


def _counts(rows):
    return {
        'total': len(rows),
        'remove': len([r for r in rows if r['section'] == SECTION_REMOVE
                       and not r['removed']]),
        'removed': len([r for r in rows if r['removed']]),
        'review': len([r for r in rows
                       if r['section'] == SECTION_REVIEW]),
        'approve': len([r for r in rows
                        if r['section'] == SECTION_APPROVE]),
        'unread': len([r for r in rows
                       if r['section'] == SECTION_UNREAD]),
        # Everything that goes onto OS Hub: nothing with a critical
        # tag or an unread note.
        'load': len([r for r in rows
                     if r['section'] == SECTION_APPROVE]),
        'pending': len([
            r for r in rows
            if r['pending'] and r['pending']['state']
            == ListPendingRow.PENDING]),
    }


def _list_counts(facility_list):
    return _counts(_ListView(facility_list).rows())


def _serialize_list(facility_list, item_count):
    contributor = facility_list.source.contributor
    replaces = facility_list.replaces
    return {
        'id': facility_list.id,
        'name': facility_list.name,
        'description': facility_list.description,
        'file_name': facility_list.file_name,
        'status': facility_list.status,
        'created_at': facility_list.created_at,
        'contributor_id': contributor.id if contributor else None,
        'contributor_name': contributor.name if contributor else '',
        'replaces': ({'id': replaces.id, 'name': replaces.name}
                     if replaces is not None else None),
        'item_count': item_count,
    }


def _moderation(facility_list):
    return ListModeration.objects.filter(
        facility_list=facility_list).first()


def moderation_payload(facility_list):
    """The whole list for the guided moderation page, in one response."""
    run = _settled_run(facility_list)
    review_open = _review_open(run)
    facility_list.refresh_from_db()
    record = _moderation(facility_list)
    auto_decided = (record is not None
                    and record.mode == ListModeration.AUTO)
    if not review_open and (
            facility_list.status == FacilityList.PENDING or auto_decided):
        seed_tags(facility_list)
    refresh_recheck(facility_list)
    view = _ListView(facility_list)
    rows = view.rows()
    record = _moderation(facility_list)
    if facility_list.status != FacilityList.PENDING:
        state = STATE_DECIDED
    elif review_open:
        state = STATE_REVIEW_OPEN
    else:
        state = STATE_READY
    return {
        'list': _serialize_list(facility_list, len(rows)),
        'state': state,
        'review_until': run.review_until if review_open else None,
        'mode': record.mode if record else None,
        'decision': record.decision if record else '',
        'decided_by': _user_label(record.decided_by) if record else None,
        'decided_at': record.decided_at if record else None,
        'email': ({'subject': record.email_subject,
                   'body': record.email_body,
                   'to': record.email_to,
                   'sent_at': record.email_sent_at}
                  if record and record.email_sent_at else None),
        'columns': view.columns,
        'tags': catalog(),
        'rows': rows,
        'counts': _counts(rows),
        'log': override_log(facility_list),
        'recheck': recheck_payload(facility_list),
        'feedback_emails': feedback_emails(facility_list),
    }


def status_payload(facility_list, user):
    record = _moderation(facility_list)
    pending = ListPendingRow.objects.filter(
        facility_list_item__source=facility_list.source,
        state=ListPendingRow.PENDING).count()
    return {
        'guided_enabled': guided_enabled(),
        'auto_enabled': auto_enabled(),
        'can_moderate': bool(user.is_superuser),
        'list_status': facility_list.status,
        'mode': record.mode if record else None,
        'decision': record.decision if record else '',
        'pending_count': pending,
        'removed_count': ListPendingRow.objects.filter(
            facility_list_item__source=facility_list.source,
            state=ListPendingRow.REMOVED).count(),
    }


# ---- running the automated checks again -------------------------------

def _last_recheck(facility_list):
    """The newest re-check that finished, or None."""
    return (ListRecheck.objects
            .filter(facility_list=facility_list,
                    status=ListRecheck.COMPLETE)
            .first())


class _RunnerHandle:
    """
    What a list-cleaning runner needs of a run, backed by a ListRecheck:
    the runners are reused as they are, and no ListCleaningRun is made,
    so the contributor's review run stays the list's latest run.
    """

    def __init__(self, recheck):
        self._recheck = recheck
        # Execution names must be unique, and "run-<id>" is taken by
        # the list's own runs.
        self.id = f'recheck-{recheck.id}'
        self.facility_list_id = recheck.facility_list_id
        self.execution_arn = recheck.execution_arn
        self.status = recheck.status
        self.started_at = recheck.started_at

    def save(self, update_fields=None):
        self._recheck.execution_arn = self.execution_arn or ''
        self._recheck.started_at = self.started_at
        self._recheck.save(update_fields=['execution_arn', 'started_at'])


def _recheck_items(facility_list):
    """The rows worth checking again: everything still in the list,
    pending rows included; not rows already removed or never read."""
    pending = set(
        ListPendingRow.objects
        .filter(facility_list_item__source=facility_list.source,
                state=ListPendingRow.PENDING)
        .values_list('facility_list_item_id', flat=True))
    return [
        i for i in _items(facility_list)
        if i.status not in (FacilityListItem.ERROR_PARSING,
                            FacilityListItem.DUPLICATE)
        and (i.status != FacilityListItem.ITEM_REMOVED or i.id in pending)
    ]


def _recheck_input(facility_list, items):
    rows = []
    for item in items:
        row = {key: '' if value is None else str(value)
               for key, value in (item.raw_json or {}).items()}
        row['row'] = item.row_index + ROW_OFFSET
        rows.append(row)
    return {'list_id': str(facility_list.id), 'rows': rows}


def _record_findings(record, item, known):
    found = []
    for issue in record.get('issues') or []:
        for code in _codes(issue.get('code')):
            found.append({
                'item_id': item.id,
                'row': record.get('row'),
                'code': _tag_code(code, issue.get('field'), known),
                'severity': issue.get('severity', '') or '',
                'field': issue.get('field', '') or '',
                'note': issue.get('note', '') or '',
            })
    if record.get('status') == 'removed' and record.get('removed_reason'):
        found.append({
            'item_id': item.id,
            'row': record.get('row'),
            'code': record['removed_reason'],
            'severity': ListCleaningSuggestion.MUST_FIX,
            'field': 'row',
            'note': '',
        })
    return found


def _store_recheck(recheck, result):
    """Keep what the checks found this time, and put a tag on any row
    with a finding it did not have before (while the list is still
    awaiting moderation; rows already on OS Hub are left alone)."""
    facility_list = recheck.facility_list
    items = {i.row_index + ROW_OFFSET: i
             for i in _recheck_items(facility_list)}
    findings = []
    known = _known_codes()
    for record in result.get('records') or []:
        item = items.get(record.get('row'))
        if item is not None:
            findings += _record_findings(record, item, known)
    found = {(f['item_id'], f['code']) for f in findings}
    item_ids = [i.id for i in items.values()]
    before = (ListItemTag.objects
              .filter(facility_list_item__in=item_ids,
                      source=ListItemTag.LISTBOT))
    active = {(t.facility_list_item_id, t.tag.code)
              for t in before.filter(removed_at__isnull=True)
              .select_related('tag')}
    ever = set(before.values_list('facility_list_item_id', 'tag__code'))
    tags = {t.code: t for t in ListErrorTag.objects.all()}
    new = []
    if facility_list.status == FacilityList.PENDING:
        by_id = {i.id: i for i in items.values()}
        notes = {(f['item_id'], f['code']): f['note'] for f in findings}
        fields = {(f['item_id'], f['code']): f['field'] for f in findings}
        for key in sorted(found - ever):
            tag = _finding_tag(tags, key[1])
            if tag is not None:
                new.append(ListItemTag(
                    facility_list_item=by_id[key[0]], tag=tag,
                    source=ListItemTag.LISTBOT, note=notes[key],
                    field=fields[key]))
    with transaction.atomic():
        if new:
            ListItemTag.objects.bulk_create(new)
        recheck.findings = findings
        recheck.rows_checked = len(items)
        recheck.summary = {
            'remain': len(active & found),
            'cleared': len(active - found),
            'new': len(new),
            'item_ids': item_ids,
        }
        recheck.status = ListRecheck.COMPLETE
        recheck.completed_at = timezone.now()
        recheck.save()
    log.info(f'[List Moderation] Re-check {recheck.id} of list '
             f'{facility_list.id}: {recheck.summary["remain"]} remain, '
             f'{recheck.summary["cleared"]} cleared, {len(new)} new')
    return recheck


def _fail_recheck(recheck, error):
    recheck.status = ListRecheck.FAILED
    recheck.error = str(error)[:2000]
    recheck.completed_at = timezone.now()
    recheck.save(update_fields=['status', 'error', 'completed_at'])
    return recheck


def start_recheck(facility_list, user):
    """
    Run the automated checks again over the list as it stands now,
    after the contributor's changes. Nothing on the list changes until
    the result is back; then each tag the first checks added is marked
    as still found or no longer found, and new findings are tagged.
    """
    if not guided_enabled():
        raise ModerationError('Guided moderation is switched off.')
    if _review_open(_settled_run(facility_list)):
        raise ModerationError(
            'The contributor is still reviewing this list.')
    rechecks = ListRecheck.objects.filter(facility_list=facility_list)
    if rechecks.filter(status=ListRecheck.RUNNING).exists():
        raise ModerationError('The checks are already running.')
    if rechecks.exclude(status=ListRecheck.FAILED).count() >= MAX_RECHECKS:
        raise ModerationError(
            f'This list has already been checked again {MAX_RECHECKS} '
            'times, which is the limit.')
    items = _recheck_items(facility_list)
    if not items:
        raise ModerationError('This list has no rows left to check.')
    runner_name = settings.LIST_CLEANING_RUNNER
    recheck = ListRecheck.objects.create(
        facility_list=facility_list, runner=runner_name,
        requested_by=user, started_at=timezone.now(),
        rows_checked=len(items))
    payload = _recheck_input(facility_list, items)
    try:
        if runner_name == ListCleaningRun.STUB:
            _store_recheck(recheck, run_rules(payload))
        else:
            from api.services.list_cleaning.runners import get_runner
            get_runner(runner_name).start(_RunnerHandle(recheck), payload)
    except Exception as e:  # noqa: BLE001 - shown to the moderator
        log.exception(f'[List Moderation] Re-check {recheck.id} of list '
                      f'{facility_list.id} failed to start: {e}')
        _fail_recheck(recheck, e)
    return recheck


def refresh_recheck(facility_list):
    """Collect the result of a re-check that is still running."""
    recheck = ListRecheck.objects.filter(
        facility_list=facility_list, status=ListRecheck.RUNNING).first()
    if recheck is None or recheck.runner == ListCleaningRun.STUB:
        return recheck
    from api.services.list_cleaning.runners import get_runner
    try:
        result = get_runner(recheck.runner).fetch_result(
            _RunnerHandle(recheck))
        if result is not None:
            _store_recheck(recheck, result)
    except Exception as e:  # noqa: BLE001 - shown to the moderator
        log.exception(f'[List Moderation] Re-check {recheck.id} could '
                      f'not be read: {e}')
        _fail_recheck(recheck, e)
    return recheck


def recheck_payload(facility_list):
    rechecks = list(ListRecheck.objects.filter(
        facility_list=facility_list))
    used = len([r for r in rechecks if r.status != ListRecheck.FAILED])
    latest = rechecks[0] if rechecks else None
    summary = dict(latest.summary) if latest else {}
    summary.pop('item_ids', None)
    return {
        'status': latest.status if latest else '',
        'requested_at': latest.created_at if latest else None,
        'requested_by': (_user_label(latest.requested_by)
                         if latest else None),
        'completed_at': latest.completed_at if latest else None,
        'rows_checked': latest.rows_checked if latest else 0,
        'error': latest.error if latest else '',
        'summary': summary,
        'left': max(0, MAX_RECHECKS - used),
        # The local stand-in only applies the built-in rules.
        'rules_only': settings.LIST_CLEANING_RUNNER == ListCleaningRun.STUB,
    }


# ---- overriding the automated checks -----------------------------------

def _hold(item, now):
    item.status = FacilityListItem.ITEM_REMOVED
    item.processing_results.append({
        'action': HELD_ACTION,
        'started_at': str(now),
        'error': False,
        'finished_at': str(now),
    })
    item.save(update_fields=['status', 'processing_results'])


def _remove(item, now, user):
    item.status = FacilityListItem.ITEM_REMOVED
    item.processing_results.append({
        'action': ProcessingAction.ITEM_REMOVED,
        'started_at': str(now),
        'error': False,
        'finished_at': str(now),
        'by': 'guided_moderation',
        'user_id': user.id if user else None,
    })
    item.save(update_fields=['status', 'processing_results'])


def _pull_back(item, pending, now):
    """
    A row that is live goes back to pending because a moderator tagged
    it. Its matches are switched off the way removing a row from a
    list does, so it comes off OS Hub; nothing is deleted, and the row
    is matched afresh when it is released.
    """
    for match in FacilityMatch.objects.filter(
            facility_list_item=item, is_active=True):
        match.is_active = False
        match._change_reason = create_dissociate_match_change_reason(
            item, match.facility)
        match.save()
    _hold(item, now)
    if pending is None:
        pending = ListPendingRow(facility_list_item=item)
    pending.state = ListPendingRow.PENDING
    pending.released_at = None
    pending.released_how = ''
    pending.released_by = None
    pending.save()
    return pending


def _clear_to_load(facility_list, items):
    """The ids of the rows nothing holds back any more: no critical
    tag, and no note a moderator has not read."""
    if not items:
        return set()
    view = _ListView(facility_list, item_ids=[i.id for i in items])
    return {r['id'] for r in view.rows()
            if r['section'] == SECTION_APPROVE}


def _release(item, pending, how, user, now):
    """A pending row becomes an ordinary parsed row again, ready to be
    geocoded and matched like the rest of its list."""
    item.status = FacilityListItem.PARSED
    item.processing_results.append({
        'action': RELEASED_ACTION,
        'started_at': str(now),
        'error': False,
        'finished_at': str(now),
        'how': how,
    })
    item.save(update_fields=['status', 'processing_results'])
    pending.state = ListPendingRow.RELEASED
    pending.released_at = now
    pending.released_how = how
    pending.released_by = user
    if pending.asked_at and not pending.reviewed_at \
            and how == ListPendingRow.MODERATOR:
        pending.reviewed_at = now
        pending.reviewed_by = user
        pending.review_outcome = ListPendingRow.RELEASED
    pending.save()


def _process(facility_list):
    """Send the list's parsed rows through geocoding and matching.
    Rows already processed, and rows held or removed, are skipped by
    the processing step itself."""
    if settings.DEBUG:
        return
    from api.aws_batch import submit_jobs
    try:
        submit_jobs(facility_list)
    except Exception as e:  # noqa: BLE001 - reported, never hidden
        log.exception(f'[List Moderation] Could not submit processing '
                      f'for list {facility_list.id}: {e}')
        from oar.rollbar import report_error_to_rollbar
        report_error_to_rollbar(
            message=f'[List Moderation] Processing was not submitted: {e}',
            extra_data={'facility_list_id': facility_list.id})


def set_tags(facility_list, item_ids, tag_code, action, user, note='',
             field=''):
    """
    Add or delete one tag on many rows. Before the decision this moves
    rows between "to remove" and "to approve". On an auto-approved
    list, deleting a pending row's last critical tag releases it to
    OS Hub, and tagging a row that is already live pulls it back to
    pending.
    """
    if action not in ('add', 'remove'):
        raise ModerationError('action must be add or remove.')
    released = []
    held = []
    with transaction.atomic():
        facility_list = (FacilityList.objects.select_for_update()
                         .get(pk=facility_list.pk))
        if tag_code in SPECIAL_TAGS:
            tag, _ = ListErrorTag.objects.get_or_create(
                code=tag_code, defaults=SPECIAL_TAGS[tag_code])
        else:
            tag = ListErrorTag.objects.filter(code=tag_code).first()
        if tag is None:
            raise ModerationError('Unknown tag.')
        if tag.locked:
            raise ModerationError(
                'This tag is set by OS Hub and cannot be changed.')
        if action == 'add' and not tag.is_active:
            raise ModerationError('This tag is no longer in use.')
        items = list(FacilityListItem.objects.filter(
            source=facility_list.source, pk__in=item_ids))
        if not items:
            raise ModerationError('No rows of this list were given.')
        pending = {p.facility_list_item_id: p
                   for p in ListPendingRow.objects.filter(
                       facility_list_item__in=items)}
        if facility_list.status == FacilityList.PENDING:
            if _review_open(_settled_run(facility_list)):
                raise ModerationError(
                    'The contributor is still reviewing this list.')
            # The starting tags must be on the rows before a moderator
            # changes any, however the request arrived.
            seed_tags(facility_list)
            allowed = [i for i in items
                       if not _locked_reason(i, pending.get(i.id))]
        elif facility_list.status == FacilityList.APPROVED:
            moderation = _moderation(facility_list)
            auto = (moderation is not None
                    and moderation.mode == ListModeration.AUTO)
            allowed = [
                i for i in items
                if (i.id in pending and pending[i.id].state
                    == ListPendingRow.PENDING)
                # A live row can be tagged too, which pulls it back.
                or (auto and action == 'add'
                    and i.status not in (FacilityListItem.ERROR_PARSING,
                                         FacilityListItem.DUPLICATE,
                                         FacilityListItem.ITEM_REMOVED))
                # A pending row a moderator removed can be put back.
                or (tag_code == REMOVED_TAG and action == 'remove'
                    and i.id in pending and pending[i.id].state
                    == ListPendingRow.REMOVED)]
        else:
            allowed = []
        if not allowed:
            raise ModerationError(
                'None of these rows can be changed now.')
        now = timezone.now()
        active = {}
        for row_tag in ListItemTag.objects.filter(
                facility_list_item__in=allowed, tag=tag,
                removed_at__isnull=True):
            active.setdefault(
                row_tag.facility_list_item_id, []).append(row_tag)
        if action == 'add':
            ListItemTag.objects.bulk_create([
                ListItemTag(facility_list_item=item, tag=tag,
                            source=ListItemTag.MODERATOR, added_by=user,
                            note=note or '', field=(field or '')[:200])
                for item in allowed if item.id not in active])
        else:
            for row_tags in active.values():
                for row_tag in row_tags:
                    row_tag.removed_at = now
                    row_tag.removed_by = user
                    row_tag.removed_reason = 'moderator'
                    row_tag.save(update_fields=[
                        'removed_at', 'removed_by', 'removed_reason'])
        if facility_list.status == FacilityList.APPROVED:
            # Either change can be the one that settles a pending row:
            # deleting its last critical tag, or marking its notes read.
            clear = _clear_to_load(facility_list, allowed)
            for item in allowed:
                is_pending = (item.id in pending and pending[item.id].state
                              == ListPendingRow.PENDING)
                if tag_code == REMOVED_TAG:
                    # Removing a pending row takes it out of the
                    # contributor's pending rows; putting it back makes
                    # it pending again, never live.
                    record = pending.get(item.id)
                    if action == 'add':
                        if not is_pending:
                            record = _pull_back(item, record, now)
                            held.append(item)
                        record.state = ListPendingRow.REMOVED
                        record.save()
                        _remove(item, now, user)
                    else:
                        record.state = ListPendingRow.PENDING
                        record.save()
                        _hold(item, now)
                    continue
                if is_pending and item.id in clear:
                    _release(item, pending[item.id],
                             ListPendingRow.MODERATOR, user, now)
                    released.append(item)
                elif not is_pending and item.id not in clear:
                    _pull_back(item, pending.get(item.id), now)
                    held.append(item)
        if released:
            cleaning_service._rederive_items(
                released, facility_list.source.contributor)
    if released:
        _process(facility_list)
    view = _ListView(facility_list, item_ids=[i.id for i in allowed])
    return {
        'rows': view.rows(),
        'counts': _list_counts(facility_list),
        'log': override_log(facility_list),
        'released': [i.id for i in released],
        'held': [i.id for i in held],
    }


# ---- the feedback email -------------------------------------------------

def _fill(text, context):
    """Replace {placeholders} staff typed into a template. Anything
    that is not one of ours is left as typed; no attribute or index
    lookups, so a template cannot reach into objects."""
    out = text or ''
    for key, value in context.items():
        out = out.replace('{' + key + '}', str(value))
    return out


def _list_url(facility_list):
    from api.mail import make_facility_list_url
    return make_facility_list_url(None, facility_list.id)


def _row_line(row):
    values = row['values']
    name = values.get('name') or ''
    line = f'  Row {row["row"]}'
    if name:
        line += f': {name}'
    if values.get('address'):
        line += f' | {values["address"]}'
    return line


def _error_sections(rows):
    """One block per tag or note present on the rows not loaded: its
    wording, then the rows it is on."""
    order = []
    by_code = {}
    wording = dict(ListErrorTag.objects.values_list('code', 'email_text'))
    for row in rows:
        reasons = [t for t in row['tags'] if t['code'] != REVIEWED_TAG]
        reasons += [{'code': n['code'], 'label': n['label'],
                     'email_text': wording.get(n['code']) or n['note']}
                    for n in row['notes']]
        for tag in reasons:
            if tag['code'] not in by_code:
                by_code[tag['code']] = {'tag': tag, 'rows': []}
                order.append(tag['code'])
            by_code[tag['code']]['rows'].append(row)
    order.sort(key=lambda c: -len(by_code[c]['rows']))
    blocks = []
    for code in order:
        entry = by_code[code]
        tag = entry['tag']
        tagged = entry['rows']
        lines = [f'{tag["label"]} ({len(tagged)} '
                 f'row{"s" if len(tagged) != 1 else ""})']
        if tag['email_text']:
            lines.append(tag['email_text'].strip())
        elif tag.get('note'):
            lines.append(tag['note'].strip())
        lines += [_row_line(r) for r in tagged[:EMAIL_EXAMPLES]]
        rest = tagged[EMAIL_EXAMPLES:]
        if rest:
            numbers = ', '.join(str(r['row']) for r in rest[:40])
            more = '' if len(rest) <= 40 else f' and {len(rest) - 40} more'
            lines.append(f'  Also rows {numbers}{more}.')
        blocks.append('\n'.join(lines))
    return '\n\n'.join(blocks)


def build_email(facility_list, key, reason='', rows=None):
    """
    The email for a decision, from the tags on the rows that are not
    going onto OS Hub. `key` is the template: approve, reject or auto.
    Returns {subject, body, to}; the moderator can edit both before it
    is sent.
    """
    if rows is None:
        rows = _ListView(facility_list).rows()
    not_loaded = [r for r in rows if r['section'] != SECTION_APPROVE]
    loaded = len(rows) - len(not_loaded)
    if key == ListEmailTemplate.REJECT:
        loaded = 0
    contributor = facility_list.source.contributor
    context = {
        'list_name': facility_list.name,
        'contributor_name': contributor.name if contributor else '',
        'rows_loaded': loaded,
        'rows_not_loaded': len(not_loaded),
        'rows_removed': len(not_loaded),
        # Pending rows can still be fixed; rows the upload could not
        # read or set aside as exact copies cannot, so they are not
        # counted as pending.
        'rows_pending': len([r for r in not_loaded
                             if r['section'] != SECTION_UNREAD]),
        'rows_total': len(rows),
        'list_url': _list_url(facility_list),
        'reason': reason or '',
    }
    template = ListEmailTemplate.objects.filter(key=key).first()
    subject = template.subject if template else 'Your list on Open Supply Hub'
    parts = [_fill(template.intro if template else '', context).strip()]
    errors = _error_sections(not_loaded)
    if errors:
        parts.append(errors)
    if template and template.closing:
        parts.append(_fill(template.closing, context).strip())
    to = ''
    if contributor is not None and contributor.admin is not None:
        to = contributor.admin.email
    return {
        'subject': _fill(subject, context).strip(),
        'body': '\n\n'.join(p for p in parts if p),
        'to': to,
    }


def _send(record):
    if not record.email_to or not record.email_body:
        return False
    html = ('<div style="font-family: Arial, sans-serif; '
            'white-space: pre-wrap;">' + escape(record.email_body)
            + '</div>')
    send_mail(record.email_subject, record.email_body,
              settings.DATA_FROM_EMAIL, [record.email_to],
              html_message=html)
    record.email_sent_at = timezone.now()
    record.save(update_fields=['email_sent_at'])
    return True


def _send_safely(record):
    try:
        return _send(record)
    except Exception as e:  # noqa: BLE001 - the decision stands
        log.exception(f'[List Moderation] The email for list '
                      f'{record.facility_list_id} was not sent: {e}')
        from oar.rollbar import report_error_to_rollbar
        report_error_to_rollbar(
            message=f'[List Moderation] A feedback email failed: {e}',
            extra_data={'facility_list_id': record.facility_list_id})
        return False


# ---- a feedback email on its own ----------------------------------------

def feedback_email_draft(facility_list):
    """The feedback email written from the tags on the list's rows as
    they are now, for the moderator to read before it is sent."""
    return build_email(facility_list, ListEmailTemplate.FEEDBACK)


def send_feedback_email(facility_list, user, subject=None, body=None):
    """
    Send the contributor the feedback email and keep a copy. The list
    is not approved or rejected by this; it is only the email.
    """
    draft = feedback_email_draft(facility_list)
    subject = (subject or '').strip() or draft['subject']
    body = (body or '').strip() or draft['body']
    if not draft['to']:
        raise ModerationError(
            'This contributor has no email address to send to.')
    html = ('<div style="font-family: Arial, sans-serif; '
            'white-space: pre-wrap;">' + escape(body) + '</div>')
    try:
        send_mail(subject, body, settings.DATA_FROM_EMAIL, [draft['to']],
                  html_message=html)
    except Exception as e:  # noqa: BLE001 - told to the moderator
        log.exception(f'[List Moderation] The feedback email for list '
                      f'{facility_list.id} was not sent: {e}')
        raise ModerationError(
            'The email could not be sent. Nothing was recorded; '
            'please try again.')
    return ListFeedbackEmail.objects.create(
        facility_list=facility_list, subject=subject[:300], body=body,
        to=draft['to'], sent_by=user)


def feedback_emails(facility_list):
    return [{
        'sent_at': e.sent_at,
        'sent_by': _user_label(e.sent_by),
        'to': e.to,
        'subject': e.subject,
    } for e in facility_list.moderation_feedback_emails.all()[:10]]


# ---- the decision -------------------------------------------------------

def _supersede(facility_list):
    if facility_list.replaces_id:
        replaced_source = facility_list.replaces.source
        replaced_source.is_active = False
        replaced_source.save()


def decide(facility_list, decision, user, subject=None, body=None,
           reason=''):
    """
    The moderator's one click. Approve removes every row in "to
    remove" and approves the rest in the same transaction, so removed
    rows are never geocoded or matched. Reject loads nothing. Either
    way the contributor gets one email: the one shown to the moderator,
    as they left it.
    """
    if decision not in (ListModeration.APPROVED, ListModeration.REJECTED):
        raise ModerationError('decision must be approved or rejected.')
    with transaction.atomic():
        facility_list = (FacilityList.objects.select_for_update()
                         .get(pk=facility_list.pk))
        if facility_list.status != FacilityList.PENDING:
            raise ModerationError(
                'This list has already been approved or rejected.')
        if _review_open(_settled_run(facility_list)):
            raise ModerationError(
                'The contributor is still reviewing this list.')
        seed_tags(facility_list)
        view = _ListView(facility_list)
        rows = view.rows()
        key = (ListEmailTemplate.APPROVE
               if decision == ListModeration.APPROVED
               else ListEmailTemplate.REJECT)
        waiting = len([r for r in rows
                       if r['section'] == SECTION_REVIEW])
        if decision == ListModeration.APPROVED and waiting:
            raise ModerationError(
                f'{waiting} row{"s are" if waiting != 1 else " is"} '
                'still in "To review". Approve or remove each one '
                'before approving the list.')
        email = build_email(facility_list, key, reason=reason, rows=rows)
        now = timezone.now()
        removed = []
        if decision == ListModeration.APPROVED:
            by_id = {i.id: i for i in view.items}
            for row in rows:
                if row['section'] == SECTION_REMOVE and not row['locked']:
                    item = by_id[row['id']]
                    _remove(item, now, user)
                    removed.append(item)
            if removed:
                cleaning_service._rederive_items(
                    removed, facility_list.source.contributor)
            facility_list.status = FacilityList.APPROVED
            _supersede(facility_list)
        else:
            facility_list.status = FacilityList.REJECTED
            if facility_list.replaces_id:
                facility_list.replaces = None
            source = facility_list.source
            source.is_active = False
            source.save()
        facility_list.status_change_reason = reason or ''
        facility_list.status_change_by = user
        facility_list.save()
        counts = _counts(rows)
        record, _ = ListModeration.objects.get_or_create(
            facility_list=facility_list)
        record.mode = ListModeration.GUIDED
        record.decision = decision
        record.decided_by = user
        record.decided_at = now
        record.rows_approved = (counts['load']
                                if decision == ListModeration.APPROVED
                                else 0)
        record.rows_removed = len(removed)
        record.rows_pending = 0
        record.email_subject = (subject if subject is not None
                                else email['subject'])[:300]
        record.email_body = body if body is not None else email['body']
        record.email_to = email['to']
        record.save()
    if decision == ListModeration.APPROVED:
        _process(facility_list)
    _send_safely(record)
    log.info(f'[List Moderation] List {facility_list.id} {decision} by '
             f'user {user.id}: {len(removed)} rows removed')
    return record


# ---- phase 2: auto-approval and pending rows ----------------------------

def _run_is_trustworthy(run):
    """Auto-approval acts only on a full set of checks: a run that
    failed, or one the model did not finish, goes to a moderator."""
    if run is None or not run.is_closed:
        return False
    if run.status != ListCleaningRun.COMPLETE:
        return False
    if run.closed_reason == ListCleaningRun.FAILED_RUN:
        return False
    meta = run.pipeline or {}
    return not meta.get('degraded') and not meta.get('model_error_rows')


def auto_approve(facility_list):
    """
    After the contributor's submission: rows with no critical tag are
    approved with no moderator, and flagged rows are held as pending
    (not on OS Hub, not removed). Returns the ListModeration record,
    or None when the list is left for a moderator.
    """
    if not auto_enabled():
        return None
    with transaction.atomic():
        facility_list = (FacilityList.objects.select_for_update()
                         .get(pk=facility_list.pk))
        if facility_list.status != FacilityList.PENDING:
            return None
        if _moderation(facility_list) is not None:
            return None
        if not _run_is_trustworthy(_latest_run(facility_list)):
            log.info(f'[List Moderation] List {facility_list.id} is left '
                     'for a moderator: its checks did not complete')
            return None
        seed_tags(facility_list)
        view = _ListView(facility_list)
        rows = view.rows()
        by_id = {i.id: i for i in view.items}
        now = timezone.now()
        held = []
        for row in rows:
            if (row['section'] in (SECTION_REMOVE, SECTION_REVIEW)
                    and not row['locked']):
                item = by_id[row['id']]
                _hold(item, now)
                ListPendingRow.objects.create(facility_list_item=item)
                held.append(item)
        if held:
            cleaning_service._rederive_items(
                held, facility_list.source.contributor)
            # A name the contributor made unique in their review.
            _settle_repeated_names(facility_list)
        email = build_email(facility_list, ListEmailTemplate.AUTO,
                            rows=rows)
        counts = _counts(rows)
        facility_list.status = FacilityList.APPROVED
        facility_list.status_change_reason = (
            f'Approved automatically: {counts["load"]} rows with no '
            f'critical error, {len(held)} rows pending.')
        facility_list.save()
        _supersede(facility_list)
        record = ListModeration.objects.create(
            facility_list=facility_list,
            mode=ListModeration.AUTO,
            decision=ListModeration.APPROVED,
            decided_at=now,
            rows_approved=counts['load'],
            rows_removed=0,
            rows_pending=len(held),
            email_subject=email['subject'][:300],
            email_body=email['body'],
            email_to=email['to'])
    _process(facility_list)
    _send_safely(record)
    log.info(f'[List Moderation] List {facility_list.id} auto-approved: '
             f'{counts["load"]} rows loading, {len(held)} pending')
    return record


def on_run_closed(run_id):
    """Entry point for the signal: a list-cleaning run just closed."""
    run = ListCleaningRun.objects.filter(pk=run_id).first()
    if run is None or not run.is_closed:
        return None
    try:
        return auto_approve(run.facility_list)
    except Exception as e:  # noqa: BLE001 - never break the submission
        log.exception(f'[List Moderation] Auto-approval of list '
                      f'{run.facility_list_id} failed: {e}')
        from oar.rollbar import report_error_to_rollbar
        report_error_to_rollbar(
            message=f'[List Moderation] Auto-approval failed: {e}',
            extra_data={'facility_list_id': run.facility_list_id})
        return None


def _pending_rows(facility_list, only_pending=True):
    query = ListPendingRow.objects.filter(
        facility_list_item__source=facility_list.source)
    if only_pending:
        query = query.filter(state=ListPendingRow.PENDING)
    return list(query.values_list('facility_list_item_id', flat=True))


def _contributor_reasons(row):
    """Why a row is pending, as the contributor sees it: its tags, and
    the notes of the automated checks in the same shape."""
    wording = dict(ListErrorTag.objects.values_list('code', 'email_text'))
    reasons = [t for t in row['tags'] if t['code'] not in SPECIAL_TAGS]
    reasons += [{
        'id': None, 'code': n['code'], 'label': n['label'],
        'is_critical': False, 'locked': False,
        'email_text': wording.get(n['code']) or n['note'],
        'source': ListItemTag.LISTBOT, 'added_by': None,
        'added_at': None, 'note': n['note'], 'field': n['field'],
        'recheck': '',
    } for n in row['notes']]
    return reasons


def pending_payload(facility_list):
    """The contributor's view of the rows that are not on OS Hub:
    the pending ones they can still act on, the ones a moderator
    removed, and the ones the upload could not load."""
    pending_ids = set(_pending_rows(facility_list))
    removed_ids = set(
        ListPendingRow.objects
        .filter(facility_list_item__source=facility_list.source,
                state=ListPendingRow.REMOVED)
        .values_list('facility_list_item_id', flat=True))
    view = _ListView(facility_list)
    wording = dict(ListErrorTag.objects.filter(
        code__in=SPECIAL_TAGS).values_list('code', 'email_text'))
    rows, removed, not_loaded = [], [], []
    for row in view.rows():
        shown = {**row, 'tags': _contributor_reasons(row), 'notes': []}
        if row['id'] in pending_ids:
            rows.append(shown)
        elif row['id'] in removed_ids:
            if not shown['tags']:
                # Removed with no other tag: say that much.
                shown['tags'] = [
                    {**t, 'email_text': wording.get(REMOVED_TAG) or ''}
                    for t in row['tags'] if t['code'] == REMOVED_TAG]
            removed.append(shown)
        elif row['section'] == SECTION_UNREAD:
            not_loaded.append({**shown, 'tags': row['tags']})
    return {
        'list': {'id': facility_list.id, 'name': facility_list.name,
                 'status': facility_list.status},
        'columns': view.columns,
        'rows': rows,
        'removed': removed,
        'not_loaded': not_loaded,
        'counts': {
            'pending': len(rows),
            'removed': len(removed),
            'not_loaded': len(not_loaded),
            'total': len(view.all_items),
            'live': len([i for i in view.all_items if i.status not in (
                FacilityListItem.ITEM_REMOVED,
                FacilityListItem.ERROR_PARSING,
                FacilityListItem.DUPLICATE)]),
        },
    }


def _pending_item(facility_list, item_id):
    pending = (ListPendingRow.objects.select_for_update()
               .select_related('facility_list_item')
               .filter(facility_list_item__source=facility_list.source,
                       facility_list_item_id=item_id).first())
    if pending is None or pending.state != ListPendingRow.PENDING:
        raise ModerationError('This row is not pending.')
    return pending, pending.facility_list_item


def _recheck(item):
    """What the deterministic rules find on the row as it stands,
    as {tag code: note}. No model call. Rules that need the rest of
    the list (a name repeated on other rows) are not run here."""
    row = {k: '' if v is None else str(v)
           for k, v in (item.raw_json or {}).items()}
    row['row'] = item.row_index + ROW_OFFSET
    records = run_rules({'rows': [row]}).get('records') or []
    found = {}
    known = _known_codes()
    for record in records:
        for issue in record.get('issues') or []:
            code = _tag_code(issue['code'], issue.get('field'), known)
            found[code] = issue.get('note') or ''
    return found


REPEATED_NAMES = 'repeated_names'
NO_LONGER_REPEATED = (
    'The name on this row is no longer repeated in the list: the other '
    'rows with the same name were renamed or removed. It has not been '
    'checked again.')


def _name_key(item):
    name = (item.raw_json or {}).get('name') or item.name or ''
    return ' '.join(str(name).split()).casefold()


def _settle_repeated_names(facility_list, user=None):
    """
    A repeated name is a problem of two rows, so fixing one fixes the
    other. A pending row tagged for a repeated name, whose name is now
    the only one of its kind in the list, is sent to a moderator with
    a note saying so. The tag stays for the moderator to delete, as
    for any other fix. Returns the ids of the rows sent.
    """
    pending = {p.facility_list_item_id: p
               for p in ListPendingRow.objects.filter(
                   facility_list_item__source=facility_list.source,
                   state=ListPendingRow.PENDING)}
    if not pending:
        return []
    names = {}
    for item in _recheck_items(facility_list):
        names[_name_key(item)] = names.get(_name_key(item), 0) + 1
    sent = []
    now = timezone.now()
    for row_tag in ListItemTag.objects.filter(
            facility_list_item_id__in=pending.keys(),
            tag__code=REPEATED_NAMES, removed_at__isnull=True
            ).exclude(source=ListItemTag.MODERATOR).select_related(
            'facility_list_item'):
        item = row_tag.facility_list_item
        record = pending[item.id]
        if names.get(_name_key(item), 0) > 1:
            continue
        if record.asked_at and not record.reviewed_at:
            continue
        if NO_LONGER_REPEATED in (record.ask_note or ''):
            continue
        record.asked_at = now
        record.asked_by = user
        record.ask_note = NO_LONGER_REPEATED
        record.reviewed_at = None
        record.reviewed_by = None
        record.review_outcome = ''
        record.save()
        sent.append(item.id)
    return sent


def fix_pending_row(facility_list, item_id, values, user):
    """
    The contributor edits a pending row. A fix never puts the row on
    OS Hub by itself: only the model's checks could confirm that what
    it flagged is gone, and those are not run again on a fix, so a
    moderator has the last word. The built-in rules run on the row
    before and after the edit, for two things only. If they still
    find a problem the row stays with the contributor, who is told
    what is left. If they find nothing more, the row is sent to a
    moderator with a note of what changed and what the rules no
    longer find. No tag is cleared here; a moderator deletes them.
    """
    errors = []
    sent = False
    with transaction.atomic():
        pending, item = _pending_item(facility_list, item_id)
        before = _recheck(item)
        raw = item.raw_json or {}
        edits = []
        for field, value in (values or {}).items():
            if field not in raw:
                continue
            value = '' if value is None else str(value)
            old = str(raw.get(field) or '')
            if old == value:
                continue
            cleaning_service._write_field(item, field, value)
            raw = item.raw_json
            edits.append((field, old, value))
        now = timezone.now()
        if edits:
            item.processing_results.append({
                'action': FIX_ACTION,
                'started_at': str(now),
                'error': False,
                'finished_at': str(now),
                'user_id': user.id if user else None,
                'changes': [{'field': f, 'old': old, 'new': new}
                            for f, old, new in edits],
            })
            item.save()
        if cleaning_service._reparse(
                item, cleaning_service.SectorCache(),
                cleaning_service.OSIDLookup()) is None:
            errors.append(
                'OS Hub cannot read this row yet: it needs a country, '
                'a name and an address.')
        found = _recheck(item)
        tags = {t.code: t for t in ListErrorTag.objects.all()}
        active = list(ListItemTag.objects.filter(
            facility_list_item=item, removed_at__isnull=True)
            .select_related('tag'))
        have = {t.tag.code for t in active}
        for code, note in found.items():
            tag = _finding_tag(tags, code)
            if tag is None or code in have:
                continue
            ListItemTag.objects.create(
                facility_list_item=item, tag=tag,
                source=ListItemTag.LISTBOT, note=note)
        labels = {t.tag.code: t.tag.label for t in active}
        for code in found:
            if code not in labels and _finding_tag(tags, code):
                labels[code] = _finding_tag(tags, code).label
        still = [labels[c] for c in found if c in labels]
        gone = [labels[c] for c in before
                if c not in found and c in labels]
        if not edits:
            errors.append('Nothing was changed on this row.')
        elif still and not errors:
            errors.append(
                'Your change is saved, but our checks still find: '
                f'{", ".join(still)}. Fix that and save again, or use '
                '"Ask a moderator" if you think it is wrong.')
        elif not errors:
            lines = ['Fixed by the contributor.']
            lines += [f'{f.replace("_", " ").capitalize()}: "{old}" '
                      f'changed to "{new}".' for f, old, new in edits]
            if gone:
                lines.append('The built-in checks no longer find: '
                             f'{", ".join(gone)}.')
            pending.asked_at = now
            pending.asked_by = user
            pending.ask_note = ' '.join(lines)[:2000]
            pending.reviewed_at = None
            pending.reviewed_by = None
            pending.review_outcome = ''
            pending.save()
            sent = True
        also_sent = []
        if any(field == 'name' for field, _, _ in edits):
            also_sent = _settle_repeated_names(facility_list, user)
    view = _ListView(facility_list, item_ids=[item.id])
    row = view.rows()[0]
    row['tags'] = _contributor_reasons(row)
    row['notes'] = []
    return {'released': False, 'sent': sent, 'row': row, 'errors': errors,
            'also_sent': [i for i in also_sent if i != item.id]}


@transaction.atomic
def ask_moderator(facility_list, item_id, user, note=''):
    """Speak to human: the contributor sends a pending row to a
    moderator, with an optional note saying why it should stand."""
    pending, item = _pending_item(facility_list, item_id)
    pending.asked_at = timezone.now()
    pending.asked_by = user
    pending.ask_note = (note or '')[:2000]
    pending.reviewed_at = None
    pending.reviewed_by = None
    pending.review_outcome = ''
    pending.save()
    return _ListView(facility_list, item_ids=[item.id]).rows()[0]


@transaction.atomic
def keep_pending(facility_list, item_id, user):
    """The moderator looked and the tag stands: the row stays pending."""
    pending, item = _pending_item(facility_list, item_id)
    pending.reviewed_at = timezone.now()
    pending.reviewed_by = user
    pending.review_outcome = ListPendingRow.KEPT
    pending.save()
    return _ListView(facility_list, item_ids=[item.id]).rows()[0]


QUEUE_SENT = 'sent'
QUEUE_PENDING = 'pending'
QUEUE_LIMIT = 2000


def _per_list(queryset):
    """{facility list id: number of rows} for a queryset of rows that
    reach their list through facility_list_item."""
    key = 'facility_list_item__source__facility_list_id'
    return dict(queryset.values_list(key)
                .annotate(n=Count('facility_list_item_id', distinct=True))
                .values_list(key, 'n'))


def lists(search='', status='', limit=200):
    """Every contributor list, newest first, with what a moderator
    needs to pick one: how many rows it has, how many carry a critical
    tag, how many are pending and how many were sent to a moderator."""
    query = (FacilityList.objects
             .filter(source__isnull=False)
             .select_related('source__contributor')
             .order_by('-created_at'))
    if status:
        query = query.filter(status=status)
    if search:
        term = search.strip()
        match = (Q(name__icontains=term)
                 | Q(source__contributor__name__icontains=term))
        if term.isdigit():
            match |= Q(pk=int(term))
        query = query.filter(match)
    total = query.count()
    found = list(query[:limit])
    ids = [f.id for f in found]
    rows = dict(FacilityListItem.objects
                .filter(source__facility_list_id__in=ids)
                .values_list('source__facility_list_id')
                .annotate(n=Count('id'))
                .values_list('source__facility_list_id', 'n'))
    scope = {'facility_list_item__source__facility_list_id__in': ids}
    tagged = _per_list(ListItemTag.objects.filter(
        removed_at__isnull=True, tag__is_critical=True, **scope))
    waiting = ListPendingRow.objects.filter(
        state=ListPendingRow.PENDING, **scope)
    pending = _per_list(waiting)
    sent = _per_list(waiting.filter(
        asked_at__isnull=False, reviewed_at__isnull=True))
    records = {m.facility_list_id: m for m in
               ListModeration.objects.filter(facility_list_id__in=ids)}
    runs = {}
    for run in (ListCleaningRun.objects.filter(facility_list_id__in=ids)
                .order_by('id')):
        runs[run.facility_list_id] = run
    out = []
    for facility_list in found:
        record = records.get(facility_list.id)
        run = runs.get(facility_list.id)
        contributor = facility_list.source.contributor
        out.append({
            'id': facility_list.id,
            'name': facility_list.name,
            'contributor_name': contributor.name if contributor else '',
            'created_at': facility_list.created_at,
            'status': facility_list.status,
            'review_open': bool(
                facility_list.status == FacilityList.PENDING
                and run is not None and _review_open(run)),
            'mode': record.mode if record else None,
            'decided_at': record.decided_at if record else None,
            'rows': rows.get(facility_list.id, 0),
            'tagged': tagged.get(facility_list.id, 0),
            'pending': pending.get(facility_list.id, 0),
            'sent': sent.get(facility_list.id, 0),
        })
    return {'lists': out, 'total': total, 'limit': limit}


def queue(scope=QUEUE_SENT):
    """Rows from every list, pulled together. By default the rows
    contributors have sent to a moderator and nobody has answered yet,
    oldest first; with scope "pending", every pending row."""
    waiting = ListPendingRow.objects.filter(state=ListPendingRow.PENDING)
    if scope != QUEUE_PENDING:
        waiting = waiting.filter(
            asked_at__isnull=False, reviewed_at__isnull=True)
    total = waiting.count()
    waiting = (waiting
               .select_related('facility_list_item__source__facility_list',
                               'facility_list_item__source__contributor')
               .order_by(F('asked_at').asc(nulls_last=True),
                         'facility_list_item_id')[:QUEUE_LIMIT])
    by_list = {}
    for pending in waiting:
        facility_list = pending.facility_list_item.source.facility_list
        by_list.setdefault(facility_list, []).append(
            pending.facility_list_item_id)
    rows = []
    for facility_list, ids in by_list.items():
        view = _ListView(facility_list, item_ids=ids)
        contributor = facility_list.source.contributor
        for row in view.rows():
            rows.append({
                **row,
                'list_id': facility_list.id,
                'list_name': facility_list.name,
                'contributor_name': contributor.name if contributor else '',
                'columns': view.columns,
            })
    rows.sort(key=lambda r: (r['pending']['asked_at'] is None,
                             r['pending']['asked_at'] or '',
                             r['list_id'], r['row']))
    return {'rows': rows, 'total': total, 'scope': scope}


def report():
    """What guided moderation and auto-approval have done, for staff:
    the lists decided, the rows live and pending, the rows sent to a
    moderator, and how often moderators overruled each tag."""
    records = list(ListModeration.objects
                   .exclude(decision='')
                   .select_related('facility_list__source__contributor')
                   .order_by('-decided_at')[:500])
    lists = []
    totals = {'lists_guided': 0, 'lists_auto': 0, 'rows_live': 0,
              'rows_pending': 0, 'rows_asked': 0, 'overrides': 0}
    for record in records:
        facility_list = record.facility_list
        source = facility_list.source
        row_tags = ListItemTag.objects.filter(
            facility_list_item__source=source)
        overrides = (
            row_tags.filter(source=ListItemTag.MODERATOR).count()
            + row_tags.exclude(source=ListItemTag.MODERATOR)
            .filter(removed_by__isnull=False).count())
        pending = ListPendingRow.objects.filter(
            facility_list_item__source=source)
        now_pending = pending.filter(state=ListPendingRow.PENDING).count()
        asked = pending.filter(asked_at__isnull=False).count()
        released = pending.filter(state=ListPendingRow.RELEASED).count()
        live = (record.rows_approved + released
                if record.decision == ListModeration.APPROVED else 0)
        contributor = source.contributor
        lists.append({
            'id': facility_list.id,
            'name': facility_list.name,
            'contributor_name': contributor.name if contributor else '',
            'mode': record.mode,
            'decision': record.decision,
            'decided_at': record.decided_at,
            'decided_by': _user_label(record.decided_by),
            'rows_approved': live,
            'rows_removed': record.rows_removed,
            'rows_pending': now_pending,
            'rows_asked': asked,
            'overrides': overrides,
        })
        totals['lists_guided' if record.mode == ListModeration.GUIDED
               else 'lists_auto'] += 1
        totals['rows_live'] += live
        totals['rows_pending'] += now_pending
        totals['rows_asked'] += asked
        totals['overrides'] += overrides
    tags = []
    for tag in ListErrorTag.objects.all():
        row_tags = ListItemTag.objects.filter(tag=tag)
        auto = row_tags.exclude(source=ListItemTag.MODERATOR)
        tags.append({
            'code': tag.code,
            'label': tag.label,
            'auto_flagged': auto.count(),
            'deleted_by_moderator': auto.filter(
                removed_by__isnull=False).count(),
            'added_by_moderator': row_tags.filter(
                source=ListItemTag.MODERATOR).count(),
        })
    return {'totals': totals, 'lists': lists, 'tags': tags}
