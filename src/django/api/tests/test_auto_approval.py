from unittest.mock import Mock

from django.test import TestCase
from waffle.testutils import override_switch

from api.list_automation.auto_approval import (
    SWITCH,
    AutoApprovalError,
    auto_approve,
    is_enabled,
)
from api.list_automation.moderation import ModerationError, add_tag, remove_tag
from api.models import FacilityList, FacilityListItem

from .test_list_moderation import GuidedModerationTestBase


class AutoApprovalMixin:
    def approve(self, **kwargs):
        '''
        Auto-approve this list as a finished hand-off covering every row of
        it would, which is the only way the view ever calls it.
        '''
        kwargs.setdefault(
            'checked_rows',
            FacilityListItem.objects.filter(source=self.source).count(),
        )
        return auto_approve(self.facility_list, self.source, **kwargs)


class AutoApprovalTest(AutoApprovalMixin, GuidedModerationTestBase, TestCase):
    '''
    Approving a list with no moderator: the rows with no critical error go
    out, the flagged ones wait for their contributor.
    '''

    def test_the_switch_is_off_by_default(self):
        # A large change in who decides what goes on OS Hub ships off.
        self.assertFalse(is_enabled())

    @override_switch(SWITCH, active=True)
    def test_the_switch_turns_it_on(self):
        self.assertTrue(is_enabled())

    def test_it_loads_the_clean_rows_and_holds_the_flagged_ones(self):
        flagged = self.item(0)
        self.tag(flagged, self.po_box, field='address')
        clean = self.item(1)

        report = self.approve()

        self.assertEqual(report.pending_rows, 1)
        self.assertEqual(report.approved_rows, 1)
        flagged.refresh_from_db()
        clean.refresh_from_db()
        self.assertEqual(flagged.status, FacilityListItem.ITEM_PENDING)
        self.assertEqual(clean.status, FacilityListItem.PARSED)

    def test_it_approves_the_list(self):
        self.item(0)

        self.approve()

        self.facility_list.refresh_from_db()
        self.assertEqual(self.facility_list.status, FacilityList.APPROVED)

    def test_it_does_not_name_anyone_as_having_decided(self):
        # Nobody did. An empty status_change_by is what lets a report count
        # the lists that went out without a person.
        self.item(0)

        self.approve()

        self.facility_list.refresh_from_db()
        self.assertIsNone(self.facility_list.status_change_by)
        self.assertIn(
            'Approved automatically',
            self.facility_list.status_change_reason,
        )

    def test_a_flagged_row_is_held_rather_than_removed(self):
        # Removing it would be a judgement nobody made.
        flagged = self.item(0)
        self.tag(flagged, self.po_box, field='address')

        self.approve()

        flagged.refresh_from_db()
        self.assertNotEqual(flagged.status, FacilityListItem.ITEM_REMOVED)
        self.assertEqual(flagged.status, FacilityListItem.ITEM_PENDING)

    def test_a_list_with_an_unjudged_row_needs_a_moderator(self):
        # The answer to "we do not know" is a person, not a default.
        unchecked = self.item(0)
        unchecked.automated_check_incomplete = True
        unchecked.save()

        with self.assertRaises(AutoApprovalError):
            self.approve()

        self.facility_list.refresh_from_db()
        self.assertEqual(self.facility_list.status, FacilityList.PENDING)

    def test_a_list_already_decided_is_refused(self):
        self.item(0)
        self.facility_list.status = FacilityList.REJECTED
        self.facility_list.save()

        with self.assertRaises(AutoApprovalError):
            self.approve()

    def test_it_hands_the_list_on_after_the_transaction_commits(self):
        # A worker started while the pending rows were uncommitted would
        # geocode rows that are not meant to go out.
        self.item(0)
        submit = Mock()

        with self.captureOnCommitCallbacks(execute=True):
            self.approve(submit=submit)

        submit.assert_called_once_with(self.facility_list)

    def test_it_retires_the_list_this_one_replaces(self):
        # Otherwise both lists' matches show at once, which is what
        # replacement exists to prevent.
        older = FacilityList.objects.create(
            header='country,name,address',
            file_name='older.csv',
            name='Older List',
            status=FacilityList.APPROVED,
        )
        from api.models import Source
        older_source = Source.objects.create(
            facility_list=older,
            source_type=Source.LIST,
            is_active=True,
            is_public=True,
            contributor=self.contributor,
        )
        self.facility_list.replaces = older
        self.facility_list.save()
        self.item(0)

        self.approve()

        older_source.refresh_from_db()
        self.assertFalse(older_source.is_active)


