from django.contrib.gis.geos import Point
from rest_framework.test import APITestCase

from api.models import (
    Contributor,
    Facility,
    FacilityList,
    FacilityListItem,
    Source,
    User,
)


COMPONENT_VALUES = {
    'claimed_status': 1,
    'recency_score': 0.84,
    'contribution_count_score': 0.68,
    'contribution_mix_score': 0.67,
    'completeness_score': 0.667,
    'claimed_only_score': 0.15,
    'assessments_audits_score': 1,
    'certifications_score': 0,
}


class ProfileCompletenessTestBase(APITestCase):
    def setUp(self):
        user = User.objects.create(email='user@example.com')
        self.contributor = Contributor.objects.create(
            name='Contributor', admin=user
        )
        self.facility = self._make_facility('US2026001AAAAAA')

    def _make_facility(self, os_id):
        facility_list = FacilityList.objects.create(
            header='header', file_name=os_id, name=os_id
        )
        source = Source.objects.create(
            facility_list=facility_list,
            source_type=Source.LIST,
            is_active=True,
            is_public=True,
            contributor=self.contributor,
        )
        list_item = FacilityListItem.objects.create(
            name='name',
            address='address',
            country_code='US',
            sector=['Apparel'],
            source=source,
            row_index=1,
            status=FacilityListItem.CONFIRMED_MATCH,
        )
        return Facility.objects.create(
            id=os_id,
            name='name',
            address='address',
            country_code='US',
            location=Point(0, 0),
            created_from=list_item,
        )
