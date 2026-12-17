from allauth.account.models import EmailAddress
from django.urls import reverse
from rest_framework.test import APITestCase
from waffle.testutils import override_switch

from api.list_automation.auto_approval import SWITCH
from api.list_automation.review_requests import (
    answer_keeping_the_row,
    open_request_for,
    raise_request,
)
from api.models import FacilityList, FacilityListItem, User

from .test_list_moderation import GuidedModerationTestBase
from .test_row_review_requests import ReviewRequestBase


class HeldRowsApiTest(ReviewRequestBase, APITestCase):
    def setUp(self):
        super().setUp()
        self.user.set_password('contributor-pass')
        self.user.save()
        self.url = reverse(
            'facility-list-held-rows', args=[self.facility_list.pk]
        )
        self.review_url = reverse(
            'facility-list-request-row-review',
            args=[self.facility_list.pk],
        )

    def login(self):
        self.client.login(
            email=self.user.email, password='contributor-pass'
        )

    def test_a_contributor_sees_their_held_rows(self):
        self.login()

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(len(body['held_rows']), 1)
        row = body['held_rows'][0]
        self.assertEqual(row['id'], self.held.pk)
        # The uploaded file's numbering, counting the header as row 1.
        self.assertEqual(row['row_number'], 2)
        self.assertEqual(
            [error['code'] for error in row['errors']], ['address_po_box']
        )
        self.assertIsNone(row['review_request'])

    def test_a_published_row_is_not_listed(self):
        self.login()

        response = self.client.get(self.url)

        ids = [row['id'] for row in response.json()['held_rows']]
        self.assertNotIn(self.published.pk, ids)

    def test_another_contributor_cannot_see_the_list(self):
        # A 404 rather than a 403: a 403 would confirm the list exists to
        # someone with no business knowing it does.
        other = User.objects.create(email='other@example.com')
        other.set_password('other-pass')
        other.save()
        self.client.login(email=other.email, password='other-pass')

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 404)

    def test_an_anonymous_request_is_refused(self):
        response = self.client.get(self.url)

        self.assertIn(response.status_code, (401, 403))

    def test_a_contributor_can_ask_for_a_review(self):
        self.login()

        response = self.client.post(
            self.review_url,
            {'item_id': self.held.pk, 'message': 'It is a building name.'},
            format='json',
        )

        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.json()['created'])
        self.assertIsNotNone(open_request_for(self.held))

    def test_asking_again_reports_the_waiting_request(self):
        self.login()
        self.client.post(
            self.review_url,
            {'item_id': self.held.pk, 'message': 'It is a building name.'},
            format='json',
        )

        response = self.client.post(
            self.review_url,
            {'item_id': self.held.pk, 'message': 'Still wrong.'},
            format='json',
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()['created'])

    def test_the_open_request_shows_on_the_held_row(self):
        self.login()
        self.client.post(
            self.review_url,
            {'item_id': self.held.pk, 'message': 'It is a building name.'},
            format='json',
        )

        response = self.client.get(self.url)

        row = response.json()['held_rows'][0]
        self.assertIsNotNone(row['review_request'])
        self.assertEqual(
            row['review_request']['message'], 'It is a building name.'
        )
        self.assertIsNone(row['review_request']['outcome'])

    def test_a_row_on_another_list_is_not_found(self):
        # Scoped to this list's source, so a guessed id belonging to
        # someone else's list is not acted on.
        other_list = FacilityList.objects.create(
            header='country,name,address',
            file_name='other.csv',
            name='Other List',
        )
        from api.models import Source
        other_source = Source.objects.create(
            facility_list=other_list,
            source_type=Source.LIST,
            is_active=True,
            is_public=True,
            contributor=self.contributor,
        )
        stranger = FacilityListItem.objects.create(
            name='Elsewhere',
            address='1 Other Street',
            country_code='BD',
            sector=['Apparel'],
            row_index=0,
            status=FacilityListItem.ITEM_PENDING,
            source=other_source,
            raw_data='BD,Elsewhere,1 Other Street',
        )
        self.login()

        response = self.client.post(
            self.review_url,
            {'item_id': stranger.pk, 'message': 'Look at this.'},
            format='json',
        )

        self.assertEqual(response.status_code, 404)

    def test_a_request_without_a_message_is_a_bad_request(self):
        self.login()

        response = self.client.post(
            self.review_url, {'item_id': self.held.pk}, format='json'
        )

        self.assertEqual(response.status_code, 400)

    def test_a_non_integer_item_id_is_a_bad_request(self):
        self.login()

        response = self.client.post(
            self.review_url,
            {'item_id': 'all of them', 'message': 'Look.'},
            format='json',
        )

        self.assertEqual(response.status_code, 400)

    def test_a_body_that_is_not_an_object_is_a_bad_request(self):
        self.login()

        response = self.client.post(
            self.review_url, [1, 2, 3], format='json'
        )

        self.assertEqual(response.status_code, 400)


