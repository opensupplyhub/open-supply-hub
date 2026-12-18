'''
Turn a contributor's finished review into a hand-off, and apply it.

The automated checks already run inside OS Hub when a list is uploaded: the
contributor is shown their findings, fixes what they can, and submits. Until
now nothing carried what was left over into guided moderation - the tags
there arrived only when something outside OS Hub posted a hand-off.

This is the missing step. When a review closes, the findings still standing
on each row are written as a hand-off in the same shape the pipeline posts,
and put through the same ingest and the same approval decision. Nothing here
writes a tag itself, so a list checked this way is indistinguishable from
one a posted hand-off covered.

Which findings still stand is a rule, not a detail:

**A finding the contributor edited still stands.** The checks are not run
again on an edit, so nothing has confirmed the new value. The edit is
spelled out in the tag's note for the moderator, who is the one able to say
it is fixed.

**A suggested correction is not a finding.** It was either applied or turned
down, and either way it says nothing is wrong with the row as it now is.

**A row the contributor removed carries nothing.** It is gone from the list;
there is nothing left to judge.
'''

import logging
import re

from django.conf import settings

from api.models import FacilityListItem
from api.models.facility.list_cleaning_run import (
    ListCleaningRun,
    ListCleaningSuggestion,
)

from .auto_approval import decide_after_handoff
from .contract import SUPPORTED_CONTRACT_VERSION, row_number_for
from .feature import is_enabled
from .ingest import IngestError, ingest_handoff

log = logging.getLogger(__name__)

# Severities the review step uses that the hand-off contract does not. An
# advisory finding is a note for the moderator, which is what the contract
# calls an internal note.
SEVERITY_FOR_HANDOFF = {
    ListCleaningSuggestion.MUST_FIX: 'must_fix',
    ListCleaningSuggestion.ADVISORY: 'internal_note',
    ListCleaningSuggestion.INTERNAL_NOTE: 'internal_note',
}

# How a finding's note says the contributor edited the flagged value. One
# phrase, so the moderation page can recognise it.
CONTRIBUTOR_EDITED = 'The contributor changed this in their review'

POSSIBLE_DUPLICATE = 'possible_duplicate'

# Words that vary between two spellings of one company name.
COMPANY_WORDS = re.compile(
    r'\b(ltd|limited|co|company|pvt|private|inc|llc|plc)\b'
)

# Rows that are no longer part of the list. Their findings are dropped.
GONE = (FacilityListItem.ITEM_REMOVED,)


def _still_stands(suggestion, item):
    if item.status in GONE:
        return False
    if suggestion.kind == ListCleaningSuggestion.CORRECTION:
        return False
    if suggestion.kind == ListCleaningSuggestion.REMOVAL:
        # A removal the contributor turned down is the checks saying the
        # row should not be published, with the row still here.
        return not suggestion.applied
    return True


def _note(suggestion):
    note = suggestion.note or ''
    edited = (
        suggestion.applied
        and suggestion.decision == ListCleaningSuggestion.EDITED
    )
    if edited:
        note = (
            f'{note} {CONTRIBUTOR_EDITED}: '
            f'"{suggestion.original_value}" to '
            f'"{suggestion.decided_value}". It has not been checked again.'
        ).strip()
    return note


def _squash(value):
    return re.sub(r'[^a-z0-9]', '', (value or '').casefold())


def _duplicate_key(item):
    name = COMPANY_WORDS.sub(' ', (item.name or '').casefold())
    key = (_squash(name), _squash(item.address))
    return key if all(key) else None


def possible_duplicates(items):
    '''
    Rows that look like one production location, as {item id: [the row
    numbers of the others]}.

    Deliberately strict: the same name once company words are set aside,
    and the same address, both compared without spacing or punctuation. It
    finds "Acme Ltd" beside "Acme" at one address and nothing looser, so a
    row is never held on a guess. Only rows that would otherwise load are
    compared - an exact copy is dropped at upload and needs no tag.
    '''
    groups = {}
    for item in items:
        if item.status != FacilityListItem.PARSED:
            continue
        key = _duplicate_key(item)
        if key is not None:
            groups.setdefault(key, []).append(item)
    found = {}
    for group in groups.values():
        if len(group) < 2:
            continue
        for item in group:
            found[item.pk] = [
                row_number_for(other.row_index)
                for other in group if other.pk != item.pk
            ]
    return found


