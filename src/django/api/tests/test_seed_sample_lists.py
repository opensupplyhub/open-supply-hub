from collections import Counter
from io import StringIO

from django.core.management import call_command
from django.db.models import Count
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from waffle.models import Switch

from api.list_automation.auto_approval import SWITCH as AUTO_APPROVE_SWITCH
from api.management.commands.check_list_locally import CODES
from api.management.commands.seed_sample_lists import (
    Command as SeedSampleListsCommand,
    DEFAULT_CONTRIBUTOR,
    LONG_ROWS,
    SAMPLES,
)
from api.models import (
    Contributor,
    FacilityList,
    FacilityListItem,
    FacilityListItemErrorTag,
    ListErrorTag,
    User,
)


@override_settings(ENVIRONMENT='Local')
class SeedSampleListsTest(TestCase):
    '''
    A queue of lists is what a moderator meets, and the shapes that matter
    are not all in one list. These tests assert on the shapes rather than
    on the row data, which is there to produce them.
    '''

    def setUp(self):
        self.user = User.objects.create(email=DEFAULT_CONTRIBUTOR)
        self.contributor = Contributor.objects.create(
            admin=self.user,
            name='Demo Contributor',
            contrib_type=Contributor.OTHER_CONTRIB_TYPE,
        )

    def seed(self, **kwargs):
        out = StringIO()
        call_command('seed_sample_lists', stdout=out, **kwargs)
        return out.getvalue()

    def lists(self, contributor=None):
        found = FacilityList.objects.all()
        if contributor is not None:
            found = found.filter(source__contributor=contributor)
        return list(found.order_by('pk'))

    def codes_on(self, facility_list):
        return sorted(set(
            FacilityListItemErrorTag.objects
            .filter(facility_list_item__source__facility_list=facility_list)
            .values_list('error_tag__code', flat=True)
        ))

    def rows_of(self, facility_list):
        return FacilityListItem.objects.filter(
            source__facility_list=facility_list
        )

    def test_it_creates_one_list_per_sample(self):
        self.seed()

        self.assertEqual(len(self.lists()), len(SAMPLES))

    def test_every_list_belongs_to_the_contributor(self):
        # Whether a list is waiting or already approved depends on the
        # flag, so that assertion lives with the run it describes. Who owns
        # it does not: the contributor pages check it on every request.
        self.seed()

        for facility_list in self.lists():
            self.assertEqual(
                facility_list.source.contributor, self.contributor
            )

    def test_one_list_has_nothing_to_remove(self):
        # The spec is explicit that Approve still has to be clicked when the
        # to-remove section is empty, so a list that produces that state has
        # to exist or the case cannot be demonstrated at all.
        self.seed()

        clean = [
            facility_list for facility_list in self.lists()
            if not self.codes_on(facility_list)
        ]
        self.assertEqual(len(clean), 1, 'exactly one list should be clean')
        self.assertGreater(self.rows_of(clean[0]).count(), 0)

    def test_one_list_carries_every_code_the_rules_can_find(self):
        self.seed()

        best = max(
            (self.codes_on(fl) for fl in self.lists()), key=len
        )
        self.assertEqual(sorted(CODES), best)

    def test_rows_carry_several_errors_where_a_real_list_would(self):
        # One error per row never shows a moderator a row whose findings
        # stack up, or that clearing one critical error leaves a row in the
        # to-remove section while it still carries another.
        self.seed()

        stacked = (
            FacilityListItem.objects
            .annotate(tags=Count('error_tags'))
            .filter(tags__gt=1)
        )
        self.assertGreaterEqual(stacked.count(), 3)
        self.assertGreaterEqual(
            stacked.filter(tags__gt=2).count(), 1,
            'at least one row should carry three findings',
        )

    def test_one_list_has_rows_the_checks_did_not_finish(self):
        self.seed()

        unfinished = [
            facility_list for facility_list in self.lists()
            if self.rows_of(facility_list).filter(
                automated_check_incomplete=True
            ).exists()
        ]
        self.assertEqual(len(unfinished), 1)
        self.assertEqual(
            self.rows_of(unfinished[0])
            .filter(automated_check_incomplete=True).count(),
            3,
        )

    def test_one_list_is_long_enough_to_scroll(self):
        self.seed()

        longest = max(self.rows_of(fl).count() for fl in self.lists())
        self.assertEqual(longest, LONG_ROWS)

    def test_the_long_list_spreads_its_problems_through_the_rows(self):
        # Bunched at the top, a long list demonstrates nothing about
        # sorting: a moderator would see every problem without scrolling.
        self.seed()

        longest = max(self.lists(), key=lambda fl: self.rows_of(fl).count())
        flagged = sorted(
            self.rows_of(longest)
            .filter(error_tags__isnull=False)
            .values_list('row_index', flat=True)
            .distinct()
        )
        self.assertGreater(len(flagged), 1)
        self.assertGreater(max(flagged), LONG_ROWS / 2)

    def test_a_repeated_name_is_found_across_rows_of_the_long_list(self):
        self.seed()

        longest = max(self.lists(), key=lambda fl: self.rows_of(fl).count())
        self.assertIn('repeated_names', self.codes_on(longest))

    def test_it_names_each_list_and_what_it_is_for(self):
        output = self.seed()

        for facility_list in self.lists():
            self.assertIn(facility_list.name, output)
            self.assertIn(
                f'/dashboard/guided-moderation/{facility_list.pk}', output
            )

    def test_a_prefix_tells_one_run_from_another(self):
        self.seed(prefix='Tuesday')

        for facility_list in self.lists():
            self.assertTrue(
                facility_list.name.startswith('Tuesday '),
                facility_list.name,
            )

    def test_it_can_be_run_twice(self):
        self.seed()
        self.seed(prefix='Again')

        self.assertEqual(len(self.lists()), len(SAMPLES) * 2)

    def test_the_tags_are_attributed_to_the_automated_checks(self):
        # A tag with a moderator on it would make the demo's overrides
        # meaningless: the page distinguishes the two.
        self.seed()

        applied = FacilityListItemErrorTag.objects.all()
        self.assertGreater(applied.count(), 0)
        self.assertFalse(applied.exclude(
            source=FacilityListItemErrorTag.Source.AUTOMATED
        ).exists())
        self.assertFalse(applied.filter(created_by__isnull=False).exists())

    def test_it_refuses_an_account_that_does_not_exist(self):
        with self.assertRaises(CommandError) as caught:
            self.seed(contributor_email='nobody@example.com')

        self.assertIn('seed_guided_moderation_demo', str(caught.exception))

    def test_it_gives_an_account_with_no_contributor_record_one(self):
        '''
        An account made with createsuperuser has no contributor, so asking
        this command for lists on your own login used to fail with an
        error whose fix was a shell snippet.
        '''
        user = User.objects.create(email='no-contributor@example.com')

        output = self.seed(contributor_email='no-contributor@example.com')

        contributor = Contributor.objects.get(admin=user)
        self.assertEqual(len(self.lists(contributor)), len(SAMPLES))
        self.assertIn('had no contributor record', output)

    def test_it_names_the_contributor_it_made_after_the_account(self):
        # Rather than something generic, so a database with several reads
        # as the accounts it was seeded for.
        User.objects.create(email='kim@example.com')

        self.seed(contributor_email='kim@example.com')

        self.assertEqual(
            Contributor.objects.get(admin__email='kim@example.com').name,
            'kim',
        )

    def test_it_leaves_a_contributor_record_that_is_already_there(self):
        user = User.objects.create(email='has-one@example.com')
        Contributor.objects.create(
            admin=user,
            name='Already Named',
            contrib_type=Contributor.OTHER_CONTRIB_TYPE,
        )

        output = self.seed(contributor_email='has-one@example.com')

        self.assertEqual(
            Contributor.objects.get(admin=user).name, 'Already Named'
        )
        self.assertNotIn('had no contributor record', output)

    def test_it_matches_an_address_whatever_case_it_is_given_in(self):
        # User.save lowercases the address, so an uppercase lookup would
        # miss an account that is there.
        self.seed(contributor_email=DEFAULT_CONTRIBUTOR.upper())

        self.assertEqual(len(self.lists()), len(SAMPLES))

    def test_it_refuses_a_code_the_catalog_has_retired(self):
        ListErrorTag.objects.filter(code='address_po_box').update(
            is_active=False
        )

        with self.assertRaises(CommandError) as caught:
            self.seed()

        self.assertIn('address_po_box', str(caught.exception))

    def test_nothing_is_left_behind_when_a_list_is_refused(self):
        # The whole run is one transaction: a half-seeded database is
        # worse than an empty one, because the failure is invisible
        # afterwards.
        ListErrorTag.objects.filter(code='address_po_box').update(
            is_active=False
        )

        with self.assertRaises(CommandError):
            self.seed()

        self.assertEqual(self.lists(), [])