class SwitchOffTest(GuidedModerationTestBase, APITestCase):
    '''
    With auto-approval off there are no held rows, so the page is empty
    rather than broken: v1 lists are unaffected by any of this.
    '''

    @override_switch(SWITCH, active=False)
    def test_a_v1_list_has_no_held_rows(self):
        self.item(0)
        self.user.set_password('contributor-pass')
        self.user.save()
        self.client.login(
            email=self.user.email, password='contributor-pass'
        )

        response = self.client.get(
            reverse(
                'facility-list-held-rows', args=[self.facility_list.pk]
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['held_rows'], [])


class UnconfirmedEmailTest(ReviewRequestBase, APITestCase):
    '''
    These endpoints read a contributor's rows and write into a moderator's
    queue, so they sit behind the same confirmed-email gate as every other
    contributor-facing list endpoint.
    '''

    def test_an_unconfirmed_user_is_refused(self):
        # An unverified primary EmailAddress is what makes the property
        # false; a user with no record at all is treated as verified,
        # because that is how an admin-created account looks.
        EmailAddress.objects.create(
            user=self.user,
            email=self.user.email,
            primary=True,
            verified=False,
        )
        self.user.set_password('contributor-pass')
        self.user.save()
        self.client.login(
            email=self.user.email, password='contributor-pass'
        )

        response = self.client.get(
            reverse(
                'facility-list-held-rows', args=[self.facility_list.pk]
            )
        )

        self.assertEqual(response.status_code, 403)


class WhyARowIsHeldTest(ReviewRequestBase, APITestCase):
    def setUp(self):
        super().setUp()
        self.user.set_password('contributor-pass')
        self.user.save()
        self.client.login(
            email=self.user.email, password='contributor-pass'
        )
        self.url = reverse(
            'facility-list-held-rows', args=[self.facility_list.pk]
        )

    def row(self):
        return self.client.get(self.url).json()['held_rows'][0]

    def test_a_row_held_by_an_unfinished_check_says_so(self):
        # It carries no tag at all, so an errors-only answer would show a
        # row held with nothing stated to fix - the "no recourse" this page
        # exists to end.
        self.held.error_tags.all().delete()
        self.held.automated_check_incomplete = True
        self.held.save()

        row = self.row()

        self.assertEqual(row['errors'], [])
        self.assertTrue(row['checks_did_not_finish'])
        self.assertTrue(row['needs_a_moderator'])

    def test_a_tag_with_no_contributor_wording_is_not_shown_raw(self):
        # Blank feedback_text marks a tag not meant to reach a contributor.
        # Passing the code through would put an internal label in front of
        # them with nothing they could act on.
        self.po_box.feedback_text = ''
        self.po_box.save()

        row = self.row()

        self.assertEqual(row['errors'], [])
        self.assertTrue(row['needs_a_moderator'])

    def test_a_row_left_pending_by_a_retired_code_still_has_a_way_out(self):
        # `is_critical` is data a moderator edits, and `reconcile` runs on
        # ingest and on a decision rather than when the catalog changes, so
        # clearing it leaves rows already pending exactly where they are.
        # Those rows list no errors, because nothing on them is critical any
        # more. Reporting them as needing nobody would render a card with no
        # reason, no note and no route out.
        self.po_box.is_critical = False
        self.po_box.save()

        row = self.row()

        self.assertEqual(row['errors'], [])
        self.assertFalse(row['checks_did_not_finish'])
        self.assertTrue(row['needs_a_moderator'])

    def test_an_ordinary_held_row_needs_no_moderator_to_explain_it(self):
        row = self.row()

        self.assertEqual(
            [error['code'] for error in row['errors']], ['address_po_box']
        )
        self.assertFalse(row['needs_a_moderator'])
        self.assertIsNotNone(row['errors'][0]['what_to_do'])


class AnsweredRequestVisibleTest(ReviewRequestBase, APITestCase):
    '''
    A moderator who answers KEPT has to write a reason, and that reason is
    written for the contributor to read.
    '''

    def setUp(self):
        super().setUp()
        self.user.set_password('contributor-pass')
        self.user.save()
        self.client.login(
            email=self.user.email, password='contributor-pass'
        )

    def test_the_contributor_can_read_the_answer(self):
        raise_request(self.held, self.user, 'It is a building name.')
        answer_keeping_the_row(
            self.held, self.moderator, 'It is a PO box, use the street.'
        )

        response = self.client.get(
            reverse(
                'facility-list-held-rows', args=[self.facility_list.pk]
            )
        )

        row = response.json()['held_rows'][0]
        self.assertIsNotNone(row['review_request'])
        self.assertEqual(row['review_request']['outcome'], 'KEPT')
        self.assertEqual(
            row['review_request']['response'],
            'It is a PO box, use the street.',
        )


class ReviewQueueApiTest(ReviewRequestBase, APITestCase):
    def setUp(self):
        super().setUp()
        self.superuser_email = 'queue-super@example.com'
        self.superuser_password = 'queue-super-pass'
        User.objects.create_superuser(
            self.superuser_email, self.superuser_password
        )
        self.queue_url = reverse(
            'facility-list-row-review-queue', args=[self.facility_list.pk]
        )
        self.keep_url = reverse(
            'facility-list-keep-row-waiting', args=[self.facility_list.pk]
        )

    def login_moderator(self):
        self.client.login(
            email=self.superuser_email, password=self.superuser_password
        )

    def test_the_queue_lists_rows_waiting_on_a_person(self):
        raise_request(self.held, self.user, 'It is a building name.')
        self.login_moderator()

        response = self.client.get(self.queue_url)

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body['count'], 1)
        entry = body['review_requests'][0]
        self.assertEqual(entry['item_id'], self.held.pk)
        self.assertEqual(entry['row_number'], 2)
        self.assertEqual(entry['message'], 'It is a building name.')
        self.assertEqual(entry['codes'], ['address_po_box'])

    def test_the_queue_is_empty_when_nobody_has_asked(self):
        self.login_moderator()

        response = self.client.get(self.queue_url)

        self.assertEqual(response.json()['count'], 0)

    def test_a_contributor_cannot_read_the_queue(self):
        self.user.set_password('contributor-pass')
        self.user.save()
        self.client.login(
            email=self.user.email, password='contributor-pass'
        )

        response = self.client.get(self.queue_url)

        self.assertIn(response.status_code, (403, 404))

    def test_a_moderator_can_leave_the_row_waiting(self):
        asked, _ = raise_request(
            self.held, self.user, 'It is a building name.'
        )
        self.login_moderator()

        response = self.client.post(
            self.keep_url,
            {
                'item_id': self.held.pk,
                'request_id': asked.pk,
                'response': 'It is a PO box.',
            },
            format='json',
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body['outcome'], 'KEPT')
        self.assertEqual(body['request_id'], asked.pk)
        self.assertEqual(body['open_requests'], 0)
        self.held.refresh_from_db()
        self.assertEqual(self.held.status, FacilityListItem.ITEM_PENDING)

    def test_an_answer_with_no_reason_is_refused(self):
        raise_request(self.held, self.user, 'It is a building name.')
        self.login_moderator()

        response = self.client.post(
            self.keep_url,
            {
                'item_id': self.held.pk,
                'request_id': 1,
                'response': '  ',
            },
            format='json',
        )

        self.assertEqual(response.status_code, 400)

    def test_answering_a_row_nobody_asked_about_is_refused(self):
        self.login_moderator()

        response = self.client.post(
            self.keep_url,
            {
                'item_id': self.held.pk,
                'request_id': 1,
                'response': 'No.',
            },
            format='json',
        )

        self.assertEqual(response.status_code, 400)

    def test_an_answer_to_a_different_request_is_refused(self):
        """
        The queue is read in one call and answered in another. Between the
        two the request the moderator read can be closed - a hand-off
        releasing the row does that - and the contributor can raise a
        fresh one once the row is held again. Their reasoning would then
        be filed against a message they never saw.
        """
        asked, _ = raise_request(
            self.held, self.user, 'It is a building name.'
        )
        self.login_moderator()

        response = self.client.post(
            self.keep_url,
            {
                'item_id': self.held.pk,
                'request_id': asked.pk + 1000,
                'response': 'It is a PO box.',
            },
            format='json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn('not the one you were shown', response.json()['detail'])
        asked.refresh_from_db()
        self.assertEqual(asked.outcome, '')

    def test_an_answer_without_a_request_id_is_refused(self):
        raise_request(self.held, self.user, 'It is a building name.')
        self.login_moderator()

        response = self.client.post(
            self.keep_url,
            {'item_id': self.held.pk, 'response': 'It is a PO box.'},
            format='json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn('request_id', response.json()['detail'])

    def test_a_row_on_another_list_is_not_found(self):
        self.login_moderator()

        response = self.client.post(
            self.keep_url,
            {'item_id': 999999, 'request_id': 1, 'response': 'No.'},
            format='json',
        )

        self.assertEqual(response.status_code, 404)
