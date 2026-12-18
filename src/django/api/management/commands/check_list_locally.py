'''
Put automated-check results onto a list that was uploaded locally.

The real checks run in the list-cleaning pipeline, which needs Bedrock and
lives in a separate repository. A local database therefore has no way to get
a list into guided moderation except the demo seeder's one fixed list, which
is not much of a demo: the interesting question is what the page does with a
list someone actually uploaded.

This runs a small set of deterministic rules over a list's own rows, builds
the hand-off a finished run would have produced, and puts it through the same
ingest the endpoint uses - so the path is the one that ships, only the
verdicts are local.

These rules are a stand-in, not the pipeline. They find what is obvious from
the text alone and nothing a model would catch, so a row this leaves clean is
only clean of these. Local development only.
'''

import json
import re

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from api.list_automation import IngestError, ingest_handoff
from api.list_automation.auto_approval import decide_after_handoff
from api.list_automation.list_state import still_releasing
from api.list_automation.pending import release_fixed_rows
from api.list_automation.recheck import (
    RecheckError,
    apply_recheck,
    mark_dispatched,
    open_recheck,
    record_failure,
)
from api.list_automation.contract import (
    SUPPORTED_CONTRACT_VERSION,
    row_number_for,
)
from api.models import FacilityList, FacilityListItem, ListErrorTag, Source

PO_BOX = re.compile(
    r'\b(p\.?\s*o\.?\s*box|post\s+office\s+box|postbox|gpo\s+box)\b',
    re.IGNORECASE,
)
EMAIL = re.compile(r'[^\s@]+@[^\s@]+\.[a-z]{2,}', re.IGNORECASE)
# A plus-prefixed run long enough to be a dialable number, rather than any
# string of digits: a street number and a postcode are not personal data.
PHONE = re.compile(r'\+\d[\d\s().-]{7,}\d')
# Scripts that are not Roman. Deliberately not "any non-ASCII character":
# Ankara, Besancon and Sao Paulo are written in Roman script with accents,
# and flagging them would be wrong.
NON_ROMAN = re.compile(
    r'[\u0400-\u04FF\u0530-\u08FF\u0E00-\u0E7F'
    r'\u3040-\u30FF\u3400-\u9FFF\uAC00-\uD7AF]'
)
SEPARATORS = (';', ' / ', ' | ')

# Every code these rules can emit. Checked against the catalog before
# anything runs, so a catalog that has moved on fails here with a list of
# names rather than inside the ingest with a skipped-codes count.
CODES = (
    'empty_row',
    'missing_name',
    'missing_address',
    'missing_country',
    'address_po_box',
    'pii',
    'non_roman_characters',
    'address_too_few',
    'multiple_addresses',
    'repeated_names',
)


def _text(value):
    return (value or '').strip()


def _tags_for(item, repeated):
    '''
    The tags these rules put on one row, as (code, field) pairs.

    A blank row gets `empty_row` and nothing else: three more tags saying
    each field is missing tell a contributor nothing they cannot see.
    '''
    name = _text(item.name)
    address = _text(item.address)
    country = _text(item.country_code)

    if not name and not address and not country:
        return [('empty_row', '')]

    tags = []
    if not name:
        tags.append(('missing_name', 'name'))
    if not address:
        tags.append(('missing_address', 'address'))
    if not country:
        tags.append(('missing_country', 'country'))

    if address and PO_BOX.search(address):
        tags.append(('address_po_box', 'address'))

    for field, value in (('name', name), ('address', address)):
        if value and (EMAIL.search(value) or PHONE.search(value)):
            tags.append(('pii', field))
            break

    for field, value in (('name', name), ('address', address)):
        if value and NON_ROMAN.search(value):
            tags.append(('non_roman_characters', field))
            break

    if address and any(sep in address for sep in SEPARATORS):
        tags.append(('multiple_addresses', 'address'))
    elif address and len(address.split()) < 3:
        # Short enough that it is probably a fragment rather than somewhere
        # a geocoder can find. A note, not a blocker.
        tags.append(('address_too_few', 'address'))

    if name and name.casefold() in repeated:
        tags.append(('repeated_names', 'name'))

    return tags


def _repeated_names(items):
    '''Names that appear on more than one row, folded for case.'''
    seen, repeated = set(), set()
    for item in items:
        name = _text(item.name).casefold()
        if not name:
            continue
        if name in seen:
            repeated.add(name)
        seen.add(name)
    return repeated


def build_payload(facility_list, items, severities, incomplete=0):
    '''
    The hand-off a finished run over these rows would have produced.

    Every row of the list is present whether or not it has tags: the ingest
    refuses a payload that does not cover the whole list, because a run that
    skipped rows cannot be told from a run that found them clean.
    '''
    repeated = _repeated_names(items)
    rows = []
    for position, item in enumerate(items):
        tags = _tags_for(item, repeated)
        rows.append({
            'row': row_number_for(item.row_index),
            'needs_review': position < incomplete,
            'tags': [
                {
                    'code': code,
                    'field': field,
                    'severity': severities[code],
                }
                for code, field in tags
            ],
        })
    return {
        'contract_version': SUPPORTED_CONTRACT_VERSION,
        'list_id': str(facility_list.pk),
        'rows': rows,
    }


