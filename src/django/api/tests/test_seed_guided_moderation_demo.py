from io import StringIO

from allauth.account.models import EmailAddress
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from waffle.models import Switch
from waffle.testutils import override_switch

from api.list_automation.auto_approval import SWITCH
from api.list_automation.feature import SWITCH as FEATURE_SWITCH
from api.models import (
    FacilityList,
    FacilityListItem,
    FacilityListItemErrorTag,
    ListModerationOverride,
    ListRowReviewRequest,
    User,
)


class SeedGuidedModerationDemoTest(TestCase):
    '''
    The demo command exists to be run, so these tests run it. It goes through
    the real ingest rather than writing tags directly, which is the point of
    it: a demo that took a shortcut would not show the path that ships.
    '''

    def seed(self, **kwargs):
        out = StringIO()
        call_command('seed_guided_moderation_demo', stdout=out, **kwargs)
        return out.getvalue()

    def test_it_creates_a_list_with_rows_and_tags(self):
        output = self.seed()

        facility_list = FacilityList.objects.get()
        items = FacilityListItem.objects.filter(
            source__facility_list=facility_list
        )
        self.assertEqual(items.count(), 10)
        self.assertGreater(FacilityListItemErrorTag.objects.count(), 0)
        self.assertIn(str(facility_list.pk), output)

    def test_it_turns_the_feature_on_and_says_so(self):
        # Without this the command seeds a database that looks untouched:
        # every page it prints answers 404 and nothing in the output says
        # why. The plain demo needs it, not only --with-v2.
        self.assertFalse(Switch.objects.filter(
            name=FEATURE_SWITCH, active=True
        ).exists())

        output = self.seed()

        self.assertTrue(Switch.objects.get(name=FEATURE_SWITCH).active)
        self.assertIn(FEATURE_SWITCH, output)

    @override_switch(FEATURE_SWITCH, active=True)
    def test_it_can_be_run_when_the_feature_is_already_on(self):
        output = self.seed()

        self.assertTrue(Switch.objects.get(name=FEATURE_SWITCH).active)
        # Nothing was changed, so nothing is announced.
        self.assertNotIn(f'Turned the {FEATURE_SWITCH}', output)

    def test_every_tag_is_attributed_to_the_automated_checks(self):
        self.seed()

        sources = set(
            FacilityListItemErrorTag.objects.values_list('source', flat=True)
        )
        self.assertEqual(
            sources, {FacilityListItemErrorTag.Source.AUTOMATED}
        )
        # Seeding is not moderating, so the override log stays empty.
        self.assertEqual(ListModerationOverride.objects.count(), 0)

    def test_it_produces_both_sections(self):
        self.seed()

        items = list(
            FacilityListItem.objects
            .prefetch_related('error_tags__error_tag')
            .all()
        )
        flagged = [item for item in items if item.is_flagged]

        self.assertGreater(len(flagged), 0, 'nothing to remove')
        self.assertLess(len(flagged), len(items), 'nothing to approve')

    def test_a_row_the_checks_did_not_finish_is_marked(self):
        self.seed()

        self.assertEqual(
            FacilityListItem.objects.filter(
                automated_check_incomplete=True
            ).count(),
            1,
        )

    def test_the_tags_land_on_the_rows_they_describe(self):
        self.seed()

        po_box = FacilityListItemErrorTag.objects.get(
            error_tag__code='address_po_box'
        )
        self.assertIn('PO Box', po_box.facility_list_item.address)

        missing_name = FacilityListItemErrorTag.objects.get(
            error_tag__code='missing_name'
        )
        self.assertEqual(missing_name.facility_list_item.name, '')

    def test_it_can_be_run_twice(self):
        self.seed()
        self.seed(name='Second demo list')

        self.assertEqual(FacilityList.objects.count(), 2)
        # The contributor is reused rather than duplicated.
        self.assertEqual(
            FacilityListItem.objects.filter(
                source__contributor__name='Demo Contributor'
            ).count(),
            20,
        )

    def test_the_name_can_be_chosen(self):
        self.seed(name='A named demo list')

        self.assertEqual(
            FacilityList.objects.get().name, 'A named demo list'
        )

    def test_both_demo_accounts_can_be_signed_into(self):
        '''
        The whole point of the command is that a demo needs no further
        setup. An account with no usable password would send whoever is
        demoing back to `createsuperuser`, which is what this replaces.
        '''
        self.seed(password='demo-pass-12345')

        moderator = User.objects.get(email='demo-moderator@example.com')
        contributor = User.objects.get(email='demo-contributor@example.com')

        self.assertTrue(moderator.is_superuser)
        self.assertTrue(moderator.check_password('demo-pass-12345'))
        self.assertFalse(contributor.is_superuser)
        self.assertTrue(contributor.check_password('demo-pass-12345'))

    def test_rerunning_leaves_the_accounts_usable(self):
        self.seed(password='demo-pass-12345')
        self.seed(name='Second demo list', password='a-different-pass-9')

        moderator = User.objects.get(email='demo-moderator@example.com')
        self.assertTrue(moderator.check_password('a-different-pass-9'))
        self.assertTrue(moderator.is_superuser)

    def test_it_refuses_one_account_playing_both_parts(self):
        '''
        A superuser can read any contributor's list, so a single account
        would walk through the contributor pages without ever exercising
        the check that keeps one contributor out of another's list.
        '''
        with self.assertRaises(CommandError) as caught:
            self.seed(
                moderator_email='both@example.com',
                contributor_email='both@example.com',
            )

        self.assertIn('different', str(caught.exception))
        self.assertEqual(User.objects.count(), 0)

    def test_it_refuses_two_spellings_of_one_address(self):
        # `User.save` lowercases the address, so these are one account.
        # Comparing the options as typed would let this through and then
        # hand both roles to the same superuser.
        with self.assertRaises(CommandError) as caught:
            self.seed(
                moderator_email='Both@example.com',
                contributor_email='both@example.com',
            )

        self.assertIn('different', str(caught.exception))
        self.assertEqual(User.objects.count(), 0)

    def test_a_mixed_case_address_can_be_run_twice(self):
        # The second run looks the account up by the address as typed. If
        # that is not lowercased first it misses the row the first run
        # wrote and tries to insert it again.
        self.seed(contributor_email='Demo.Contributor@example.com')
        self.seed(
            name='Second demo list',
            contributor_email='Demo.Contributor@example.com',
        )

        self.assertEqual(
            User.objects.filter(
                email='demo.contributor@example.com'
            ).count(),
            1,
        )

    def test_it_refuses_an_existing_superuser_as_the_contributor(self):
        # Different addresses are not the separation the command is after:
        # a superuser reads any list, so the ownership checks the
        # contributor walkthrough is meant to exercise never run.
        User.objects.create_superuser('admin@example.com', 'whatever')

        with self.assertRaises(CommandError) as caught:
            self.seed(contributor_email='admin@example.com')

        self.assertIn('superuser', str(caught.exception))
        admin = User.objects.get(email='admin@example.com')
        self.assertTrue(admin.is_superuser)

    def test_a_reused_account_with_an_unverified_address_can_sign_in(self):
        # An account that registered through the UI and never confirmed is
        # refused by the login endpoint however good its password is, so
        # `check_password` alone would report a demo that is set up and
        # unusable.
        user = User.objects.create(email='demo-contributor@example.com')
        EmailAddress.objects.create(
            user=user,
            email=user.email,
            primary=True,
            verified=False,
        )

        self.seed(password='demo-pass-12345')

        user.refresh_from_db()
        self.assertTrue(user.did_register_and_confirm_email)

        response = self.client.post(
            '/user-login/',
            {'email': user.email, 'password': 'demo-pass-12345'},
        )
        self.assertEqual(response.status_code, 200)

    def test_a_long_name_does_not_overflow_the_second_list(self):
        limit = FacilityList._meta.get_field('name').max_length
        call_command(
            'seed_guided_moderation_demo',
            name='x' * limit,
            with_v2=True,
            stdout=StringIO(),
        )

        for facility_list in FacilityList.objects.all():
            self.assertLessEqual(len(facility_list.name), limit)

    def test_it_refuses_to_run_outside_a_local_database(self):
        '''
        It creates a superuser whose password is printed to the terminal.
        That is fine on a laptop and nowhere else.
        '''
        with self.settings(ENVIRONMENT='Production'):
            with self.assertRaises(CommandError) as caught:
                self.seed()

        self.assertIn('local database', str(caught.exception))
        self.assertEqual(User.objects.count(), 0)


