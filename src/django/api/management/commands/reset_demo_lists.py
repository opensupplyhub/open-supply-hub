'''
Delete seeded lists so the demo can be built again from nothing.

Re-running a seeder on a database that already holds its lists does not
replace them, it adds more, and a queue holding four copies of "Sample 3"
is worse than no demo at all. Starting over otherwise means dropping the
whole database and migrating from scratch, which costs minutes and takes
the accounts with it.

The order matters and is the reason this is a command rather than a line
of shell: `Source.facility_list` is PROTECT, so deleting a list before its
source raises ProtectedError. Sources go first, and their items, tags,
overrides, review requests and rechecks cascade from there.

Local development only. It deletes submitted data and nothing it deletes
can be recovered.
'''

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from api.models import Contributor, FacilityList, FacilityListItem, Source


class Command(BaseCommand):
    help = (
        'Delete lists and everything on them, so the seeders can be run '
        'again on a clean database.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--contributor-email',
            default=None,
            help=(
                'Only delete lists belonging to this contributor. By '
                'default every list in the database goes.'
            ),
        )
        parser.add_argument(
            '--noinput',
            action='store_true',
            help='Do not ask for confirmation first.',
        )

    def handle(self, *args, **options):
        if settings.ENVIRONMENT != 'Local':
            raise CommandError(
                f'This command deletes submitted lists and only runs '
                f'against a local database. DJANGO_ENV is '
                f'"{settings.ENVIRONMENT}".'
            )

        email = options['contributor_email']
        if email is None:
            # Every list, including any left with no source by an earlier
            # half-finished delete. Narrowing by source would hide exactly
            # those, which are the ones most in the way of a clean re-seed.
            lists = FacilityList.objects.all()
        else:
            lists = FacilityList.objects.filter(
                source__contributor=self._contributor(email)
            )

        # Resolved now, not when the delete runs. These were querysets
        # defined in terms of each other, and deleting the sources first
        # emptied the subquery the lists were selected by - so the rows
        # went and every list stayed, orphaned and invisible to the next
        # run of this command.
        list_ids = list(lists.values_list('pk', flat=True).order_by('pk'))
        names = list(
            FacilityList.objects.filter(pk__in=list_ids)
            .values_list('pk', 'name').order_by('pk')
        )
        source_ids = list(
            Source.objects.filter(facility_list_id__in=list_ids)
            .values_list('pk', flat=True)
        )
        rows = FacilityListItem.objects.filter(
            source_id__in=source_ids
        ).count()

        if not names:
            self.stdout.write(
                'No lists to delete.'
                + (f' Nothing belongs to {email}.' if email else '')
            )
            return

        self._describe(names, rows, email)
        if not options['noinput'] and not self._confirmed():
            self.stdout.write('Nothing was deleted.')
            return

        deleted_rows, deleted_lists = self._delete(source_ids, list_ids)
        self.stdout.write(self.style.SUCCESS(
            f'Deleted {deleted_lists} list(s) and {deleted_rows} row(s). '
            f'Seed again with:\n'
            f'  ./scripts/manage seed_guided_moderation_demo\n'
            f'  ./scripts/manage seed_sample_lists --compare'
        ))

    def _contributor(self, email):
        try:
            return Contributor.objects.get(admin__email=email.strip().lower())
        except Contributor.DoesNotExist as exc:
            raise CommandError(
                f'No contributor for {email}.'
            ) from exc

    def _describe(self, names, rows, email):
        whose = f" belonging to {email}" if email else ''
        self.stdout.write(self.style.WARNING(
            f'About to delete {len(names)} list(s){whose} and the {rows} '
            f'row(s) on them. This cannot be undone.'
        ))
        for pk, name in names:
            self.stdout.write(f'  {pk}  {name}')

    def _confirmed(self):
        # Typing the word rather than "y": the lists being deleted may be
        # someone's own uploads on a database they also use for other work,
        # and a single keystroke is too small a gap for that.
        answer = input('Type "delete" to confirm: ')
        return answer.strip().lower() == 'delete'

    @transaction.atomic
    def _delete(self, source_ids, list_ids):
        '''
        Innermost first. Both of the foreign keys up this chain are PROTECT
        - `FacilityListItem.source` and `Source.facility_list` - so nothing
        here can be deleted from the top down, and the obvious one-liner
        (`FacilityList.objects.all().delete()`) raises ProtectedError
        before it removes anything.

        The tags, overrides, review requests and rechecks hang off the
        items and the sources with CASCADE, so they go on their own.

        Both arguments are lists of ids rather than querysets. A queryset
        would be re-run at each step, and the second step changes what the
        third would have matched.
        '''
        items = FacilityListItem.objects.filter(source_id__in=source_ids)
        rows = items.count()
        items.delete()
        Source.objects.filter(pk__in=source_ids).delete()
        count, _ = FacilityList.objects.filter(pk__in=list_ids).delete()
        return rows, count
