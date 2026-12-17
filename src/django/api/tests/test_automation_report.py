from io import StringIO

from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from api.list_automation.auto_approval import auto_approve
from api.list_automation.moderation import add_tag, remove_tag
from api.list_automation.pending import reconcile
from api.list_automation.report import build_report
from api.list_automation.review_requests import (
    answer_keeping_the_row,
    raise_request,
)
from api.models import (
    FacilityList,
    FacilityListItem,
    ListErrorTag,
    User,
)

from .test_list_moderation import GuidedModerationTestBase


class ReportBase(GuidedModerationTestBase):
    def approve_without_a_moderator(self):
        auto_approve(
            self.facility_list,
            self.source,
            checked_rows=FacilityListItem.objects.filter(
                source=self.source
            ).count(),
        )
        self.facility_list.refresh_from_db()

    def code_row(self, report, code):
        for row in report.codes:
            if row.code == code:
                return row
        raise AssertionError(f'{code} not in the report')


class DecisionCountsTest(ReportBase, TestCase):
    def test_an_auto_approved_list_is_counted_as_automatic(self):
        # Nobody decided it, which is exactly what the empty
        # status_change_by records and what makes it countable.
        self.item(0)
        self.approve_without_a_moderator()

        report = build_report()

        self.assertEqual(report.decisions['approved_automatically'], 1)
        self.assertEqual(report.decisions['approved_by_a_moderator'], 0)

    def test_a_hand_edited_list_is_counted_as_neither(self):
        # The Django admin sets a status with no hook to fill in the
        # decider, as do several fixture commands. Counting on an empty
        # decider alone would report a hand-edited list as one the
        # automation decided - while the switch is off, that would be
        # reporting automation that is not running at all.
        self.item(0)
        self.facility_list.status = FacilityList.APPROVED
        self.facility_list.save()

        decisions = build_report().decisions

        self.assertEqual(decisions['approved_automatically'], 0)
        self.assertEqual(decisions['approved_by_a_moderator'], 0)
        self.assertEqual(decisions['approved_by_neither'], 1)

    def test_a_moderator_approved_list_is_counted_as_a_persons(self):
        self.item(0)
        self.facility_list.status = FacilityList.APPROVED
        self.facility_list.status_change_by = self.moderator
        self.facility_list.save()

        report = build_report()

        self.assertEqual(report.decisions['approved_by_a_moderator'], 1)
        self.assertEqual(report.decisions['approved_automatically'], 0)

    def test_an_undecided_list_is_counted_rather_than_left_out(self):
        self.item(0)

        report = build_report()

        self.assertEqual(report.decisions['lists_uploaded'], 1)
        self.assertEqual(report.decisions['still_undecided'], 1)

    def test_a_list_older_than_the_window_is_not_counted(self):
        self.item(0)
        FacilityList.objects.filter(pk=self.facility_list.pk).update(
            created_at=timezone.now() - timezone.timedelta(days=90)
        )

        report = build_report(window_days=30)

        self.assertEqual(report.decisions['lists_uploaded'], 0)

    def test_the_window_must_be_at_least_a_day(self):
        with self.assertRaises(ValueError):
            build_report(window_days=0)


