'''
Put a finished automated-checks run onto a list from a file.

The same ingest the endpoint uses, reached without the pipeline running:
for working on a real hand-off captured from a run, and for re-running the
checks on a demo list locally.
'''

from django.core.management.base import BaseCommand, CommandError

from api.list_automation import IngestError, ingest_handoff, load_payload
from api.models import FacilityList, Source


class Command(BaseCommand):
    help = 'Apply a list-cleaning hand-off file to an uploaded list.'

    def add_arguments(self, parser):
        parser.add_argument(
            'list_id',
            type=int,
            help='The FacilityList to apply the hand-off to.',
        )
        parser.add_argument(
            'path',
            help='A JSON file holding the hand-off payload.',
        )

    def handle(self, *args, **options):
        try:
            facility_list = FacilityList.objects.get(pk=options['list_id'])
        except FacilityList.DoesNotExist as exc:
            raise CommandError(
                f"No facility list with id {options['list_id']}."
            ) from exc

        try:
            source = facility_list.source
        except Source.DoesNotExist as exc:
            raise CommandError(
                f'Facility list {facility_list.id} has no source.'
            ) from exc

        try:
            payload = load_payload(options['path'])
            report = ingest_handoff(source, payload)
        except IngestError as exc:
            raise CommandError(f'The hand-off was refused: {exc}') from exc
        except OSError as exc:
            raise CommandError(f'Could not read the hand-off: {exc}') from exc
        except ValueError as exc:
            raise CommandError(f'The hand-off is not valid JSON: {exc}')\
                from exc

        self.stdout.write(
            f'Applied {report.rows} row(s) to "{facility_list.name}": '
            f'{report.tags_created} tag(s) written, '
            f'{report.tags_removed} replaced.'
        )
        # Named rather than dropped: a code this OS Hub does not have is a
        # sign the catalog and the pipeline have drifted apart, and it is
        # only visible here.
        if report.skipped_codes:
            self.stdout.write(
                f"Skipped codes: {', '.join(report.skipped_codes)}."
            )
        if report.severity_mismatches:
            self.stdout.write(
                'Severity disagrees with the catalog for: '
                f"{', '.join(report.severity_mismatches)}."
            )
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
        if report.incomplete_rows:
            self.stdout.write(
                f'{report.incomplete_rows} row(s) came back without a '
                f'verdict and are marked as not fully checked.'
            )
