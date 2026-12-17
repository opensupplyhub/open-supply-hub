from django.test import TestCase

from api.list_automation.auto_approval import auto_approve
from api.list_automation.moderation import remove_tag
from api.list_automation.pending import reconcile
from api.list_automation.review_requests import (
    MAX_MESSAGE_LENGTH,
    ReviewRequestError,
    answer_keeping_the_row,
    open_request_for,
    open_requests,
    raise_request,
    withdraw_for,
)
from api.models import FacilityListItem, ListRowReviewRequest

from .test_list_moderation import GuidedModerationTestBase


class ReviewRequestBase(GuidedModerationTestBase):
    '''A list auto-approved with one row held and one row published.'''

    def setUp(self):
        super().setUp()
        self.held = self.item(0)
        self.tag(self.held, self.po_box, field='address')
        self.published = self.item(1)
        auto_approve(
            self.facility_list,
            self.source,
            checked_rows=FacilityListItem.objects.filter(
                source=self.source
            ).count(),
        )
        self.held.refresh_from_db()
        self.published.refresh_from_db()

    def ask(self, item=None, message='This is a building name, not a PO box.'):
        return raise_request(item or self.held, self.user, message)


class RaisingARequestTest(ReviewRequestBase, TestCase):
    def test_a_contributor_can_ask_about_a_held_row(self):
        request, created = self.ask()

        self.assertTrue(created)
        self.assertTrue(request.is_open)
        self.assertEqual(request.facility_list_item, self.held)
        self.assertEqual(request.created_by, self.user)

    def test_asking_does_not_release_the_row(self):
        # A request is not an appeal that suspends the verdict. Publishing
        # the row while someone looked at it would put up exactly the data
        # the checks flagged.
        self.ask()

        self.held.refresh_from_db()
        self.assertEqual(self.held.status, FacilityListItem.ITEM_PENDING)

    def test_a_row_that_is_not_waiting_cannot_be_asked_about(self):
        # It is already on OS Hub; there is nothing for a moderator to
        # decide.
        with self.assertRaises(ReviewRequestError) as caught:
            self.ask(item=self.published)

        self.assertIn('not waiting', str(caught.exception))

    def test_asking_twice_does_not_queue_the_row_twice(self):
        # A contributor clicking twice must not make a moderator answer the
        # same row twice.
        first, created_first = self.ask()
        second, created_second = self.ask(message='Still wrong.')

        self.assertTrue(created_first)
        self.assertFalse(created_second)
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(
            ListRowReviewRequest.objects.filter(
                facility_list_item=self.held
            ).count(),
            1,
        )

    def test_a_request_with_no_explanation_is_refused(self):
        with self.assertRaises(ReviewRequestError):
            self.ask(message='   ')

    def test_an_over_long_message_is_refused(self):
        with self.assertRaises(ReviewRequestError):
            self.ask(message='x' * (MAX_MESSAGE_LENGTH + 1))

    def test_a_row_can_be_asked_about_again_after_an_answer(self):
        # The constraint covers only open requests, so a row whose first
        # request was answered is not barred from a second.
        self.ask()
        answer_keeping_the_row(self.held, self.moderator, 'It is a PO box.')

        _, created = self.ask(message='Here is the deed.')

        self.assertTrue(created)
        self.assertEqual(
            ListRowReviewRequest.objects.filter(
                facility_list_item=self.held
            ).count(),
            2,
        )


