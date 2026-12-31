from django.contrib.gis.geos import Point
from django.http import QueryDict
from django.test import TestCase
from rest_framework import status

from api.models import Contributor, User
from api.models.facility.claimed_filter import apply_claimed_filter
from api.models.facility.facility_index import FacilityIndex
from api.tests.facility_api_test_case_base import FacilityAPITestCaseBase
from api.serializers.facility.facility_query_params_serializer import (
    FacilityQueryParamsSerializer,
)


class ClaimedFilterTest(TestCase):
    """Tests for the `claimed` facilities search filter."""

    def setUp(self):
        self.user = User.objects.create(email='test@example.com')
        self.contributor = Contributor.objects.create(
            admin=self.user,
            name='Test Contributor',
            contrib_type=Contributor.OTHER_CONTRIB_TYPE,
        )
        self.claimed = self._make_facility('BD2026000CLMD', [101])
        self.unclaimed = self._make_facility('BD2026000UNCL', [])

    def _make_facility(self, facility_id, approved_claim_ids):
        return FacilityIndex.objects.create(
            id=facility_id,
            name='Test Facility',
            address='123 Main St',
            country_code='BD',
            sector=['Apparel'],
            location=Point(90.4, 23.8),
            contributors_count=1,
            contributors_id=[self.contributor.id],
            contributors=[{'id': self.contributor.id, 'name': 'Test'}],
            contrib_types=[Contributor.OTHER_CONTRIB_TYPE],
            facility_addresses=[{'address': '123 Main St'}],
            extended_fields=[],
            lists=[],
            approved_claim_ids=approved_claim_ids,
            facility_names=[],
        )

    def _filtered_ids(self, query_string):
        queryset = apply_claimed_filter(
            FacilityIndex.objects.all(),
            QueryDict(query_string),
        )
        return set(queryset.values_list('id', flat=True))

    def test_claimed_true_keeps_only_claimed_facilities(self):
        self.assertEqual(self._filtered_ids('claimed=true'),
                         {self.claimed.id})

    def test_claimed_false_keeps_only_unclaimed_facilities(self):
        self.assertEqual(self._filtered_ids('claimed=false'),
                         {self.unclaimed.id})

    def test_numeric_and_mixed_case_values_are_accepted(self):
        self.assertEqual(self._filtered_ids('claimed=1'), {self.claimed.id})
        self.assertEqual(self._filtered_ids('claimed=TRUE'),
                         {self.claimed.id})
        self.assertEqual(self._filtered_ids('claimed=0'),
                         {self.unclaimed.id})

    def test_every_spelling_the_serializer_accepts_is_applied(self):
        for value in ('yes', 'on', 't', 'y'):
            self.assertEqual(self._filtered_ids(f'claimed={value}'),
                             {self.claimed.id}, value)
        for value in ('no', 'off', 'f', 'n'):
            self.assertEqual(self._filtered_ids(f'claimed={value}'),
                             {self.unclaimed.id}, value)

    def test_absent_param_leaves_queryset_unfiltered(self):
        self.assertEqual(self._filtered_ids(''),
                         {self.claimed.id, self.unclaimed.id})


class ClaimedQueryParamValidationTest(TestCase):
    def test_absent_claimed_is_not_read_as_false(self):
        serializer = FacilityQueryParamsSerializer(data=QueryDict(''))
        self.assertTrue(serializer.is_valid())
        self.assertIsNone(serializer.validated_data.get('claimed'))

    def test_invalid_claimed_value_is_rejected(self):
        serializer = FacilityQueryParamsSerializer(
            data=QueryDict('claimed=maybe'))
        self.assertFalse(serializer.is_valid())
        self.assertIn('claimed', serializer.errors)


class ClaimedFilterFacilitiesEndpointTest(FacilityAPITestCaseBase):
    """`claimed` on the old /api/facilities/ endpoint the search page uses."""

    facilities_url = '/api/facilities/'

    def setUp(self):
        super().setUp()
        self.client.login(email=self.user_email, password=self.user_password)

    def _ids(self, query):
        response = self.client.get(self.facilities_url, query)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        return [f['id'] for f in response.data['features']]

    def _mark_claimed(self):
        FacilityIndex.objects.filter(id=self.facility.id).update(
            approved_claim_ids=[101])

    def test_unclaimed_facility_is_only_in_unclaimed_results(self):
        self.assertIn(self.facility.id, self._ids({}))
        self.assertIn(self.facility.id, self._ids({'claimed': 'false'}))
        self.assertNotIn(self.facility.id, self._ids({'claimed': 'true'}))

    def test_claimed_facility_is_only_in_claimed_results(self):
        self._mark_claimed()
        self.assertIn(self.facility.id, self._ids({'claimed': 'true'}))
        self.assertNotIn(self.facility.id, self._ids({'claimed': 'false'}))

    def test_invalid_claimed_value_returns_400(self):
        response = self.client.get(self.facilities_url, {'claimed': 'maybe'})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
