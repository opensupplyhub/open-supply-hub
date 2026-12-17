'''
Print the automation report.

The same report the endpoint serves, for reading it without a browser -
on a shell against a deployed environment, or locally while working on
the checks.
'''

import json

from django.core.management.base import BaseCommand, CommandError

from api.list_automation.report import (
    DEFAULT_WINDOW_DAYS,
    as_dict,
    build_report,
)


class Command(BaseCommand):
    help = 'Print what the automated list checks have been doing.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--window-days',
            type=int,
            default=DEFAULT_WINDOW_DAYS,
            help='How many days of history to count.',
        )
        parser.add_argument(
            '--json',
            action='store_true',
            help='Print the report as JSON rather than as a table.',
        )

    def handle(self, *args, **options):
        try:
            report = build_report(options['window_days'])
        except ValueError as exc:
            raise CommandError(str(exc)) from exc

        if options['json']:
            self.stdout.write(
                json.dumps(as_dict(report), indent=2, default=str)
            )
            return

        self._write_table(report)

    def _write_table(self, report):
        self.stdout.write(
            self.style.MIGRATE_HEADING(
                f'List automation, last {report.window_days} days'
            )
        )

        self.stdout.write('\nLists uploaded in this window:')
        for key, value in report.decisions.items():
            self.stdout.write(f'  {key.replace("_", " "):<28} {value}')

        self.stdout.write('\nWaiting right now:')
        for key, value in report.waiting.items():
            shown = 'none' if value is None else value
            self.stdout.write(f'  {key.replace("_", " "):<28} {shown}')

        self.stdout.write('\nWhere humans disagreed with the checks:')
        header = (
            f'  {"code":<26}{"applied":>9}{"deleted":>9}{"added":>7}'
            f'{"asked":>7}{"upheld":>8}'
        )
        self.stdout.write(header)
        for row in report.codes:
            if not row.touched_by_a_human:
                # Codes nobody has touched are the bulk of the catalog and
                # push the interesting rows off the screen.
                continue
            self.stdout.write(
                f'  {row.code:<26}{row.applied_now:>9}'
                f'{row.moderator_deleted:>9}{row.moderator_added:>7}'
                f'{row.challenged:>7}{row.challenge_upheld:>8}'
            )

        self.stdout.write(
            self.style.WARNING('\nWhat this cannot tell you:')
        )
        for caveat in report.caveats:
            self.stdout.write(f'  - {caveat}')
