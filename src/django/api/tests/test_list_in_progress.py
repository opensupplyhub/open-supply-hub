'''
The IN_PROGRESS list status: decided, and not finished with.

APPROVED was answering two questions at once - "was this list allowed
through?" and "is there anything left to do with it?" - and automatic
approval made the two come apart. A list can be approved with some rows
published and the rest held, or with every row held and nothing published
at all, and both read in the moderator's queue as a finished list.

What is tested here is the state and the one-way move out of it. Every
door a row can leave the hold by has to settle the list behind it, so each
of them gets a test: there is no way to read a status and tell which caller
forgot.
'''

from django.test import TestCase

from api.list_automation.list_state import (
    PublicationState,
    publication_state,
    settle_status,
    still_releasing,
)
from api.list_automation.moderation import remove_tag
from api.list_automation.pending import release_fixed_rows
from api.list_automation.row_decision import Decision, decide_unjudged_row
from api.models import (
    FacilityList,
    FacilityListItem,
    FacilityListItemErrorTag,
    ListErrorTag,
    User,
)

from .test_list_moderation import GuidedModerationTestBase


class InProgressTestBase(GuidedModerationTestBase):
    '''A list automatic approval decided, with one row held behind.'''

    def setUp(self):
        super().setUp()
        self.moderator = User.objects.create_superuser(
            'mod-in-progress@example.com', 'superuser'
        )
        self.live = self.item(0, name='Live')
        self.held = self.item(1, name='Held')
        self.hold(self.held)
        self.facility_list.status = FacilityList.IN_PROGRESS
        self.facility_list.save(update_fields=['status'])

    def hold(self, item):
        item.status = FacilityListItem.ITEM_PENDING
        item.save(update_fields=['status'])

    def flag(self, item, code='address_po_box'):
        entry = ListErrorTag.objects.get(code=code)
        FacilityListItemErrorTag.objects.create(
            facility_list_item=item,
            error_tag=entry,
            field='address',
            source=FacilityListItemErrorTag.Source.AUTOMATED,
        )
        return entry

    def status(self):
        self.facility_list.refresh_from_db()
        return self.facility_list.status


class InProgressStateTest(InProgressTestBase, TestCase):
    def test_an_in_progress_list_is_still_releasing(self):
        '''
        The release machinery turns on the status, so a part-done list that
        it did not recognise would hold its rows for good.
        '''
        self.assertTrue(still_releasing(self.facility_list, self.source))

    def test_an_in_progress_list_with_live_rows_is_partly_published(self):
        self.assertEqual(
            publication_state(self.facility_list, self.source),
            PublicationState.PARTIALLY_PUBLISHED,
        )

    def test_an_in_progress_list_with_no_live_rows_has_nothing_live(self):
        '''
        What a badly prepared upload looks like: every row flagged, nothing
        published. "Partially published" claimed some of it was live.
        '''
        self.hold(self.live)

        self.assertEqual(
            publication_state(self.facility_list, self.source),
            PublicationState.NOTHING_LIVE_YET,
        )

    def test_a_row_that_failed_parsing_does_not_count_as_live(self):
        '''
        A rejected row never went out either, so a list holding one row and
        failing on the other has nothing published.
        '''
        self.live.status = FacilityListItem.ERROR_PARSING
        self.live.save(update_fields=['status'])

        self.assertEqual(
            publication_state(self.facility_list, self.source),
            PublicationState.NOTHING_LIVE_YET,
        )

    def test_settling_moves_a_finished_list_to_approved(self):
        self.held.status = FacilityListItem.PARSED
        self.held.save(update_fields=['status'])

        self.assertTrue(settle_status(self.facility_list, self.source))
        self.assertEqual(self.status(), FacilityList.APPROVED)

    def test_settling_leaves_a_list_that_is_still_holding_a_row(self):
        self.assertFalse(settle_status(self.facility_list, self.source))
        self.assertEqual(self.status(), FacilityList.IN_PROGRESS)

    def test_settling_does_not_move_a_list_in_any_other_status(self):
        '''
        One-way, and only out of IN_PROGRESS. A rejected list that was left
        holding rows must not be approved by a row leaving the hold.
        '''
        for status in (
            FacilityList.PENDING,
            FacilityList.REJECTED,
            FacilityList.APPROVED,
        ):
            with self.subTest(status=status):
                self.facility_list.status = status
                self.facility_list.save(update_fields=['status'])
                self.held.status = FacilityListItem.PARSED
                self.held.save(update_fields=['status'])

                self.assertFalse(
                    settle_status(self.facility_list, self.source)
                )
                self.assertEqual(self.status(), status)


