from api.constants import ProcessingAction
from api.list_automation.pending import (
    pending_queryset,
    reconcile,
)
from api.models import FacilityListItem

from .test_list_moderation import GuidedModerationTestBase


class ReconcilePendingTest(GuidedModerationTestBase):
    '''
    Pending is the absence of a verdict, not a verdict: a row is pending
    while a critical error is on it, and stops being pending when there is
    none.
    '''

    def rows(self):
        return list(
            FacilityListItem.objects
            .filter(source=self.source)
            .prefetch_related('error_tags__error_tag')
            .order_by('row_index')
        )

    def test_a_flagged_row_becomes_pending(self):
        flagged = self.item(0)
        self.tag(flagged, self.po_box, field='address')

        report = reconcile(self.rows())

        self.assertEqual(report.made_pending, [flagged.pk])
        flagged.refresh_from_db()
        self.assertEqual(flagged.status, FacilityListItem.ITEM_PENDING)

    def test_a_clean_row_is_left_to_be_loaded(self):
        # Status PARSED is what geocoding picks rows up by, so leaving it
        # alone is what sends the row on.
        clean = self.item(0)

        report = reconcile(self.rows())

        self.assertEqual(report.made_pending, [])
        self.assertEqual(report.unchanged, 1)
        clean.refresh_from_db()
        self.assertEqual(clean.status, FacilityListItem.PARSED)

    def test_a_row_whose_checks_did_not_finish_is_held(self):
        # No verdict is not the same as a clean verdict, and treating it as
        # one is how an error nobody looked at reaches the site.
        unchecked = self.item(0)
        unchecked.automated_check_incomplete = True
        unchecked.save()

        reconcile(self.rows())

        unchecked.refresh_from_db()
        self.assertEqual(unchecked.status, FacilityListItem.ITEM_PENDING)

    def test_a_fixed_row_is_released(self):
        fixed = self.item(0)
        tag = self.tag(fixed, self.po_box, field='address')
        reconcile(self.rows())
        tag.delete()

        report = reconcile(self.rows())

        self.assertEqual(report.released, [fixed.pk])
        fixed.refresh_from_db()
        self.assertEqual(fixed.status, FacilityListItem.PARSED)

    def test_a_row_still_carrying_an_error_stays_pending(self):
        held = self.item(0)
        self.tag(held, self.po_box, field='address')
        self.tag(held, self.missing_name, field='name')
        reconcile(self.rows())

        report = reconcile(self.rows())

        self.assertEqual(report.made_pending, [])
        self.assertEqual(report.released, [])
        held.refresh_from_db()
        self.assertEqual(held.status, FacilityListItem.ITEM_PENDING)

    def test_a_note_holds_a_row_back_until_someone_has_read_it(self):
        # Nobody reviews a list approved without a moderator, so a note on
        # a row is a note nobody has read. The row waits.
        row = self.item(0)
        self.tag(row, self.spelling, field='name')

        reconcile(self.rows())

        row.refresh_from_db()
        self.assertEqual(row.status, FacilityListItem.ITEM_PENDING)

    def test_clearing_the_note_lets_the_row_go(self):
        row = self.item(0)
        note = self.tag(row, self.spelling, field='name')
        reconcile(self.rows())
        note.delete()

        reconcile(self.rows())

        row.refresh_from_db()
        self.assertEqual(row.status, FacilityListItem.PARSED)

    def test_a_removed_row_is_not_resurrected(self):
        # A moderator took this row out; that is final.
        removed = self.item(0)
        self.tag(removed, self.po_box, field='address')
        removed.status = FacilityListItem.ITEM_REMOVED
        removed.save()

        reconcile(self.rows())

        removed.refresh_from_db()
        self.assertEqual(removed.status, FacilityListItem.ITEM_REMOVED)

    def test_a_failed_row_keeps_the_status_that_says_why(self):
        failed = self.item(0)
        self.tag(failed, self.po_box, field='address')
        failed.status = FacilityListItem.ERROR_PARSING
        failed.save()

        reconcile(self.rows())

        failed.refresh_from_db()
        self.assertEqual(failed.status, FacilityListItem.ERROR_PARSING)

    def test_a_row_already_on_os_hub_is_not_taken_back(self):
        # Making it pending would claim it is waiting for a fix when it is
        # already published. That is a moderator's problem, not something to
        # resolve by quietly withdrawing the row.
        loaded = self.item(0)
        self.tag(loaded, self.po_box, field='address')
        loaded.status = FacilityListItem.MATCHED
        loaded.save()

        reconcile(self.rows())

        loaded.refresh_from_db()
        self.assertEqual(loaded.status, FacilityListItem.MATCHED)

    def test_it_writes_down_why_a_row_is_waiting(self):
        held = self.item(0)
        self.tag(held, self.po_box, field='address')

        reconcile(self.rows())

        held.refresh_from_db()
        last = held.processing_results[-1]
        self.assertEqual(last['action'], ProcessingAction.ITEM_PENDING)
        self.assertIn('address_po_box', last['reason'])

    def test_it_writes_down_when_a_row_was_let_go(self):
        held = self.item(0)
        tag = self.tag(held, self.po_box, field='address')
        reconcile(self.rows())
        tag.delete()

        reconcile(self.rows())

        held.refresh_from_db()
        last = held.processing_results[-1]
        self.assertEqual(last['action'], ProcessingAction.ITEM_RELEASED)

    def test_it_says_a_moderator_flagged_the_row_when_one_did(self):
        held = self.item(0)
        self.tag(held, self.po_box, field='address')

        reconcile(self.rows(), moderator=self.moderator)

        held.refresh_from_db()
        self.assertIn('A moderator', held.processing_results[-1]['reason'])

    def test_it_says_so_when_there_was_no_verdict(self):
        unchecked = self.item(0)
        unchecked.automated_check_incomplete = True
        unchecked.save()

        reconcile(self.rows())

        unchecked.refresh_from_db()
        self.assertIn(
            'did not finish', unchecked.processing_results[-1]['reason']
        )

    def test_a_list_can_hold_both_approved_and_pending_rows(self):
        # The thing v2 needs to be true before it can go live.
        held = self.item(0)
        self.tag(held, self.po_box, field='address')
        passing = self.item(1)

        reconcile(self.rows())

        held.refresh_from_db()
        passing.refresh_from_db()
        self.assertEqual(held.status, FacilityListItem.ITEM_PENDING)
        self.assertEqual(passing.status, FacilityListItem.PARSED)
        self.assertEqual(
            list(pending_queryset(self.source).values_list('pk', flat=True)),
            [held.pk],
        )

    def test_reconciling_twice_changes_nothing_the_second_time(self):
        held = self.item(0)
        self.tag(held, self.po_box, field='address')
        self.item(1)
        reconcile(self.rows())

        report = reconcile(self.rows())

        self.assertEqual(report.made_pending, [])
        self.assertEqual(report.released, [])
        self.assertEqual(report.unchanged, 2)
