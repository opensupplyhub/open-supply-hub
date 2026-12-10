from api.models import (
    Contributor,
    FacilityList,
    FacilityListItem,
    Source,
    User,
)

from unittest.mock import patch

from api.tests.test_view_response_cache import (
    BrokenCache,
    FakeCache,
    patched_caches,
)
from api.views.contributor.active_contributors import active_contributors

from django.test import TestCase, override_settings

ACTIVE_CONTRIBUTORS_PATH = (
    "api.views.contributor.all_contributors.active_contributors"
)


class ContributorsListAPIEndpointTest(TestCase):
    def setUp(self):
        self.name_one = "name_one"
        self.name_two = "name_two"
        self.name_three = "name_three"
        self.name_four = "name_four"

        self.address_one = "address_one"
        self.address_two = "address_two"
        self.address_three = "address_three"
        self.address_four = "address_four"

        self.email_one = "one@example.com"
        self.email_two = "two@example.com"
        self.email_three = "three@example.com"
        self.email_four = "four@example.com"
        self.email_five = "five@example.com"
        self.email_six = "six@example.com"
        self.email_seven = "seven@example.com"

        self.contrib_one_name = "contributor that should be included"
        self.contrib_two_name = "contributor with no lists"
        self.contrib_three_name = "contributor with an inactive list"
        self.contrib_four_name = "contributor with a non public list"
        self.contrib_five_name = "contributor with only error items"
        self.contrib_six_name = "contributor with one good and one error item"
        self.contrib_seven_name = "contributor with create=False API source"

        self.contrib_one_type = "Brand / Retailer"
        self.contrib_two_type = "Multi-Stakeholder Initiative"
        self.contrib_three_type = "Union"
        self.contrib_four_type = "Brand / Retailer"
        self.contrib_five_type = "Multi-Stakeholder Initiative"
        self.contrib_six_type = "Test"
        self.contrib_seven_type = "Union"

        self.country_code = "US"
        self.list_one_name = "one"
        self.list_one_b_name = "one-b"
        self.list_three_name = "three"
        self.list_four_name = "four"
        self.list_five_name = "five"
        self.list_six_name = "six"
        self.list_seven_name = "seven"

        self.user_one = User.objects.create(email=self.email_one)
        self.user_two = User.objects.create(email=self.email_two)
        self.user_three = User.objects.create(email=self.email_three)
        self.user_four = User.objects.create(email=self.email_four)
        self.user_five = User.objects.create(email=self.email_five)
        self.user_six = User.objects.create(email=self.email_six)
        self.user_seven = User.objects.create(email=self.email_seven)

        self.contrib_one = Contributor.objects.create(
            admin=self.user_one,
            name=self.contrib_one_name,
            contrib_type=self.contrib_one_type,
        )

        self.contrib_two = Contributor.objects.create(
            admin=self.user_two,
            name=self.contrib_two_name,
            contrib_type=self.contrib_two_type,
        )

        self.contrib_three = Contributor.objects.create(
            admin=self.user_three,
            name=self.contrib_three_name,
            contrib_type=self.contrib_three_type,
        )

        self.contrib_four = Contributor.objects.create(
            admin=self.user_four,
            name=self.contrib_four_name,
            contrib_type=self.contrib_four_type,
        )

        self.contrib_five = Contributor.objects.create(
            admin=self.user_five,
            name=self.contrib_five_name,
            contrib_type=self.contrib_five_type,
        )

        self.contrib_six = Contributor.objects.create(
            admin=self.user_six,
            name=self.contrib_six_name,
            contrib_type=Contributor.OTHER_CONTRIB_TYPE,
            other_contrib_type=self.contrib_six_type,
        )

        self.contrib_seven = Contributor.objects.create(
            admin=self.user_seven,
            name=self.contrib_seven_name,
            contrib_type=self.contrib_seven_type,
        )

        self.list_one = FacilityList.objects.create(
            header="header", file_name="one", name=self.list_one_name
        )

        self.source_one = Source.objects.create(
            source_type=Source.LIST,
            facility_list=self.list_one,
            contributor=self.contrib_one,
        )

        self.list_item_one = FacilityListItem.objects.create(
            row_index=0,
            source=self.source_one,
            sector=[],
            status=FacilityListItem.MATCHED,
        )

        self.list_one_b = FacilityList.objects.create(
            header="header", file_name="one-b", name=self.list_one_b_name
        )

        self.source_one_b = Source.objects.create(
            source_type=Source.LIST,
            facility_list=self.list_one_b,
            contributor=self.contrib_one,
        )

        self.list_item_one_b = FacilityListItem.objects.create(
            row_index=0,
            source=self.source_one_b,
            sector=[],
            status=FacilityListItem.MATCHED,
        )

        # Contributor two has no lists

        self.list_three = FacilityList.objects.create(
            header="header", file_name="three", name=self.list_three_name
        )

        self.source_three = Source.objects.create(
            source_type=Source.LIST,
            facility_list=self.list_three,
            is_public=True,
            is_active=False,
            contributor=self.contrib_three,
        )

        self.list_four = FacilityList.objects.create(
            header="header", file_name="four", name=self.list_four_name
        )

        self.source_four = Source.objects.create(
            source_type=Source.LIST,
            facility_list=self.list_four,
            is_public=False,
            is_active=True,
            contributor=self.contrib_four,
        )

        self.list_five = FacilityList.objects.create(
            header="header", file_name="five", name=self.list_five_name
        )

        self.source_five = Source.objects.create(
            source_type=Source.LIST,
            facility_list=self.list_five,
            contributor=self.contrib_five,
        )

        self.list_item_five = FacilityListItem.objects.create(
            row_index=0,
            source=self.source_five,
            sector=[],
            status=FacilityListItem.ERROR_PARSING,
        )

        self.list_six = FacilityList.objects.create(
            header="header", file_name="six", name=self.list_six_name
        )

        self.source_six = Source.objects.create(
            source_type=Source.LIST,
            facility_list=self.list_six,
            contributor=self.contrib_six,
        )

        self.list_item_six_a = FacilityListItem.objects.create(
            row_index=0,
            source=self.source_six,
            sector=[],
            status=FacilityListItem.ERROR_PARSING,
        )

        self.list_item_six_b = FacilityListItem.objects.create(
            row_index=1,
            source=self.source_six,
            sector=[],
            status=FacilityListItem.MATCHED,
        )

        # Test to ensure contributors don't appear in the list if all of their
        # sources have create=False
        self.source_seven = Source.objects.create(
            source_type=Source.SINGLE,
            create=False,
            contributor=self.contrib_seven,
        )

        self.list_item_seven = FacilityListItem.objects.create(
            row_index=0,
            source=self.source_seven,
            sector=[],
            status=FacilityListItem.MATCHED,
        )

    def test_contributors_list_has_only_contributors_with_active_lists(self):
        response = self.client.get("/api/contributors/")
        response_data = response.json()
        contributor_names = list(zip(*response_data))[1]
        contributor_types = list(zip(*response_data))[2]

        self.assertIn(
            self.contrib_one_name,
            contributor_names,
        )

        self.assertIn(
            self.contrib_one_type,
            contributor_types,
        )

        self.assertNotIn(
            self.contrib_two_name,
            contributor_names,
        )

        self.assertNotIn(
            self.contrib_three_name,
            contributor_names,
        )

        self.assertNotIn(
            self.contrib_four_name,
            contributor_names,
        )

        self.assertNotIn(
            self.contrib_five_name,
            contributor_names,
        )

        self.assertIn(
            self.contrib_six_name,
            contributor_names,
        )

        self.assertIn(
            self.contrib_six_type,
            contributor_types,
        )

        self.assertEqual(
            2,
            len(contributor_names),
        )

    def test_repeat_request_is_served_from_cache(self):
        with patched_caches(FakeCache()), patch(
            ACTIVE_CONTRIBUTORS_PATH, wraps=active_contributors
        ) as mock_active_contributors:
            first = self.client.get("/api/contributors/")
            second = self.client.get("/api/contributors/")

        self.assertEqual(200, first.status_code)
        self.assertEqual(200, second.status_code)
        self.assertEqual(first.json(), second.json())
        self.assertEqual(1, mock_active_contributors.call_count)

    @override_settings(VIEW_RESPONSE_CACHE_MAX_BYTES=10)
    def test_oversized_payload_is_served_uncached(self):
        fake_cache = FakeCache()
        with patched_caches(fake_cache), patch(
            ACTIVE_CONTRIBUTORS_PATH, wraps=active_contributors
        ) as mock_active_contributors:
            first = self.client.get("/api/contributors/")
            second = self.client.get("/api/contributors/")

        self.assertEqual(200, first.status_code)
        self.assertEqual(200, second.status_code)
        self.assertEqual(first.json(), second.json())
        self.assertEqual(2, len(first.json()))
        self.assertEqual({}, fake_cache.data)
        self.assertEqual(2, mock_active_contributors.call_count)

    def test_cache_errors_fail_open(self):
        with patched_caches(BrokenCache()):
            response = self.client.get("/api/contributors/")

        self.assertEqual(200, response.status_code)
        contributor_names = list(zip(*response.json()))[1]
        self.assertIn(self.contrib_one_name, contributor_names)
        self.assertIn(self.contrib_six_name, contributor_names)