class SeedSampleListsAutomaticallyTest(SeedSampleListsTest):
    '''
    The same five lists, handed to automatic approval the way the hand-off
    endpoint hands them. Subclassed so every check above still has to hold:
    the shapes are the point, and approving them must not quietly change
    what was seeded.
    '''

    def seed(self, **kwargs):
        kwargs.setdefault('auto_approve', True)
        return super().seed(**kwargs)

    def test_it_approves_the_lists_without_a_moderator(self):
        self.seed()

        approved = [
            fl for fl in self.lists()
            if fl.status in FacilityList.PUBLISHED_STATUSES
        ]
        self.assertEqual(len(approved), len(SAMPLES) - 1)
        for facility_list in approved:
            # No moderator decided these, and the report counts them by
            # exactly that.
            self.assertIsNone(facility_list.status_change_by)

    def test_the_unjudged_list_is_left_for_a_moderator(self):
        # The guard, seen from the outside: one list refusing while the
        # others go through is most of what there is to understand about
        # when a person is still needed.
        output = self.seed()

        waiting = [
            fl for fl in self.lists() if fl.status == FacilityList.PENDING
        ]
        self.assertEqual(len(waiting), 1)
        self.assertIn('did not finish', waiting[0].name)
        self.assertIn('left for a moderator', output)

    def test_a_refusal_does_not_stop_the_other_lists(self):
        # Reported, not raised. A list automatic approval will not take is
        # a normal outcome, not a failed run.
        self.seed()

        self.assertEqual(len(self.lists()), len(SAMPLES))

    def test_the_flagged_rows_are_held_and_the_rest_published(self):
        self.seed()

        approved = [
            fl for fl in self.lists()
            if fl.status in FacilityList.PUBLISHED_STATUSES
            and self.codes_on(fl)
        ]
        self.assertTrue(approved)
        for facility_list in approved:
            rows = self.rows_of(facility_list)
            self.assertTrue(
                rows.filter(status=FacilityListItem.ITEM_PENDING).exists(),
                facility_list.name,
            )
            self.assertTrue(
                rows.filter(status=FacilityListItem.PARSED).exists(),
                facility_list.name,
            )

    def test_a_list_with_nothing_wrong_holds_no_rows(self):
        self.seed()

        clean = [
            fl for fl in self.lists() if not self.codes_on(fl)
        ][0]
        self.assertEqual(clean.status, FacilityList.APPROVED)
        self.assertFalse(
            self.rows_of(clean)
            .filter(status=FacilityListItem.ITEM_PENDING)
            .exists()
        )

    def test_it_turns_the_auto_approval_switch_on_and_says_so(self):
        output = self.seed()

        self.assertTrue(Switch.objects.get(name=AUTO_APPROVE_SWITCH).active)
        self.assertIn(AUTO_APPROVE_SWITCH, output)


