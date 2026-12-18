import json
import tempfile
from pathlib import Path

from django.core.management import call_command
from django.core.management.base import CommandError
from django.urls import reverse
from rest_framework.test import APITestCase
from waffle.testutils import override_switch

from api.list_automation.auto_approval import SWITCH
from api.list_automation.moderation import remove_tag
from api.models import (
    FacilityList,
    FacilityListItem,
    FacilityListItemErrorTag,
    ListModerationOverride,
    User,
)
from api.views.facility.list_automation_handoff_view import (
    MAX_PAYLOAD_BYTES,
)

from .test_list_automation_ingest import payload, prow, ptag
from .test_list_moderation import GuidedModerationTestBase


class HandoffApiTest(APITestCase, GuidedModerationTestBase):
    '''
    The one door a finished automated-checks run comes in by.
    '''

    def setUp(self):
        super().setUp()
        self.superuser_email = 'superuser@example.com'
        self.superuser_password = 'superuser'
        self.superuser = User.objects.create_superuser(
            self.superuser_email, self.superuser_password
        )
        self.first = self.item(0, name='First Facility')
        self.second = self.item(1, name='Second Facility')
        self.url = reverse(
            'facility-list-list-automation-handoff',
            args=[self.facility_list.pk],
        )

    def login(self):
        self.client.login(
            email=self.superuser_email, password=self.superuser_password
        )

    def post(self, body):
        return self.client.post(self.url, body, format='json')

    def body(self, rows):
        return payload(rows, list_id=self.facility_list.pk)

    def test_an_anonymous_request_is_refused(self):
        self.assertEqual(self.post(self.body([])).status_code, 401)

    def test_a_non_superuser_is_refused(self):
        self.user.set_password('contributor')
        self.user.save()
        self.client.login(
            email='contributor@example.com', password='contributor'
        )

        self.assertEqual(self.post(self.body([])).status_code, 403)

    def test_a_run_tags_the_rows_it_judged(self):
        self.login()

        response = self.post(
            self.body([
                prow(2, [ptag('address_po_box')]),
                prow(3),
            ])
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['rows'], 2)
        self.assertEqual(response.json()['tags_created'], 1)
        self.first.refresh_from_db()
        self.assertTrue(self.first.is_flagged)
        self.second.refresh_from_db()
        self.assertFalse(self.second.is_flagged)

    def test_posting_again_re_runs_the_checks(self):
        # Step 3 of guided moderation: after a contributor submits, the
        # checks run again. A row they fixed must lose its tag rather than
        # keep a stale one.
        self.login()
        self.post(self.body([prow(2, [ptag('address_po_box')]), prow(3)]))

        response = self.post(self.body([prow(2), prow(3)]))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['tags_removed'], 1)
        self.first.refresh_from_db()
        self.assertFalse(self.first.is_flagged)

    def test_a_re_run_will_not_undo_a_moderator(self):
        self.login()
        self.post(self.body([prow(2, [ptag('address_po_box')]), prow(3)]))
        ListModerationOverride.objects.create(
            facility_list_item=self.first,
            error_tag=self.po_box,
            error_tag_code='address_po_box',
            field='address',
            was_critical=True,
            action=ListModerationOverride.Action.DELETED,
            moderator=self.moderator,
        )
        FacilityListItemErrorTag.objects.all().delete()

        response = self.post(self.body([
            prow(2, [ptag('address_po_box')]), prow(3),
        ]))

        # The hand-off is accepted - refusing it would strand every other
        # row on the list - but the tag the moderator took off stays off.
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['tags_a_moderator_had_deleted'], 1)
        self.first.refresh_from_db()
        self.assertFalse(self.first.is_flagged)

    def test_a_payload_that_does_not_line_up_is_refused_whole(self):
        # A mis-numbered run must not leave half a list tagged.
        self.login()

        response = self.post(self.body([prow(2, [ptag('address_po_box')])]))

        self.assertEqual(response.status_code, 400)
        self.assertEqual(FacilityListItemErrorTag.objects.count(), 0)

    def test_a_hand_off_for_another_list_is_refused(self):
        self.login()

        response = self.post(payload([prow(2), prow(3)], list_id=99999))

        self.assertEqual(response.status_code, 400)
        self.assertEqual(FacilityListItemErrorTag.objects.count(), 0)

    def test_a_decided_list_will_not_take_another_run(self):
        # A moderator who agrees with every automated tag writes no
        # override at all, so the "has a moderator started?" check does not
        # catch this. The list's flagged rows have already been removed, and
        # a row that newly gained a critical tag would stay in "to remove"
        # for good because nothing is left to remove it.
        self.login()
        self.post(self.body([prow(2, [ptag('address_po_box')]), prow(3)]))
        self.facility_list.status = FacilityList.APPROVED
        self.facility_list.save()

        response = self.post(self.body([prow(2), prow(3)]))

        self.assertEqual(response.status_code, 400)
        self.first.refresh_from_db()
        self.assertTrue(self.first.is_flagged)

    def test_a_tag_code_that_is_not_a_string_is_a_bad_request(self):
        # An unhashable code raises on the catalog lookup rather than
        # leaving as an IngestError, which would reach the pipeline as a
        # 500 it cannot act on.
        self.login()

        response = self.post(
            self.body([
                {'row': 2, 'status': 'unchanged', 'tags': [{'code': ['a']}]},
                prow(3),
            ])
        )

        self.assertEqual(response.status_code, 400)

    def test_an_unsortable_mix_of_skipped_codes_is_a_bad_request(self):
        # A string code and a numeric one both land in the same set of
        # skipped codes, which is then sorted for the report.
        self.login()

        response = self.post(
            self.body([
                {'row': 2, 'status': 'unchanged', 'tags': [{'code': 'nope'}]},
                {'row': 3, 'status': 'unchanged', 'tags': [{'code': 7}]},
            ])
        )

        self.assertEqual(response.status_code, 400)

    def test_a_tag_severity_that_is_not_a_string_is_a_bad_request(self):
        self.login()

        response = self.post(
            self.body([
                {
                    'row': 2,
                    'status': 'unchanged',
                    'tags': [{'code': 'address_po_box', 'severity': {}}],
                },
                prow(3),
            ])
        )

        self.assertEqual(response.status_code, 400)

    def test_an_oversized_hand_off_is_refused_with_a_reason(self):
        # Django reads the body into memory before the view runs, and its
        # own limit would reject it with a bare 400 carrying no reason.
        self.login()

        response = self.client.post(
            self.url,
            self.body([prow(2), prow(3)]),
            format='json',
            CONTENT_LENGTH=str(MAX_PAYLOAD_BYTES + 1),
        )

        self.assertEqual(response.status_code, 413)
        self.assertIn('over the', response.json()['detail'])

    def test_a_body_that_is_not_an_object_is_a_bad_request(self):
        self.login()

        response = self.client.post(self.url, [1, 2], format='json')

        self.assertEqual(response.status_code, 400)

    def test_a_malformed_payload_is_a_bad_request_not_a_crash(self):
        self.login()

        response = self.client.post(
            self.url, {'contract_version': 1}, format='json'
        )

        self.assertEqual(response.status_code, 400)

    def test_an_unknown_list_is_not_found(self):
        self.login()
        url = reverse(
            'facility-list-list-automation-handoff', args=[999999]
        )

        self.assertEqual(
            self.client.post(url, self.body([]), format='json').status_code,
            404,
        )

    def test_the_reply_names_what_it_could_not_use(self):
        # A code this OS Hub does not have is the sign the catalog and the
        # pipeline have drifted; dropping it silently is how that goes
        # unnoticed.
        self.login()

        response = self.post(
            self.body([
                prow(2, [ptag('no_such_code')]),
                prow(3),
            ])
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['skipped_codes'], ['no_such_code'])

    def test_a_row_without_a_verdict_is_reported_as_unchecked(self):
        self.login()

        response = self.post(
            self.body([prow(2, needs_review=True), prow(3)])
        )

        self.assertEqual(response.json()['rows_without_a_verdict'], 1)
        self.first.refresh_from_db()
        self.assertTrue(self.first.automated_check_incomplete)


