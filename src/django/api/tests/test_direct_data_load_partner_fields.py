from unittest.mock import MagicMock

from api.management.commands.direct_data_load import (
    CORE_COLUMNS,
    _report_row_error,
    build_column_range,
    build_partner_field_raw_data,
    validate_partner_field_columns,
)
from api.models import Contributor, User
from api.models.partner_field import PartnerField
from api.partner_data_file_upload.parsing.parser import (
    PartnerFieldSheetParser,
)
from django.test import TestCase

SCHEMA = {
    "type": "object",
    "properties": {
        "site_lei": {"type": "string"},
        "site_legal_name": {"type": "string"},
    },
}


class DirectDataLoadPartnerFieldsTest(TestCase):
    """Partner field support in the direct_data_load command (OSDEV-3967).

    The command previously mapped only an allowlist of core location
    fields into raw_data, so a partner field column was read from the
    sheet and then silently dropped.
    """

    def setUp(self):
        self.user = User.objects.create(email='loader@example.com')
        self.contributor = Contributor.objects.create(
            admin=self.user,
            name='partner contributor',
            contrib_type=Contributor.OTHER_CONTRIB_TYPE,
        )
        self.field = PartnerField.objects.get_all_including_inactive().create(
            name='gleif_lei',
            type=PartnerField.OBJECT,
            json_schema=SCHEMA,
            active=True,
        )
        self.contributor.partner_fields.add(self.field)

    def __fields(self):
        return list(self.contributor.all_partner_fields_including_inactive)

    def test_flattened_columns_become_nested_raw_data(self):
        record = {
            'os_id': 'ES2024284FSSWN0',
            'gleif_lei_site_lei': '95980020140005820565',
            'gleif_lei_site_legal_name': 'JUAN BALLESTER ROSES',
        }

        raw_data = build_partner_field_raw_data(
            record,
            ['gleif_lei_site_lei', 'gleif_lei_site_legal_name'],
            self.__fields(),
        )

        self.assertEqual(raw_data, {
            'gleif_lei': {
                'site_lei': '95980020140005820565',
                'site_legal_name': 'JUAN BALLESTER ROSES',
            },
        })

    def test_an_all_digit_value_is_not_coerced_to_a_number(self):
        # LEIs may be 20 digits. Rounding one to a float would silently
        # merge distinct companies, so the value must stay a string.
        record = {'gleif_lei_site_lei': '31570010000000067413'}

        raw_data = build_partner_field_raw_data(
            record, ['gleif_lei_site_lei'], self.__fields()
        )

        self.assertEqual(
            raw_data['gleif_lei']['site_lei'], '31570010000000067413'
        )

    def test_inactive_partner_field_is_still_accepted(self):
        # Matches the v1 API, so a partner can be loaded before their
        # field goes live.
        PartnerField.objects.get_all_including_inactive().filter(
            pk=self.field.pk
        ).update(active=False)
        contributor = Contributor.objects.get(pk=self.contributor.pk)

        record = {'gleif_lei_site_lei': '5493000C50HWZWQMIL72'}

        # The active-only manager cannot see the field at all, which is
        # why the command must pass the including-inactive list. Passing
        # contributor.partner_fields here would silently drop the value.
        self.assertEqual(list(contributor.partner_fields.all()), [])
        self.assertEqual(
            build_partner_field_raw_data(
                record,
                ['gleif_lei_site_lei'],
                list(contributor.partner_fields.all()),
            ),
            {},
        )

        raw_data = build_partner_field_raw_data(
            record,
            ['gleif_lei_site_lei'],
            list(contributor.all_partner_fields_including_inactive),
        )

        self.assertEqual(
            raw_data, {'gleif_lei': {'site_lei': '5493000C50HWZWQMIL72'}}
        )

    def test_row_with_no_partner_columns_returns_nothing(self):
        raw_data = build_partner_field_raw_data(
            {'os_id': 'ES2024284FSSWN0', 'name': 'A factory'},
            [],
            self.__fields(),
        )

        self.assertEqual(raw_data, {})

    def test_row_with_empty_partner_cells_returns_nothing(self):
        # A sheet may carry partner columns that are blank on some rows.
        # Those rows still have core fields to load, so they must not be
        # rejected for having no partner values.
        raw_data = build_partner_field_raw_data(
            {'os_id': 'ES2024284FSSWN0', 'gleif_lei_site_lei': ''},
            ['gleif_lei_site_lei'],
            self.__fields(),
        )

        self.assertEqual(raw_data, {})

    def test_column_for_an_unassigned_field_does_not_match(self):
        # The command raises on these rather than dropping them; this
        # pins the match that decision is based on.
        other_field = PartnerField.objects \
            .get_all_including_inactive() \
            .create(
                name='other_partner',
                type=PartnerField.OBJECT,
                json_schema=SCHEMA,
                active=True,
            )
        self.assertNotIn(other_field, self.__fields())

        self.assertIsNone(
            PartnerFieldSheetParser.match_column(
                'other_partner_site_lei', self.__fields()
            )
        )

    def test_core_columns_are_not_treated_as_partner_columns(self):
        columns = [
            'os_id', 'name', 'address', 'country', 'lat', 'lng', 'sector',
            'facility_type', 'processing_type', 'product_type',
            'parent_company_os_id', 'rba_id', 'error',
            'gleif_lei_site_lei',
        ]

        partner_columns = [c for c in columns if c not in CORE_COLUMNS]

        self.assertEqual(partner_columns, ['gleif_lei_site_lei'])

    def test_a_bad_cell_raises_so_the_row_can_be_reported(self):
        # The command catches this and marks the row rather than
        # stopping the load, so the contract has to be a ValueError
        # that names the offending column.
        self.contributor.partner_fields.add(
            PartnerField.objects.get_all_including_inactive().create(
                name='site_headcount',
                type=PartnerField.INT,
                active=True,
            )
        )

        with self.assertRaises(ValueError) as raised:
            build_partner_field_raw_data(
                {'site_headcount': 'not a number'},
                ['site_headcount'],
                self.__fields(),
            )

        self.assertIn('site_headcount', str(raised.exception))

    def test_a_partner_field_may_not_shadow_a_core_raw_data_key(self):
        # raw_data['source'] is set to the API source before partner
        # values are merged. A field named 'source' would replace it
        # and every one of its rows would fail validation, so the
        # column is rejected before any row is processed.
        self.contributor.partner_fields.add(
            PartnerField.objects.get_all_including_inactive().create(
                name='source',
                type=PartnerField.STRING,
                active=True,
            )
        )

        with self.assertRaises(ValueError) as raised:
            validate_partner_field_columns(['source'], self.__fields())

        self.assertIn('source', str(raised.exception))

    def test_an_unmatched_column_is_still_rejected(self):
        with self.assertRaises(ValueError) as raised:
            validate_partner_field_columns(
                ['not_a_partner_field'], self.__fields()
            )

        self.assertIn('not_a_partner_field', str(raised.exception))

    def test_valid_partner_columns_pass_validation(self):
        self.assertIsNone(
            validate_partner_field_columns(
                ['gleif_lei_site_lei'], self.__fields()
            )
        )

    def test_an_ambiguous_column_resolves_as_in_the_sheet_upload(self):
        # 'audit_score' matches two fields: the string field of that
        # name, and property 'score' of the object field 'audit'. The
        # first match wins, so the two upload routes only agree while
        # both order fields by name descending.
        for partner_field in (
            PartnerField.objects.get_all_including_inactive().create(
                name='audit',
                type=PartnerField.OBJECT,
                json_schema={
                    'type': 'object',
                    'properties': {'score': {'type': 'string'}},
                },
                active=True,
            ),
            PartnerField.objects.get_all_including_inactive().create(
                name='audit_score',
                type=PartnerField.STRING,
                active=True,
            ),
        ):
            self.contributor.partner_fields.add(partner_field)

        ordered = list(
            self.contributor.all_partner_fields_including_inactive
            .order_by('-name')
        )

        self.assertEqual(
            build_partner_field_raw_data(
                {'audit_score': 'gold'}, ['audit_score'], ordered
            ),
            {'audit_score': 'gold'},
        )