class SeedSampleListsLeavesThemWaitingTest(TestCase):
    @override_settings(ENVIRONMENT='Local')
    def test_without_the_flag_nothing_is_approved(self):
        user = User.objects.create(email=DEFAULT_CONTRIBUTOR)
        Contributor.objects.create(
            admin=user,
            name='Demo Contributor',
            contrib_type=Contributor.OTHER_CONTRIB_TYPE,
        )

        call_command('seed_sample_lists', stdout=StringIO())

        self.assertFalse(
            FacilityList.objects.exclude(
                status=FacilityList.PENDING
            ).exists()
        )
        self.assertFalse(
            Switch.objects.filter(
                name=AUTO_APPROVE_SWITCH, active=True
            ).exists()
        )


class SeedSampleListsEnvironmentTest(TestCase):
    @override_settings(ENVIRONMENT='Staging')
    def test_it_refuses_to_run_outside_a_local_database(self):
        with self.assertRaises(CommandError) as caught:
            call_command('seed_sample_lists', stdout=StringIO())

        self.assertIn('local database', str(caught.exception))


@override_settings(ENVIRONMENT='Local')
class ComparisonSampleTest(SeedSampleListsTest):
    '''
    The sample that exists to be opened two ways.

    Guided review and the plain list page show the same rows; the only
    difference is whether the automated checks' split is in front of the
    moderator. That comparison only works on a list a moderator has not
    decided yet, so this one must be left pending with a real mix on it.
    '''

    def test_the_comparison_sample_is_seeded(self):
        call_command('seed_sample_lists')

        names = [facility_list.name for facility_list in self.lists()]

        self.assertIn('Sample 6 - guided review against plain review', names)

    def test_without_auto_approval_every_sample_waits_for_a_moderator(self):
        '''
        The flag is the whole difference: no flag, no list is decided, so
        they all land in the moderation queue.
        '''
        call_command('seed_sample_lists')

        statuses = {
            facility_list.status for facility_list in self.lists()
        }

        self.assertEqual(statuses, {FacilityList.PENDING})

    def test_the_comparison_sample_has_rows_on_both_sides(self):
        call_command('seed_sample_lists')

        comparison = next(
            facility_list for facility_list in self.lists()
            if facility_list.name.startswith('Sample 6')
        )
        items = list(
            FacilityListItem.objects
            .filter(source=comparison.source)
            .prefetch_related('error_tags__error_tag')
        )
        flagged = [item for item in items if item.is_flagged]

        self.assertTrue(flagged, 'needs rows a moderator must decide on')
        self.assertTrue(
            len(flagged) < len(items),
            'needs rows that would have gone out on their own',
        )


