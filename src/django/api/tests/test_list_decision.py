import json

from django.core import mail
from django.urls import reverse
from rest_framework.test import APITestCase

from api.list_automation.decision import (
    DecisionError,
    decide,
    moderation_revision,
)
from api.models import (
    FacilityList,
    FacilityListItem,
    ListFeedbackEmail,
    Source,
    User,
)

from .test_list_moderation import GuidedModerationTestBase


class DecideTest(GuidedModerationTestBase):
    def setUp(self):
        super().setUp()
        self.sent = []

    def send(self, recipient, subject, body):
        self.sent.append((recipient, subject, body))

    def decide(self, approve=True, subject='Subject', body='Body', **kwargs):
        kwargs.setdefault('send', self.send)
        return decide(
            self.facility_list,
            self.source,
            self.moderator,
            approve=approve,
            subject=subject,
            body=body,
            **kwargs,
        )

    def test_approving_removes_the_flagged_rows(self):
        flagged = self.item(0)
        clean = self.item(1)
        self.tag(flagged, self.po_box, field='address')

        _, removed, _ = self.decide()

        self.assertEqual(removed, [flagged.pk])
        flagged.refresh_from_db()
        clean.refresh_from_db()
        self.assertEqual(flagged.status, FacilityListItem.ITEM_REMOVED)
        self.assertEqual(clean.status, FacilityListItem.PARSED)

    def test_a_removed_row_records_why(self):
        flagged = self.item(0)
        self.tag(flagged, self.po_box, field='address')

        self.decide()

        flagged.refresh_from_db()
        self.assertEqual(
            flagged.processing_results[-1]['action'], 'item_removed'
        )
        self.assertFalse(flagged.processing_results[-1]['error'])

    def test_approving_a_list_with_nothing_to_remove_still_works(self):
        # Step 6 of the process: the moderator clicks Approve even when
        # "to remove" is empty.
        self.item(0)

        decided, removed, _ = self.decide()

        self.assertEqual(removed, [])
        self.assertEqual(decided.status, FacilityList.APPROVED)

    def test_rejecting_removes_nothing_and_deactivates_the_source(self):
        flagged = self.item(0)
        self.tag(flagged, self.po_box, field='address')

        decided, removed, _ = self.decide(approve=False)

        self.assertEqual(removed, [])
        flagged.refresh_from_db()
        self.assertEqual(flagged.status, FacilityListItem.PARSED)
        self.assertEqual(decided.status, FacilityList.REJECTED)
        self.source.refresh_from_db()
        self.assertFalse(self.source.is_active)

    def test_approving_leaves_the_source_active(self):
        self.item(0)

        self.decide()

        self.source.refresh_from_db()
        self.assertTrue(self.source.is_active)

    def test_the_email_is_sent_to_the_contributor(self):
        self.item(0)

        with self.captureOnCommitCallbacks(execute=True):
            self.decide(subject='Hello', body='Body text')

        self.assertEqual(
            self.sent, [('contributor@example.com', 'Hello', 'Body text')]
        )

    def test_what_was_sent_is_recorded_beside_what_was_generated(self):
        flagged = self.item(0)
        self.item(1)
        self.tag(flagged, self.po_box, field='address')

        with self.captureOnCommitCallbacks(execute=True):
            _, _, email = self.decide(
                subject='Edited', body='Edited body'
            )

        email.refresh_from_db()
        self.assertEqual(email.subject, 'Edited')
        self.assertIn('Test List', email.generated_subject)
        self.assertIn('PO box', email.generated_body)
        self.assertTrue(email.was_edited)
        self.assertEqual(email.rows_not_approved, 1)
        self.assertEqual(email.recipient, 'contributor@example.com')
        self.assertIsNotNone(email.sent_at)
        self.assertEqual(email.sent_by_id, self.moderator.pk)

    def test_an_unedited_draft_is_recorded_as_unedited(self):
        from api.list_automation.feedback_email import build_draft
        from api.list_automation.moderation import moderation_queryset

        self.item(0)
        draft = build_draft(
            self.facility_list, moderation_queryset(self.source)
        )

        _, _, email = self.decide(subject=draft.subject, body=draft.body)

        self.assertFalse(email.was_edited)

    def test_the_email_describes_the_list_before_the_rows_were_removed(self):
        # Built first on purpose: afterwards the removed rows are gone from
        # the counts, and the email would describe a list nobody saw.
        flagged = self.item(0)
        self.item(1)
        self.tag(flagged, self.po_box, field='address')

        _, _, email = self.decide()

        self.assertIn('1 of 2 rows were accepted', email.generated_body)

    def test_approved_rows_are_handed_on_only_after_the_removals_commit(
        self,
    ):
        from django.test import TestCase as DjangoTestCase

        self.assertTrue(issubclass(type(self), DjangoTestCase))
        flagged = self.item(0)
        self.item(1)
        self.tag(flagged, self.po_box, field='address')
        submitted = []

        self.decide(submit=submitted.append)

        # TestCase wraps each test in a transaction that never commits, so
        # an on_commit callback must not have run here. That it has not is
        # the point: the worker is handed the list after the removed rows
        # are really gone, not while they are still visible.
        self.assertEqual(submitted, [])

    def test_a_rejected_list_is_never_handed_on(self):
        self.item(0)
        submitted = []

        with self.captureOnCommitCallbacks(execute=True):
            self.decide(approve=False, submit=submitted.append)

        self.assertEqual(submitted, [])

    def test_an_approved_list_is_handed_on_once_committed(self):
        self.item(0)
        submitted = []

        with self.captureOnCommitCallbacks(execute=True):
            self.decide(submit=submitted.append)

        self.assertEqual(submitted, [self.facility_list])

    def test_nothing_is_sent_without_a_sender(self):
        self.item(0)

        _, _, email = self.decide(send=None)

        self.assertEqual(self.sent, [])
        self.assertIsNone(email.sent_at)

    def test_a_list_is_decided_only_once(self):
        self.item(0)
        self.decide()

        with self.assertRaises(DecisionError):
            self.decide()

        self.assertEqual(ListFeedbackEmail.objects.count(), 1)

    def test_a_rejected_list_cannot_then_be_approved(self):
        self.item(0)
        self.decide(approve=False)

        with self.assertRaises(DecisionError):
            self.decide(approve=True)

    def test_a_decision_taken_elsewhere_is_seen_under_the_lock(self):
        # The caller fetched this list before the lock existed. If the guard
        # trusted that copy, two moderators clicking Approve at the same
        # moment would both get through.
        self.item(0)
        FacilityList.objects.filter(pk=self.facility_list.pk).update(
            status=FacilityList.APPROVED
        )

        with self.assertRaises(DecisionError):
            self.decide()

        self.assertEqual(ListFeedbackEmail.objects.count(), 0)

    def test_approving_deactivates_the_source_of_the_list_it_replaces(self):
        old_list = FacilityList.objects.create(
            header='country,name,address',
            file_name='old.csv',
            name='Old List',
        )
        old_source = Source.objects.create(
            facility_list=old_list,
            source_type=Source.LIST,
            is_active=True,
            contributor=self.contributor,
        )
        self.facility_list.replaces = old_list
        self.facility_list.save()
        self.item(0)

        self.decide()

        old_source.refresh_from_db()
        self.assertFalse(old_source.is_active)

    def test_rejecting_lets_go_of_the_list_it_was_replacing(self):
        # Upload refuses a second replacement of the same list, so holding
        # the link would stop the contributor ever uploading the fix this
        # email asks them for.
        old_list = FacilityList.objects.create(
            header='country,name,address',
            file_name='old.csv',
            name='Old List',
        )
        Source.objects.create(
            facility_list=old_list,
            source_type=Source.LIST,
            contributor=self.contributor,
        )
        self.facility_list.replaces = old_list
        self.facility_list.save()
        self.item(0)

        self.decide(approve=False)

        self.facility_list.refresh_from_db()
        self.assertIsNone(self.facility_list.replaces_id)

    def test_a_row_that_failed_processing_is_left_as_it_is(self):
        broken = FacilityListItem.objects.create(
            name='', address='', country_code='BD', sector=['Apparel'],
            row_index=0, status=FacilityListItem.ERROR_PARSING,
            source=self.source, raw_data='bad',
        )
        self.tag(broken, self.missing_name, field='name')

        _, removed, _ = self.decide()

        broken.refresh_from_db()
        self.assertEqual(broken.status, FacilityListItem.ERROR_PARSING)
        self.assertEqual(removed, [])

    def test_a_row_already_removed_is_not_removed_twice(self):
        item = self.item(0)
        item.status = FacilityListItem.ITEM_REMOVED
        item.save()
        self.tag(item, self.po_box, field='address')
        before = len(item.processing_results)

        _, removed, _ = self.decide()

        item.refresh_from_db()
        self.assertEqual(removed, [])
        self.assertEqual(len(item.processing_results), before)

    def test_the_email_is_recorded_before_it_is_sent(self):
        self.item(0)

        with self.captureOnCommitCallbacks(execute=False):
            _, _, email = self.decide()
            # Still inside the transaction: the record exists, nothing has
            # left yet.
            self.assertIsNotNone(email.pk)
            self.assertEqual(self.sent, [])
            self.assertIsNone(email.sent_at)

    def test_the_email_goes_out_once_the_decision_commits(self):
        self.item(0)

        with self.captureOnCommitCallbacks(execute=True):
            _, _, email = self.decide(subject='Hi', body='There')

        email.refresh_from_db()
        self.assertEqual(
            self.sent, [('contributor@example.com', 'Hi', 'There')]
        )
        self.assertIsNotNone(email.sent_at)

    def test_a_rejection_email_never_claims_rows_were_published(self):
        flagged = self.item(0)
        self.item(1)
        self.tag(flagged, self.po_box, field='address')

        _, _, email = self.decide(approve=False)

        self.assertNotIn('were accepted', email.generated_body)
        self.assertIn('This list was not published', email.generated_body)
        self.assertIn('None of its 2 rows', email.generated_body)
        # Every row is coming back, not only the tagged one.
        self.assertEqual(email.rows_not_approved, 2)

    def test_a_rejection_email_still_names_the_errors_found(self):
        flagged = self.item(0)
        self.tag(flagged, self.po_box, field='address')

        _, _, email = self.decide(approve=False)

        self.assertIn(self.po_box.feedback_text, email.generated_body)

    def test_a_contributor_with_no_admin_does_not_stop_the_decision(self):
        self.item(0)
        self.source.contributor = None
        self.source.save()

        _, _, email = self.decide()

        self.assertEqual(self.sent, [])
        self.assertEqual(email.recipient, '')
        self.assertIsNone(email.sent_at)
        self.facility_list.refresh_from_db()
        self.assertEqual(self.facility_list.status, FacilityList.APPROVED)