class DisagreementTest(ReportBase, TestCase):
    def test_a_moderator_deleting_a_tag_counts_against_that_code(self):
        flagged = self.item(0)
        self.tag(flagged, self.po_box, field='address')

        remove_tag(
            self.source, [flagged.pk], 'address_po_box', self.moderator
        )

        row = self.code_row(build_report(), 'address_po_box')
        self.assertEqual(row.moderator_deleted, 1)
        self.assertEqual(row.moderator_added, 0)

    def test_a_moderator_adding_a_tag_counts_the_other_way(self):
        clean = self.item(0)

        add_tag(self.source, [clean.pk], 'missing_name', self.moderator)

        row = self.code_row(build_report(), 'missing_name')
        self.assertEqual(row.moderator_added, 1)

    def test_the_count_survives_the_tags_being_rewritten(self):
        # The override log is what makes this countable: current tags are
        # replaced every time the checks re-run.
        flagged = self.item(0)
        self.tag(flagged, self.po_box, field='address')
        remove_tag(
            self.source, [flagged.pk], 'address_po_box', self.moderator
        )
        flagged.error_tags.all().delete()

        row = self.code_row(build_report(), 'address_po_box')
        self.assertEqual(row.moderator_deleted, 1)
        self.assertEqual(row.applied_now, 0)

    def test_an_override_older_than_the_window_is_not_counted(self):
        from api.models import ListModerationOverride
        flagged = self.item(0)
        self.tag(flagged, self.po_box, field='address')
        remove_tag(
            self.source, [flagged.pk], 'address_po_box', self.moderator
        )
        ListModerationOverride.objects.all().update(
            created_at=timezone.now() - timezone.timedelta(days=90)
        )

        row = self.code_row(build_report(window_days=30), 'address_po_box')
        self.assertEqual(row.moderator_deleted, 0)

    def test_no_rate_is_published(self):
        # Nothing records how often a code was applied over time, so a
        # rate would have no denominator. The gap is named instead.
        report = build_report()

        self.assertTrue(
            any('denominator' in caveat for caveat in report.caveats)
        )


class ChallengeTest(ReportBase, TestCase):
    def setUp(self):
        super().setUp()
        self.held = self.item(0)
        self.tag(self.held, self.po_box, field='address')
        self.approve_without_a_moderator()
        self.held.refresh_from_db()

    def test_a_contributor_asking_counts_against_the_code(self):
        raise_request(self.held, self.user, 'It is a building name.')

        row = self.code_row(build_report(), 'address_po_box')
        self.assertEqual(row.challenged, 1)
        self.assertEqual(row.challenge_upheld, 0)

    def test_a_request_answered_by_releasing_counts_as_upheld(self):
        # The case the whole snapshot exists for. A request is answered by
        # the row being released, and a row is released once its last
        # critical tag is gone - so deriving the disputed codes from the
        # row afterwards would find nothing, and a contributor who was
        # right would be the one outcome that always counted zero.
        raise_request(self.held, self.user, 'It is a building name.')

        remove_tag(
            self.source, [self.held.pk], 'address_po_box', self.moderator
        )

        self.assertEqual(self.held.error_tags.count(), 0)
        row = self.code_row(build_report(), 'address_po_box')
        self.assertEqual(row.challenged, 1)
        self.assertEqual(row.challenge_upheld, 1)
        self.assertEqual(row.moderator_deleted, 1)

    def test_a_challenge_and_its_override_are_not_added_together(self):
        # One moderator disagreeing about one row, recorded by two
        # mechanisms. A total over both would report it as two.
        raise_request(self.held, self.user, 'It is a building name.')
        remove_tag(
            self.source, [self.held.pk], 'address_po_box', self.moderator
        )

        report = build_report()
        row = self.code_row(report, 'address_po_box')

        self.assertTrue(row.touched_by_a_human)
        self.assertTrue(
            any('must not be added together' in caveat
                for caveat in report.caveats)
        )

    def test_the_codes_are_recorded_when_the_contributor_asks(self):
        request, _ = raise_request(
            self.held, self.user, 'It is a building name.'
        )

        self.assertEqual(request.disputed_codes, ['address_po_box'])

    def test_a_contributor_fixing_the_row_still_counts_as_a_challenge(self):
        # Same erasure problem: fixing the row deletes the tag, so the
        # challenge would otherwise vanish along with it.
        raise_request(self.held, self.user, 'It is a building name.')
        self.held.error_tags.all().delete()
        reconcile(
            FacilityListItem.objects
            .filter(pk=self.held.pk)
            .prefetch_related('error_tags__error_tag')
        )

        row = self.code_row(build_report(), 'address_po_box')
        self.assertEqual(row.challenged, 1)

    def test_a_challenge_survives_its_code_being_purged(self):
        '''
        Purging a catalog entry is supported, and the override log already
        survives it by keeping its own copy of the code. The snapshot on a
        request is the same kind of evidence: dropping it would lose the
        challenges against a purged code while keeping the moderator
        deletions of it, and leave the halves of one disagreement in
        disagreement with each other.
        '''
        raise_request(self.held, self.user, 'It is a building name.')
        self.held.error_tags.all().delete()
        ListErrorTag.objects.filter(code='address_po_box').delete()

        row = self.code_row(build_report(), 'address_po_box')
        self.assertEqual(row.challenged, 1)
        self.assertEqual(row.label, '(no longer in the catalog)')

    def test_a_request_refused_counts_as_refused(self):
        raise_request(self.held, self.user, 'It is a building name.')
        answer_keeping_the_row(self.held, self.moderator, 'It is a PO box.')

        row = self.code_row(build_report(), 'address_po_box')
        self.assertEqual(row.challenged, 1)
        self.assertEqual(row.challenge_refused, 1)
        self.assertEqual(row.challenge_upheld, 0)

    def test_a_row_held_by_two_codes_counts_once_for_each(self):
        # Overcounting, named in the caveats: a request is about a row, and
        # picking one of its codes to blame would be a guess.
        self.tag(self.held, self.missing_name, field='name')
        raise_request(self.held, self.user, 'Both of these are wrong.')

        report = build_report()

        self.assertEqual(self.code_row(report, 'address_po_box').challenged, 1)
        self.assertEqual(self.code_row(report, 'missing_name').challenged, 1)
        self.assertTrue(
            any('counted against' in caveat for caveat in report.caveats)
        )