class CompareModeTest(SeedSampleListsTest):
    '''
    --compare exists to answer one question: what does the automation
    change? It can only answer it if the two lists differ in nothing but
    their review, so these tests are mostly about what stays the same.
    '''

    def ordered_rows(self, facility_list):
        return list(self.rows_of(facility_list).order_by('row_index'))

    def test_it_seeds_exactly_two_lists(self):
        self.seed(compare=True)

        self.assertEqual(len(self.lists()), 2)

    def test_one_waits_for_a_moderator_and_one_is_approved(self):
        self.seed(compare=True)

        waiting, approved = self.lists()
        self.assertEqual(waiting.status, FacilityList.PENDING)
        # In progress rather than approved: the same rows that make the
        # comparison worth seeing leave some of them held.
        self.assertEqual(approved.status, FacilityList.IN_PROGRESS)

    def test_the_two_lists_hold_the_same_rows(self):
        '''
        The comparison is worthless if the content differs: a difference
        in what the pages show would be a difference in the lists.
        '''
        self.seed(compare=True)

        waiting, approved = self.lists()
        self.assertEqual(
            [
                (item.name, item.address, item.country_code)
                for item in self.ordered_rows(waiting)
            ],
            [
                (item.name, item.address, item.country_code)
                for item in self.ordered_rows(approved)
            ],
        )

    def test_the_two_lists_carry_the_same_tags(self):
        self.seed(compare=True)

        waiting, approved = self.lists()
        self.assertEqual(
            [sorted(t.error_tag.code for t in item.error_tags.all())
             for item in self.ordered_rows(waiting)],
            [sorted(t.error_tag.code for t in item.error_tags.all())
             for item in self.ordered_rows(approved)],
        )

    def test_the_approved_list_holds_its_flagged_rows_and_sends_the_rest(self):
        self.seed(compare=True)

        _, approved = self.lists()
        statuses = Counter(
            item.status for item in self.ordered_rows(approved)
        )
        self.assertGreater(statuses[FacilityListItem.ITEM_PENDING], 0)
        self.assertGreater(statuses[FacilityListItem.PARSED], 0)

    def test_the_waiting_list_holds_nothing_back(self):
        '''
        Nothing has been decided on it, so no row is waiting for anyone.
        Its flagged rows are a suggestion on a page, not a state.
        '''
        self.seed(compare=True)

        waiting, _ = self.lists()
        self.assertEqual(
            [item.status for item in self.ordered_rows(waiting)],
            [FacilityListItem.PARSED] * len(self.ordered_rows(waiting)),
        )

    def test_it_prints_all_three_reviews_with_their_urls(self):
        output = self.seed(compare=True)

        waiting, approved = self.lists()
        self.assertIn(f'/lists/{waiting.pk}', output)
        self.assertIn(f'/dashboard/guided-moderation/{waiting.pk}', output)
        self.assertIn(f'/dashboard/guided-moderation/{approved.pk}', output)
        self.assertIn(f'/lists/{approved.pk}/held-rows', output)

    def test_it_turns_the_auto_approval_switch_on(self):
        self.seed(compare=True)

        self.assertTrue(
            Switch.objects.get(name=AUTO_APPROVE_SWITCH).active
        )

    def test_the_prefix_still_applies(self):
        self.seed(compare=True, prefix='demo')

        for facility_list in self.lists():
            self.assertTrue(facility_list.name.startswith('demo '))

    def test_it_does_not_seed_the_whole_sample_set(self):
        '''
        --compare is the small, legible demo. Seeding the full set beside
        it would bury the pair it exists to show.
        '''
        output = self.seed(compare=True)

        self.assertNotIn('Sample 1', output)
        self.assertEqual(
            FacilityList.objects.filter(name__contains='Sample').count(), 0
        )

    def test_the_third_note_follows_what_happened_to_the_list(self):
        '''
        The heading says "no moderator at all". The note under it must not
        claim rows were published when the list is still waiting.
        '''
        command = SeedSampleListsCommand()
        approved = FacilityList(status=FacilityList.APPROVED)
        # The usual outcome with these rows: decided, and holding some.
        in_progress = FacilityList(status=FacilityList.IN_PROGRESS)
        waiting = FacilityList(status=FacilityList.PENDING)

        for decided in (approved, in_progress):
            with self.subTest(status=decided.status):
                self.assertIn(
                    'went out on their own',
                    command._third_note(
                        decided, 'approved automatically: 9 of 13'
                    ),
                )
        refused = command._third_note(waiting, 'left for a moderator: x')
        self.assertIn('Nothing was published', refused)
        self.assertNotIn('went out on their own', refused)
