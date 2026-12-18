import json
from unittest.mock import patch

from django.urls import reverse
from rest_framework.test import APITestCase

from django.contrib.gis.geos import Point

from api.models import (
    Facility,
    FacilityList,
    FacilityListItem,
    FacilityMatch,
    FacilityListItemErrorTag,
    ListErrorTag,
    ListModerationOverride,
    User,
)

from .test_list_moderation import GuidedModerationTestBase


class GuidedModerationApiTest(APITestCase, GuidedModerationTestBase):
    def setUp(self):
        super().setUp()
        self.superuser_email = 'superuser@example.com'
        self.superuser_password = 'superuser'
        self.superuser = User.objects.create_superuser(
            self.superuser_email, self.superuser_password
        )
        self.flagged = self.item(0, name='Flagged Facility')
        self.flagged.raw_json = {
            'country': 'BD',
            'name': 'Flagged Facility',
            'address': 'PO Box 12',
        }
        self.flagged.save()
        self.clean = self.item(1, name='Clean Facility')
        self.tag(
            self.flagged,
            self.po_box,
            field='address',
            source=FacilityListItemErrorTag.Source.AUTOMATED,
        )
        self.url = reverse(
            'facility-list-guided-moderation',
            args=[self.facility_list.pk],
        )
        self.add_url = reverse(
            'facility-list-guided-moderation-add-tag',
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
        url = reverse('facility-list-guided-moderation', args=[999999])

        self.assertEqual(self.client.get(url).status_code, 404)

    def test_the_list_opens_split_in_two(self):
        self.login()

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data['counts']['total'], 2)
        self.assertEqual(data['counts']['to_remove'], 1)
        self.assertEqual(data['counts']['to_approve'], 1)
        self.assertEqual(data['to_remove'][0]['id'], self.flagged.pk)
        self.assertEqual(data['to_approve'][0]['id'], self.clean.pk)

    def test_a_row_carries_its_tags_and_submitted_columns(self):
        self.login()

        row = self.client.get(self.url).json()['to_remove'][0]

        self.assertEqual(row['columns']['address'], 'PO Box 12')
        self.assertEqual(len(row['tags']), 1)
        self.assertEqual(row['tags'][0]['code'], 'address_po_box')
        self.assertTrue(row['tags'][0]['is_critical'])
        self.assertEqual(row['tags'][0]['source'], 'AUTOMATED')

    def test_the_response_carries_the_catalog_and_header(self):
        self.login()

        data = self.client.get(self.url).json()

        self.assertEqual(data['columns'], ['country', 'name', 'address'])
        codes = {tag['code'] for tag in data['catalog']}
        self.assertIn('address_po_box', codes)
        self.assertEqual(len(codes), ListErrorTag.objects.count())

    def test_a_retired_tag_is_not_offered(self):
        self.login()
        ListErrorTag.objects.filter(code='missing_name').update(
            is_active=False
        )

        data = self.client.get(self.url).json()

        self.assertNotIn(
            'missing_name', {tag['code'] for tag in data['catalog']}
        )

    def test_adding_a_tag_moves_a_row_and_returns_both_sections(self):
        self.login()

        response = self.client.post(
            self.add_url,
            json.dumps({
                'item_ids': [self.clean.pk],
                'code': 'missing_name',
                'field': 'name',
            }),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data['changed'], [self.clean.pk])
        self.assertEqual(data['counts']['to_remove'], 2)
        self.assertEqual(data['counts']['to_approve'], 0)

    def test_removing_a_tag_moves_a_row_back(self):
        self.login()

        response = self.client.post(
            self.remove_url,
            json.dumps({
                'item_ids': [self.flagged.pk],
                'code': 'address_po_box',
            }),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data['changed'], [self.flagged.pk])
        self.assertEqual(data['counts']['to_remove'], 0)
        self.assertEqual(data['counts']['to_approve'], 2)

    def test_the_override_names_the_signed_in_moderator(self):
        self.login()

        self.client.post(
            self.remove_url,
            json.dumps({
                'item_ids': [self.flagged.pk],
                'code': 'address_po_box',
            }),
            content_type='application/json',
        )

        self.assertEqual(
            ListModerationOverride.objects.get().moderator_id,
            self.superuser.pk,
        )

    def test_an_unknown_code_is_a_bad_request(self):
        self.login()

        response = self.client.post(
            self.add_url,
            json.dumps({'item_ids': [self.clean.pk], 'code': 'nope'}),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 400)

    def test_an_empty_batch_is_a_bad_request(self):
        self.login()

        response = self.client.post(
            self.add_url,
            json.dumps({'item_ids': [], 'code': 'missing_name'}),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 400)

    def test_a_missing_code_is_a_bad_request(self):
        self.login()

        response = self.client.post(
            self.add_url,
            json.dumps({'item_ids': [self.clean.pk]}),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 400)

    def test_item_ids_must_be_integers(self):
        self.login()

        response = self.client.post(
            self.add_url,
            json.dumps({
                'item_ids': [str(self.clean.pk)], 'code': 'missing_name',
            }),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 400)

    def test_a_refused_batch_changes_nothing(self):
        self.login()

        self.client.post(
            self.add_url,
            json.dumps({
                'item_ids': [self.clean.pk, 999999], 'code': 'missing_name',
            }),
            content_type='application/json',
        )

        self.assertEqual(
            FacilityListItemErrorTag.objects.filter(
                facility_list_item=self.clean
            ).count(),
            0,
        )

    def test_a_non_string_code_is_a_bad_request(self):
        self.login()

        response = self.client.post(
            self.add_url,
            json.dumps({'item_ids': [self.clean.pk], 'code': ['nope']}),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 400)

    def test_an_over_long_field_is_a_bad_request(self):
        self.login()

        response = self.client.post(
            self.add_url,
            json.dumps({
                'item_ids': [self.clean.pk],
                'code': 'missing_name',
                'field': 'x' * 101,
            }),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            FacilityListItemErrorTag.objects.filter(
                facility_list_item=self.clean
            ).count(),
            0,
        )

    def test_a_non_string_note_is_a_bad_request(self):
        self.login()

        response = self.client.post(
            self.add_url,
            json.dumps({
                'item_ids': [self.clean.pk],
                'code': 'missing_name',
                'note': {'oops': True},
            }),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 400)

    def test_a_body_that_is_not_an_object_is_a_bad_request(self):
        self.login()

        response = self.client.post(
            self.add_url,
            json.dumps([self.clean.pk]),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 400)

    def test_a_list_over_the_row_cap_is_refused(self):
        self.login()

        with patch(
            'api.views.facility.guided_moderation_view.'
            'MAX_MODERATION_ROWS',
            1,
        ):
            get_response = self.client.get(self.url)
            post_response = self.client.post(
                self.add_url,
                json.dumps({
                    'item_ids': [self.clean.pk], 'code': 'missing_name',
                }),
                content_type='application/json',
            )

        self.assertEqual(get_response.status_code, 400)
        self.assertIn('does not paginate', get_response.json()['detail'])
        self.assertEqual(post_response.status_code, 400)
        self.assertEqual(ListModerationOverride.objects.count(), 0)

    def test_a_long_list_holding_one_row_can_still_be_released(self):
        '''
        The worst case the cap used to create. A list over the limit that
        the automation approved on its own, holding a single row: guided
        moderation refused to open it and refused the tag change that
        would have let the row go, so nothing could ever release it.

        Only the held rows are rendered for a releasing list, so the cap
        now measures what the response actually carries.
        '''
        self.login()
        self.flagged.status = FacilityListItem.ITEM_PENDING
        self.flagged.save()
        self.facility_list.status = FacilityList.APPROVED
        self.facility_list.save()

        with patch(
            'api.views.facility.guided_moderation_view.'
            'MAX_MODERATION_ROWS',
            1,
        ):
            get_response = self.client.get(self.url)
            post_response = self.client.post(
                self.remove_url,
                json.dumps({
                    'item_ids': [self.flagged.pk],
                    'code': 'address_po_box',
                }),
                content_type='application/json',
            )

        self.assertEqual(get_response.status_code, 200)
        self.assertEqual(post_response.status_code, 200)
        self.assertEqual(post_response.json()['released'], [self.flagged.pk])
        self.flagged.refresh_from_db()
        self.assertEqual(self.flagged.status, FacilityListItem.PARSED)

    def test_a_post_is_refused_for_an_anonymous_user(self):
        response = self.client.post(
            self.add_url,
            json.dumps({'item_ids': [self.clean.pk], 'code': 'missing_name'}),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 401)
        self.assertEqual(ListModerationOverride.objects.count(), 0)


