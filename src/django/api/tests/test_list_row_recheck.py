'''
Asking for the rows with no verdict to be checked again.

The dangerous thing here is not the request, it is the result: a run that
covered three rows must change those three rows and leave every other row
exactly as it was. Half of these tests are about rows the run did not look
at.
'''

from django.db import transaction
from django.db.utils import IntegrityError

from api.list_automation.ingest import IngestError
from api.list_automation.recheck import (
    MAX_ATTEMPTS,
    RecheckError,
    apply_recheck,
    latest_recheck,
    mark_dispatched,
    open_recheck,
    record_failure,
    request_recheck,
    rows_without_a_verdict,
)
from api.models import (
    FacilityList,
    FacilityListItem,
    FacilityListItemErrorTag,
    ListRowRecheck,
)

from .test_list_automation_ingest import payload, prow, ptag
from .test_list_moderation import GuidedModerationTestBase


class RecheckTestBase(GuidedModerationTestBase):
    def setUp(self):
        super().setUp()
        # Three rows. The middle one came back without a verdict; the other
        # two were judged, and one of them carries a tag that must survive
        # a recheck it is not part of.
        self.judged = self.item(0, name='Judged')
        self.unfinished = self.item(1, name='Unfinished')
        self.tagged = self.item(2, name='Tagged')
        self.unfinished.automated_check_incomplete = True
        self.unfinished.save(update_fields=['automated_check_incomplete'])
        self.tag(self.tagged, self.po_box, field='address')

    def result(self, rows):
        return payload(rows, list_id=self.facility_list.pk)

    def row_number(self, item):
        # The pipeline numbers rows as a spreadsheet does; the header is
        # row 1, so row_index 0 is row 2.
        return item.row_index + 2


class RequestRecheckTest(RecheckTestBase):
    def test_it_covers_the_rows_with_no_verdict(self):
        recheck = request_recheck(self.source, self.moderator)

        self.assertEqual(recheck.row_indexes, [self.unfinished.row_index])
        self.assertEqual(recheck.status, ListRowRecheck.Status.PENDING)
        self.assertEqual(recheck.requested_by, self.moderator)

    def test_it_refuses_a_list_with_nothing_waiting_for_a_verdict(self):
        self.unfinished.automated_check_incomplete = False
        self.unfinished.save(update_fields=['automated_check_incomplete'])

        with self.assertRaises(RecheckError) as caught:
            request_recheck(self.source)

        self.assertIn('nothing to run again', str(caught.exception))

    def test_it_refuses_a_list_that_has_been_decided(self):
        self.facility_list.status = FacilityList.REJECTED
        self.facility_list.save(update_fields=['status'])

        with self.assertRaises(RecheckError) as caught:
            request_recheck(self.source)

        self.assertIn('rejected', str(caught.exception).lower())

    def test_asking_twice_is_the_same_request(self):
        first = request_recheck(self.source, self.moderator)
        second = request_recheck(self.source, self.moderator)

        self.assertEqual(first.pk, second.pk)
        self.assertEqual(ListRowRecheck.objects.count(), 1)

    def test_a_second_open_recheck_is_refused_by_the_database(self):
        '''
        Two requests arriving together both pass a check that only reads.
        The constraint is what stops them, so it is tested directly rather
        than through the helper that avoids it.
        '''
        request_recheck(self.source)

        # In its own atomic block: the constraint fires inside the
        # database, and without the savepoint the refusal would poison the
        # test's own transaction and take the teardown down with it.
        with self.assertRaises(IntegrityError), transaction.atomic():
            ListRowRecheck.objects.create(source=self.source, row_indexes=[1])

    def test_a_finished_list_can_be_asked_again(self):
        first = request_recheck(self.source)
        first.status = ListRowRecheck.Status.DONE
        first.save(update_fields=['status'])

        second = request_recheck(self.source)

        self.assertNotEqual(first.pk, second.pk)

    def test_a_releasing_list_covers_only_the_rows_still_waiting(self):
        '''
        The rows that have gone out are with the geocode and match worker,
        which writes each one back after it runs. A verdict written onto one
        here would be overwritten and the row would go up anyway.
        '''
        self.judged.automated_check_incomplete = True
        self.judged.status = FacilityListItem.PARSED
        self.judged.save()
        self.unfinished.status = FacilityListItem.ITEM_PENDING
        self.unfinished.save(update_fields=['status'])
        self.facility_list.status = FacilityList.APPROVED
        self.facility_list.save(update_fields=['status'])

        recheck = request_recheck(self.source)

        self.assertEqual(recheck.row_indexes, [self.unfinished.row_index])

    def test_rows_without_a_verdict_reads_the_same_set(self):
        rows = rows_without_a_verdict(self.source, self.facility_list)

        self.assertEqual([row.pk for row in rows], [self.unfinished.pk])


