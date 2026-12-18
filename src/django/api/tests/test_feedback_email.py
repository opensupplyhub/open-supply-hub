import json
from unittest.mock import patch

from django.urls import reverse
from rest_framework.test import APITestCase

from api.list_automation.feedback_email import MAX_ROWS_LISTED, build_draft
from api.list_automation.moderation import moderation_queryset
from api.models import (
    FacilityListItem,
    FacilityListItemErrorTag,
    ListErrorTag,
    ListFeedbackEmail,
    User,
)

from .test_list_moderation import GuidedModerationTestBase


class FeedbackEmailDraftTest(GuidedModerationTestBase):
    def draft(self):
        return build_draft(
            self.facility_list, moderation_queryset(self.source)
        )

    def test_a_list_with_nothing_to_fix_says_so(self):
        self.item(0)
        self.item(1)

        draft = self.draft()

        self.assertEqual(draft.rows_not_approved, 0)
        self.assertEqual(draft.groups, [])
        self.assertIn('All 2 rows were accepted', draft.body)
        self.assertIn('nothing you need to do', draft.body)

    def test_no_row_is_called_published_yet(self):
        # Approval queues the geocode and match jobs and this email goes out
        # as soon as that commits, so nothing in it is on OS Hub when the
        # contributor reads it. Saying rows "were published" would be a
        # promise the moderator cannot keep by pressing Approve.
        self.item(0)
        self.item(1, name='Bad Row')
        self.tag(
            FacilityListItem.objects.get(row_index=1),
            self.po_box,
            field='address',
        )

        body = self.draft().body

        self.assertNotIn('were published', body)
        self.assertNotIn('are published', body)
        self.assertIn('being published now', body)

    def test_the_subject_names_the_list(self):
        self.item(0)

        self.assertIn('Test List', self.draft().subject)

    def test_a_critical_tag_becomes_a_section_of_the_email(self):
        flagged = self.item(0)
        self.item(1)
        self.tag(flagged, self.po_box, field='address')

        draft = self.draft()

        self.assertEqual(draft.rows_not_approved, 1)
        self.assertEqual(len(draft.groups), 1)
        group = draft.groups[0]
        self.assertEqual(group.code, 'address_po_box')
        self.assertEqual(group.row_numbers, [2])
        self.assertIn(self.po_box.feedback_text, draft.body)
        self.assertIn('1 of 2 rows were accepted', draft.body)

    def test_a_row_left_with_a_note_is_named_in_the_email(self):
        # Approving removes a row still carrying a note, so its contributor
        # is told which row and why. A note has no wording of its own, so
        # its label is what the email says.
        item = self.item(0)
        self.tag(item, self.spelling, field='name')

        draft = self.draft()

        self.assertEqual(draft.rows_not_approved, 1)
        self.assertEqual(draft.groups[0].row_numbers, [2])
        self.assertIn(self.spelling.label, draft.body)

    def test_rows_are_numbered_as_the_uploaded_file_numbers_them(self):
        # row_index 0 is the first data row, which is row 2 of the file.
        first = self.item(0)
        third = self.item(2)
        self.tag(first, self.po_box)
        self.tag(third, self.po_box)

        self.assertEqual(self.draft().groups[0].row_numbers, [2, 4])

    def test_one_error_on_many_rows_is_written_once(self):
        for index in range(3):
            item = self.item(index)
            self.tag(item, self.po_box, field='address')

        draft = self.draft()

        self.assertEqual(len(draft.groups), 1)
        self.assertEqual(draft.groups[0].row_numbers, [2, 3, 4])
        self.assertEqual(draft.body.count(self.po_box.feedback_text), 1)
        self.assertIn('Rows 2, 3, 4', draft.body)

    def test_a_single_row_reads_as_a_single_row(self):
        item = self.item(0)
        self.tag(item, self.po_box)

        self.assertIn('Row 2.', self.draft().body)

    def test_a_very_long_row_list_is_cut_off(self):
        for index in range(MAX_ROWS_LISTED + 5):
            self.tag(self.item(index), self.po_box)

        body = self.draft().body

        self.assertIn('and 5 more', body)

    def test_the_same_code_on_two_columns_lists_the_row_once(self):
        item = self.item(0)
        self.tag(item, self.po_box, field='address')
        self.tag(item, self.po_box, field='address_line_2')

        self.assertEqual(self.draft().groups[0].row_numbers, [2])

    def test_groups_follow_the_order_the_rows_appear_in(self):
        self.tag(self.item(0), self.missing_name, field='name')
        self.tag(self.item(1), self.po_box, field='address')

        self.assertEqual(
            [group.code for group in self.draft().groups],
            ['missing_name', 'address_po_box'],
        )

    def test_a_tag_with_no_wording_is_reported_not_silently_dropped(self):
        ListErrorTag.objects.filter(code='address_po_box').update(
            feedback_text=''
        )
        item = self.item(0)
        self.tag(item, self.po_box, field='address')

        draft = self.draft()

        self.assertEqual(draft.codes_without_wording, ['address_po_box'])
        self.assertEqual(draft.groups, [])
        # The row still counts as one the contributor must act on, even
        # though the email cannot say why.
        self.assertEqual(draft.rows_not_approved, 1)

    def test_a_moderator_added_tag_reads_the_same_as_an_automated_one(self):
        item = self.item(0)
        self.tag(
            item,
            self.po_box,
            field='address',
            source=FacilityListItemErrorTag.Source.MODERATOR,
        )

        self.assertEqual(self.draft().groups[0].code, 'address_po_box')

    def test_rows_held_back_with_no_wording_do_not_promise_reasons(self):
        # Widening is_critical is a catalog UPDATE, so an entry can become
        # critical before anyone writes its contributor wording. The email
        # must not say reasons follow and then list none.
        ListErrorTag.objects.filter(code='address_po_box').update(
            feedback_text=''
        )
        self.tag(self.item(0), self.po_box, field='address')
        self.item(1)

        body = self.draft().body

        self.assertNotIn('for the reasons below', body)
        self.assertIn('could not be accepted yet.', body)
        self.assertIn('will be in touch', body)

    def test_a_row_that_failed_processing_is_not_called_published(self):
        self.item(0)
        FacilityListItem.objects.create(
            name='Broken', address='', country_code='BD', sector=['Apparel'],
            row_index=1, status=FacilityListItem.ERROR_PARSING,
            source=self.source, raw_data='bad',
        )

        draft = self.draft()

        self.assertEqual(draft.failed_rows, 1)
        self.assertEqual(draft.rows_not_approved, 0)
        self.assertNotIn('All 2 rows were accepted', draft.body)
        self.assertIn('1 of 2 rows were accepted', draft.body)
        self.assertIn('could not be processed at all', draft.body)

    def test_a_failed_row_is_not_counted_against_the_published_total(self):
        self.tag(self.item(0), self.po_box, field='address')
        self.item(1)
        FacilityListItem.objects.create(
            name='Broken', address='', country_code='BD', sector=['Apparel'],
            row_index=2, status=FacilityListItem.ERROR_MATCHING,
            source=self.source, raw_data='bad',
        )

        draft = self.draft()

        # 3 rows: one published, one to fix, one that never got that far.
        self.assertEqual(draft.failed_rows, 1)
        self.assertEqual(draft.rows_not_approved, 1)
        self.assertIn('1 of 3 rows were accepted', draft.body)

    def test_a_clean_list_still_reads_as_a_clean_list(self):
        self.item(0)
        self.item(1)

        self.assertIn('All 2 rows were accepted', self.draft().body)

    def test_the_email_invites_a_reply(self):
        self.tag(self.item(0), self.po_box)

        self.assertIn('reply to this email', self.draft().body)


