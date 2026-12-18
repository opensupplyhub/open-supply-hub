from django.core import mail
from django.urls import reverse
from rest_framework.test import APITestCase

from api.models import ListFeedbackEmail, User

from .test_row_review_requests import ReviewRequestBase


class HeldRowsFeedbackApiTest(ReviewRequestBase, APITestCase):
    def setUp(self):
        super().setUp()
        self.admin = User.objects.create(
            email='admin@example.com', is_superuser=True, is_staff=True
        )
        self.url = reverse(
            'facility-list-held-rows-feedback',
            args=[self.facility_list.pk],
        )

    def test_the_draft_says_what_is_held_and_where_to_fix_it(self):
        self.client.force_login(self.admin)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        draft = response.json()
        self.assertEqual(draft['rows_held'], 1)
        self.assertIn('Test List', draft['subject'])
        self.assertIn('Address is a PO box', draft['body'])
        self.assertIn('Row 2.', draft['body'])
        self.assertIn(
            f'/lists/{self.facility_list.pk}/held-rows', draft['body']
        )

    def test_sending_emails_the_contributor_what_the_moderator_wrote(self):
        self.client.force_login(self.admin)

        response = self.client.post(
            self.url,
            {'subject': 'About your list', 'body': 'Please fix row 2.'},
            format='json',
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, [self.user.email])
        self.assertEqual(mail.outbox[0].subject, 'About your list')
        self.assertEqual(mail.outbox[0].body, 'Please fix row 2.')

    def test_what_was_sent_is_kept(self):
        self.client.force_login(self.admin)

        self.client.post(
            self.url,
            {'subject': 'About your list', 'body': 'Please fix row 2.'},
            format='json',
        )

        record = ListFeedbackEmail.objects.get(
            facility_list=self.facility_list
        )
        self.assertEqual(record.body, 'Please fix row 2.')
        self.assertEqual(record.sent_by, self.admin)
        self.assertIsNotNone(record.sent_at)
        self.assertEqual(record.rows_not_approved, 1)

    def test_sending_does_not_change_the_row(self):
        self.client.force_login(self.admin)

        self.client.post(
            self.url, {'subject': 'S', 'body': 'B'}, format='json'
        )

        before = self.held.status
        self.held.refresh_from_db()
        self.assertEqual(self.held.status, before)
        self.assertTrue(self.held.is_flagged)

    def test_an_empty_body_is_refused(self):
        self.client.force_login(self.admin)

        response = self.client.post(
            self.url, {'subject': 'S', 'body': '  '}, format='json'
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(len(mail.outbox), 0)

    def test_a_list_holding_nothing_has_nothing_to_send(self):
        self.held.delete()
        self.client.force_login(self.admin)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 400)

    def test_a_contributor_cannot_send_it(self):
        self.client.force_login(self.user)

        response = self.client.post(
            self.url, {'subject': 'S', 'body': 'B'}, format='json'
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(len(mail.outbox), 0)
