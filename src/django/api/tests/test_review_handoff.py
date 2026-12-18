from unittest.mock import patch

from django.test import TestCase
from waffle.testutils import override_switch

from api.list_automation.auto_approval import SWITCH as AUTO_APPROVAL_SWITCH
from api.list_automation.feature import SWITCH as GUIDED_MODERATION_SWITCH
from api.list_automation.review_handoff import (
    build_review_handoff,
    hand_off_review,
    on_review_closed,
)
from api.models import (
    Contributor,
    FacilityList,
    FacilityListItem,
    FacilityListItemErrorTag,
    Source,
    User,
)
from api.models.facility.list_cleaning_run import (
    ListCleaningRun,
    ListCleaningSuggestion,
)
from api.services.list_cleaning.service import (
    record_decisions,
    start_run,
    submit_run,
)

ROWS = (
    ('Viet Nam', 'Thanh Cong Textile',
     '36 Tay Thanh Street, Ho Chi Minh City, Vietnam'),
    ('Bangladesh', 'ABC Garments', 'PO Box 41, Dhaka'),
    ('India', 'Sunrise Mills', '12 Industrial Estate Road, Tiruppur 641604'),
)


class ReviewHandoffTestBase(TestCase):
    def setUp(self):
        # Approval hands rows to AWS Batch; these tests only check that it
        # was asked to.
        patcher = patch('api.aws_batch.submit_jobs')
        self.submit_jobs = patcher.start()
        self.addCleanup(patcher.stop)
        self.user = User.objects.create(email='owner@example.com')
        self.contributor = Contributor.objects.create(
            admin=self.user,
            name='Owner',
            contrib_type=Contributor.OTHER_CONTRIB_TYPE,
        )
        self.facility_list = FacilityList.objects.create(
            header='country,name,address',
            file_name='list.csv',
            name='Spring list',
        )
        self.source = Source.objects.create(
            source_type=Source.LIST,
            facility_list=self.facility_list,
            contributor=self.contributor,
        )
        self.items = [
            FacilityListItem.objects.create(
                source=self.source,
                row_index=index,
                raw_data=f'"{country}","{name}","{address}"',
                raw_json={
                    'country': country, 'name': name, 'address': address,
                },
                name=name,
                address=address,
                country_code='VN',
                sector=['Apparel'],
                status=FacilityListItem.PARSED,
            )
            for index, (country, name, address) in enumerate(ROWS)
        ]
        self.po_box_row = self.items[1]

    def review(self):
        '''A finished run of the checks, with the review still open.'''
        run = start_run(
            self.facility_list, runner_name='stub', force=True
        )
        self.assertEqual(run.status, ListCleaningRun.COMPLETE)
        return run

    def tags(self, item):
        return set(
            FacilityListItemErrorTag.objects
            .filter(facility_list_item=item)
            .values_list('error_tag__code', flat=True)
        )

    def po_box_finding(self, run):
        return run.suggestions.get(
            facility_list_item=self.po_box_row,
            code='address_po_box',
        )


class BuildReviewHandoffTest(ReviewHandoffTestBase):
    def test_it_covers_every_row_numbered_as_the_file_is(self):
        run = self.review()

        payload = build_review_handoff(self.facility_list, run)

        self.assertEqual(payload['list_id'], str(self.facility_list.pk))
        # The header is row 1, so three data rows are rows 2 to 4.
        self.assertEqual([row['row'] for row in payload['rows']], [2, 3, 4])

    def test_a_finding_becomes_a_tag_on_its_own_row(self):
        run = self.review()

        payload = build_review_handoff(self.facility_list, run)

        by_row = {row['row']: row['tags'] for row in payload['rows']}
        self.assertIn(
            ('address_po_box', 'address'),
            {(tag['code'], tag['field']) for tag in by_row[3]},
        )
        self.assertNotIn(
            'address_po_box', {tag['code'] for tag in by_row[2]}
        )

    def test_an_edited_finding_still_stands_and_says_what_changed(self):
        run = self.review()
        finding = self.po_box_finding(run)
        record_decisions(run, [{
            'id': finding.id,
            'decision': ListCleaningSuggestion.EDITED,
            'value': '41 Mill Road, Dhaka',
        }], self.user)
        submit_run(run, self.user)

        payload = build_review_handoff(self.facility_list, run)

        tag = next(
            tag for tag in payload['rows'][1]['tags']
            if tag['code'] == 'address_po_box'
        )
        self.assertIn('PO Box 41, Dhaka', tag['note'])
        self.assertIn('41 Mill Road, Dhaka', tag['note'])
        self.assertIn('not been checked again', tag['note'])

    def test_a_row_the_contributor_removed_carries_nothing(self):
        run = self.review()
        self.po_box_row.status = FacilityListItem.ITEM_REMOVED
        self.po_box_row.save()

        payload = build_review_handoff(self.facility_list, run)

        self.assertEqual(payload['rows'][1]['tags'], [])