class SeedDemoWithV2Test(TestCase):
    '''
    `--with-v2` seeds the state every v2 page needs to show anything: a list
    the automation approved with nobody looking, rows held back from it, and
    a contributor waiting on an answer.
    '''

    def seed(self, **kwargs):
        out = StringIO()
        call_command(
            'seed_guided_moderation_demo', with_v2=True, stdout=out, **kwargs
        )
        return out.getvalue()

    def test_it_seeds_a_list_the_automation_approved_on_its_own(self):
        self.seed()

        # In progress rather than approved: the demo list exists to hold
        # rows back, so some of it is always still waiting.
        approved = FacilityList.objects.get(
            status=FacilityList.IN_PROGRESS
        )
        # Nobody decided it. That empty field is what the report counts, so
        # a demo that filled it in would show nothing.
        self.assertIsNone(approved.status_change_by)
        self.assertIn('Approved automatically', approved.status_change_reason)

    def test_the_approved_list_holds_some_rows_and_releases_the_rest(self):
        self.seed()

        approved = FacilityList.objects.get(
            status=FacilityList.IN_PROGRESS
        )
        items = FacilityListItem.objects.filter(
            source__facility_list=approved
        )
        held = items.filter(status=FacilityListItem.ITEM_PENDING).count()
        released = items.filter(status=FacilityListItem.PARSED).count()

        self.assertGreater(held, 0, 'nothing held, so no held-rows page')
        self.assertGreater(released, 0, 'nothing released, so no contrast')

    def test_a_row_is_already_waiting_on_a_person(self):
        self.seed()

        request = ListRowReviewRequest.objects.get()
        self.assertEqual(request.outcome, '')
        self.assertEqual(
            request.facility_list_item.status, FacilityListItem.ITEM_PENDING
        )
        # Snapshotted when the request was raised, which is what makes a
        # successful challenge countable after the row is released.
        self.assertIn('address_po_box', request.disputed_codes)

    def test_it_turns_the_switch_on_and_says_so(self):
        output = self.seed()

        from waffle.models import Switch
        self.assertTrue(Switch.objects.get(name=SWITCH).active)
        self.assertIn(SWITCH, output)

    @override_switch(SWITCH, active=True)
    def test_it_can_be_run_when_the_switch_is_already_on(self):
        output = self.seed()

        self.assertEqual(
            FacilityList.objects.filter(
                status__in=FacilityList.PUBLISHED_STATUSES
            ).count(),
            1,
        )
        # This switch was already on, so it does not claim to have
        # changed it. The feature switch is a separate announcement.
        self.assertNotIn(f'Turned the {SWITCH}', output)

    @override_switch(SWITCH, active=True)
    def test_the_v1_list_is_still_left_for_a_moderator(self):
        '''
        The switch being on must not swallow the list the v1 demo is about.
        Only a list handed to `auto_approve` is decided; an ingest on its
        own still leaves the list pending.

        The switch is forced on for the whole run rather than left to the
        command to turn on partway through, which it does only after the
        v1 list has already been seeded: that ordering would make this pass
        whether or not an ingest decides a list on its own.
        '''
        self.seed()

        pending = FacilityList.objects.filter(status=FacilityList.PENDING)
        self.assertEqual(pending.count(), 1)