class AnonymizedContributorsListTest(TestCase):
    """
    A contributor whose sources are all anonymized has no locations
    attributed to it in search, so it must not be offered in the contributor
    filter drop-down or counted as active (OSDEV-4082).
    """

    def setUp(self):
        self.anonymized_only = self._make_contributor(
            "anonymized@example.com", "contributor with only anonymized SLC"
        )
        self._add_contribution(self.anonymized_only, is_anonymized=True)
        self._add_contribution(self.anonymized_only, is_anonymized=True)

        self.mixed = self._make_contributor(
            "mixed@example.com", "contributor with anonymized and plain"
        )
        self._add_contribution(self.mixed, is_anonymized=True)
        self._add_contribution(self.mixed, is_anonymized=False)

    @staticmethod
    def _make_contributor(email, name):
        return Contributor.objects.create(
            admin=User.objects.create(email=email),
            name=name,
            contrib_type="Brand / Retailer",
        )

    @staticmethod
    def _add_contribution(contributor, is_anonymized):
        source = Source.objects.create(
            source_type=Source.SINGLE,
            contributor=contributor,
            is_anonymized=is_anonymized,
        )
        FacilityListItem.objects.create(
            row_index=0,
            source=source,
            sector=[],
            status=FacilityListItem.MATCHED,
        )

    def _listed_ids(self):
        # A fresh cache per request keeps entries from other tests out.
        with patched_caches(FakeCache()):
            response = self.client.get("/api/contributors/")
        self.assertEqual(200, response.status_code)
        return [row[0] for row in response.json()]

    def test_contributor_with_only_anonymized_sources_is_hidden(self):
        self.assertNotIn(self.anonymized_only.id, self._listed_ids())

    def test_contributor_with_a_non_anonymized_source_is_listed(self):
        self.assertIn(self.mixed.id, self._listed_ids())

    def test_active_count_excludes_anonymized_only_contributor(self):
        response = self.client.get("/api/contributors/active_count/")

        self.assertEqual(200, response.status_code)
        self.assertEqual({"count": 1}, response.json())

    def test_claimant_contribution_lists_hidden_contributor(self):
        self.assertNotIn(self.anonymized_only.id, self._listed_ids())

        # Approving the contributor's claim records a CLAIM contribution
        # through a non-anonymized source (EventApprovalTemplate only
        # anonymizes SLC events), which is what this stands in for.
        self._add_contribution(self.anonymized_only, is_anonymized=False)

        self.assertIn(self.anonymized_only.id, self._listed_ids())
