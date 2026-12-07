from datetime import date

from django.urls import reverse
from waffle.testutils import override_switch

from api.models import FacilityProfileCompleteness
from api.profile_completeness import (
    COMPONENT_KEYS,
    PROFILE_COMPLETENESS_SWITCH,
)
from api.tests.profile_completeness_test_base import (
    COMPONENT_VALUES,
    ProfileCompletenessTestBase,
)


class ProfileCompletenessEndpointTest(ProfileCompletenessTestBase):
    def setUp(self):
        super().setUp()
        FacilityProfileCompleteness.objects.create(
            facility=self.facility,
            run_date=date(2026, 11, 11),
            score=0.627,
            components=COMPONENT_VALUES,
            scorer_version='v111126',
        )

    def _url(self, os_id=None):
        return reverse(
            'profile_completeness',
            kwargs={'os_id': os_id or self.facility.id},
        )

    def test_switch_is_created_off(self):
        response = self.client.get(self._url())
        self.assertEqual(response.status_code, 404)

    @override_switch(PROFILE_COMPLETENESS_SWITCH, active=True)
    def test_anonymous_visitor_gets_the_score_when_on(self):
        response = self.client.get(self._url())
        self.assertEqual(response.status_code, 200)

        data = response.json()
        self.assertEqual(data['os_id'], self.facility.id)
        self.assertEqual(data['value'], 0.627)
        self.assertEqual(data['level'], 2)
        self.assertEqual(data['level_name'], 'Enhanced')
        self.assertEqual(data['max_level'], 3)
        self.assertNotIn('scorer_version', data)
        self.assertNotIn('run_date', data)
        self.assertEqual(
            [c['key'] for c in data['components']], list(COMPONENT_KEYS)
        )
        self.assertEqual(
            data['components'][0],
            {'key': 'claimed_status', 'label': 'Claimed status', 'value': 1},
        )

    def test_not_in_the_public_api_docs(self):
        response = self.client.get('/api/docs/?format=openapi')
        self.assertEqual(response.status_code, 200)
        docs = response.content.decode()
        # A neighbouring public endpoint is there, so the docs are complete.
        self.assertIn('claim-profile-options', docs)
        self.assertNotIn('profile-completeness', docs)

    @override_switch(PROFILE_COMPLETENESS_SWITCH, active=False)
    def test_switch_off_gets_404(self):
        response = self.client.get(self._url())
        self.assertEqual(response.status_code, 404)

    @override_switch(PROFILE_COMPLETENESS_SWITCH, active=True)
    def test_latest_run_is_returned(self):
        FacilityProfileCompleteness.objects.create(
            facility=self.facility,
            run_date=date(2026, 12, 1),
            score=0.71,
            components=COMPONENT_VALUES,
            scorer_version='v120126',
        )
        data = self.client.get(self._url()).json()
        self.assertEqual(data['value'], 0.71)
        self.assertEqual(data['level'], 3)
        self.assertEqual(data['level_name'], 'Extensive')

    @override_switch(PROFILE_COMPLETENESS_SWITCH, active=True)
    def test_location_without_a_score_gets_404(self):
        other = self._make_facility('US2026001BBBBBB')
        response = self.client.get(self._url(other.id))
        self.assertEqual(response.status_code, 404)