class Command(BaseCommand):
    help = (
        'Run stand-in automated checks over an uploaded list and apply the '
        'result, so the list can be opened in guided moderation. Local '
        'development only.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            'list_id',
            type=int,
            help='The FacilityList to check.',
        )
        parser.add_argument(
            '--write',
            metavar='PATH',
            help=(
                'Write the hand-off to this file instead of applying it. '
                'Useful for editing the verdicts by hand and feeding the '
                'result to ingest_list_handoff.'
            ),
        )
        parser.add_argument(
            '--incomplete-rows',
            type=int,
            default=0,
            help=(
                'Mark this many rows as rows the checks did not finish, to '
                'exercise the path where a list cannot be auto-approved.'
            ),
        )
        parser.add_argument(
            '--recheck',
            action='store_true',
            help=(
                'Answer the open recheck on this list instead of checking '
                'the whole list: run the rules over the rows that recheck '
                'was asked for, and apply the result to those rows only. '
                'This is what the pipeline would do, standing in for a '
                'dispatcher OS Hub does not have yet.'
            ),
        )

    def handle(self, *args, **options):
        # These verdicts did not come from the pipeline. On a real database
        # they would be indistinguishable from ones that did, and a
        # contributor would be told to fix things no check actually found.
        if settings.ENVIRONMENT != 'Local':
            raise CommandError(
                f'This command invents automated-check results and only runs '
                f'against a local database. DJANGO_ENV is '
                f'"{settings.ENVIRONMENT}".'
            )

        facility_list = self._list(options['list_id'])
        source = self._source(facility_list)
        items = list(
            FacilityListItem.objects
            .filter(source=source)
            .order_by('row_index')
        )
        if not items:
            raise CommandError(
                f'List {facility_list.pk} has no rows. An upload that is '
                f'still parsing has none yet.'
            )

        incomplete = options['incomplete_rows']
        if incomplete < 0 or incomplete > len(items):
            raise CommandError(
                f'--incomplete-rows must be between 0 and {len(items)}, '
                f'the number of rows on this list.'
            )

        if options['recheck']:
            self._recheck(facility_list, source, items, incomplete)
            return

        payload = build_payload(
            facility_list, items, self._severities(), incomplete
        )

        if options['write']:
            self._write(options['write'], payload)
            return

        try:
            report = ingest_handoff(source, payload)
        except IngestError as exc:
            raise CommandError(f'The hand-off was refused: {exc}') from exc

        # The step the endpoint takes once the tags are on, and the reason a
        # v2 list publishes its clean rows instead of queueing them. `submit`
        # is None because nothing here runs a worker; the rows are left in
        # PARSED for one to pick up, which is what the command's closing
        # lines say.
        outcome = decide_after_handoff(
            facility_list, source, report.rows, submit=None
        )

        self._report(facility_list, report, incomplete, outcome)

    def _recheck(self, facility_list, source, items, incomplete):
        """
        Answer the open recheck, standing in for the pipeline.

        The payload covers the rows that recheck was asked for and no
        others, which is what the real thing has to do: the rows outside it
        carry verdicts this run never looked at.

        `--incomplete-rows` still applies, so a row can come back without a
        verdict a second time - which is the case worth seeing, because it
        is the one where asking again does not help.
        """
        recheck = open_recheck(source)
        if recheck is None:
            raise CommandError(
                f'List {facility_list.pk} has no recheck waiting. Press '
                f'"Re-run the checks" on the moderation page first, or run '
                f'this without --recheck to check the whole list.'
            )

        wanted = set(recheck.row_indexes or [])
        rows = [item for item in items if item.row_index in wanted]
        if len(rows) != len(wanted):
            raise CommandError(
                f'This recheck covers {len(wanted)} row(s) but only '
                f'{len(rows)} of them are still on the list. A row was '
                f'deleted after the recheck was asked for.'
            )

        mark_dispatched(recheck)
        payload = build_payload(
            facility_list, rows, self._severities(), min(incomplete, len(rows))
        )
        try:
            recheck, report = apply_recheck(recheck, payload)
        except (IngestError, RecheckError) as exc:
            record_failure(recheck, exc)
            raise CommandError(f'The recheck was refused: {exc}') from exc

        # The same release the real door does, so the command shows what a
        # recheck is for: a row the second run cleared stops waiting.
        released = 0
        if still_releasing(facility_list, source):
            released = release_fixed_rows(facility_list, source, submit=None)

        still_waiting = report.incomplete_rows
        self.stdout.write(self.style.SUCCESS(
            f'Re-checked {report.rows} row(s) of "{facility_list.name}": '
            f'{report.tags_created} tag(s) written, '
            f'{report.tags_removed} replaced.'
        ))
        if released:
            self.stdout.write(self.style.SUCCESS(
                f'{released} row(s) that were waiting have been released. '
                f'In a running system the worker loads them from here; this '
                f'command does not start one.'
            ))
        if still_waiting:
            self.stdout.write(self.style.WARNING(
                f'{still_waiting} of them came back without a verdict '
                f'again, so they are still in "Checks did not finish".'
            ))
        self.stdout.write(
            f'Open /dashboard/guided-moderation/{facility_list.pk} as a '
            f'superuser.'
        )

    def _list(self, pk):
        try:
            return FacilityList.objects.get(pk=pk)
        except FacilityList.DoesNotExist as exc:
            raise CommandError(f'No facility list with id {pk}.') from exc

    def _source(self, facility_list):
        try:
            return facility_list.source
        except Source.DoesNotExist as exc:
            raise CommandError(
                f'Facility list {facility_list.pk} has no source.'
            ) from exc

    def _severities(self):
        '''
        How the catalog rates each code this command can emit.

        Read rather than hardcoded: the ingest cross-checks the payload's
        severity against the catalog and reports a disagreement, and a
        stand-in disagreeing with the catalog would be noise that looks
        like pipeline drift.
        '''
        found = dict(
            ListErrorTag.objects
            .filter(code__in=CODES, is_active=True)
            .values_list('code', 'severity')
        )
        # Retired as well as absent: the ingest drops a tag whose code is
        # not active, so emitting one would quietly lose a verdict.
        missing = sorted(set(CODES) - set(found))
        if missing:
            raise CommandError(
                f"These codes are not in the error tag catalog, or are no "
                f"longer active in it: {', '.join(missing)}. Has migration "
                f"0294 run?"
            )
        return {
            code: 'must_fix'
            if severity == ListErrorTag.Severity.MUST_FIX
            else 'internal_note'
            for code, severity in found.items()
        }

    def _write(self, path, payload):
        try:
            with open(path, 'w') as handle:
                json.dump(payload, handle, indent=2)
        except OSError as exc:
            raise CommandError(f'Could not write {path}: {exc}') from exc
        tagged = sum(1 for row in payload['rows'] if row['tags'])
        self.stdout.write(self.style.SUCCESS(
            f"Wrote {len(payload['rows'])} row(s), {tagged} of them tagged, "
            f'to {path}. Apply it with:\n'
            f"  ./scripts/manage ingest_list_handoff "
            f"{payload['list_id']} {path}"
        ))

    def _report(self, facility_list, report, incomplete, outcome):
        self.stdout.write(self.style.SUCCESS(
            f'Checked {report.rows} row(s) of "{facility_list.name}": '
            f'{report.tags_created} tag(s) written, '
            f'{report.tags_removed} replaced.'
        ))
        # No skipped-codes or severity-mismatch line here, unlike
        # `ingest_list_handoff`: this command reads both the codes and
        # their severities from the catalog moments earlier, so neither can
        # happen. A file written with --write and applied later can drift,
        # and that command reports it.
        if report.collided_with_moderator:
            self.stdout.write(
                f'{report.collided_with_moderator} tag(s) were left as the '
                f'moderator had them.'
            )
        if report.withheld_from_moderator:
            self.stdout.write(
                f'{report.withheld_from_moderator} tag(s) were not re-added: '
                f'a moderator had deleted them from those rows.'
            )
        if incomplete:
            self.stdout.write(
                f'{incomplete} row(s) are marked as rows the checks did not '
                f'finish, so this list cannot be approved automatically.'
            )
        facility_list.refresh_from_db()
        self._report_auto_approval(facility_list, outcome)
        if facility_list.status != FacilityList.PENDING:
            self.stdout.write(self.style.WARNING(
                f'This list is {facility_list.status}, not PENDING, so '
                f'guided moderation shows it as a list being released '
                f'rather than one waiting for a decision.'
            ))
        self.stdout.write(
            f'Open /dashboard/guided-moderation/{facility_list.pk} as a '
            f'superuser.'
        )

    def _report_auto_approval(self, facility_list, outcome):
        '''
        Say what automatic approval did, and when it declined, why.

        The reason is the useful half. "Nothing was approved" sends someone
        looking for a bug; "the switch is off" or "3 rows have no verdict"
        tells them which of the two it is and what to do about it.

        Not approving is not the same as needing a moderator. A list that
        was already approved comes back here too, because this run was the
        contributor's fixes rather than a first verdict, and telling someone
        that list is in the moderator queue would be plainly wrong.
        '''
        if outcome.ran:
            self.stdout.write(self.style.SUCCESS(
                f'Approved automatically: {outcome.approved_rows} row(s) '
                f'are loading, {outcome.pending_rows} are waiting for the '
                f'contributor. No moderator is needed. In a running system '
                f'the worker picks the loading rows up from here; this '
                f'command does not start one.'
            ))
            return

        self.stdout.write(self.style.WARNING(
            f'Not approved automatically: {outcome.reason}'
        ))
        if outcome.rows_released:
            self.stdout.write(self.style.SUCCESS(
                f'{outcome.rows_released} row(s) that were waiting have '
                f'been released. In a running system the worker picks them '
                f'up from here; this command does not start one.'
            ))
        if facility_list.status == FacilityList.PENDING:
            self.stdout.write('It is in the moderator queue.')