class DecisionApiTest(APITestCase, GuidedModerationTestBase):
    def setUp(self):
        super().setUp()
        self.superuser_email = 'superuser@example.com'
        self.superuser_password = 'superuser'
        self.superuser = User.objects.create_superuser(
            self.superuser_email, self.superuser_password
        )
        self.flagged = self.item(0)
        self.clean = self.item(1)
        self.tag(self.flagged, self.po_box, field='address')
        self.approve_url = reverse(
            'facility-list-guided-moderation-approve',
            args=[self.facility_list.pk],
        )
        self.reject_url = reverse(
            'facility-list-guided-moderation-reject',
            args=[self.facility_list.pk],
        )

    def login(self):
        self.client.login(
            email=self.superuser_email, password=self.superuser_password
        )

    def post(self, url, **body):
        '''
        Make the request and run what it queued for commit.

        The test wraps each request in a transaction that never commits, so
        without this the email the decision scheduled on commit would never
        be delivered and the test would be asserting against a half-done
        decision.
        '''
        payload = {
            'subject': 'Subject',
            'body': 'Body',
            # The page gets this from the draft it is confirming. Defaulted
            # here so each test states only what it is about; the tests for
            # the check itself pass their own.
            'revision': moderation_revision(self.source),
        }
        payload.update(body)
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(
                url, json.dumps(payload), content_type='application/json'
            )

    def test_an_anonymous_request_is_refused(self):
        self.assertEqual(self.post(self.approve_url).status_code, 401)
        self.facility_list.refresh_from_db()
        self.assertEqual(self.facility_list.status, FacilityList.PENDING)

    def test_a_non_superuser_is_refused(self):
        self.user.set_password('contributor')
        self.user.save()
        self.client.login(
            email='contributor@example.com', password='contributor'
        )

        self.assertEqual(self.post(self.approve_url).status_code, 403)

    def test_an_unknown_list_is_not_found(self):
        self.login()
        url = reverse(
            'facility-list-guided-moderation-approve', args=[999999]
        )

        self.assertEqual(self.post(url).status_code, 404)

    def test_approving_removes_the_flagged_row_and_sends_the_email(self):
        self.login()

        response = self.post(
            self.approve_url, subject='Your list', body='Please fix row 2.'
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data['list']['status'], FacilityList.APPROVED)
        self.assertEqual(data['removed_item_ids'], [self.flagged.pk])
        self.assertTrue(data['feedback_email']['will_send'])
        self.assertEqual(len(mail.outbox), 1)
        self.assertIsNotNone(
            ListFeedbackEmail.objects.get().sent_at,
            'the record should say it went once the decision committed',
        )
        self.assertEqual(mail.outbox[0].subject, 'Your list')
        self.assertEqual(mail.outbox[0].to, ['contributor@example.com'])

    def test_rejecting_loads_nothing_and_sends_the_email(self):
        self.login()

        response = self.post(self.reject_url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()['list']['status'], FacilityList.REJECTED
        )
        self.assertEqual(response.json()['removed_item_ids'], [])
        self.flagged.refresh_from_db()
        self.assertEqual(self.flagged.status, FacilityListItem.PARSED)
        self.assertEqual(len(mail.outbox), 1)

    def test_a_missing_body_is_a_bad_request(self):
        self.login()

        response = self.client.post(
            self.approve_url,
            json.dumps({'subject': 'Only a subject'}),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(len(mail.outbox), 0)
        self.facility_list.refresh_from_db()
        self.assertEqual(self.facility_list.status, FacilityList.PENDING)

    def test_a_blank_body_is_a_bad_request(self):
        self.login()

        response = self.post(self.approve_url, body='   ')

        self.assertEqual(response.status_code, 400)
        self.assertEqual(len(mail.outbox), 0)

    def test_an_over_long_subject_is_a_bad_request(self):
        self.login()

        response = self.post(self.approve_url, subject='x' * 301)

        self.assertEqual(response.status_code, 400)

    def test_a_body_that_is_not_an_object_is_a_bad_request(self):
        self.login()

        response = self.client.post(
            self.approve_url,
            json.dumps(['nope']),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 400)

    def test_a_decision_without_a_revision_is_refused(self):
        # A confirmation that cannot say which draft it came from is the
        # case the check exists for, so it is refused rather than let
        # through unchecked.
        self.login()

        response = self.client.post(
            self.approve_url,
            json.dumps({'subject': 'Subject', 'body': 'Body'}),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn('revision', response.json()['detail'])
        self.facility_list.refresh_from_db()
        self.assertEqual(self.facility_list.status, FacilityList.PENDING)

    def test_a_list_that_moved_since_the_draft_is_not_decided(self):
        """
        The moderator reads the draft, edits it, and confirms some time
        later. If a tag moved in between, their wording describes a list
        that is not the one about to be decided - the contributor would be
        told a row could not be accepted while this very decision
        publishes it.
        """
        self.login()
        stale = moderation_revision(self.source)
        self.flagged.error_tags.all().delete()

        response = self.post(self.approve_url, revision=stale)

        self.assertEqual(response.status_code, 409)
        self.assertIn('changed', response.json()['detail'])
        self.facility_list.refresh_from_db()
        self.assertEqual(self.facility_list.status, FacilityList.PENDING)
        self.assertEqual(ListFeedbackEmail.objects.count(), 0)

    def test_the_fresh_revision_decides_the_list(self):
        self.login()
        self.flagged.error_tags.all().delete()

        response = self.post(
            self.approve_url, revision=moderation_revision(self.source)
        )

        self.assertEqual(response.status_code, 200)
        self.facility_list.refresh_from_db()
        self.assertEqual(self.facility_list.status, FacilityList.APPROVED)

    def test_deciding_twice_is_a_bad_request(self):
        self.login()
        self.post(self.approve_url)

        response = self.post(self.approve_url)

        self.assertEqual(response.status_code, 400)
        self.assertIn('already approved', response.json()['detail'])
        self.assertEqual(len(mail.outbox), 1)

    def test_a_refused_decision_sends_nothing_and_removes_nothing(self):
        self.login()

        self.post(self.approve_url, subject='')

        self.flagged.refresh_from_db()
        self.assertEqual(self.flagged.status, FacilityListItem.PARSED)
        self.assertEqual(ListFeedbackEmail.objects.count(), 0)
        self.assertEqual(len(mail.outbox), 0)