class RecheckStateTest(RecheckTestBase):
    def test_dispatch_is_recorded(self):
        recheck = mark_dispatched(request_recheck(self.source))

        self.assertEqual(recheck.status, ListRowRecheck.Status.DISPATCHED)
        self.assertEqual(recheck.attempts, 1)
        self.assertIsNotNone(recheck.dispatched_at)

    def test_a_failure_leaves_it_askable_again(self):
        recheck = record_failure(request_recheck(self.source), 'no capacity')

        self.assertEqual(recheck.status, ListRowRecheck.Status.PENDING)
        self.assertEqual(recheck.attempts, 1)
        self.assertEqual(recheck.last_error, 'no capacity')
        self.assertTrue(recheck.is_open)

    def test_it_gives_up_after_enough_failures(self):
        recheck = request_recheck(self.source)
        for _ in range(MAX_ATTEMPTS):
            record_failure(recheck, 'no capacity')

        self.assertEqual(recheck.status, ListRowRecheck.Status.FAILED)
        self.assertFalse(recheck.is_open)
        self.assertIsNotNone(recheck.completed_at)

    def test_a_list_can_be_asked_again_once_it_has_given_up(self):
        recheck = request_recheck(self.source)
        for _ in range(MAX_ATTEMPTS):
            record_failure(recheck, 'no capacity')

        self.assertNotEqual(request_recheck(self.source).pk, recheck.pk)

    def test_a_closed_recheck_takes_no_more_state_changes(self):
        recheck = request_recheck(self.source)
        recheck.status = ListRowRecheck.Status.DONE
        recheck.save(update_fields=['status'])

        with self.assertRaises(RecheckError):
            mark_dispatched(recheck)
        with self.assertRaises(RecheckError):
            record_failure(recheck, 'too late')

    def test_open_and_latest_see_different_things(self):
        recheck = request_recheck(self.source)
        recheck.status = ListRowRecheck.Status.DONE
        recheck.save(update_fields=['status'])

        self.assertIsNone(open_recheck(self.source))
        self.assertEqual(latest_recheck(self.source).pk, recheck.pk)


class ApplyRecheckTest(RecheckTestBase):
    def test_it_writes_the_verdict_onto_the_row(self):
        recheck = mark_dispatched(request_recheck(self.source))

        _, report = apply_recheck(recheck, self.result([
            prow(self.row_number(self.unfinished), [ptag('address_po_box')]),
        ]))

        self.unfinished.refresh_from_db()
        self.assertFalse(self.unfinished.automated_check_incomplete)
        self.assertEqual(report.tags_created, 1)
        self.assertTrue(
            FacilityListItemErrorTag.objects
            .filter(facility_list_item=self.unfinished).exists()
        )

    def test_it_leaves_the_tags_of_rows_it_did_not_cover(self):
        '''
        The worst thing this file could do. A full hand-off clears every
        automated tag and writes the payload's back; a recheck of one row
        clearing the whole list would silently un-flag the rest, which looks
        exactly like a clean list.
        '''
        recheck = mark_dispatched(request_recheck(self.source))

        apply_recheck(recheck, self.result([
            prow(self.row_number(self.unfinished)),
        ]))

        self.assertTrue(
            FacilityListItemErrorTag.objects
            .filter(facility_list_item=self.tagged).exists()
        )

    def test_it_leaves_the_unfinished_flag_of_rows_it_did_not_cover(self):
        later = self.item(3, name='Unfinished after the ask')
        recheck = mark_dispatched(request_recheck(self.source))
        # Marked after the request, so the run never looked at it.
        later.automated_check_incomplete = True
        later.save(update_fields=['automated_check_incomplete'])

        apply_recheck(recheck, self.result([
            prow(self.row_number(self.unfinished)),
        ]))

        later.refresh_from_db()
        self.assertTrue(later.automated_check_incomplete)

    def test_a_row_can_come_back_still_without_a_verdict(self):
        recheck = mark_dispatched(request_recheck(self.source))

        apply_recheck(recheck, self.result([
            prow(self.row_number(self.unfinished), needs_review=True),
        ]))

        self.unfinished.refresh_from_db()
        self.assertTrue(self.unfinished.automated_check_incomplete)

    def test_a_payload_covering_a_row_outside_the_run_is_refused(self):
        recheck = mark_dispatched(request_recheck(self.source))

        with self.assertRaises(IngestError) as caught:
            apply_recheck(recheck, self.result([
                prow(self.row_number(self.unfinished)),
                prow(self.row_number(self.tagged), [ptag('address_po_box')]),
            ]))

        self.assertIn('no matching list item', str(caught.exception))

    def test_a_payload_missing_a_row_of_the_run_is_refused(self):
        self.judged.automated_check_incomplete = True
        self.judged.save(update_fields=['automated_check_incomplete'])
        recheck = mark_dispatched(request_recheck(self.source))

        with self.assertRaises(IngestError) as caught:
            apply_recheck(recheck, self.result([
                prow(self.row_number(self.unfinished)),
            ]))

        self.assertIn('asked for', str(caught.exception))

    def test_nothing_is_written_when_the_payload_is_refused(self):
        recheck = mark_dispatched(request_recheck(self.source))

        with self.assertRaises(IngestError):
            apply_recheck(recheck, self.result([
                prow(self.row_number(self.unfinished)),
                prow(self.row_number(self.tagged)),
            ]))

        recheck.refresh_from_db()
        self.unfinished.refresh_from_db()
        self.assertTrue(recheck.is_open)
        self.assertTrue(self.unfinished.automated_check_incomplete)

    def test_a_result_delivered_twice_is_refused(self):
        recheck = mark_dispatched(request_recheck(self.source))
        body = self.result([prow(self.row_number(self.unfinished))])
        apply_recheck(recheck, body)

        with self.assertRaises(RecheckError):
            apply_recheck(recheck, body)

    def test_a_moderators_tag_survives_the_recheck(self):
        moderator_tag = self.tag(
            self.unfinished,
            self.missing_name,
            field='name',
            source=FacilityListItemErrorTag.Source.MODERATOR,
        )
        recheck = mark_dispatched(request_recheck(self.source))

        apply_recheck(recheck, self.result([
            prow(self.row_number(self.unfinished)),
        ]))

        self.assertTrue(
            FacilityListItemErrorTag.objects
            .filter(pk=moderator_tag.pk).exists()
        )