class WaitingTest(ReportBase, TestCase):
    def test_held_rows_and_waiting_requests_are_counted(self):
        held = self.item(0)
        self.tag(held, self.po_box, field='address')
        self.item(1)
        self.approve_without_a_moderator()
        held.refresh_from_db()
        raise_request(held, self.user, 'It is a building name.')

        waiting = build_report().waiting

        self.assertEqual(waiting['rows_held'], 1)
        self.assertEqual(waiting['lists_with_rows_held'], 1)
        self.assertEqual(waiting['requests_waiting'], 1)
        self.assertEqual(waiting['longest_request_wait_days'], 0)

    def test_nothing_waiting_reports_no_longest_wait(self):
        self.item(0)

        waiting = build_report().waiting

        self.assertEqual(waiting['requests_waiting'], 0)
        self.assertIsNone(waiting['longest_request_wait_days'])
        self.assertIsNone(waiting['longest_hold_days'])

    def test_a_row_held_with_nobody_asking_still_counts_as_a_wait(self):
        '''
        The common case, and the one this section exists to catch: nothing
        emails a contributor when a row is held, so most held rows have no
        request against them. Reporting only the request wait would print
        "nobody has been waiting" about a contributor who has been waiting
        and was never told they could ask.
        '''
        held = self.item(0)
        self.tag(held, self.po_box, field='address')
        self.approve_without_a_moderator()

        waiting = build_report().waiting

        self.assertEqual(waiting['rows_held'], 1)
        self.assertEqual(waiting['requests_waiting'], 0)
        self.assertIsNone(waiting['longest_request_wait_days'])
        self.assertIsNotNone(waiting['longest_hold_days'])

    def test_a_rejected_list_holds_its_rows_outside_the_backlog(self):
        '''
        Nothing releases a held row on a rejected list - publishing it is
        what the rejection was for. Counted as backlog it would ratchet
        the number upward with every rejected list, until "rows held" no
        longer told anyone what there is to work through.
        '''
        held = self.item(0)
        self.tag(held, self.po_box, field='address')
        self.approve_without_a_moderator()
        held.refresh_from_db()
        raise_request(held, self.user, 'It is a building name.')
        self.facility_list.status = FacilityList.REJECTED
        self.facility_list.save()

        waiting = build_report().waiting

        self.assertEqual(waiting['rows_held'], 0)
        self.assertEqual(waiting['lists_with_rows_held'], 0)
        self.assertEqual(waiting['rows_held_on_closed_lists'], 1)
        self.assertEqual(waiting['lists_closed_holding_rows'], 1)
        # And its open request stops climbing with it.
        self.assertEqual(waiting['requests_waiting'], 0)
        self.assertIsNone(waiting['longest_request_wait_days'])

    def test_a_deactivated_list_holds_its_rows_outside_the_backlog(self):
        held = self.item(0)
        self.tag(held, self.po_box, field='address')
        self.approve_without_a_moderator()
        self.source.is_active = False
        self.source.save()

        waiting = build_report().waiting

        self.assertEqual(waiting['rows_held'], 0)
        self.assertEqual(waiting['rows_held_on_closed_lists'], 1)

    def test_the_closed_backlog_is_named_in_the_caveats(self):
        self.assertTrue(
            any(
                'rows_held_on_closed_lists' in caveat
                for caveat in build_report().caveats
            )
        )

    def test_the_hold_measure_says_what_it_is_measured_from(self):
        self.assertTrue(
            any(
                'longest_hold_days' in caveat
                for caveat in build_report().caveats
            )
        )

    def test_a_request_on_a_released_row_is_not_still_waiting(self):
        held = self.item(0)
        self.tag(held, self.po_box, field='address')
        self.approve_without_a_moderator()
        held.refresh_from_db()
        raise_request(held, self.user, 'It is a building name.')

        remove_tag(
            self.source, [held.pk], 'address_po_box', self.moderator
        )

        self.assertEqual(build_report().waiting['requests_waiting'], 0)


