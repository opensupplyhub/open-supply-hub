import json
import re

from api.models import Contributor, User
from django.conf import settings
from django.test import TestCase, override_settings
from django.urls import reverse

# Admin templates resolve static URLs through the manifest storage, which
# needs a collectstatic run the test suite does not do. Render them with
# the plain storage instead.
TEST_STORAGES = {
    **settings.STORAGES,
    'staticfiles': {
        'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage',
    },
}


@override_settings(STORAGES=TEST_STORAGES)
class PartnerDataFileUploadAdminContributorTest(TestCase):
    """Contributor picker on the partner data file upload admin.

    OSDEV-3966: the field used to render every contributor in a plain
    select, whose native type-ahead only matches from the start of an
    option label, so a contributor could not be found by a word in the
    middle of its name.
    """

    def setUp(self):
        self.superuser = User.objects.create_superuser(
            email='super@example.com', password='example123'
        )
        self.client.force_login(self.superuser)

        self.gleif = self._create_contributor(
            'gleif@example.com',
            'Global Legal Entity Identifier Foundation (GLEIF)',
        )
        self.other = self._create_contributor(
            'other@example.com', 'Another Contributor'
        )

    @staticmethod
    def _create_contributor(email, name):
        return Contributor.objects.create(
            admin=User.objects.create(email=email),
            name=name,
            contrib_type=Contributor.OTHER_CONTRIB_TYPE,
        )

    def _add_page(self):
        response = self.client.get(
            reverse('admin:api_partnerdatafileupload_add')
        )
        self.assertEqual(response.status_code, 200)
        return response

    def _autocomplete(self, term):
        """Query the endpoint the rendered contributor widget points at.

        The parameters are read back off the page rather than hardcoded,
        so this exercises the lookup a moderator's browser would make.
        """
        page = self._add_page().content.decode()
        params = {}
        for attr in ('app-label', 'model-name', 'field-name'):
            match = re.search(
                r'data-{}="([^"]+)"'.format(attr), page
            )
            self.assertIsNotNone(
                match,
                'contributor widget renders no data-{} attribute, so it '
                'is not an autocomplete widget'.format(attr),
            )
            params[attr.replace('-', '_')] = match.group(1)
        params['term'] = term

        return self.client.get(reverse('admin:autocomplete'), params)

    def test_autocomplete_matches_mid_name_term(self):
        response = self._autocomplete('GLEIF')

        self.assertEqual(response.status_code, 200)
        results = json.loads(response.content)['results']
        self.assertEqual([r['id'] for r in results], [str(self.gleif.id)])
        self.assertEqual(results[0]['text'], str(self.gleif))

    def test_autocomplete_narrows_to_the_matching_contributor(self):
        response = self._autocomplete('Another')

        results = json.loads(response.content)['results']
        self.assertEqual([r['id'] for r in results], [str(self.other.id)])

    def test_add_form_does_not_inline_every_contributor(self):
        response = self._add_page()

        # The admin wraps the field widget in a RelatedFieldWidgetWrapper
        # that adds the add/change/delete links.
        widget = response.context['adminform'].form.fields[
            'contributor'
        ].widget.widget
        self.assertEqual(widget.__class__.__name__, 'AutocompleteSelect')
        # The options are fetched over the autocomplete endpoint, so no
        # contributor is written into the page itself.
        self.assertNotContains(response, 'Another Contributor')
