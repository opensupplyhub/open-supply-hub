from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db.models import Count
from waffle.models import Switch

from api.list_automation.auto_approval import SWITCH as AUTO_APPROVE_SWITCH
from api.list_automation.feature import SWITCH as GUIDED_MODERATION_SWITCH
from api.models import FacilityList, FacilityListItem

MODERATION_PATH = '/dashboard/guided-moderation/{id}'
HELD_ROWS_PATH = '/lists/{id}/held-rows'
REPORT_PATH = '/dashboard/list-automation-report'


class Command(BaseCommand):
    '''
    Print what is in the database to demo, and where to open it.

    Nothing here changes anything. It exists because the seeders report
    what they created as they run, and that scrolls away: coming back to a
    database seeded yesterday, the list ids are the one thing needed and
    the hardest to recover.
    '''

    help = (
        'Show the seeded lists, their state, and the URLs to open them at.'
    )

    def handle(self, *args, **options):
        # The paths and account names below are only true of a seeded local
        # database, and the lists it names hold invented data.
        if settings.ENVIRONMENT != 'Local':
            raise CommandError(
                f'This command describes a local demo database. DJANGO_ENV '
                f'is "{settings.ENVIRONMENT}".'
            )

        lists = list(FacilityList.objects.order_by('id'))
        if not lists:
            self.stdout.write(
                'No lists. Run ./scripts/demo_list_automation to seed them.'
            )
            return

        self._switches()
        self._lists(lists)
        self._where()

    def _switches(self):
        '''
        Say which switches are on.

        A feature behind a switch that is off answers 404, which reads as
        a broken branch rather than a feature nobody turned on.
        '''
        states = {
            switch.name: switch.active
            for switch in Switch.objects.filter(
                name__in=[GUIDED_MODERATION_SWITCH, AUTO_APPROVE_SWITCH]
            )
        }
        self.stdout.write(self.style.MIGRATE_HEADING('Switches'))
        for name in (GUIDED_MODERATION_SWITCH, AUTO_APPROVE_SWITCH):
            state = states.get(name)
            if state is None:
                shown = 'missing - run migrate'
            else:
                shown = 'ON' if state else 'off'
            self.stdout.write(f'  {name:<32} {shown}')
        self.stdout.write('')

    def _lists(self, lists):
        held_by_list = self._held_counts()
        total_by_list = self._row_counts()

        self.stdout.write(self.style.MIGRATE_HEADING('Lists'))
        self.stdout.write(
            f'  {"id":>4}  {"status":<11} {"held":>4} {"rows":>5}  name'
        )
        for facility_list in lists:
            held = held_by_list.get(facility_list.id, 0)
            total = total_by_list.get(facility_list.id, 0)
            self.stdout.write(
                f'  {facility_list.id:>4}  {facility_list.status:<11} '
                f'{held:>4} {total:>5}  {facility_list.name}'
            )
        self.stdout.write('')

    def _held_counts(self):
        '''
        Rows waiting for their contributor, per list.

        Counted rather than read off the list: a v2 list is APPROVED while
        it is still holding rows, so its status alone does not say whether
        there is anything on the contributor's page to look at.
        '''
        return self._count(
            FacilityListItem.objects.filter(
                status=FacilityListItem.ITEM_PENDING
            )
        )

    def _row_counts(self):
        return self._count(FacilityListItem.objects.all())

    def _count(self, queryset):
        '''
        Counted in the database, not by reading the rows.

        A local database may be a restored dump rather than the seeded
        twelve lists, and pulling a row per item to count them would take
        minutes on one of those for a number Postgres can give directly.
        '''
        counts = (
            queryset
            .values('source__facility_list_id')
            .annotate(total=Count('id'))
        )
        return {
            row['source__facility_list_id']: row['total']
            for row in counts
            if row['source__facility_list_id'] is not None
        }

    def _where(self):
        self.stdout.write(self.style.MIGRATE_HEADING('Where to open them'))
        self.stdout.write(
            '  Sign in at http://localhost:6543 - the React dev server. '
            'Port 8081 is\n  Django, which serves the API and /admin/ but '
            'not the pages below.'
        )
        self.stdout.write('')
        self.stdout.write(
            '  As the moderator, any list above:\n'
            f'    http://localhost:6543{MODERATION_PATH.format(id="<id>")}\n'
            f'    http://localhost:6543{REPORT_PATH}'
        )
        self.stdout.write('')
        self.stdout.write(
            '  As the contributor, a list holding rows (held > 0):\n'
            f'    http://localhost:6543{HELD_ROWS_PATH.format(id="<id>")}'
        )
        self.stdout.write('')
        self.stdout.write(
            '  /lists shows only the signed-in account\'s own lists, so the '
            'seeded\n  ones are not there when you are signed in as the '
            'moderator. The\n  moderation pages take any list id.'
        )
