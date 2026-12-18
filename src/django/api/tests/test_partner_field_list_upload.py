"""
Partner (Spotlight) field values in a contributor's list upload
(OSDEV-4092).

Before this, a Spotlight column in an uploaded CSV was silently dropped:
only the v1 contribution flow and the moderator Google Sheet upload
created partner extended fields.
"""
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test.utils import CaptureQueriesContext

from api.extended_fields import create_partner_extendedfields_for_single_item
from api.models import ExtendedField
from api.models.contributor.contributor import Contributor
from api.models.partner_field import PartnerField
from api.models.user import User
from api.partner_fields.list_upload import (
    build_partner_column_mappings,
    partner_values_for_row,
)
from api.tests.facility_api_test_case_base import FacilityAPITestCaseBase
from contricleaner.lib.contri_cleaner import ContriCleaner
from contricleaner.tests.os_id_lookup_mock import OSIDLookupMock
from contricleaner.tests.sector_cache_mock import SectorCacheMock


BASE_COLUMNS = 'country,name,address,sector'
BASE_VALUES = 'US,Mill,1 Main St,Apparel'


class PartnerFieldListUploadTest(FacilityAPITestCaseBase):
    def _add_field(self, name, field_type=PartnerField.STRING,
                   json_schema=None, contributor=None):
        """Create a partner field and assign it to a contributor."""
        field = PartnerField.objects.create(
            name=name,
            type=field_type,
            label=name.replace('_', ' ').title(),
            json_schema=json_schema,
        )
        (contributor or self.contributor).partner_fields.add(field)
        return field

    @staticmethod
    def _row(extra_columns, extra_values):
        """Parse a one-row CSV through the real list parser."""
        content = (
            f'{BASE_COLUMNS},{extra_columns}\n'
            f'{BASE_VALUES},{extra_values}\n'
        ).encode()
        uploaded = SimpleUploadedFile('list.csv', content)
        return ContriCleaner(
            uploaded, SectorCacheMock(), OSIDLookupMock()
        ).process_data().rows[0]

    def _values(self, extra_columns, extra_values, contributor=None):
        """Run the full column-match then row-parse path for one row."""
        row = self._row(extra_columns, extra_values)
        mappings = build_partner_column_mappings(
            contributor or self.contributor,
            row.raw_json.keys(),
        )
        return partner_values_for_row(row.raw_json, mappings)

    def test_a_csv_column_fills_the_contributors_partner_field(self):
        """The headline case the ticket asks for."""
        self._add_field('certification_status')

        values, errors = self._values('certification_status', 'Certified')

        self.assertEqual(errors, [])
        self.assertEqual(values, {'certification_status': 'Certified'})

    def test_the_value_becomes_an_extended_field(self):
        """
        The values hand off to the same function the v1 approval path
        uses, so a list upload and an API contribution store alike.
        """
        self._add_field('certification_status')
        values, _ = self._values('certification_status', 'Certified')

        create_partner_extendedfields_for_single_item(self.list_item, values)

        field = ExtendedField.objects.get(
            facility_list_item=self.list_item,
            field_name='certification_status',
        )
        self.assertEqual(field.value, {'raw_value': 'Certified'})
        self.assertEqual(field.contributor, self.contributor)

    def test_a_column_for_a_field_the_contributor_does_not_have_is_ignored(
        self
    ):
        """
        Partner fields are per contributor. Someone else's column name
        must not let this contributor write into that field.
        """
        other_user = User.objects.create(email='other@example.com')
        other = Contributor.objects.create(
            admin=other_user,
            name='Other',
            contrib_type=Contributor.OTHER_CONTRIB_TYPE,
        )
        self._add_field('certification_status', contributor=other)

        values, errors = self._values('certification_status', 'Certified')

        self.assertEqual(values, {})
        self.assertEqual(errors, [])

    def test_a_contributor_with_no_partner_fields_matches_nothing(self):
        """The common case costs one query and stores nothing."""
        row = self._row('certification_status', 'Certified')
        mappings = build_partner_column_mappings(
            self.contributor, row.raw_json.keys(),
        )
        self.assertEqual(mappings, {})

    def test_a_numeric_column_is_coerced_from_text(self):
        """
        Every cell arrives as text, unlike the JSON the API receives, so
        an int field has to be read from the string the file carries.
        """
        self._add_field('worker_count', field_type=PartnerField.INT)

        values, errors = self._values('worker_count', '1200')

        self.assertEqual(errors, [])
        self.assertEqual(values, {'worker_count': 1200})

    def test_a_cell_that_is_not_its_fields_type_is_reported(self):
        """A bad cell is named, and nothing is stored for the row."""
        self._add_field('worker_count', field_type=PartnerField.INT)

        values, errors = self._values('worker_count', 'twelve')

        self.assertEqual(values, {})
        self.assertEqual(len(errors), 1)
        self.assertIn('worker_count', errors[0])

    def test_an_empty_cell_stores_nothing_and_is_not_an_error(self):
        """A partially filled column must not fail a row."""
        self._add_field('certification_status')

        values, errors = self._values('certification_status', '')

        self.assertEqual(values, {})
        self.assertEqual(errors, [])

    def test_an_object_field_is_filled_one_column_per_property(self):
        """
        An object field follows the moderator sheet's convention:
        one column per leaf, named `<field>_<property>`.
        """
        self._add_field(
            'audit',
            field_type=PartnerField.OBJECT,
            json_schema={
                'type': 'object',
                'properties': {
                    'score': {'type': 'number'},
                    'auditor': {'type': 'string'},
                },
            },
        )

        values, errors = self._values(
            'audit_score,audit_auditor', '4.5,Example Auditor',
        )

        self.assertEqual(errors, [])
        self.assertEqual(
            values,
            {'audit': {'score': 4.5, 'auditor': 'Example Auditor'}},
        )

    def test_preloaded_fields_are_not_requeried_per_row(self):
        """
        A list is processed row by row, and
        `all_partner_fields_including_inactive` builds a fresh queryset
        every time it is read, so reading it per row would cost one query
        per row on a 5,000-row list. The caller passes the fields it has
        already matched instead.
        """
        field = self._add_field('certification_status')
        values, _ = self._values('certification_status', 'Certified')

        with CaptureQueriesContext(connection) as captured:
            create_partner_extendedfields_for_single_item(
                self.list_item, values, [field],
            )

        partner_field_reads = [
            query['sql'] for query in captured.captured_queries
            if 'api_partnerfield' in query['sql']
        ]
        self.assertEqual(partner_field_reads, [])
        self.assertTrue(
            ExtendedField.objects.filter(
                facility_list_item=self.list_item,
                field_name='certification_status',
            ).exists()
        )

    def test_an_object_value_is_checked_against_its_schema(self):
        """
        The cell parsers only check each leaf's primitive type, so
        without a schema check a file upload could store what the API
        answers 422 for.
        """
        self._add_field(
            'audit',
            field_type=PartnerField.OBJECT,
            json_schema={
                'type': 'object',
                'required': ['score'],
                'properties': {
                    'score': {'type': 'number'},
                    'status': {'enum': ['pass', 'fail']},
                },
            },
        )

        values, errors = self._values('audit_status', 'banana')

        self.assertEqual(values, {})
        self.assertEqual(len(errors), 1)
        self.assertIn('audit', errors[0])

    def test_a_field_named_for_a_platform_key_is_not_mapped(self):
        """
        `direct_data_load` refuses these names because the platform
        writes an ExtendedField under each of them itself.
        """
        self._add_field('product_type')

        row = self._row('product_type', 'Shirts')
        mappings = build_partner_column_mappings(
            self.contributor, row.raw_json.keys(),
        )

        self.assertEqual(mappings, {})

    def test_a_semicolon_in_a_bad_cell_is_one_error_not_two(self):
        """
        The parser joins its per-column messages with '; ', so splitting
        that string back apart would invent errors never raised.
        """
        self._add_field('worker_count', field_type=PartnerField.INT)

        values, errors = self._values('worker_count', '12; 34')

        self.assertEqual(values, {})
        self.assertEqual(len(errors), 1)