class SettlingThroughEveryDoorTest(InProgressTestBase, TestCase):
    '''
    Each way a row leaves the hold, seen from the list's own status.

    These are the paths that would silently leave a finished list labelled
    in progress, and each is a different module's job to call `settle_status`
    - which is exactly why none of them is trusted to.
    '''

    def test_a_recheck_releasing_the_last_row_finishes_the_list(self):
        release_fixed_rows(self.facility_list, self.source, submit=None)

        self.held.refresh_from_db()
        self.assertEqual(self.held.status, FacilityListItem.PARSED)
        self.assertEqual(self.status(), FacilityList.APPROVED)

    def test_a_recheck_leaves_a_list_still_holding_a_row(self):
        self.flag(self.held)

        release_fixed_rows(self.facility_list, self.source, submit=None)

        self.held.refresh_from_db()
        self.assertEqual(self.held.status, FacilityListItem.ITEM_PENDING)
        self.assertEqual(self.status(), FacilityList.IN_PROGRESS)

    def test_a_moderator_clearing_the_last_error_finishes_the_list(self):
        entry = self.flag(self.held)

        result = remove_tag(
            self.source, [self.held.pk], entry.code, self.moderator
        )

        self.assertEqual(result.released, [self.held.pk])
        self.assertEqual(self.status(), FacilityList.APPROVED)

    def test_a_moderator_judging_the_last_row_finishes_the_list(self):
        self.held.automated_check_incomplete = True
        self.held.save(update_fields=['automated_check_incomplete'])

        decide_unjudged_row(
            self.source,
            self.held.pk,
            Decision.JUDGED_CLEAN,
            moderator=self.moderator,
        )

        self.held.refresh_from_db()
        self.assertEqual(self.held.status, FacilityListItem.PARSED)
        self.assertEqual(self.status(), FacilityList.APPROVED)

    def test_a_moderator_removing_the_last_row_finishes_the_list(self):
        '''
        Removal is an exit from the hold too. The row never goes out, but
        nothing is waiting on the contributor any more.
        '''
        self.held.automated_check_incomplete = True
        self.held.save(update_fields=['automated_check_incomplete'])

        decide_unjudged_row(
            self.source,
            self.held.pk,
            Decision.REMOVED,
            moderator=self.moderator,
        )

        self.held.refresh_from_db()
        self.assertEqual(self.held.status, FacilityListItem.ITEM_REMOVED)
        self.assertEqual(self.status(), FacilityList.APPROVED)

    def test_judging_a_row_that_is_still_flagged_leaves_the_list(self):
        '''
        `JUDGED_CLEAN` is not "publish regardless": a row also carrying a
        critical error stays held on that error, so the list is unfinished.
        '''
        self.held.automated_check_incomplete = True
        self.held.save(update_fields=['automated_check_incomplete'])
        self.flag(self.held)

        decide_unjudged_row(
            self.source,
            self.held.pk,
            Decision.JUDGED_CLEAN,
            moderator=self.moderator,
        )

        self.held.refresh_from_db()
        self.assertEqual(self.held.status, FacilityListItem.ITEM_PENDING)
        self.assertEqual(self.status(), FacilityList.IN_PROGRESS)
