from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from waffle.models import Switch

from api.list_automation.auto_approval import SWITCH as AUTO_APPROVE_SWITCH
from api.list_automation.feature import SWITCH as GUIDED_MODERATION_SWITCH
from api.models import (
    Contributor,
    FacilityList,
    FacilityListItem,
    Source,
    User,
)


@override_settings(ENVIRONMENT='Local')
class ShowDemoListsTest(TestCase):
    def setUp(self):
        self.user = User.objects.create(email='owner@example.com')
        self.contributor = Contributor.objects.create(
            admin=self.user,
            name='Demo Contributor',
            contrib_type=Contributor.OTHER_CONTRIB_TYPE,
        )

    def _list(self, name, status, rows):
        facility_list = FacilityList.objects.create(
            header='country,name,address',
            file_name=f'{name}.csv',
            name=name,
            status=status,
        )
        source = Source.objects.create(
            facility_list=facility_list,
            source_type=Source.LIST,
            contributor=self.contributor,
        )
        for index, row_status in enumerate(rows):
            FacilityListItem.objects.create(
                source=source,
                row_index=index,
                raw_data='BD,Facility,1 Test Street',
                sector=['Apparel'],
                status=row_status,
            )
        return facility_list

    def _run(self):
        out = StringIO()
        call_command('show_demo_lists', stdout=out)
        return out.getvalue()

    def test_it_names_each_list_with_its_id(self):
        facility_list = self._list(
            'V2 Sample 3', FacilityList.APPROVED, [FacilityListItem.PARSED]
        )

        output = self._run()

        self.assertIn(str(facility_list.id), output)
        self.assertIn('V2 Sample 3', output)
        self.assertIn('APPROVED', output)

    def test_it_counts_the_rows_waiting_for_their_contributor(self):
        '''
        A v2 list is APPROVED while it is still holding rows, so its status
        alone does not say whether there is anything on the contributor's
        page to open.
        '''
        self._list(
            'Holding three',
            FacilityList.APPROVED,
            [
                FacilityListItem.ITEM_PENDING,
                FacilityListItem.ITEM_PENDING,
                FacilityListItem.ITEM_PENDING,
                FacilityListItem.PARSED,
            ],
        )

        row = [
            line
            for line in self._run().splitlines()
            if 'Holding three' in line
        ][0]

        # id, status, held, rows, name
        self.assertEqual(row.split()[2:4], ['3', '4'])

    def test_it_counts_nothing_held_on_a_list_with_no_pending_rows(self):
        self._list(
            'All out',
            FacilityList.APPROVED,
            [FacilityListItem.PARSED, FacilityListItem.PARSED],
        )

        row = [
            line for line in self._run().splitlines() if 'All out' in line
        ][0]

        self.assertEqual(row.split()[2:4], ['0', '2'])

    def test_it_says_which_switches_are_on(self):
        # A feature behind a switch that is off answers 404, which reads as
        # a broken branch rather than a feature nobody turned on.
        Switch.objects.update_or_create(
            name=GUIDED_MODERATION_SWITCH, defaults={'active': True}
        )
        Switch.objects.update_or_create(
            name=AUTO_APPROVE_SWITCH, defaults={'active': False}
        )
        self._list('Any', FacilityList.PENDING, [FacilityListItem.PARSED])

        output = self._run()

        self.assertIn(f'{GUIDED_MODERATION_SWITCH:<32} ON', output)
        self.assertIn(f'{AUTO_APPROVE_SWITCH:<32} off', output)

    def test_it_says_a_switch_is_missing_rather_than_calling_it_off(self):
        '''
        A switch no migration has created yet is not the same as one that
        was turned off, and the fix is different: migrate, not click.
        '''
        Switch.objects.filter(name=GUIDED_MODERATION_SWITCH).delete()
        self._list('Any', FacilityList.PENDING, [FacilityListItem.PARSED])

        self.assertIn(
            f'{GUIDED_MODERATION_SWITCH:<32} missing - run migrate',
            self._run(),
        )

    def test_it_points_at_the_seeder_when_there_is_nothing_to_show(self):
        self.assertIn('demo_list_automation', self._run())

    def test_it_says_where_to_open_the_pages(self):
        self._list('Any', FacilityList.PENDING, [FacilityListItem.PARSED])

        output = self._run()

        self.assertIn('/dashboard/guided-moderation/', output)
        self.assertIn('/held-rows', output)
        self.assertIn('localhost:6543', output)

    def test_it_warns_that_lists_shows_only_your_own(self):
        # The question that has come up every time: the seeded lists belong
        # to the contributor, so a moderator looking at /lists sees none.
        self._list('Any', FacilityList.PENDING, [FacilityListItem.PARSED])

        self.assertIn('/lists shows only', self._run())

    def test_it_lists_in_id_order(self):
        first = self._list('One', FacilityList.PENDING, [])
        second = self._list('Two', FacilityList.PENDING, [])

        output = self._run()

        self.assertLess(
            output.index(f'  {first.id:>4}  '),
            output.index(f'  {second.id:>4}  '),
        )

    @override_settings(ENVIRONMENT='Staging')
    def test_it_refuses_to_run_anywhere_but_a_local_database(self):
        '''
        It prints account names and local URLs that are only true of a
        seeded laptop, over data that is only invented there.
        '''
        with self.assertRaises(CommandError) as raised:
            self._run()

        self.assertIn('Staging', str(raised.exception))
