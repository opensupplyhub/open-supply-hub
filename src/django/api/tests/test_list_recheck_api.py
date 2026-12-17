'''
The two doors a recheck goes out and comes back through.

The thing worth testing at this level is that they are two doors. A result
arriving at the hand-off door replaces every automated tag on the list; the
same body arriving at the recheck door replaces the tags of the rows that
recheck named and nothing else. A single door deciding between those at
runtime is the failure this split exists to prevent.
'''

import uuid

from django.urls import reverse
from rest_framework.test import APITestCase
from waffle.testutils import override_switch

from api.list_automation.auto_approval import (
    SWITCH as AUTO_APPROVAL_SWITCH,
)
from api.list_automation.feature import SWITCH as GUIDED_MODERATION_SWITCH
from api.models import (
    FacilityList,
    FacilityListItem,
    FacilityListItemErrorTag,
    ListRowRecheck,
    User,
)

from .test_list_automation_ingest import payload, prow, ptag
from .test_list_moderation import GuidedModerationTestBase


class RecheckApiTest(APITestCase, GuidedModerationTestBase):
    def setUp(self):
        super().setUp()
        self.superuser_email = 'superuser@example.com'
        self.superuser_password = 'superuser'
        self.superuser = User.objects.create_superuser(
            self.superuser_email, self.superuser_password
        )
        self.judged = self.item(0, name='Judged')
        self.unfinished = self.item(1, name='Unfinished')
        self.unfinished.automated_check_incomplete = True
        self.unfinished.save(update_fields=['automated_check_incomplete'])
        self.tag(self.judged, self.po_box, field='address')

        self.ask_url = reverse(
            'facility-list-request-row-recheck',
            args=[self.facility_list.pk],
        )

    def login(self):
        self.client.login(
            email=self.superuser_email, password=self.superuser_password
        )

    def result_url(self, token):
        return reverse(
            'facility-list-ingest-recheck-result',
            args=[self.facility_list.pk, token],
        )

    def ask(self):
        return self.client.post(self.ask_url, format='json')

    def row_number(self, item):
        return item.row_index + 2

    def body(self, rows):
        return payload(rows, list_id=self.facility_list.pk)

    # --- asking -----------------------------------------------------------

    def test_an_anonymous_request_is_refused(self):
        self.assertEqual(self.ask().status_code, 401)

    def test_a_non_superuser_is_refused(self):
        self.client.login(
            email=self.user.email, password='not-the-password'
        )
        self.assertEqual(self.ask().status_code, 401)

    def test_it_is_unreachable_while_the_switch_is_off(self):
        with override_switch(GUIDED_MODERATION_SWITCH, active=False):
            self.login()
            self.assertEqual(self.ask().status_code, 404)

    def test_asking_records_the_rows_with_no_verdict(self):
        self.login()

        response = self.ask()

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data['rows'], 1)
        self.assertEqual(response.data['status'], 'PENDING')
        self.assertTrue(response.data['created'])

    def test_asking_twice_says_so(self):
        self.login()
        self.ask()

        response = self.ask()

        self.assertEqual(response.status_code, 201)
        self.assertFalse(response.data['created'])
        self.assertEqual(ListRowRecheck.objects.count(), 1)

    def test_asking_about_a_list_with_every_row_judged_is_refused(self):
        self.unfinished.automated_check_incomplete = False
        self.unfinished.save(update_fields=['automated_check_incomplete'])
        self.login()

        response = self.ask()

        self.assertEqual(response.status_code, 409)
        self.assertIn('nothing to run again', response.data['detail'])

    def test_the_page_carries_the_last_recheck(self):
        self.login()
        self.ask()

        response = self.client.get(reverse(
            'facility-list-guided-moderation', args=[self.facility_list.pk]
        ))

        self.assertEqual(response.data['recheck']['rows'], 1)
        self.assertTrue(response.data['recheck']['is_open'])

    def test_the_page_says_nothing_about_a_list_nobody_asked_about(self):
        self.login()

        response = self.client.get(reverse(
            'facility-list-guided-moderation', args=[self.facility_list.pk]
        ))

        self.assertIsNone(response.data['recheck'])

    # --- answering --------------------------------------------------------

    def post_result(self, token, rows):
        return self.client.post(
            self.result_url(token), self.body(rows), format='json'
        )

    def test_a_result_is_applied_to_the_rows_that_were_asked_for(self):
        self.login()
        token = self.ask().data and ListRowRecheck.objects.get().token

        response = self.post_result(
            token,
            [prow(self.row_number(self.unfinished), [ptag('pii')])],
        )

        self.assertEqual(response.status_code, 200)
        self.unfinished.refresh_from_db()
        self.assertFalse(self.unfinished.automated_check_incomplete)
        self.assertEqual(response.data['recheck']['status'], 'DONE')

    def test_a_result_leaves_the_tags_of_every_other_row(self):
        self.login()
        self.ask()
        token = ListRowRecheck.objects.get().token

        self.post_result(token, [prow(self.row_number(self.unfinished))])

        self.assertTrue(
            FacilityListItemErrorTag.objects
            .filter(facility_list_item=self.judged).exists()
        )

    def test_a_result_about_a_row_outside_the_run_is_refused(self):
        self.login()
        self.ask()
        token = ListRowRecheck.objects.get().token

        response = self.post_result(
            token,
            [
                prow(self.row_number(self.unfinished)),
                prow(self.row_number(self.judged)),
            ],
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn('no matching list item', response.data['detail'])

    def test_a_result_quoting_an_unknown_token_is_not_found(self):
        self.login()
        self.ask()

        response = self.post_result(
            uuid.uuid4(), [prow(self.row_number(self.unfinished))]
        )

        self.assertEqual(response.status_code, 404)

    def test_a_result_delivered_twice_is_refused(self):
        self.login()
        self.ask()
        token = ListRowRecheck.objects.get().token
        rows = [prow(self.row_number(self.unfinished))]
        self.post_result(token, rows)

        response = self.post_result(token, rows)

        self.assertEqual(response.status_code, 409)

    def test_a_body_that_is_not_an_object_is_refused(self):
        self.login()
        self.ask()
        token = ListRowRecheck.objects.get().token

        response = self.client.post(
            self.result_url(token), [], format='json'
        )

        self.assertEqual(response.status_code, 400)

    def test_the_result_door_is_closed_while_the_switch_is_off(self):
        self.login()
        self.ask()
        token = ListRowRecheck.objects.get().token

        with override_switch(GUIDED_MODERATION_SWITCH, active=False):
            response = self.post_result(
                token, [prow(self.row_number(self.unfinished))]
            )

        self.assertEqual(response.status_code, 404)

    def test_a_row_can_come_back_unjudged_again(self):
        '''
        Asking again does not guarantee an answer. The row stays where it
        was rather than being read as clean, which is the whole reason the
        flag is not an error tag.
        '''
        self.login()
        self.ask()
        token = ListRowRecheck.objects.get().token

        response = self.post_result(
            token,
            [prow(self.row_number(self.unfinished), needs_review=True)],
        )

        self.assertEqual(response.status_code, 200)
        self.unfinished.refresh_from_db()
        self.assertTrue(self.unfinished.automated_check_incomplete)

    def test_a_decided_list_cannot_be_asked_about(self):
        self.facility_list.status = FacilityList.APPROVED
        self.facility_list.save(update_fields=['status'])
        FacilityListItem.objects.filter(source=self.source).update(
            status=FacilityListItem.PARSED
        )
        self.login()

        response = self.ask()

        self.assertEqual(response.status_code, 409)


class RecheckOnAReleasingListTest(APITestCase, GuidedModerationTestBase):
    '''
    What a recheck does to a list that was approved automatically.

    This is the case the button exists for. On such a list a row with no
    verdict is not merely unlabelled, it is *held* - `reconcile` holds a row
    the checks never finished for exactly as it holds a flagged one. So the
    recheck has to do both halves: give the row its verdict, and let it go
    if that verdict is clean. Doing only the first leaves the row held with
    nothing left that would ever lift it.
    '''

    def setUp(self):
        super().setUp()
        self.superuser_email = 'superuser@example.com'
        self.superuser_password = 'superuser'
        self.superuser = User.objects.create_superuser(
            self.superuser_email, self.superuser_password
        )
        self.held = self.item(0, name='Held')
        self.held.automated_check_incomplete = True
        self.held.status = FacilityListItem.ITEM_PENDING
        self.held.save(
            update_fields=['automated_check_incomplete', 'status']
        )

        self.facility_list.status = FacilityList.APPROVED
        self.facility_list.save(update_fields=['status'])

        self.client.login(
            email=self.superuser_email, password=self.superuser_password
        )

    def ask(self):
        return self.client.post(
            reverse(
                'facility-list-request-row-recheck',
                args=[self.facility_list.pk],
            ),
            format='json',
        )

    def deliver(self, token, rows):
        return self.client.post(
            reverse(
                'facility-list-ingest-recheck-result',
                args=[self.facility_list.pk, token],
            ),
            payload(rows, list_id=self.facility_list.pk),
            format='json',
        )

    def clean_row(self):
        return prow(self.held.row_index + 2, tags=[])

    def test_a_row_the_recheck_clears_stops_waiting(self):
        with override_switch(AUTO_APPROVAL_SWITCH, active=True):
            self.assertEqual(self.ask().status_code, 201)
            token = ListRowRecheck.objects.get().token
            response = self.deliver(token, [self.clean_row()])

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['rows_released'], 1)
        self.held.refresh_from_db()
        self.assertEqual(self.held.status, FacilityListItem.PARSED)
        self.assertFalse(self.held.automated_check_incomplete)

    def test_a_row_the_recheck_flags_keeps_waiting(self):
        with override_switch(AUTO_APPROVAL_SWITCH, active=True):
            self.assertEqual(self.ask().status_code, 201)
            token = ListRowRecheck.objects.get().token
            response = self.deliver(token, [
                prow(
                    self.held.row_index + 2,
                    tags=[ptag(self.po_box.code, field='address')],
                )
            ])

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['rows_released'], 0)
        self.held.refresh_from_db()
        self.assertEqual(self.held.status, FacilityListItem.ITEM_PENDING)

    def test_a_row_that_comes_back_unjudged_again_keeps_waiting(self):
        with override_switch(AUTO_APPROVAL_SWITCH, active=True):
            self.assertEqual(self.ask().status_code, 201)
            token = ListRowRecheck.objects.get().token
            response = self.deliver(token, [
                prow(self.held.row_index + 2, tags=[], needs_review=True)
            ])

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['rows_released'], 0)
        self.held.refresh_from_db()
        self.assertEqual(self.held.status, FacilityListItem.ITEM_PENDING)
        self.assertTrue(self.held.automated_check_incomplete)

    def test_a_result_is_refused_while_auto_approval_is_off(self):
        '''
        The kill-switch has to be one here too.

        With nothing left to release the held rows, taking this result would
        rewrite their tags and leave them held for good - so it is refused
        before the ingest, while the tags are still intact.
        '''
        with override_switch(AUTO_APPROVAL_SWITCH, active=True):
            self.assertEqual(self.ask().status_code, 201)
            token = ListRowRecheck.objects.get().token

        with override_switch(AUTO_APPROVAL_SWITCH, active=False):
            response = self.deliver(token, [self.clean_row()])

        self.assertEqual(response.status_code, 409)
        self.held.refresh_from_db()
        self.assertEqual(self.held.status, FacilityListItem.ITEM_PENDING)
        self.assertTrue(self.held.automated_check_incomplete)
        self.assertTrue(
            ListRowRecheck.objects.get(token=token).is_open,
            'A refused result must leave the recheck askable again.',
        )

    def test_a_list_still_being_moderated_releases_nothing(self):
        self.facility_list.status = FacilityList.PENDING
        self.facility_list.save(update_fields=['status'])
        self.held.status = FacilityListItem.PARSED
        self.held.save(update_fields=['status'])

        self.assertEqual(self.ask().status_code, 201)
        token = ListRowRecheck.objects.get().token
        response = self.deliver(token, [self.clean_row()])

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['rows_released'], 0)
