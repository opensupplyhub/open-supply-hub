from api.management.commands.direct_data_load import (
    CORE_COLUMNS,
    build_partner_field_raw_data,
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