class AutoApprovalThroughHandoffTest(APITestCase, GuidedModerationTestBase):
    '''
    The v2 path end to end: the checks finish, the clean rows load, the
    flagged ones wait, the contributor fixes them and the next run lets
    them go.
    '''

    def setUp(self):
        super().setUp()
        self.superuser_email = 'superuser@example.com'
        self.superuser_password = 'superuser'
        User.objects.create_superuser(
            self.superuser_email, self.superuser_password
        )
        self.first = self.item(0)
        self.second = self.item(1)
        self.url = reverse(
            'facility-list-list-automation-handoff',
            args=[self.facility_list.pk],
        )
        self.client.login(
            email=self.superuser_email, password=self.superuser_password
        )

    def post(self, rows):
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(
                self.url,
                payload(rows, list_id=self.facility_list.pk),
                format='json',
            )

    def test_the_switch_off_leaves_the_list_to_a_moderator(self):
        response = self.post([prow(2, [ptag('address_po_box')]), prow(3)])

        self.assertFalse(response.json()['auto_approval']['ran'])
        self.facility_list.refresh_from_db()
        self.assertEqual(self.facility_list.status, FacilityList.PENDING)

    @override_switch(SWITCH, active=True)
    def test_a_run_approves_the_list_without_a_moderator(self):
        response = self.post([prow(2, [ptag('address_po_box')]), prow(3)])

        auto = response.json()['auto_approval']
        self.assertTrue(auto['ran'])
        self.assertEqual(auto['pending_rows'], 1)
        self.assertEqual(auto['approved_rows'], 1)
        self.facility_list.refresh_from_db()
        # Decided, and not finished: one row went out and one is held, so
        # the list is in progress rather than approved.
        self.assertEqual(self.facility_list.status, FacilityList.IN_PROGRESS)
        self.first.refresh_from_db()
        self.assertEqual(self.first.status, FacilityListItem.ITEM_PENDING)

    @override_switch(SWITCH, active=True)
    def test_a_later_run_releases_a_row_the_contributor_fixed(self):
        # Step 4: the contributor fixes the pending row, the checks run
        # again, and the fixed row is approved. Under the first version of
        # the "already decided" guard this second run was refused and the
        # row could never be released.
        self.post([prow(2, [ptag('address_po_box')]), prow(3)])

        response = self.post([prow(2), prow(3)])

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['auto_approval']['rows_released'], 1)
        self.first.refresh_from_db()
        self.assertEqual(self.first.status, FacilityListItem.PARSED)

    @override_switch(SWITCH, active=True)
    def test_a_moderator_releasing_one_row_does_not_strand_the_others(self):
        # Both rows are held. A moderator looks at the first and disagrees,
        # deleting its tag, which writes an override. The contributor then
        # fixes the second and the checks run again.
        #
        # The override used to refuse that whole hand-off, so the second row
        # - which no moderator had touched - could never be released by the
        # path that exists to release it. It stayed held for good.
        self.post([
            prow(2, [ptag('address_po_box')]),
            prow(3, [ptag('address_po_box')]),
        ])
        with self.captureOnCommitCallbacks(execute=True):
            remove_tag(
                self.source,
                [self.first.pk],
                'address_po_box',
                self.moderator,
            )

        response = self.post([prow(2), prow(3)])

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['auto_approval']['rows_released'], 1)
        self.second.refresh_from_db()
        self.assertEqual(self.second.status, FacilityListItem.PARSED)

    @override_switch(SWITCH, active=True)
    def test_the_released_row_is_not_tagged_again_by_that_run(self):
        # The same run still carries the tag the moderator deleted. Putting
        # it back would hold the row they had just let go.
        self.post([
            prow(2, [ptag('address_po_box')]),
            prow(3, [ptag('address_po_box')]),
        ])
        with self.captureOnCommitCallbacks(execute=True):
            remove_tag(
                self.source,
                [self.first.pk],
                'address_po_box',
                self.moderator,
            )

        response = self.post([
            prow(2, [ptag('address_po_box')]),
            prow(3, [ptag('address_po_box')]),
        ])

        self.assertEqual(response.json()['tags_a_moderator_had_deleted'], 1)
        self.first.refresh_from_db()
        self.assertFalse(self.first.is_flagged)
        self.assertEqual(self.first.status, FacilityListItem.PARSED)

    @override_switch(SWITCH, active=True)
    def test_a_row_that_is_still_broken_keeps_waiting(self):
        self.post([prow(2, [ptag('address_po_box')]), prow(3)])

        response = self.post([prow(2, [ptag('address_po_box')]), prow(3)])

        self.assertEqual(response.json()['auto_approval']['rows_released'], 0)
        self.first.refresh_from_db()
        self.assertEqual(self.first.status, FacilityListItem.ITEM_PENDING)

    @override_switch(SWITCH, active=True)
    def test_a_list_with_an_unjudged_row_still_needs_a_moderator(self):
        response = self.post([prow(2, needs_review=True), prow(3)])

        auto = response.json()['auto_approval']
        self.assertFalse(auto['ran'])
        self.assertIn('no verdict', auto['reason'])
        self.facility_list.refresh_from_db()
        self.assertEqual(self.facility_list.status, FacilityList.PENDING)

    @override_switch(SWITCH, active=True)
    def test_a_finished_list_takes_no_further_run(self):
        # Every row went out, so there is nothing left waiting.
        self.post([prow(2), prow(3)])

        response = self.post([prow(2, [ptag('address_po_box')]), prow(3)])

        self.assertEqual(response.status_code, 400)

    def test_turning_the_switch_off_does_not_strand_the_waiting_rows(self):
        # The switch has to be a kill-switch. Accepting this run with it off
        # would rewrite the tags - clearing the one holding the row - while
        # the code that releases a row never runs, leaving it held for good
        # with nothing left that could let it go.
        with override_switch(SWITCH, active=True):
            self.post([prow(2, [ptag('address_po_box')]), prow(3)])

        response = self.post([prow(2), prow(3)])

        self.assertEqual(response.status_code, 409)
        self.assertIn('turned off', response.json()['detail'])
        self.first.refresh_from_db()
        self.assertEqual(self.first.status, FacilityListItem.ITEM_PENDING)
        self.assertTrue(self.first.is_flagged)

    @override_switch(SWITCH, active=True)
    def test_a_rejected_list_does_not_release_its_waiting_rows(self):
        # The contributor's data was refused. Releasing a row now would put
        # on OS Hub exactly what the rejection kept off it.
        self.post([prow(2, [ptag('address_po_box')]), prow(3)])
        self.facility_list.refresh_from_db()
        self.facility_list.status = FacilityList.REJECTED
        self.facility_list.save()

        response = self.post([prow(2), prow(3)])

        self.assertEqual(response.status_code, 400)
        self.first.refresh_from_db()
        self.assertEqual(self.first.status, FacilityListItem.ITEM_PENDING)

    @override_switch(SWITCH, active=True)
    def test_a_deactivated_list_does_not_release_its_waiting_rows(self):
        # Same for a list the contributor withdrew themselves.
        self.post([prow(2, [ptag('address_po_box')]), prow(3)])
        self.source.refresh_from_db()
        self.source.is_active = False
        self.source.save()

        response = self.post([prow(2), prow(3)])

        self.assertEqual(response.status_code, 400)
        self.first.refresh_from_db()
        self.assertEqual(self.first.status, FacilityListItem.ITEM_PENDING)