class FeedbackEmailDraftApiTest(APITestCase, GuidedModerationTestBase):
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
        self.url = reverse(
            'facility-list-guided-moderation-feedback-email',
            args=[self.facility_list.pk],
        )
        self.remove_url = reverse(
            'facility-list-guided-moderation-remove-tag',
            args=[self.facility_list.pk],
        )

    def login(self):
        self.client.login(
            email=self.superuser_email, password=self.superuser_password
        )

    def test_an_anonymous_request_is_refused(self):
        self.assertEqual(self.client.get(self.url).status_code, 401)

    def test_a_non_superuser_is_refused(self):
        self.user.set_password('contributor')
        self.user.save()
        self.client.login(
            email='contributor@example.com', password='contributor'
        )

        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_an_unknown_list_is_not_found(self):
        self.login()
        url = reverse(
            'facility-list-guided-moderation-feedback-email', args=[999999]
        )

        self.assertEqual(self.client.get(url).status_code, 404)

    def test_the_draft_describes_the_unapproved_rows(self):
        self.login()

        data = self.client.get(self.url).json()

        self.assertEqual(data['rows_not_approved'], 1)
        self.assertEqual(len(data['groups']), 1)
        self.assertEqual(data['groups'][0]['code'], 'address_po_box')
        self.assertEqual(data['groups'][0]['row_numbers'], [2])
        self.assertEqual(data['groups'][0]['row_count'], 1)
        self.assertIn('Test List', data['subject'])

    def test_the_draft_follows_a_moderator_override(self):
        # The email is rebuilt from the tags each time, so it can never
        # describe a different split from the one on the page.
        self.login()
        self.client.post(
            self.remove_url,
            json.dumps({
                'item_ids': [self.flagged.pk], 'code': 'address_po_box',
            }),
            content_type='application/json',
        )

        data = self.client.get(self.url).json()

        self.assertEqual(data['rows_not_approved'], 0)
        self.assertEqual(data['groups'], [])
        self.assertIn('All 2 rows were accepted', data['body'])

    def test_a_list_over_the_row_cap_is_refused(self):
        # The sibling endpoints refuse an unrenderable list rather than
        # build a response nothing can read; this one must too.
        self.login()

        with patch(
            'api.views.facility.guided_moderation_view.MAX_MODERATION_ROWS',
            1,
        ):
            response = self.client.get(self.url)

        self.assertEqual(response.status_code, 400)
        self.assertIn('does not paginate', response.json()['detail'])

    def test_the_reject_draft_does_not_claim_rows_were_published(self):
        self.login()

        data = self.client.get(self.url, {'decision': 'reject'}).json()

        self.assertEqual(data['decision'], 'reject')
        self.assertNotIn('were accepted', data['body'])
        self.assertIn('This list was not published', data['body'])
        # Nothing went out, so every row comes back, not only the tagged one.
        self.assertEqual(data['rows_not_approved'], 2)

    def test_the_approve_draft_is_the_default(self):
        self.login()

        data = self.client.get(self.url).json()

        self.assertEqual(data['decision'], 'approve')
        self.assertIn('1 of 2 rows were accepted', data['body'])

    def test_an_unknown_decision_is_a_bad_request(self):
        self.login()

        response = self.client.get(self.url, {'decision': 'maybe'})

        self.assertEqual(response.status_code, 400)

    def test_asking_twice_changes_nothing(self):
        self.login()

        first = self.client.get(self.url).json()
        second = self.client.get(self.url).json()

        self.assertEqual(first, second)


class ListFeedbackEmailModelTest(GuidedModerationTestBase):
    def record(self, **kwargs):
        return ListFeedbackEmail.objects.create(
            facility_list=self.facility_list,
            decision=ListFeedbackEmail.Decision.APPROVED,
            subject='Subject',
            body='Body',
            **kwargs,
        )

    def test_an_untouched_draft_does_not_read_as_edited(self):
        record = self.record(
            generated_subject='Subject', generated_body='Body'
        )

        self.assertFalse(record.was_edited)

    def test_a_changed_body_reads_as_edited(self):
        record = self.record(
            generated_subject='Subject', generated_body='Something else'
        )

        self.assertTrue(record.was_edited)

    def test_a_record_with_no_generated_wording_cannot_answer(self):
        # Reporting True here would inflate the signal this model exists to
        # produce, so it says it does not know instead.
        self.assertIsNone(self.record().was_edited)
