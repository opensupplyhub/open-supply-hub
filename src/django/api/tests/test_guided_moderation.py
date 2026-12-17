import json
from unittest.mock import patch

from django.urls import reverse
from rest_framework.test import APITestCase

from api.models import (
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

    def test_a_post_is_refused_for_an_anonymous_user(self):
        response = self.client.post(
            self.add_url,
            json.dumps({'item_ids': [self.clean.pk], 'code': 'missing_name'}),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 401)
        self.assertEqual(ListModerationOverride.objects.count(), 0)