class DirectDataLoadColumnRangeTest(TestCase):
    """The A1 range the command reads from the sheet.

    Column letters are base-26. Truncating them at Z meant a sheet with
    more than 26 columns was read only as far as Z, and the remaining
    columns arrived empty with no error.
    """

    def test_range_covers_a_sheet_no_wider_than_z(self):
        self.assertEqual(
            build_column_range('Sheet1', ['col'] * 14, 2, 500),
            'Sheet1!A2:N500',
        )

    def test_range_covers_a_sheet_wider_than_z(self):
        self.assertEqual(
            build_column_range('Sheet1', ['col'] * 30, 2, 500),
            'Sheet1!A2:AD500',
        )

    def test_range_covers_a_single_column(self):
        self.assertEqual(
            build_column_range('Sheet1', ['os_id'], 2, 2),
            'Sheet1!A2:A2',
        )


class DirectDataLoadRowErrorTest(TestCase):
    """Reporting a row-level error back into the sheet.

    Reporting exists so one bad row costs only itself. Anything here
    that raises would defeat that and stop the load partway, with the
    earlier rows already approved.
    """

    COLUMNS = ['os_id', 'name', 'error']

    def __report(self, service, columns=None):
        return _report_row_error(
            service=service,
            spreadsheet_id='sheet-id',
            tab_id=0,
            row_idx=5,
            columns=self.COLUMNS if columns is None else columns,
            errors={'detail': 'Invalid partner field value.'},
        )

    def __highlight_end(self, service):
        request = service.spreadsheets().batchUpdate.call_args
        requests = request.kwargs['body']['requests']
        return requests[0]['repeatCell']['range']['endColumnIndex']

    def test_the_highlight_stops_at_the_last_supplied_column(self):
        # Reaching past it exceeds the grid on a sheet trimmed to
        # exactly these columns, and Sheets rejects the whole batch,
        # taking the error cell with it.
        service = MagicMock()

        self.assertTrue(self.__report(service))
        self.assertEqual(self.__highlight_end(service), len(self.COLUMNS))

    def test_a_sheets_failure_does_not_escape(self):
        service = MagicMock()
        service.spreadsheets().batchUpdate.side_effect = Exception(
            'exceeds grid limits'
        )

        self.assertFalse(self.__report(service))

    def test_a_sheet_without_an_error_column_is_not_marked(self):
        service = MagicMock()

        self.assertFalse(self.__report(service, columns=['os_id', 'name']))
        service.spreadsheets().batchUpdate.assert_not_called()