class ReleasingListPayloadTest(APITestCase, GuidedModerationTestBase):
    '''
    What the page is told about a v2 list that is approved but still
    holding rows. The page has no other way to tell such a list from a v1
    list whose rows have all gone, and it reads APPROVED as finished.
    '''

    def setUp(self):
        super().setUp()
        self.superuser = User.objects.create_superuser(
            'superuser@example.com', 'superuser'
        )
        self.client.login(
            email='superuser@example.com', password='superuser'
        )
        self.held = self.item(0, name='Held Facility')
        self.gone = self.item(1, name='Published Facility')
        self.tag(
            self.held,
            self.po_box,
            field='address',
            source=FacilityListItemErrorTag.Source.AUTOMATED,
        )
        self.url = reverse(
            'facility-list-guided-moderation',
            args=[self.facility_list.pk],
        )
        self.remove_url = reverse(
            'facility-list-guided-moderation-remove-tag',
            args=[self.facility_list.pk],
        )

    def approve_with_the_row_held(self):
        self.held.status = FacilityListItem.ITEM_PENDING
        self.held.save()
        self.facility_list.status = FacilityList.APPROVED
        self.facility_list.save()

    def test_a_list_being_moderated_is_not_releasing(self):
        data = self.client.get(self.url).json()

        self.assertFalse(data['list']['still_releasing'])
        self.assertEqual(data['counts']['waiting'], 0)

    def test_an_approved_list_holding_a_row_is_releasing(self):
        self.approve_with_the_row_held()

        data = self.client.get(self.url).json()

        self.assertEqual(data['list']['status'], FacilityList.APPROVED)
        self.assertTrue(data['list']['still_releasing'])
        self.assertEqual(data['counts']['waiting'], 1)

    def test_an_approved_list_holding_nothing_is_not_releasing(self):
        self.facility_list.status = FacilityList.APPROVED
        self.facility_list.save()

        data = self.client.get(self.url).json()

        self.assertFalse(data['list']['still_releasing'])
        self.assertEqual(data['counts']['waiting'], 0)

    def test_a_rejected_list_is_not_releasing(self):
        self.held.status = FacilityListItem.ITEM_PENDING
        self.held.save()
        self.facility_list.status = FacilityList.REJECTED
        self.facility_list.save()

        data = self.client.get(self.url).json()

        self.assertFalse(data['list']['still_releasing'])
        # The row is still held, and still reported as such: a rejected
        # list is closed, but saying nothing waits would be untrue.
        self.assertEqual(data['counts']['waiting'], 1)

    def test_a_tag_change_reports_the_list_as_it_now_stands(self):
        '''
        Releasing the last held row ends the releasing phase, and the page
        has to be told, or it goes on offering a mode the server has left.
        '''
        self.approve_with_the_row_held()

        response = self.client.post(
            self.remove_url,
            json.dumps({
                'item_ids': [self.held.pk], 'code': 'address_po_box',
            }),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data['released'], [self.held.pk])
        self.assertFalse(data['list']['still_releasing'])
        self.assertEqual(data['counts']['waiting'], 0)

    def test_a_tag_change_leaving_a_row_held_stays_releasing(self):
        other = self.item(2, name='Other Held Facility')
        self.tag(
            other,
            self.po_box,
            field='address',
            source=FacilityListItemErrorTag.Source.AUTOMATED,
        )
        other.status = FacilityListItem.ITEM_PENDING
        other.save()
        self.approve_with_the_row_held()

        data = self.client.post(
            self.remove_url,
            json.dumps({
                'item_ids': [self.held.pk], 'code': 'address_po_box',
            }),
            content_type='application/json',
        ).json()

        self.assertTrue(data['list']['still_releasing'])
        self.assertEqual(data['counts']['waiting'], 1)

    def test_a_held_row_carries_its_status_to_the_page(self):
        '''
        The page decides which checkboxes work from the row's status, so a
        held row has to be distinguishable from one that has gone out.
        '''
        self.approve_with_the_row_held()

        data = self.client.get(self.url).json()

        statuses = {
            row['id']: row['status']
            for row in data['to_remove'] + data['to_approve']
        }
        self.assertEqual(
            statuses[self.held.pk], FacilityListItem.ITEM_PENDING
        )

    def test_a_releasing_list_sends_only_the_rows_still_held(self):
        '''
        The published rows went out when the list was approved and nothing
        on this page can act on them - the page already refuses to offer a
        checkbox on one. Sending them made a long list unopenable at the
        one moment a moderator needed it: a list over the row limit that
        was auto-approved holding a single row could not be opened, so the
        tag could not be removed and the row could never be released.
        '''
        self.approve_with_the_row_held()

        data = self.client.get(self.url).json()

        sent = {row['id'] for row in data['to_remove'] + data['to_approve']}
        self.assertEqual(sent, {self.held.pk})

    def publish(self, item):
        '''
        Put a row on Open Supply Hub the way matching does, so that taking
        it back off has something to deactivate.
        '''
        item.status = FacilityListItem.CONFIRMED_MATCH
        item.save()
        facility = Facility.objects.create(
            name=item.name,
            address=item.address,
            country_code=item.country_code,
            location=Point(0, 0),
            created_from=item,
        )
        return FacilityMatch.objects.create(
            status=FacilityMatch.AUTOMATIC,
            facility=facility,
            facility_list_item=item,
            confidence=0.85,
            results='',
            is_active=True,
        )

    def test_a_row_taken_back_off_the_site_stops_being_published(self):
        '''
        Taking a published row off Open Supply Hub deactivates its matches
        and leaves its status alone, so status by itself would still call
        it published. A moderator who removed a row would reload the page,
        see it still listed as live, and conclude their removal had done
        nothing - when it had done exactly what they asked.
        '''
        match = self.publish(self.gone)
        self.approve_with_the_row_held()

        before = self.client.get(self.url).json()['published']
        self.assertEqual(before['total'], 1)

        match.is_active = False
        match.save()

        after = self.client.get(self.url).json()['published']
        self.assertEqual(after['total'], 0)

    def test_a_row_that_has_not_reached_matching_is_still_published(self):
        '''
        A row with no matches at all is on its way to the site through
        geocoding and matching, not off it. Reading "no active match" as
        "removed" would drop every row the matcher had not reached yet.
        '''
        self.approve_with_the_row_held()

        published = self.client.get(self.url).json()['published']

        self.assertEqual(published['total'], 1)
        self.assertEqual(
            [row['id'] for row in published['rows']], [self.gone.pk]
        )

    def test_the_counts_still_describe_the_whole_list(self):
        # Only the held rows are sent, but "2 rows" is the truth about the
        # list and is what the moderator is being told about.
        self.approve_with_the_row_held()

        counts = self.client.get(self.url).json()['counts']

        self.assertEqual(counts['total'], 2)
        self.assertEqual(counts['shown'], 1)
        self.assertEqual(counts['waiting'], 1)

    def test_a_list_being_moderated_still_sends_every_row(self):
        # Nothing has been decided, so the moderator is choosing what to
        # remove from the list as a whole.
        data = self.client.get(self.url).json()

        sent = {row['id'] for row in data['to_remove'] + data['to_approve']}
        self.assertEqual(sent, {self.held.pk, self.gone.pk})
