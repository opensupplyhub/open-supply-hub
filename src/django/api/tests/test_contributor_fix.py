from django.urls import reverse
from rest_framework.test import APITestCase

from api.list_automation.contributor_fix import ROW_FIXED
from api.list_automation.review_requests import open_request_for
from api.models import FacilityListItem, User

from .test_row_review_requests import ReviewRequestBase


class ContributorFixApiTest(ReviewRequestBase, APITestCase):
    def setUp(self):
        super().setUp()
        self.user.set_password('contributor-pass')
        self.user.save()
        self.held.raw_json = {
            'country': 'Bangladesh',
            'name': self.held.name,
            'address': 'PO Box 41, Dhaka',
        }
        self.held.address = 'PO Box 41, Dhaka'
        self.held.save()
        self.url = reverse(
            'facility-list-fix-held-row', args=[self.facility_list.pk]
        )

    def login(self):
        self.client.login(
            email=self.user.email, password='contributor-pass'
        )

    def fix(self, values, item=None):
        return self.client.post(
            self.url,
            {'item_id': (item or self.held).pk, 'values': values},
            format='json',
        )

    def test_the_edit_is_saved_and_the_row_stays_held(self):
        self.login()

        response = self.fix({'address': '41 Mill Road, Dhaka'})

        self.assertEqual(response.status_code, 200)
        self.held.refresh_from_db()
        self.assertEqual(self.held.address, '41 Mill Road, Dhaka')
        self.assertEqual(
            self.held.raw_json['address'], '41 Mill Road, Dhaka'
        )
        # Nothing has checked the new value, so the row does not go up and
        # the tag that holds it is still there.
        self.assertEqual(self.held.status, FacilityListItem.ITEM_PENDING)
        self.assertTrue(self.held.is_flagged)

    def test_a_moderator_is_asked_and_told_what_changed(self):
        self.login()

        response = self.fix({'address': '41 Mill Road, Dhaka'})

        request = open_request_for(self.held)
        self.assertIsNotNone(request)
        self.assertIn('Fixed by the contributor', request.message)
        self.assertIn('PO Box 41, Dhaka', request.message)
        self.assertIn('41 Mill Road, Dhaka', request.message)
        self.assertEqual(
            response.json()['changes'],
            [{
                'field': 'address',
                'old': 'PO Box 41, Dhaka',
                'new': '41 Mill Road, Dhaka',
            }],
        )

    def test_the_change_is_written_into_the_rows_history(self):
        self.login()

        self.fix({'address': '41 Mill Road, Dhaka'})

        self.held.refresh_from_db()
        entry = self.held.processing_results[-1]
        self.assertEqual(entry['action'], ROW_FIXED)
        self.assertEqual(entry['changes'][0]['old'], 'PO Box 41, Dhaka')

    def test_the_held_rows_page_is_given_the_columns_to_edit(self):
        self.login()

        response = self.client.get(reverse(
            'facility-list-held-rows', args=[self.facility_list.pk]
        ))

        row = response.json()['held_rows'][0]
        self.assertEqual(row['columns']['address'], 'PO Box 41, Dhaka')

    def test_saving_with_nothing_changed_is_refused(self):
        self.login()

        response = self.fix({'address': 'PO Box 41, Dhaka'})

        self.assertEqual(response.status_code, 400)
        self.assertIsNone(open_request_for(self.held))

    def test_a_column_the_row_does_not_have_is_refused(self):
        self.login()

        response = self.fix({'status': 'MATCHED'})

        self.assertEqual(response.status_code, 400)

    def test_a_row_that_already_went_up_cannot_be_changed(self):
        self.login()

        response = self.fix({'address': 'Somewhere else'}, self.published)

        self.assertEqual(response.status_code, 400)
        self.published.refresh_from_db()
        self.assertNotEqual(self.published.address, 'Somewhere else')

    def test_someone_elses_list_is_not_found(self):
        other = User.objects.create(email='other@example.com')
        other.set_password('other-pass')
        other.save()
        self.client.login(email=other.email, password='other-pass')

        response = self.fix({'address': '41 Mill Road, Dhaka'})

        self.assertIn(response.status_code, (403, 404))
        self.held.refresh_from_db()
        self.assertEqual(self.held.address, 'PO Box 41, Dhaka')

    def test_a_fix_that_leaves_the_problem_is_saved_but_not_sent(self):
        self.login()

        response = self.fix({'address': 'P.O. Box 99, Dhaka'})

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertFalse(body['sent'])
        self.assertEqual(body['still_found'], ['Address is a PO box'])
        self.held.refresh_from_db()
        self.assertEqual(self.held.address, 'P.O. Box 99, Dhaka')
        self.assertIsNone(open_request_for(self.held))

    def test_the_moderator_is_told_what_the_rules_no_longer_find(self):
        self.login()

        response = self.fix({'address': '41 Mill Road, Dhaka'})

        self.assertTrue(response.json()['sent'])
        self.assertIn(
            'The built-in checks no longer find: Address is a PO box.',
            open_request_for(self.held).message,
        )