class IngestHandoffCommandTest(GuidedModerationTestBase):
    def setUp(self):
        super().setUp()
        self.first = self.item(0)
        self.second = self.item(1)

    def write(self, body):
        handle = tempfile.NamedTemporaryFile(
            mode='w', suffix='.json', delete=False, encoding='utf-8'
        )
        json.dump(body, handle)
        handle.close()
        self.addCleanup(Path(handle.name).unlink)
        return handle.name

    def test_it_applies_a_hand_off_from_a_file(self):
        path = self.write(
            payload(
                [prow(2, [ptag('address_po_box')]), prow(3)],
                list_id=self.facility_list.pk,
            )
        )

        call_command('ingest_list_handoff', self.facility_list.pk, path)

        self.first.refresh_from_db()
        self.assertTrue(self.first.is_flagged)

    def test_an_unknown_list_is_an_error(self):
        path = self.write(payload([], list_id=1))

        with self.assertRaises(CommandError):
            call_command('ingest_list_handoff', 999999, path)

    def test_a_refused_hand_off_is_an_error_not_a_traceback(self):
        path = self.write(
            payload([prow(2)], list_id=self.facility_list.pk)
        )

        with self.assertRaises(CommandError):
            call_command('ingest_list_handoff', self.facility_list.pk, path)

    def test_a_file_that_is_not_json_is_an_error(self):
        handle = tempfile.NamedTemporaryFile(
            mode='w', suffix='.json', delete=False, encoding='utf-8'
        )
        handle.write('not json at all')
        handle.close()
        self.addCleanup(Path(handle.name).unlink)

        with self.assertRaises(CommandError):
            call_command(
                'ingest_list_handoff', self.facility_list.pk, handle.name
            )

    def test_a_missing_file_is_an_error(self):
        with self.assertRaises(CommandError):
            call_command(
                'ingest_list_handoff',
                self.facility_list.pk,
                '/nowhere/handoff.json',
            )
