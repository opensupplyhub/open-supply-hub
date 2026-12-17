'''
A moderator judging a row the automated checks never finished.

The case this exists for: a row held on an unfinished check carries no
critical tag, so there is no tag to clear, and the only other way out is a
recheck coming back - which, if the pipeline keeps failing, it never does.
Before this the row sat held for good, actionable by nobody.
'''

from rest_framework.test import APITestCase

from api.list_automation.row_decision import (
    Decision,
    RowDecisionError,
    decide_unjudged_row,
)
from api.models import FacilityList, FacilityListItem, User

from .test_list_moderation import GuidedModerationTestBase


class RowDecisionTestBase(GuidedModerationTestBase):
    def setUp(self):
        super().setUp()
        self.unjudged = self.item(0, name='Unjudged')
        self.unjudged.automated_check_incomplete = True
        self.unjudged.save(update_fields=['automated_check_incomplete'])
        self.judged = self.item(1, name='Judged')

    def hold(self, item):
        item.status = FacilityListItem.ITEM_PENDING
        item.save(update_fields=['status'])

    def release_mode(self):
        '''An approved list with the unjudged row held, as v2 leaves it.'''
        self.facility_list.status = FacilityList.APPROVED
        self.facility_list.save(update_fields=['status'])
        self.hold(self.unjudged)


class DecideUnjudgedRowTest(RowDecisionTestBase, APITestCase):
    def decide(self, item, decision, note=''):
        return decide_unjudged_row(
            self.source,
            item.pk,
            decision,
            moderator=self.moderator,
            note=note,
        )

    def test_judging_a_held_row_clean_releases_it(self):
        self.release_mode()

        self.decide(self.unjudged, Decision.JUDGED_CLEAN)

        self.unjudged.refresh_from_db()
        self.assertEqual(self.unjudged.status, FacilityListItem.PARSED)
        self.assertFalse(self.unjudged.automated_check_incomplete)

    def test_a_judged_clean_row_carrying_an_error_stays_held(self):
        '''
        This is not "publish regardless".

        The row stops being unjudged and is then treated on its tags like
        any other, so a critical error still holds it and clearing that is
        still the tag path.
        '''
        self.release_mode()
        self.tag(self.unjudged, self.po_box, field='address')

        self.decide(self.unjudged, Decision.JUDGED_CLEAN)

        self.unjudged.refresh_from_db()
        self.assertEqual(
            self.unjudged.status, FacilityListItem.ITEM_PENDING
        )
        self.assertFalse(self.unjudged.automated_check_incomplete)

    def test_removing_a_held_row_takes_it_off(self):
        self.release_mode()

        self.decide(self.unjudged, Decision.REMOVED)

        self.unjudged.refresh_from_db()
        self.assertEqual(
            self.unjudged.status, FacilityListItem.ITEM_REMOVED
        )

    def test_judging_a_row_clean_on_a_list_being_moderated(self):
        '''
        No row is held yet, so nothing moves: the row simply stops being
        unjudged and joins the section its tags put it in.
        '''
        self.decide(self.unjudged, Decision.JUDGED_CLEAN)

        self.unjudged.refresh_from_db()
        self.assertFalse(self.unjudged.automated_check_incomplete)
        self.assertEqual(self.unjudged.status, FacilityListItem.PARSED)

    def test_a_row_the_checks_judged_cannot_be_decided_this_way(self):
        '''
        A moderator's click and a check that ran must not look the same in
        the history - that distinction is what the whole of v2 rests on.
        '''
        with self.assertRaises(RowDecisionError):
            self.decide(self.judged, Decision.JUDGED_CLEAN)

    def test_a_row_from_another_list_is_refused(self):
        other_list = FacilityList.objects.create(
            header='country,name,address', file_name='o.csv', name='Other'
        )
        with self.assertRaises(RowDecisionError):
            decide_unjudged_row(
                self.source, other_list.pk + 10_000, Decision.JUDGED_CLEAN
            )

    def test_an_unknown_decision_is_refused(self):
        with self.assertRaises(RowDecisionError):
            self.decide(self.unjudged, 'publish_regardless')

    def test_a_rejected_list_cannot_be_decided(self):
        self.facility_list.status = FacilityList.REJECTED
        self.facility_list.save(update_fields=['status'])

        with self.assertRaises(RowDecisionError):
            self.decide(self.unjudged, Decision.JUDGED_CLEAN)

    def test_the_decision_is_written_into_the_row_history(self):
        '''
        "Why is this row where it is" is answered from the row itself.
        '''
        self.decide(self.unjudged, Decision.JUDGED_CLEAN, note='checked')

        self.unjudged.refresh_from_db()
        reasons = [
            entry.get('reason', '')
            for entry in self.unjudged.processing_results
        ]
        self.assertTrue(
            any('judged this row themselves' in r for r in reasons)
        )
        self.assertTrue(any('checked' in r for r in reasons))

    def test_a_removal_names_the_moderator(self):
        self.decide(self.unjudged, Decision.REMOVED)

        self.unjudged.refresh_from_db()
        reasons = [
            entry.get('reason', '')
            for entry in self.unjudged.processing_results
        ]
        self.assertTrue(
            any(self.moderator.email in r for r in reasons)
        )


class DecideRowApiTest(RowDecisionTestBase, APITestCase):
    def setUp(self):
        super().setUp()
        User.objects.create_superuser('super@example.com', 'superuser')
        self.url = (
            f'/api/facility-lists/{self.facility_list.pk}'
            f'/guided-moderation/decide-row/'
        )

    def login(self):
        self.client.login(email='super@example.com', password='superuser')

    def post(self, body):
        return self.client.post(self.url, body, format='json')

    def test_an_anonymous_request_is_refused(self):
        self.assertEqual(
            self.post({'item_id': self.unjudged.pk,
                       'decision': Decision.JUDGED_CLEAN}).status_code,
            401,
        )

    def test_a_decision_comes_back_with_the_redrawn_sections(self):
        self.login()

        response = self.post({
            'item_id': self.unjudged.pk,
            'decision': Decision.JUDGED_CLEAN,
        })

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body['decided'], self.unjudged.pk)
        self.assertIn('to_remove', body)
        self.assertIn('counts', body)

    def test_a_missing_item_id_is_a_400(self):
        self.login()

        self.assertEqual(
            self.post({'decision': Decision.JUDGED_CLEAN}).status_code, 400
        )

    def test_a_boolean_item_id_is_a_400(self):
        '''True is an int in Python; it is not a row id.'''
        self.login()

        self.assertEqual(
            self.post({'item_id': True,
                       'decision': Decision.JUDGED_CLEAN}).status_code,
            400,
        )

    def test_an_over_long_note_is_a_400(self):
        self.login()

        response = self.post({
            'item_id': self.unjudged.pk,
            'decision': Decision.JUDGED_CLEAN,
            'note': 'x' * 501,
        })

        self.assertEqual(response.status_code, 400)

    def test_an_unknown_decision_is_a_400_not_a_500(self):
        self.login()

        self.assertEqual(
            self.post({'item_id': self.unjudged.pk,
                       'decision': 'nonsense'}).status_code,
            400,
        )

    def test_a_body_that_is_not_an_object_is_a_400(self):
        self.login()

        self.assertEqual(
            self.client.post(self.url, [1, 2], format='json').status_code,
            400,
        )
