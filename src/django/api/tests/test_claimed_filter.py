from django.contrib.gis.geos import Point
from django.http import QueryDict
from django.test import TestCase
from django.urls import reverse
from rest_framework import status

from api.models import Contributor, User
from api.models.facility.claimed_filter import apply_claimed_filter
from api.models.facility.facility_index import FacilityIndex
from api.serializers.facility.facility_query_params_serializer import (
    FacilityQueryParamsSerializer,
)
from api.tests.facility_api_test_case_base import FacilityAPITestCaseBase


class ClaimStatusFilterTest(TestCase):
    """
    `claim_status` narrows the search index by approved claims.

    The name and values match the v1 production-locations API's
    `claim_status`, so API users and the search page use one vocabulary
    for "is this location claimed?" across both APIs. An unclaimed
    location stores an empty `approved_claim_ids`. See OSDEV-2877.
    """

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

    def test_claimed_keeps_only_claimed_facilities(self):
        self.assertEqual(self._filtered_ids('claim_status=claimed'),
                         {self.claimed.id})

    def test_unclaimed_keeps_only_unclaimed_facilities(self):
        self.assertEqual(self._filtered_ids('claim_status=unclaimed'),
                         {self.unclaimed.id})

    def test_both_values_apply_no_filter(self):
        self.assertEqual(
            self._filtered_ids('claim_status=claimed&claim_status=unclaimed'),
            {self.claimed.id, self.unclaimed.id},
        )

    def test_absent_param_applies_no_filter(self):
        self.assertEqual(self._filtered_ids(''),
                         {self.claimed.id, self.unclaimed.id})


class ClaimStatusQueryParamValidationTest(TestCase):
    """
    The serializer accepts the values this endpoint supports and rejects
    the rest, including v1's `pending`, which needs the claims table and
    is not supported on /api/facilities/ yet (OSDEV-2877).
    """

    def _errors(self, query_string):
        serializer = FacilityQueryParamsSerializer(
            data=QueryDict(query_string))
        serializer.is_valid()
        return serializer.errors

    def test_supported_values_are_accepted(self):
        for query in ('', 'claim_status=claimed', 'claim_status=unclaimed',
                      'claim_status=claimed&claim_status=unclaimed'):
            self.assertNotIn('claim_status', self._errors(query), query)

    def test_unsupported_values_are_rejected(self):
        for query in ('claim_status=pending', 'claim_status=maybe',
                      'claim_status=true'):
            self.assertIn('claim_status', self._errors(query), query)


class ClaimStatusFacilitiesEndpointTest(FacilityAPITestCaseBase):
    """
    `claim_status` on GET /api/facilities/, the old API the search page
    uses for its results, map tiles and downloads (OSDEV-2877).
    """

    def setUp(self):
        super().setUp()
        self.url = reverse('facility-list')
        self.client.login(email=self.user_email, password=self.user_password)

    def _ids(self, query):
        response = self.client.get(self.url, query)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        return [f['id'] for f in response.data['features']]

    def _mark_claimed(self):
        FacilityIndex.objects.filter(id=self.facility.id).update(
            approved_claim_ids=[101])

    def test_unclaimed_facility_is_only_in_unclaimed_results(self):
        self.assertIn(self.facility.id, self._ids({}))
        self.assertIn(self.facility.id,
                      self._ids({'claim_status': 'unclaimed'}))
        self.assertNotIn(self.facility.id,
                         self._ids({'claim_status': 'claimed'}))

    def test_claimed_facility_is_only_in_claimed_results(self):
        self._mark_claimed()
        self.assertIn(self.facility.id,
                      self._ids({'claim_status': 'claimed'}))
        self.assertNotIn(self.facility.id,
                         self._ids({'claim_status': 'unclaimed'}))

    def test_unsupported_value_returns_400(self):
        response = self.client.get(self.url, {'claim_status': 'pending'})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
