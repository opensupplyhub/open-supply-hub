from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings

from api.models import (
    Contributor,
    FacilityList,
    FacilityListItem,
    Source,
    User,
)


class ResetDemoListsTest(TestCase):
    '''
    Starting the demo over. The command deletes submitted data, so these
    tests are as much about what it leaves alone as what it removes.
    '''

    def setUp(self):
        self.user = User.objects.create(email='contributor@example.com')
        self.contributor = Contributor.objects.create(
            admin=self.user,
            name='Demo Contributor',
            contrib_type=Contributor.OTHER_CONTRIB_TYPE,
        )
        self.other_user = User.objects.create(email='other@example.com')
        self.other = Contributor.objects.create(
            admin=self.other_user,
            name='Someone Else',
            contrib_type=Contributor.OTHER_CONTRIB_TYPE,
        )

    def make_list(self, name, contributor=None, rows=2):
        facility_list = FacilityList.objects.create(
            header='country,name,address', file_name='l.csv', name=name,
        )
        source = Source.objects.create(
            facility_list=facility_list,
            source_type=Source.LIST,
            is_active=True,
            is_public=True,
            contributor=contributor or self.contributor,
        )
        for index in range(rows):
            FacilityListItem.objects.create(
                name=f'Mill {index}',
                address=f'{index} Road',
                country_code='BD',
                sector=['Apparel'],
                row_index=index,
                status=FacilityListItem.PARSED,
                source=source,
                raw_data=f'BD,Mill {index},{index} Road',
            )
        return facility_list

    def reset(self, **kwargs):
        out = StringIO()
        call_command('reset_demo_lists', noinput=True, stdout=out, **kwargs)
        return out.getvalue()

    def test_it_deletes_the_lists_not_only_their_rows(self):
        '''
        The lists and the rows were selected by querysets defined in terms
        of each other, so deleting the rows first emptied the subquery the
        lists were chosen by and every list survived.
        '''
        self.make_list('One')
        self.make_list('Two')

        self.reset()

        self.assertEqual(FacilityList.objects.count(), 0)
        self.assertEqual(FacilityListItem.objects.count(), 0)
        self.assertEqual(
            Source.objects.filter(source_type=Source.LIST).count(), 0
        )

    def test_it_reports_what_it_deleted(self):
        self.make_list('One', rows=3)

        output = self.reset()

        self.assertIn('Deleted 1 list(s) and 3 row(s)', output)

    def test_it_deletes_a_list_whose_source_is_already_gone(self):
        '''
        An earlier half-finished delete leaves lists with no source. They
        are the ones most in the way of a clean re-seed, and a command that
        looked for lists through their sources could not see them at all.
        '''
        orphan = self.make_list('Orphaned')
        FacilityListItem.objects.filter(source__facility_list=orphan).delete()
        Source.objects.filter(facility_list=orphan).delete()

        self.reset()

        self.assertEqual(FacilityList.objects.count(), 0)

    def test_it_can_be_run_twice(self):
        self.make_list('One')

        self.reset()
        output = self.reset()

        self.assertIn('No lists to delete', output)

    def test_a_contributor_filter_leaves_everyone_else_alone(self):
        mine = self.make_list('Mine')
        theirs = self.make_list('Theirs', contributor=self.other)

        self.reset(contributor_email='contributor@example.com')

        remaining = list(FacilityList.objects.all())
        self.assertEqual(remaining, [theirs])
        self.assertFalse(
            FacilityList.objects.filter(pk=mine.pk).exists()
        )

    def test_it_leaves_the_accounts_in_place(self):
        '''
        Deleting the contributor would take the sign-in with it, and the
        next seeder run refuses without one.
        '''
        self.make_list('One')

        self.reset()

        self.assertTrue(User.objects.filter(pk=self.user.pk).exists())
        self.assertTrue(
            Contributor.objects.filter(pk=self.contributor.pk).exists()
        )

    def test_an_unknown_contributor_is_an_error(self):
        with self.assertRaises(CommandError):
            self.reset(contributor_email='nobody@example.com')

    def test_nothing_is_deleted_without_confirmation(self):
        self.make_list('One')

        with patch('builtins.input', return_value='no'):
            call_command('reset_demo_lists', stdout=StringIO())

        self.assertEqual(FacilityList.objects.count(), 1)

    def test_typing_delete_confirms_it(self):
        self.make_list('One')

        with patch('builtins.input', return_value='delete'):
            call_command('reset_demo_lists', stdout=StringIO())

        self.assertEqual(FacilityList.objects.count(), 0)


class ResetDemoListsEnvironmentTest(TestCase):
    @override_settings(ENVIRONMENT='Production')
    def test_it_refuses_outside_a_local_database(self):
        with self.assertRaises(CommandError):
            call_command('reset_demo_lists', noinput=True, stdout=StringIO())