class ReportApiTest(ReportBase, APITestCase):
    def setUp(self):
        super().setUp()
        self.superuser_email = 'report-super@example.com'
        self.superuser_password = 'report-super-pass'
        User.objects.create_superuser(
            self.superuser_email, self.superuser_password
        )
        self.url = reverse('list-automation-report')

    def login_moderator(self):
        self.client.login(
            email=self.superuser_email, password=self.superuser_password
        )

    def test_a_moderator_can_read_the_report(self):
        self.item(0)
        self.approve_without_a_moderator()
        self.login_moderator()

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body['decisions']['approved_automatically'], 1)
        self.assertIn('caveats', body)
        self.assertTrue(body['caveats'])

    def test_the_caveats_travel_with_the_numbers(self):
        # A number whose limits travel with it is useful; the same number
        # without them is how a decision gets made on evidence that does
        # not support it.
        self.login_moderator()

        body = self.client.get(self.url).json()

        self.assertGreaterEqual(len(body['caveats']), 4)

    def test_a_contributor_cannot_read_it(self):
        self.user.set_password('contributor-pass')
        self.user.save()
        self.client.login(
            email=self.user.email, password='contributor-pass'
        )

        response = self.client.get(self.url)

        self.assertIn(response.status_code, (403, 404))

    def test_a_window_that_is_not_a_number_is_refused(self):
        self.login_moderator()

        response = self.client.get(self.url, {'window_days': 'forever'})

        self.assertEqual(response.status_code, 400)

    def test_an_out_of_range_window_is_refused(self):
        self.login_moderator()

        self.assertEqual(
            self.client.get(self.url, {'window_days': 0}).status_code, 400
        )
        self.assertEqual(
            self.client.get(self.url, {'window_days': 5000}).status_code,
            400,
        )


class ReportCommandTest(ReportBase, TestCase):
    def test_the_command_prints_the_report(self):
        flagged = self.item(0)
        self.tag(flagged, self.po_box, field='address')
        remove_tag(
            self.source, [flagged.pk], 'address_po_box', self.moderator
        )
        out = StringIO()

        call_command('list_automation_report', stdout=out)

        printed = out.getvalue()
        self.assertIn('address_po_box', printed)
        self.assertIn('What this cannot tell you', printed)

    def test_the_command_can_print_json(self):
        import json
        self.item(0)
        out = StringIO()

        call_command('list_automation_report', '--json', stdout=out)

        body = json.loads(out.getvalue())
        self.assertIn('decisions', body)
        self.assertIn('caveats', body)
