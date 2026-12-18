from unittest.mock import patch

from django.test import TestCase, override_settings
from django.urls import reverse

TILE_KEY = 'web.views.Facility.current_tile_cache_key'


@patch(TILE_KEY, return_value='1')
@override_settings(DARK_VISITORS_PROJECT_KEY='project-key')
class EnvironmentJsDarkVisitorsTest(TestCase):
    @override_settings(INSTANCE_SOURCE='os_hub')
    def test_includes_dark_visitors_project_key(self, _):
        response = self.client.get(reverse('environment'))

        self.assertEqual(
            response.context['environment']['DARK_VISITORS_PROJECT_KEY'],
            'project-key',
        )

    @override_settings(INSTANCE_SOURCE='rba')
    def test_omits_dark_visitors_project_key_on_rba_instance(self, _):
        response = self.client.get(reverse('environment'))

        self.assertEqual(
            response.context['environment']['DARK_VISITORS_PROJECT_KEY'],
            '',
        )
