from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APITestCase

from api.list_automation.removal import moderator_removal
from api.list_automation.review_requests import open_request_for
from api.list_automation.row_decision import (
    HeldDecision,
    RowDecisionError,
    decide_held_row,
)
from api.models import (
    FacilityListItem,
    FacilityListItemErrorTag,
    ListModerationOverride,
    User,
)

from .test_row_review_requests import ReviewRequestBase


class DecideHeldRowTest(ReviewRequestBase, TestCase):
    def decide(self, decision, item=None, **kwargs):
        return decide_held_row(
            self.source, (item or self.held).pk, decision,
            moderator=self.moderator, **kwargs,
        )

    def test_approving_lets_the_row_out(self):
        self.decide(HeldDecision.APPROVED)

        self.held.refresh_from_db()
        self.assertEqual(self.held.status, FacilityListItem.PARSED)
        self.assertFalse(
            FacilityListItemErrorTag.objects
            .filter(facility_list_item=self.held).exists()
        )

    def test_approving_records_what_the_moderator_overruled(self):
        self.decide(HeldDecision.APPROVED)

        override = ListModerationOverride.objects.get(
            facility_list_item=self.held
        )
        self.assertEqual(
            override.action, ListModerationOverride.Action.DELETED
        )
        self.assertEqual(override.error_tag, self.po_box)
        self.assertEqual(override.moderator, self.moderator)

    def test_approving_a_row_held_only_by_a_note_lets_it_out(self):
        self.held.error_tags.all().delete()
        self.tag(self.held, self.spelling, field='name')

        self.decide(HeldDecision.APPROVED)

        self.held.refresh_from_db()
        self.assertEqual(self.held.status, FacilityListItem.PARSED)

    def test_removing_is_final_and_keeps_why_it_was_held(self):
        self.decide(HeldDecision.REMOVED, note='Not a production site.')

        self.held.refresh_from_db()
        self.assertEqual(self.held.status, FacilityListItem.ITEM_REMOVED)
        self.assertTrue(self.held.is_flagged)
        self.assertIn(
            'Not a production site.',
            self.held.processing_results[-1]['reason'],
        )

    def test_the_reason_is_what_was_tagged_when_none_is_given(self):
        self.decide(HeldDecision.REMOVED)

        self.held.refresh_from_db()
        record = moderator_removal(self.held)
        self.assertIn(self.po_box.label, record['reason'])

    def test_the_contributor_sees_what_was_removed_and_why(self):
        self.decide(HeldDecision.REMOVED, note='Not a production site.')
        self.client.force_login(self.user)

        response = self.client.get(
            reverse('facility-list-held-rows', args=[self.facility_list.pk])
        )

        removed = response.json()['removed_rows']
        self.assertEqual([row['id'] for row in removed], [self.held.pk])
        self.assertEqual(removed[0]['reason'], 'Not a production site.')

    def test_removing_needs_no_critical_error_on_the_row(self):
        # The point of the decision: a moderator refusing a row that only
        # carries a note does not have to call the note an error first.
        self.held.error_tags.all().delete()
        self.tag(self.held, self.spelling, field='name')

        self.decide(HeldDecision.REMOVED)

        self.held.refresh_from_db()
        self.assertEqual(self.held.status, FacilityListItem.ITEM_REMOVED)
        self.assertFalse(self.held.is_flagged)

    def test_removing_closes_a_request_waiting_on_the_row(self):
        self.ask()

        self.decide(HeldDecision.REMOVED)

        self.assertIsNone(open_request_for(self.held))

    def test_a_row_that_already_went_out_cannot_be_decided(self):
        with self.assertRaises(RowDecisionError):
            self.decide(HeldDecision.REMOVED, item=self.published)

        self.published.refresh_from_db()
        self.assertEqual(self.published.status, FacilityListItem.PARSED)


class DecideHeldRowApiTest(ReviewRequestBase, APITestCase):
    def setUp(self):
        super().setUp()
        self.admin = User.objects.create(
            email='admin@example.com', is_superuser=True, is_staff=True
        )
        self.url = reverse(
            'facility-list-guided-moderation-decide-row',
            args=[self.facility_list.pk],
        )

    def post(self, decision):
        return self.client.post(
            self.url,
            {'item_id': self.held.pk, 'decision': decision},
            format='json',
        )

    def test_a_moderator_approves_a_held_row(self):
        self.client.force_login(self.admin)

        response = self.post('approved')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['status'], FacilityListItem.PARSED)

    def test_a_moderator_removes_a_held_row(self):
        self.client.force_login(self.admin)

        response = self.post('removed')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()['status'], FacilityListItem.ITEM_REMOVED
        )

    def test_a_contributor_cannot_decide(self):
        self.client.force_login(self.user)

        response = self.post('approved')

        self.assertEqual(response.status_code, 403)
        self.held.refresh_from_db()
        self.assertEqual(self.held.status, FacilityListItem.ITEM_PENDING)