class UncheckedListTest(AutoApprovalMixin, GuidedModerationTestBase, TestCase):
    '''
    A list the checks never ran on must not be mistaken for a clean one.
    '''

    def test_a_list_no_run_covered_is_refused(self):
        # Every row reads as checked and clean, because
        # automated_check_incomplete is false by default. Only the count of
        # rows the run judged tells the two apart.
        self.item(0)
        self.item(1)

        with self.assertRaises(AutoApprovalError) as caught:
            self.approve(checked_rows=0)

        self.assertIn('covered 0', str(caught.exception))
        self.facility_list.refresh_from_db()
        self.assertEqual(self.facility_list.status, FacilityList.PENDING)

    def test_a_run_covering_only_part_of_the_list_is_refused(self):
        self.item(0)
        self.item(1)

        with self.assertRaises(AutoApprovalError):
            self.approve(checked_rows=1)


class PendingRowOverrideTest(
    AutoApprovalMixin, GuidedModerationTestBase, TestCase
):
    '''
    After an automatic approval the pending rows are still the live part of
    the list: a moderator can act on those, and only those.
    '''

    def setUp(self):
        super().setUp()
        self.pending = self.item(0)
        self.tag(self.pending, self.po_box, field='address')
        self.loaded = self.item(1)
        self.approve()
        self.pending.refresh_from_db()
        self.loaded.refresh_from_db()

    def test_clearing_the_last_critical_tag_releases_the_row(self):
        # Step 5: the moderator agrees with the contributor and deletes the
        # tag. Deleting it is what approves the row, so the row has to come
        # out of ITEM_PENDING here - nothing else will ever move it. The
        # override it writes stops any later hand-off being accepted, so a
        # row left pending here would be stuck for good.
        result = remove_tag(
            self.source,
            [self.pending.pk],
            'address_po_box',
            self.moderator,
        )

        self.assertEqual(result.changed, [self.pending.pk])
        self.assertEqual(result.released, [self.pending.pk])
        self.pending.refresh_from_db()
        self.assertEqual(self.pending.status, FacilityListItem.PARSED)

    def test_a_row_keeping_another_critical_tag_stays_held(self):
        self.tag(self.pending, self.missing_name, field='name')

        result = remove_tag(
            self.source,
            [self.pending.pk],
            'address_po_box',
            self.moderator,
        )

        self.assertEqual(result.released, [])
        self.pending.refresh_from_db()
        self.assertEqual(self.pending.status, FacilityListItem.ITEM_PENDING)

    def test_a_row_that_has_gone_out_can_no_longer_be_tagged(self):
        # It is on OS Hub; a tag put on it now would move nothing.
        with self.assertRaises(ModerationError):
            add_tag(
                self.source,
                [self.loaded.pk],
                'missing_name',
                self.moderator,
            )

    def test_a_finished_list_refuses_every_override(self):
        # Releasing the last pending row finishes the list: there is now
        # nothing waiting, so it closes.
        remove_tag(
            self.source,
            [self.pending.pk],
            'address_po_box',
            self.moderator,
        )

        with self.assertRaises(ModerationError):
            add_tag(
                self.source,
                [self.pending.pk],
                'missing_name',
                self.moderator,
            )


class WithdrawnListTest(
    AutoApprovalMixin, GuidedModerationTestBase, TestCase
):
    '''
    A list that was refused or withdrawn keeps its pending rows shut.

    Neither the legacy reject endpoint nor contributor deactivation clears
    pending rows, so both can leave rows behind. Releasing one would put on
    OS Hub exactly the data that was refused.
    '''

    def setUp(self):
        super().setUp()
        self.pending = self.item(0)
        self.tag(self.pending, self.po_box, field='address')
        self.approve()
        self.pending.refresh_from_db()

    def test_a_rejected_list_is_closed_even_with_rows_waiting(self):
        self.facility_list.status = FacilityList.REJECTED
        self.facility_list.save()

        with self.assertRaises(ModerationError):
            remove_tag(
                self.source,
                [self.pending.pk],
                'address_po_box',
                self.moderator,
            )

    def test_a_deactivated_list_is_closed_even_with_rows_waiting(self):
        self.source.is_active = False
        self.source.save()

        with self.assertRaises(ModerationError):
            remove_tag(
                self.source,
                [self.pending.pk],
                'address_po_box',
                self.moderator,
            )
