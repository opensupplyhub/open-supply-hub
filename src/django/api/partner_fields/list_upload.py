"""
Partner (Spotlight) field values arriving in a contributor's list upload
(OSDEV-4092).

Until now a list upload ignored partner field columns completely. Only two
paths created partner extended fields: the v1 single-location contribution
flow, and the moderator-driven Google Sheet upload added in OSDEV-2657.
`ProcessingFacilityList` called `create_extendedfields_for_single_item` but
never its partner counterpart, so a contributor who put a Spotlight column
in their CSV saw it silently dropped.

Everything here delegates to `PartnerFieldSheetParser`, the parser the
moderator sheet upload already uses, rather than restating its rules. Both
paths read spreadsheet cells, so both need the same column conventions and
the same string-to-typed-value coercion, and a second implementation would
drift from the first. That means a contributor's file follows exactly the
conventions a moderator's sheet does:

* a scalar field (string, int, float) is filled by a column whose header is
  the field's name exactly;
* an object field is filled by one column per leaf property, named
  ``<field name>_<flattened property path>``.

Columns that match none of the contributor's fields are left alone: a list
is mostly ordinary columns (name, address, country, sector), and they are
not this module's business.
"""
from typing import Dict, Iterable, List, Mapping, Tuple

import jsonschema
from jsonschema.exceptions import ValidationError as JsonSchemaValidationError
from jsonschema.validators import Draft202012Validator

from api.management.commands.direct_data_load import RESERVED_RAW_DATA_KEYS
from api.models.partner_field import PartnerField
from api.partner_data_file_upload.parsing.parser import PartnerFieldSheetParser
from api.partner_data_file_upload.parsing.types import ColumnMapping

FORMAT_CHECKER = jsonschema.FormatChecker()


def build_partner_column_mappings(
    contributor,
    headers: Iterable[str],
) -> Dict[str, ColumnMapping]:
    """
    Work out which of this contributor's partner fields each uploaded
    column fills, ignoring every column that fills none of them.

    `PartnerFieldSheetParser.build_column_mappings` is deliberately not
    used: it treats an unmatched column as an error, which is right for a
    sheet a moderator prepared for exactly this purpose and wrong for a
    facility list, where most columns are ordinary location data. The
    per-column matching rule itself is still the parser's.

    A contributor with no partner fields gets an empty mapping, so the
    whole feature costs one query and nothing else for everybody else.
    """
    contributor_fields = PartnerFieldSheetParser \
        .get_contributor_partner_fields(contributor)
    if not contributor_fields:
        return {}

    mappings: Dict[str, ColumnMapping] = {}
    for header in headers:
        column = str(header) if header is not None else ''
        if not column or column in mappings:
            continue
        mapping = PartnerFieldSheetParser.match_column(
            column,
            contributor_fields,
        )
        if mapping is None:
            continue
        # `direct_data_load` refuses these names for the same reason: the
        # platform writes an ExtendedField under each of them itself, and
        # a second row with a partner field's shape breaks every reader
        # that unpacks the standard one.
        if mapping.partner_field.name in RESERVED_RAW_DATA_KEYS:
            continue
        mappings[column] = mapping

    return mappings


def partner_values_for_row(
    record: Mapping[str, object],
    column_mappings: Mapping[str, ColumnMapping],
) -> Tuple[Dict[str, object], List[str]]:
    """
    Turn one uploaded row into partner field values keyed by field name,
    ready to hand to `create_partner_extendedfields_for_single_item`.

    Returns the values and a list of human-readable problems. A cell that
    cannot be read as its field's type (``twelve`` for an int field) is
    reported rather than stored, and reported per column so a contributor
    can fix every bad cell in one pass. Empty cells are skipped, so a
    partially filled column is not an error.
    """
    if not column_mappings:
        return {}, []

    # A row carrying no partner values at all is the normal case in a
    # facility list and must not be an error. `build_patch_raw_data`
    # raises "No partner field values provided." for it, which is right
    # for a moderator's sheet, where partner data is the whole point of
    # the row, and wrong here.
    if all(
        PartnerFieldSheetParser.is_cell_empty(record.get(column))
        for column in column_mappings
    ):
        return {}, []

    try:
        raw_data = PartnerFieldSheetParser.build_patch_raw_data(
            record,
            column_mappings,
        )
    except ValueError as error:
        # Kept whole. `build_patch_raw_data` joins its per-column
        # messages with '; ', and a cell value may itself contain that,
        # so splitting the string back apart invents errors that were
        # never raised.
        return {}, [str(error)]

    schema_errors = _schema_errors(raw_data, column_mappings)
    if schema_errors:
        return {}, schema_errors

    return raw_data, []


def _schema_errors(
    raw_data: Mapping[str, object],
    column_mappings: Mapping[str, ColumnMapping],
) -> List[str]:
    '''
    Check an object field's assembled value against its JSON Schema.

    The cell parsers only check each leaf's primitive type, so without
    this a list upload would be the one write path that skips the schema:
    the v1 API, the partner data file upload and `direct_data_load` all
    reach `PartnerFieldTypeProcessor`, which runs the same validator
    against the same schema. A value that the API answers 422 for must
    not be storable by uploading a file instead.
    '''
    fields_by_name = {
        mapping.partner_field.name: mapping.partner_field
        for mapping in column_mappings.values()
    }

    errors = []
    for field_name, value in raw_data.items():
        partner_field = fields_by_name.get(field_name)
        if partner_field is None:
            continue
        if partner_field.type != PartnerField.OBJECT:
            continue
        schema = partner_field.json_schema
        if not schema:
            continue
        try:
            Draft202012Validator(
                schema=schema,
                format_checker=FORMAT_CHECKER,
            ).validate(instance=value)
        except JsonSchemaValidationError as error:
            path = '.'.join(str(part) for part in error.absolute_path)
            errors.append(
                f'{field_name}: {path}: {error.message}' if path
                else f'{field_name}: {error.message}'
            )
        except Exception as error:
            errors.append(f'{field_name}: schema validation error: {error}')

    return errors