class AnsweringARequestTest(ReviewRequestBase, TestCase):
    def test_a_moderator_can_leave_the_row_where_it_is(self):
        self.ask()

        answered = answer_keeping_the_row(
            self.held, self.moderator, 'That is a PO box, please use the '
            'street address.'
        )

        self.assertEqual(
            answered.outcome, ListRowReviewRequest.Outcome.KEPT
        )
        self.assertEqual(answered.resolved_by, self.moderator)
        self.assertIsNotNone(answered.resolved_at)
        self.held.refresh_from_db()
        self.assertEqual(self.held.status, FacilityListItem.ITEM_PENDING)

    def test_an_answer_must_say_something(self):
        # "No" with no reason leaves the contributor nothing to act on.
        self.ask()

        with self.assertRaises(ReviewRequestError):
            answer_keeping_the_row(self.held, self.moderator, '')

    def test_answering_a_row_nobody_asked_about_is_refused(self):
        with self.assertRaises(ReviewRequestError):
            answer_keeping_the_row(self.held, self.moderator, 'No.')

    def test_clearing_the_tag_answers_the_request_as_released(self):
        # The answer is whatever happened to the row, recorded by the code
        # that did it - not a second call that could disagree with it.
        request, _ = self.ask()

        remove_tag(
            self.source, [self.held.pk], 'address_po_box', self.moderator
        )

        request.refresh_from_db()
        self.assertEqual(
            request.outcome, ListRowReviewRequest.Outcome.RELEASED
        )
        self.assertEqual(request.resolved_by, self.moderator)
        self.held.refresh_from_db()
        self.assertEqual(self.held.status, FacilityListItem.PARSED)

    def test_the_contributor_fixing_the_row_closes_their_own_request(self):
        # They asked, then fixed it themselves while they waited. A request
        # left open here is a moderator asked to decide something that has
        # already been decided.
        request, _ = self.ask()
        self.held.error_tags.all().delete()

        reconcile(
            FacilityListItem.objects
            .filter(pk=self.held.pk)
            .prefetch_related('error_tags__error_tag')
        )

        request.refresh_from_db()
        self.assertEqual(
            request.outcome, ListRowReviewRequest.Outcome.FIXED
        )
        # Nobody decided it, so nobody is named as having done so.
        self.assertIsNone(request.resolved_by)

    def test_a_fix_and_a_moderator_release_are_told_apart(self):
        # Both are a yes to the contributor, but only one is a moderator
        # overruling the checks, and a report that conflated them would
        # overstate how often that happens.
        self.assertNotEqual(
            ListRowReviewRequest.Outcome.FIXED,
            ListRowReviewRequest.Outcome.RELEASED,
        )


class OpenQueueTest(ReviewRequestBase, TestCase):
    def test_the_queue_holds_only_unanswered_requests(self):
        self.ask()

        self.assertEqual(open_requests(self.source).count(), 1)

        answer_keeping_the_row(self.held, self.moderator, 'It is a PO box.')

        self.assertEqual(open_requests(self.source).count(), 0)

    def test_open_request_for_finds_the_waiting_one(self):
        self.assertIsNone(open_request_for(self.held))

        request, _ = self.ask()

        self.assertEqual(open_request_for(self.held), request)

    def test_the_queue_leaves_out_a_row_that_is_gone(self):
        # A row can leave the hold by routes that never reach `reconcile`.
        # A request against a row that is gone asks a moderator to decide
        # something no longer decidable.
        self.ask()
        self.held.status = FacilityListItem.ITEM_REMOVED
        self.held.save()

        self.assertEqual(open_requests(self.source).count(), 0)


class AddingToAnOpenRequestTest(ReviewRequestBase, TestCase):
    '''
    Asking again does not queue the row twice, but must not throw the new
    message away either.
    '''

    def test_a_second_message_is_added_to_the_waiting_request(self):
        first, _ = self.ask(message='It is a building name.')

        again, created = self.ask(message='Here is the deed.')

        self.assertFalse(created)
        self.assertEqual(first.pk, again.pk)
        again.refresh_from_db()
        self.assertIn('It is a building name.', again.message)
        self.assertIn('Here is the deed.', again.message)

    def test_repeating_the_same_message_adds_nothing(self):
        self.ask(message='It is a building name.')

        again, _ = self.ask(message='It is a building name.')

        again.refresh_from_db()
        self.assertEqual(again.message, 'It is a building name.')

    def test_a_second_message_that_would_overflow_is_refused(self):
        self.ask(message='x' * (MAX_MESSAGE_LENGTH - 10))

        with self.assertRaises(ReviewRequestError):
            self.ask(message='y' * 100)


class WithdrawnRequestTest(ReviewRequestBase, TestCase):
    def test_removing_a_row_closes_its_request(self):
        # A removed row is final, so the request can never be answered
        # either way and must not stay open forever.
        request, _ = self.ask()

        withdraw_for([self.held.pk])

        request.refresh_from_db()
        self.assertEqual(
            request.outcome, ListRowReviewRequest.Outcome.WITHDRAWN
        )
        self.assertIsNotNone(request.resolved_at)


class AnsweringRacesTest(ReviewRequestBase, TestCase):
    def test_a_row_released_first_cannot_then_be_kept(self):
        # Recording KEPT on a row that in fact went out is the log saying
        # the opposite of what happened.
        self.ask()
        remove_tag(
            self.source, [self.held.pk], 'address_po_box', self.moderator
        )

        with self.assertRaises(ReviewRequestError) as caught:
            answer_keeping_the_row(self.held, self.moderator, 'No.')

        self.assertIn('no longer waiting', str(caught.exception))