def _duplicate_tag(others):
    numbers = ', '.join(str(number) for number in others)
    return {
        'code': POSSIBLE_DUPLICATE,
        'field': '',
        'severity': 'internal_note',
        'note': (
            f'Looks like the same location as row {numbers}. Keep one and '
            'remove the other.'
        ),
    }


def build_review_handoff(facility_list, run):
    '''
    The hand-off for `facility_list` as its review `run` left it.

    Every row of the list is present whether or not anything stands on it:
    the ingest refuses a payload that does not cover the whole list.
    '''
    items = list(
        FacilityListItem.objects
        .filter(source=facility_list.source)
        .order_by('row_index')
    )
    findings = {}
    for suggestion in run.suggestions.all().order_by('id'):
        findings.setdefault(
            suggestion.facility_list_item_id, []
        ).append(suggestion)

    duplicates = possible_duplicates(items)
    rows = []
    for item in items:
        tags = [
            {
                'code': s.code,
                'field': s.field or '',
                'severity': SEVERITY_FOR_HANDOFF.get(s.severity, s.severity),
                'note': _note(s),
            }
            for s in findings.get(item.pk, [])
            if s.code and _still_stands(s, item)
        ]
        if item.pk in duplicates:
            tags.append(_duplicate_tag(duplicates[item.pk]))
        rows.append({
            'row': row_number_for(item.row_index),
            'needs_review': False,
            'tags': tags,
        })
    return {
        'contract_version': SUPPORTED_CONTRACT_VERSION,
        'list_id': str(facility_list.pk),
        'rows': rows,
    }


def hand_off_review(run, submit=None):
    '''
    Apply a closed review's findings to its list, then let automatic
    approval decide. Returns (ingest report, approval outcome), or None when
    there was nothing to do.

    Only a review whose checks finished is handed off. One that failed has
    no findings, and a hand-off saying every row is clean would be a verdict
    nobody reached - that list is left for a moderator to read unaided.
    '''
    if not is_enabled():
        return None
    if not run.is_closed or run.status != ListCleaningRun.COMPLETE:
        return None
    facility_list = run.facility_list
    source = facility_list.source
    payload = build_review_handoff(facility_list, run)
    report = ingest_handoff(source, payload)
    if report.skipped_codes:
        # A finding whose code the catalog does not have is not applied.
        # Said out loud, because a row held back by nothing else would
        # otherwise go out with no sign anything was found on it.
        log.warning(
            '[List Automation] Review of list %s had findings with no '
            'catalog entry, which were not applied: %s',
            facility_list.pk, ', '.join(report.skipped_codes),
        )
    outcome = decide_after_handoff(
        facility_list, source, report.rows, submit=submit
    )
    return report, outcome


def on_review_closed(run_id):
    '''
    Entry point for the signal: a contributor's review has just closed.

    Never raises. The review is already submitted by the time this runs, and
    a list this cannot hand off is still there for a moderator to open.
    '''
    run = ListCleaningRun.objects.filter(pk=run_id).first()
    if run is None:
        return None
    submit = None
    if not settings.DEBUG:
        from api.aws_batch import submit_jobs
        submit = submit_jobs
    try:
        return hand_off_review(run, submit=submit)
    except IngestError as exc:
        log.warning(
            '[List Automation] Review of list %s was not handed off: %s',
            run.facility_list_id, exc,
        )
    except Exception as exc:  # noqa: BLE001 - never break the submission
        log.exception(
            '[List Automation] Handing off the review of list %s failed',
            run.facility_list_id,
        )
        from oar.rollbar import report_error_to_rollbar
        report_error_to_rollbar(
            message=f'[List Automation] Review hand-off failed: {exc}',
            extra_data={'facility_list_id': run.facility_list_id},
        )
    return None
