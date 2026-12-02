import json

from api.constants import FacilityClaimStatuses
from api.signals import moderation_event_update_handler_for_opensearch
from api.models import (
    ModerationEvent,
    Contributor,
    Facility,
    FacilityClaim,
    FacilityList,
    FacilityListItem,
    FacilityMatch,
    Source,
    User,
)
from api.models.extended_field import ExtendedField
from api.models.facility.facility_index import FacilityIndex
from rest_framework.test import APITestCase
from waffle.testutils import override_switch

from django.contrib.gis.geos import Point
from django.db.models.signals import post_save
from django.core import mail


class ApprovedFacilityClaimTest(APITestCase):
    def setUp(self):
        # A claimed-details edit of the name or address now records a
        # moderation event; its OpenSearch propagation is outside unit
        # tests, like in the moderation event test base.
        post_save.disconnect(
            moderation_event_update_handler_for_opensearch, ModerationEvent
        )
        self.email = "test@example.com"
        self.password = "example123"
        self.user = User.objects.create(email=self.email)
        self.user.set_password(self.password)
        self.user.save()

        self.user_contributor = Contributor.objects.create(
            admin=self.user,
            name="text contributor",
            contrib_type=Contributor.OTHER_CONTRIB_TYPE,
        )

        self.contributor_email = "contributor@example.com"
        self.contributor_user = User.objects.create(
            email=self.contributor_email
        )

        self.list_contributor = Contributor.objects.create(
            admin=self.contributor_user,
            name="test contributor",
            contrib_type=Contributor.OTHER_CONTRIB_TYPE,
        )

        self.facility_list = FacilityList.objects.create(
            header="header", file_name="one", name="List"
        )

        self.source = Source.objects.create(
            facility_list=self.facility_list,
            source_type=Source.LIST,
            is_active=True,
            is_public=True,
            contributor=self.list_contributor,
        )

        self.list_item = FacilityListItem.objects.create(
            name="Item",
            address="Address",
            country_code="US",
            sector=["Apparel"],
            row_index=1,
            geocoded_point=Point(0, 0),
            status=FacilityListItem.CONFIRMED_MATCH,
            source=self.source,
        )

        self.facility = Facility.objects.create(
            name="Name",
            address="Address",
            country_code="US",
            location=Point(0, 0),
            created_from=self.list_item,
        )

        self.facility_match = FacilityMatch.objects.create(
            status=FacilityMatch.CONFIRMED,
            facility=self.facility,
            results="",
            facility_list_item=self.list_item,
        )

        self.facility_claim = FacilityClaim.objects.create(
            contributor=self.user_contributor,
            facility=self.facility,
            contact_person="Name",
            facility_phone_number='12345',
            company_name="Test",
            website="http://example.com",
            facility_description="description",
        )

        self.superuser_email = "superuser@example.com"
        self.superuser_password = "superuser"

        self.superuser = User.objects.create_superuser(
            self.superuser_email, self.superuser_password
        )

        self.client.login(email=self.email, password=self.password)

    @override_switch("claim_a_facility", active=True)
    def test_non_approved_facility_claim_is_not_visible(self):
        api_url = "/api/facility-claims/{}/claimed/".format(
            self.facility_claim.id
        )
        pending_response = self.client.get(api_url)
        self.assertEqual(404, pending_response.status_code)

        self.facility_claim.status = FacilityClaimStatuses.DENIED
        self.facility_claim.save()
        denied_response = self.client.get(api_url)
        self.assertEqual(404, denied_response.status_code)

        self.facility_claim.status = FacilityClaimStatuses.REVOKED
        self.facility_claim.save()
        revoked_response = self.client.get(api_url)
        self.assertEqual(404, revoked_response.status_code)

    @override_switch("claim_a_facility", active=True)
    def test_approved_facility_claim_is_visible_to_claimant(self):
        self.facility_claim.status = FacilityClaimStatuses.APPROVED
        self.facility_claim.save()

        response = self.client.get(
            "/api/facility-claims/{}/claimed/".format(self.facility_claim.id)
        )
        self.assertEqual(200, response.status_code)

    @override_switch("claim_a_facility", active=True)
    def test_other_user_approved_facility_claims_are_not_visible(self):
        self.client.logout()

        self.client.login(
            email=self.superuser_email, pasword=self.superuser_password
        )

        self.facility_claim.status = FacilityClaimStatuses.APPROVED
        self.facility_claim.save()

        response = self.client.get(
            "/api/facility-claims/{}/claimed/".format(self.facility_claim.id)
        )
        self.assertEqual(401, response.status_code)

    @override_switch("claim_a_facility", active=True)
    def test_approved_facility_claim_info_is_in_details_response(self):
        self.facility_claim.status = FacilityClaimStatuses.APPROVED
        self.facility_claim.facility_description = "new_description"
        self.facility_claim.save()

        response_data = self.client.get(
            "/api/facilities/{}/".format(self.facility_claim.facility.id)
        ).json()["properties"]["claim_info"]["facility"]

        self.assertEqual(response_data["description"], "new_description")

    @override_switch("claim_a_facility", active=True)
    def test_updating_claim_profile_sends_email_to_contributor(self):
        self.assertEqual(len(mail.outbox), 0)
        self.facility_claim.status = FacilityClaimStatuses.APPROVED
        self.facility_claim.save()

        response = self.client.put(
            "/api/facility-claims/{}/claimed/".format(self.facility_claim.id),
            {
                "facility_description": "test_facility_description",
                "facility_phone_number_publicly_visible": False,
                "point_of_contact_publicly_visible": False,
                "office_info_publicly_visible": False,
                "facility_website_publicly_visible": False,
            },
        )

        self.assertEqual(200, response.status_code)

        updated_description = FacilityClaim.objects.get(
            pk=self.facility_claim.id
        ).facility_description

        self.assertEqual(updated_description, "test_facility_description")

        self.assertEqual(len(mail.outbox), 1)

    def save_parent_company(self, parent_company, **fields):
        # Approve the claim without saving this test's copy of it: a
        # full save would write the copy's stale values over whatever an
        # earlier request in the same test stored.
        FacilityClaim.objects.filter(pk=self.facility_claim.id).update(
            status=FacilityClaimStatuses.APPROVED
        )
        payload = {
            "facility_description": "description",
            "facility_phone_number_publicly_visible": False,
            "point_of_contact_publicly_visible": False,
            "office_info_publicly_visible": False,
            "facility_website_publicly_visible": False,
            "facility_parent_company": parent_company,
        }
        payload.update(fields)
        return self.client.put(
            "/api/facility-claims/{}/claimed/".format(self.facility_claim.id),
            payload,
            format="json",
        )

    def saved_claim(self):
        return FacilityClaim.objects.get(pk=self.facility_claim.id)

    def store_on_claim(self, **values):
        # Sets the claim up in the database, where the endpoint reads
        # it. Changing self.facility_claim alone would not reach it.
        FacilityClaim.objects.filter(pk=self.facility_claim.id).update(
            **values
        )
        claim = self.saved_claim()
        for name, value in values.items():
            self.assertEqual(value, getattr(claim, name))

    @override_switch("claim_a_facility", active=True)
    def test_typed_parent_company_at_the_length_limit_is_saved(self):
        # The limit counts characters, so one outside the basic plane
        # (sent by a browser as two UTF-16 units) still counts once.
        for name in ("n" * 200, "n" * 199 + "\U0001F3ED"):
            with self.subTest(name=name[-2:]):
                response = self.save_parent_company(
                    {"id": None, "name": name}
                )

                self.assertEqual(200, response.status_code)
                self.assertEqual(
                    name, self.saved_claim().parent_company_name
                )

    @override_switch("claim_a_facility", active=True)
    def test_typed_parent_company_over_the_length_limit_is_rejected(self):
        # Used to reach the database and fail there with a server error.
        response = self.save_parent_company(
            {"id": None, "name": "n" * 201},
            facility_description="must not be saved",
        )

        self.assertEqual(400, response.status_code)
        self.assertEqual(
            ["The parent company must be 200 characters or fewer."],
            response.json()["facility_parent_company"],
        )
        claim = self.saved_claim()
        self.assertIsNone(claim.parent_company_name)
        self.assertNotEqual("must not be saved", claim.facility_description)

    @override_switch("claim_a_facility", active=True)
    def test_female_workers_percentage_is_saved(self):
        for sent, stored in ((40, 40), ("40", 40), (0, 0), (100, 100),
                             (" 7 ", 7), (55.0, 55)):
            with self.subTest(sent=sent):
                response = self.save_parent_company(
                    None, facility_female_workers_percentage=sent
                )

                self.assertEqual(200, response.status_code)
                self.assertEqual(
                    stored,
                    self.saved_claim().facility_female_workers_percentage,
                )

    @override_switch("claim_a_facility", active=True)
    def test_empty_female_workers_percentage_clears_the_value(self):
        for sent in (None, ""):
            with self.subTest(sent=sent):
                self.save_parent_company(
                    None, facility_female_workers_percentage=40
                )
                self.assertEqual(
                    40, self.saved_claim().facility_female_workers_percentage
                )
                response = self.save_parent_company(
                    None, facility_female_workers_percentage=sent
                )

                self.assertEqual(200, response.status_code)
                self.assertIsNone(
                    self.saved_claim().facility_female_workers_percentage
                )

    @override_switch("claim_a_facility", active=True)
    def test_invalid_female_workers_percentage_is_rejected(self):
        # Used to be saved as sent (112, -3) or cleared without an
        # error (45.5, "abc").
        self.save_parent_company(None, facility_female_workers_percentage=40)

        for sent in (112, -3, "112", "45.5", 45.5, "abc", True, [40],
                     "+50", "-0", "1e2", "\u0663\u0665", "9" * 5000,
                     10 ** 30):
            with self.subTest(sent=sent):
                response = self.save_parent_company(
                    None,
                    facility_female_workers_percentage=sent,
                    facility_description="must not be saved",
                )

                self.assertEqual(400, response.status_code)
                self.assertEqual(
                    ["Enter a whole number from 0 to 100."],
                    response.json()["facility_female_workers_percentage"],
                )
                claim = self.saved_claim()
                self.assertEqual(40, claim.facility_female_workers_percentage)
                self.assertEqual("description", claim.facility_description)

    @override_switch("claim_a_facility", active=True)
    def test_typed_parent_company_is_saved_with_the_other_changes(self):
        # The form sends a newly typed value with a null id (OSDEV-3914).
        response = self.save_parent_company(
            {"id": None, "name": "  New Parent Group "},
            facility_description="a new description",
        )

        self.assertEqual(200, response.status_code)
        claim = self.saved_claim()
        self.assertEqual("New Parent Group", claim.parent_company_name)
        self.assertIsNone(claim.parent_company)
        self.assertEqual("a new description", claim.facility_description)
        self.assertEqual(
            "New Parent Group",
            response.json()["facility_parent_company"]["name"],
        )
        extended_field = ExtendedField.objects.get(
            facility_claim=claim,
            field_name=ExtendedField.PARENT_COMPANY,
        )
        self.assertIn(
            "New Parent Group", json.dumps(extended_field.value)
        )

    @override_switch("claim_a_facility", active=True)
    def test_parent_company_saved_before_is_kept_when_sent_back(self):
        # A typed value is read back with the name as its id, and the
        # form sends it back unchanged.
        self.store_on_claim(parent_company_name="Old Parent Co. Ltd.")
        response = self.save_parent_company(
            {"id": "Old Parent Co. Ltd.", "name": "Old Parent Co. Ltd."}
        )

        self.assertEqual(200, response.status_code)
        claim = self.saved_claim()
        self.assertEqual("Old Parent Co. Ltd.", claim.parent_company_name)
        self.assertIsNone(claim.parent_company)

    @override_switch("claim_a_facility", active=True)
    def test_typed_parent_company_made_of_digits_is_not_a_contributor(self):
        response = self.save_parent_company(
            {"id": str(self.list_contributor.id),
             "name": str(self.list_contributor.id)}
        )

        self.assertEqual(200, response.status_code)
        claim = self.saved_claim()
        self.assertEqual(
            str(self.list_contributor.id), claim.parent_company_name
        )
        self.assertIsNone(claim.parent_company)

    @override_switch("claim_a_facility", active=True)
    def test_parent_company_without_an_id_is_saved_as_typed(self):
        response = self.save_parent_company({"name": "Typed Group"})

        self.assertEqual(200, response.status_code)
        self.assertEqual("Typed Group", self.saved_claim().parent_company_name)

    @override_switch("claim_a_facility", active=True)
    def test_parent_company_with_a_contributor_id_links_the_contributor(self):
        response = self.save_parent_company(
            {"id": self.list_contributor.id, "name": "ignored"}
        )

        self.assertEqual(200, response.status_code)
        claim = self.saved_claim()
        self.assertEqual(self.list_contributor, claim.parent_company)
        self.assertEqual(
            self.list_contributor.name, claim.parent_company_name
        )

    @override_switch("claim_a_facility", active=True)
    def test_unknown_parent_company_id_is_a_field_error_and_saves_nothing(
        self
    ):
        response = self.save_parent_company(
            {"id": 987654321, "name": "Nobody"},
            facility_description="must not be saved",
        )

        self.assertEqual(400, response.status_code)
        self.assertIn("facility_parent_company", response.json())
        claim = self.saved_claim()
        self.assertEqual("description", claim.facility_description)
        self.assertIsNone(claim.parent_company_name)

    @override_switch("claim_a_facility", active=True)
    def test_empty_parent_company_clears_it(self):
        self.store_on_claim(parent_company_name="Old Group")
        response = self.save_parent_company({"id": None, "name": "  "})

        self.assertEqual(200, response.status_code)
        self.assertIsNone(self.saved_claim().parent_company_name)

    @override_switch("claim_a_facility", active=True)
    def test_noop_claim_profile_update_skips_save(self):
        # Re-submitting the edit form without changing anything must not
        # bump updated_at (which feeds the claimed section's "last
        # updated" date) or notify list contributors.
        self.facility_claim.status = FacilityClaimStatuses.APPROVED
        self.facility_claim.save()

        payload = {
            "facility_description": "test_facility_description",
            "facility_phone_number_publicly_visible": False,
            "point_of_contact_publicly_visible": False,
            "office_info_publicly_visible": False,
            "facility_website_publicly_visible": False,
        }
        api_url = "/api/facility-claims/{}/claimed/".format(
            self.facility_claim.id
        )

        first_response = self.client.put(api_url, payload)
        self.assertEqual(200, first_response.status_code)
        self.assertEqual(len(mail.outbox), 1)
        updated_at_after_first_save = FacilityClaim.objects.get(
            pk=self.facility_claim.id
        ).updated_at

        second_response = self.client.put(api_url, payload)
        self.assertEqual(200, second_response.status_code)

        # No new email and no updated_at bump for the identical payload.
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(
            FacilityClaim.objects.get(pk=self.facility_claim.id).updated_at,
            updated_at_after_first_save,
        )

        # Changing a single field must still save: a false "no change"
        # here would silently drop the claimant's edit.
        changed_payload = dict(
            payload, facility_description="a different description"
        )
        third_response = self.client.put(api_url, changed_payload)
        self.assertEqual(200, third_response.status_code)
        self.assertEqual(len(mail.outbox), 2)
        claim_after_change = FacilityClaim.objects.get(
            pk=self.facility_claim.id
        )
        self.assertEqual(
            claim_after_change.facility_description,
            "a different description",
        )
        self.assertGreater(
            claim_after_change.updated_at,
            updated_at_after_first_save,
        )

    @override_switch("claim_a_facility", active=True)
    def test_blank_text_fields_stored_as_null_are_not_a_change(self):
        # The claim form submits '' for every field left blank, but most
        # approved claims hold NULL in those columns. NULL and '' are
        # indistinguishable to anyone reading the profile, so submitting ''
        # over a NULL must not count as an edit — otherwise nearly every
        # claimant's first save bumps the claimed section's "last updated"
        # date without changing anything they can see.
        self.facility_claim.status = FacilityClaimStatuses.APPROVED
        self.facility_claim.save()

        self.assertIsNone(self.facility_claim.facility_website)
        self.assertIsNone(self.facility_claim.office_official_name)

        updated_at_before = FacilityClaim.objects.get(
            pk=self.facility_claim.id
        ).updated_at

        response = self.client.put(
            "/api/facility-claims/{}/claimed/".format(self.facility_claim.id),
            {
                # unchanged values the claim already holds
                "facility_description": "description",
                "facility_phone_number": "12345",
                "facility_phone_number_publicly_visible": False,
                "facility_website_publicly_visible": False,
                "point_of_contact_publicly_visible": False,
                "office_info_publicly_visible": False,
                # blank in the form, NULL in the database
                "facility_website": "",
                "facility_name_english": "",
                "office_official_name": "",
                "point_of_contact_person_name": "",
            },
        )

        self.assertEqual(200, response.status_code)
        self.assertEqual(len(mail.outbox), 0)

        claim = FacilityClaim.objects.get(pk=self.facility_claim.id)
        self.assertEqual(claim.updated_at, updated_at_before)
        # Nothing was written, so the columns keep their NULLs.
        self.assertIsNone(claim.facility_website)
        self.assertIsNone(claim.office_official_name)

    @override_switch("claim_a_facility", active=True)
    def test_clearing_a_populated_text_field_still_saves(self):
        # The NULL/'' equivalence must not swallow a real edit: emptying a
        # field that currently holds a value is a change the claimant
        # intended, and it has to persist.
        self.facility_claim.status = FacilityClaimStatuses.APPROVED
        self.facility_claim.save()

        updated_at_before = FacilityClaim.objects.get(
            pk=self.facility_claim.id
        ).updated_at

        response = self.client.put(
            "/api/facility-claims/{}/claimed/".format(self.facility_claim.id),
            {
                "facility_description": "",
                "facility_phone_number": "12345",
                "facility_phone_number_publicly_visible": False,
                "facility_website_publicly_visible": False,
                "point_of_contact_publicly_visible": False,
                "office_info_publicly_visible": False,
            },
        )

        self.assertEqual(200, response.status_code)
        self.assertEqual(len(mail.outbox), 1)

        claim = FacilityClaim.objects.get(pk=self.facility_claim.id)
        self.assertGreater(claim.updated_at, updated_at_before)
        self.assertEqual(claim.facility_description, "")

    @override_switch("claim_a_facility", active=True)
    def test_updating_claim_profile_refreshes_indexed_claim_info(self):
        # OSDEV-2679: editing an approved claim must refresh the indexed
        # claim_info blob (this happens via the DB trigger
        # facility_claim_post_update_insert_indexing_trigger, installed by
        # the 0170 migration — no explicit reindex call in the view), and
        # the blob must carry the claim's updated_at so the claimed section
        # can show the latest edit date.
        self.facility_claim.status = FacilityClaimStatuses.APPROVED
        self.facility_claim.save()

        response = self.client.put(
            "/api/facility-claims/{}/claimed/".format(self.facility_claim.id),
            {
                "facility_description": "post-edit description",
                "facility_phone_number_publicly_visible": False,
                "point_of_contact_publicly_visible": False,
                "office_info_publicly_visible": False,
                "facility_website_publicly_visible": False,
            },
        )
        self.assertEqual(200, response.status_code)

        claim_info = FacilityIndex.objects.get(id=self.facility.id).claim_info
        self.assertIsNotNone(claim_info)
        self.assertIn("updated_at", claim_info)
        self.assertIsNotNone(claim_info["updated_at"])
        # The blob was rebuilt after the edit, not served stale.
        self.assertEqual(
            claim_info["facility"]["description"], "post-edit description"
        )

    @override_switch("claim_a_facility", active=True)
    def test_non_visible_facility_phone_is_not_in_details_response(self):
        self.facility_claim.status = FacilityClaimStatuses.APPROVED
        self.facility_claim.save()

        response_data = self.client.get(
            "/api/facilities/{}/".format(self.facility_claim.facility.id)
        ).json()["properties"]["claim_info"]["facility"]

        self.assertIsNone(response_data["phone_number"])

    @override_switch("claim_a_facility", active=True)
    def test_non_visible_office_info_is_not_in_details_response(self):
        self.facility_claim.status = FacilityClaimStatuses.APPROVED
        self.facility_claim.save()

        response_data = self.client.get(
            "/api/facilities/{}/".format(self.facility_claim.facility.id)
        ).json()["properties"]["claim_info"]

        self.assertIsNone(response_data["contact"])

    @override_switch("claim_a_facility", active=True)
    def test_non_visible_contact_info_is_not_in_details_response(self):
        self.facility_claim.status = FacilityClaimStatuses.APPROVED
        self.facility_claim.save()

        response_data = self.client.get(
            "/api/facilities/{}/".format(self.facility_claim.facility.id)
        ).json()["properties"]["claim_info"]

        self.assertIsNone(response_data["office"])

    @override_switch("claim_a_facility", active=True)
    def test_non_visible_website_is_not_in_details_response(self):
        self.facility_claim.status = FacilityClaimStatuses.APPROVED
        self.facility_claim.save()

        response_data = self.client.get(
            "/api/facilities/{}/".format(self.facility_claim.facility.id)
        ).json()["properties"]["claim_info"]["facility"]

        self.assertIsNone(response_data["website"])

    @override_switch("claim_a_facility", active=True)
    def test_update_location(self):
        self.facility_claim.status = FacilityClaimStatuses.APPROVED
        self.facility_claim.save()

        new_point = {"type": "Point", "coordinates": [44, 55]}
        response = self.client.put(
            "/api/facility-claims/{}/claimed/".format(self.facility_claim.id),
            {
                "facility_description": "test_facility_description",
                "facility_phone_number_publicly_visible": False,
                "point_of_contact_publicly_visible": False,
                "office_info_publicly_visible": False,
                "facility_website_publicly_visible": False,
                "facility_location": new_point,
                "facility_address": "134 Claim St",
            },
            format="json",
        )

        self.assertEqual(200, response.status_code)

        updated_location = FacilityClaim.objects.get(
            pk=self.facility_claim.id
        ).facility_location

        self.assertEqual(json.loads(updated_location.geojson), new_point)

    @override_switch("claim_a_facility", active=True)
    def test_clears_location(self):
        point = Point(44, 55)

        self.facility_claim.status = FacilityClaimStatuses.APPROVED
        self.facility_claim.facility_address = "134 Claim St"
        self.facility_claim.facility_location = point
        self.facility_claim.save()

        original_facility_location = self.facility.location

        self.facility.location = point
        self.facility.save()

        self.client.put(
            "/api/facility-claims/{}/claimed/".format(self.facility_claim.id),
            {
                "facility_description": "test_facility_description",
                "facility_phone_number_publicly_visible": False,
                "point_of_contact_publicly_visible": False,
                "office_info_publicly_visible": False,
                "facility_website_publicly_visible": False,
                "facility_location": json.loads(point.geojson),
                "facility_address": "",
            },
            format="json",
        )

        updated_location = FacilityClaim.objects.get(
            pk=self.facility_claim.id
        ).facility_location
        self.assertIsNone(updated_location)

        updated_facility_location = Facility.objects.get(
            pk=self.facility_claim.facility_id
        ).location
        self.assertEqual(
            json.loads(updated_facility_location.geojson),
            json.loads(original_facility_location.geojson),
        )

    @override_switch("claim_a_facility", active=True)
    def test_claim_request_creation_date_is_returned(self):
        self.facility_claim.status = FacilityClaimStatuses.APPROVED
        self.facility_claim.save()

        response = self.client.get(
            "/api/facilities/{}/".format(self.facility_claim.facility.id)
        ).json()["properties"]["claim_info"]["created_at"]

        self.assertIsNotNone(response)