@override_switch(GUIDED_MODERATION_SWITCH, active=True)
class HandOffReviewTest(ReviewHandoffTestBase):
    def test_submitting_a_review_tags_the_rows(self):
        run = self.review()

        with self.captureOnCommitCallbacks(execute=True):
            submit_run(run, self.user)

        self.assertIn('address_po_box', self.tags(self.po_box_row))
        self.assertNotIn('address_po_box', self.tags(self.items[0]))
        tag = FacilityListItemErrorTag.objects.get(
            facility_list_item=self.po_box_row,
            error_tag__code='address_po_box',
        )
        self.assertEqual(
            tag.source, FacilityListItemErrorTag.Source.AUTOMATED
        )

    def test_the_list_waits_for_a_moderator_without_auto_approval(self):
        run = self.review()

        with self.captureOnCommitCallbacks(execute=True):
            submit_run(run, self.user)

        self.facility_list.refresh_from_db()
        self.assertEqual(self.facility_list.status, FacilityList.PENDING)

    @override_switch(AUTO_APPROVAL_SWITCH, active=True)
    def test_with_auto_approval_clean_rows_go_and_flagged_rows_wait(self):
        run = self.review()

        with self.captureOnCommitCallbacks(execute=True):
            submit_run(run, self.user)

        self.facility_list.refresh_from_db()
        self.assertEqual(self.facility_list.status, FacilityList.APPROVED)
        self.po_box_row.refresh_from_db()
        self.assertEqual(
            self.po_box_row.status, FacilityListItem.ITEM_PENDING
        )
        self.items[0].refresh_from_db()
        self.assertEqual(self.items[0].status, FacilityListItem.PARSED)
        self.submit_jobs.assert_called_once()

    @override_switch(AUTO_APPROVAL_SWITCH, active=True)
    def test_a_row_edited_in_the_review_is_still_held(self):
        run = self.review()
        record_decisions(run, [{
            'id': self.po_box_finding(run).id,
            'decision': ListCleaningSuggestion.EDITED,
            'value': '41 Mill Road, Dhaka',
        }], self.user)

        with self.captureOnCommitCallbacks(execute=True):
            submit_run(run, self.user)

        self.po_box_row.refresh_from_db()
        self.assertEqual(self.po_box_row.address, '41 Mill Road, Dhaka')
        self.assertEqual(
            self.po_box_row.status, FacilityListItem.ITEM_PENDING
        )

    def test_a_review_whose_checks_failed_is_not_handed_off(self):
        run = self.review()
        submit_run(run, self.user)
        run.status = ListCleaningRun.FAILED
        run.save()

        self.assertIsNone(hand_off_review(run))

    def test_a_missing_review_is_ignored(self):
        self.assertIsNone(on_review_closed(0))


class SwitchOffTest(ReviewHandoffTestBase):
    def test_nothing_is_tagged_while_the_feature_is_off(self):
        run = self.review()

        with self.captureOnCommitCallbacks(execute=True):
            submit_run(run, self.user)

        self.assertFalse(FacilityListItemErrorTag.objects.exists())


@override_switch(GUIDED_MODERATION_SWITCH, active=True)
@override_switch(AUTO_APPROVAL_SWITCH, active=True)
class RowsWaitingFilterTest(ReviewHandoffTestBase):
    '''A moderator can find an approved list that is still holding rows.'''

    def lists(self, status):
        moderator = User.objects.create(
            email='admin@example.com', is_superuser=True, is_staff=True
        )
        self.client.force_login(moderator)
        response = self.client.get(
            '/api/admin-facility-lists/',
            {'status': status, 'match_responsibility': 'moderator'},
        )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        rows = body['results'] if isinstance(body, dict) else body
        return [row['id'] for row in rows]

    def test_a_list_holding_rows_is_listed(self):
        with self.captureOnCommitCallbacks(execute=True):
            submit_run(self.review(), self.user)

        self.assertEqual(
            self.lists('ROWS_WAITING'), [self.facility_list.pk]
        )

    def test_a_list_with_nothing_held_is_not(self):
        self.po_box_row.delete()
        with self.captureOnCommitCallbacks(execute=True):
            submit_run(self.review(), self.user)

        self.assertEqual(self.lists('ROWS_WAITING'), [])


class PossibleDuplicateTest(ReviewHandoffTestBase):
    def add(self, index, name, address):
        return FacilityListItem.objects.create(
            source=self.source,
            row_index=index,
            raw_data=f'"India","{name}","{address}"',
            raw_json={'country': 'India', 'name': name, 'address': address},
            name=name,
            address=address,
            country_code='IN',
            sector=['Apparel'],
            status=FacilityListItem.PARSED,
        )

    def duplicate_rows(self, payload):
        return [
            row['row'] for row in payload['rows']
            if any(tag['code'] == 'possible_duplicate' for tag in row['tags'])
        ]

    def test_two_spellings_of_one_place_are_both_tagged(self):
        self.add(3, 'Sunrise Mills Pvt Ltd',
                 '12 Industrial Estate Road, Tiruppur 641604')
        run = self.review()

        payload = build_review_handoff(self.facility_list, run)

        # Row 4 is "Sunrise Mills" and row 5 the same place with Pvt Ltd.
        self.assertEqual(self.duplicate_rows(payload), [4, 5])
        tag = next(
            tag for tag in payload['rows'][2]['tags']
            if tag['code'] == 'possible_duplicate'
        )
        self.assertIn('row 5', tag['note'])

    def test_the_same_name_somewhere_else_is_not_a_duplicate(self):
        self.add(3, 'Sunrise Mills', '99 Other Road, Chennai 600001')
        run = self.review()

        payload = build_review_handoff(self.facility_list, run)

        self.assertEqual(self.duplicate_rows(payload), [])

    @override_switch(GUIDED_MODERATION_SWITCH, active=True)
    @override_switch(AUTO_APPROVAL_SWITCH, active=True)
    def test_both_rows_are_held_for_a_moderator_to_choose(self):
        twin = self.add(3, 'Sunrise Mills Pvt Ltd',
                        '12 Industrial Estate Road, Tiruppur 641604')
        run = self.review()

        with self.captureOnCommitCallbacks(execute=True):
            submit_run(run, self.user)

        for item in (self.items[2], twin):
            item.refresh_from_db()
            self.assertEqual(item.status, FacilityListItem.ITEM_PENDING)
        self.items[0].refresh_from_db()
        self.assertEqual(self.items[0].status, FacilityListItem.PARSED)
