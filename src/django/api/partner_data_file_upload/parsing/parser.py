import json
from typing import Dict, List, Mapping, Optional, Tuple

from api.models.partner_field import PartnerField
from api.partner_data_file_upload.constants import (
    RESERVED_COLUMNS,
    SNAKE_CASE_COLUMN_PATTERN,
)
from api.partner_data_file_upload.parsing.cell_value_parsers import (
    CELL_PARSERS,
    LEAF_TYPE_VALIDATORS,
)
from api.partner_data_file_upload.parsing.types import (
    ColumnMapping,
    header_label,
)


class PartnerFieldSheetParser:
    @staticmethod
    def _raise_validation_errors(errors: List[str]) -> None:
        if errors:
            raise ValueError("; ".join(errors))

    @classmethod
    def build_header_map(cls, headers: List[str]) -> Dict[str, int]:
        header_map = {}
        duplicate_headers = []
        for idx, header in enumerate(headers):
            column_name = header_label(header)
            if not column_name.strip():
                continue
            if column_name in header_map:
                if column_name not in duplicate_headers:
                    duplicate_headers.append(column_name)
                continue
            header_map[column_name] = idx

        if duplicate_headers:
            raise ValueError(
                "Sheet contains duplicate headers: "
                f"{','.join(sorted(duplicate_headers))}"
            )
        return header_map

    @classmethod
    def validate_headers(cls, header_map: Dict[str, int]) -> List[str]:
        errors = []
        if not header_map:
            errors.append("Google Sheet header row is empty.")
            cls._raise_validation_errors(errors)

        invalid_headers = sorted(
            column
            for column in header_map
            if not SNAKE_CASE_COLUMN_PATTERN.match(column)
        )
        if invalid_headers:
            errors.append(
                "Sheet headers must already be lowercase snake_case "
                "(for example 'os_id', not 'OS ID'): "
                f"{','.join(invalid_headers)}"
            )

        if "os_id" not in header_map:
            errors.append("Sheet must include required column 'os_id'.")

        data_columns = [
            column
            for column in header_map
            if column not in RESERVED_COLUMNS
        ]
        if not data_columns:
            errors.append(
                "Sheet must include at least one partner field column "
                "in addition to os_id."
            )

        cls._raise_validation_errors(errors)
        return data_columns

    @staticmethod
    def parse_json_schema(partner_field: PartnerField) -> Optional[dict]:
        json_schema = partner_field.json_schema
        if json_schema is None:
            return None
        if isinstance(json_schema, dict):
            return json_schema
        if isinstance(json_schema, str):
            try:
                return json.loads(json_schema)
            except (json.JSONDecodeError, TypeError):
                return None
        return None

    @classmethod
    def collect_unsupported_array_paths(
        cls,
        schema: dict,
        prefix_segments: Optional[List[str]] = None,
    ) -> List[str]:
        prefix_segments = prefix_segments or []
        properties = schema.get("properties", {})
        if not isinstance(properties, dict):
            return []

        unsupported = []
        for key, subschema in properties.items():
            if not isinstance(subschema, dict):
                continue

            segments = prefix_segments + [key]
            path_str = "_".join(segments)
            if subschema.get("type") == "array":
                unsupported.append(path_str)
                continue

            if cls._is_nested_object_schema(subschema):
                unsupported.extend(
                    cls.collect_unsupported_array_paths(subschema, segments)
                )
        return unsupported

    @classmethod
    def iter_schema_leaf_paths(
        cls,
        schema: dict,
        prefix_segments: Optional[List[str]] = None,
    ):
        prefix_segments = prefix_segments or []
        properties = schema.get("properties", {})
        if not isinstance(properties, dict):
            return

        for key, subschema in properties.items():
            if not isinstance(subschema, dict):
                continue

            segments = prefix_segments + [key]
            schema_type = subschema.get("type")

            if schema_type == "array":
                continue

            if cls._is_nested_object_schema(subschema):
                yield from cls.iter_schema_leaf_paths(subschema, segments)
            else:
                path_str = "_".join(segments)
                yield path_str, segments, subschema

    @staticmethod
    def _is_nested_object_schema(schema: dict) -> bool:
        if schema.get("type") == "object":
            return bool(schema.get("properties"))
        return bool(schema.get("properties")) and schema.get("type") is None

    @classmethod
    def allowed_flattened_columns(
        cls,
        field_name: str,
        schema: dict,
    ) -> Dict[str, Tuple[List[str], dict]]:
        allowed = {}
        for path_str, segments, leaf_schema in cls.iter_schema_leaf_paths(
            schema
        ):
            allowed[f"{field_name}_{path_str}"] = (segments, leaf_schema)
        return allowed

    @classmethod
    def get_contributor_partner_fields(cls, contributor) -> List[PartnerField]:
        """
        Return every partner field assigned to the contributor, including
        fields with active=False. Active fields come first, and each group
        is sorted by name from Z to A.

        Why include inactive fields: `contributor.partner_fields` only
        returns fields with active=True, so a sheet column for an inactive
        field would match no field and build_column_mappings would raise an
        error for it. Inactive fields are hidden from the public, but a
        partner assigned to one must still be able to load data into it.
        The API (PATCH /api/v1/production-locations/{os_id}/) and the
        `direct_data_load` management command already allow this.

        Why the order matters: `match_column` gives a column to the first
        field in this list that matches it, and one column name can match
        two fields. For example, 'audit_score' matches a text field named
        'audit_score' and also the 'score' property of an object field named
        'audit'.

        Why active fields first: before inactive fields were included, a
        column could only go to an active field. Putting active fields
        first keeps it that way, so every column that matched an active
        field before still goes to that same field, and inactive fields
        only get columns that no active field matches.

        Why Z to A within each group: it puts 'audit_score' before 'audit',
        so when two fields of the same group match, the column always goes
        to the field whose whole name is the column name.

        Keep this order the same as in `direct_data_load`. Both routes sort
        the partner fields the same two ways: active fields first, then
        field name from Z to A. When a column name matches two fields, the
        first one in the list gets the column. Because both routes use the
        same order, a column goes to the same field whichever route is
        used. If you change the order here, change it in `direct_data_load`
        too.
        """
        return list(
            contributor.all_partner_fields_including_inactive.order_by(
                "-active",
                "-name",
            )
        )

    @classmethod
    def match_column(
        cls,
        column: str,
        contributor_fields: List[PartnerField],
    ) -> Optional[ColumnMapping]:
        for partner_field in contributor_fields:
            if partner_field.type in (
                PartnerField.STRING,
                PartnerField.INT,
                PartnerField.FLOAT,
            ):
                if column == partner_field.name:
                    return ColumnMapping(
                        column_name=column,
                        partner_field=partner_field,
                    )
                continue

            if partner_field.type != PartnerField.OBJECT:
                continue

            schema = cls.parse_json_schema(partner_field)
            if not schema:
                continue

            prefix = f"{partner_field.name}_"
            if not column.startswith(prefix):
                continue

            allowed = cls.allowed_flattened_columns(
                partner_field.name,
                schema,
            )
            if column not in allowed:
                continue

            path_segments, leaf_schema = allowed[column]
            return ColumnMapping(
                column_name=column,
                partner_field=partner_field,
                path_segments=path_segments,
                leaf_schema=leaf_schema,
            )

        return None

    @classmethod
    def build_column_mappings(
        cls,
        data_columns: List[str],
        contributor,
    ) -> Tuple[Dict[str, ColumnMapping], Dict[str, PartnerField]]:
        """
        Work out which of the contributor's partner fields each sheet column
        fills, and raise ValueError if any column can't be filled.

        Returns two dicts:
        - column name -> ColumnMapping (the field the column fills, plus the
          property path inside the field for an object field's column)
        - field name -> PartnerField, for every field that at least one
          column was matched to

        The ValueError lists every problem found in the sheet's columns, so
        the moderator can fix them all before uploading again.
        """
        # Step 1: get every field assigned to this contributor, including
        # inactive ones. Active fields come first, and each group is sorted
        # by name from Z to A. The docstring of
        # get_contributor_partner_fields explains why.
        contributor_fields = cls.get_contributor_partner_fields(contributor)
        contributor_allowed = {field.name for field in contributor_fields}

        column_mappings = {}
        partner_fields_by_name = {}
        unmatched_columns = []
        unauthorized_fields = set()

        # Step 2: try to match each sheet column to one of those fields.
        for column in data_columns:
            mapping = cls.match_column(column, contributor_fields)

            # No field matched: add the column to unmatched_columns. Step 3
            # reports these columns, and steps 4 and 5 use them to find the
            # field each one was probably meant for.
            if mapping is None:
                unmatched_columns.append(column)
                continue

            # The matched field isn't assigned to this contributor. This
            # can't happen today, because match_column only receives the
            # contributor's own fields. The check is a safeguard: if a
            # future change passed other fields to match_column, a
            # contributor still couldn't write to a field not assigned to
            # it.
            if mapping.partner_field.name not in contributor_allowed:
                unauthorized_fields.add(mapping.partner_field.name)
                continue

            # Matched: store the mapping under the column name, and store
            # the field under its own name to record that the sheet uses
            # it.
            column_mappings[column] = mapping
            partner_fields_by_name[mapping.partner_field.name] = (
                mapping.partner_field
            )

        # Step 3: add an error message for the unmatched and unauthorized
        # columns found in step 2. Messages are collected in mapping_errors
        # and raised together in step 6, so one ValueError lists every
        # problem.
        mapping_errors = []
        if unmatched_columns:
            mapping_errors.append(
                "Unknown or invalid sheet columns, or columns the "
                "contributor is not authorized to write: "
                f"{','.join(sorted(unmatched_columns))}"
            )

        if unauthorized_fields:
            mapping_errors.append(
                "Contributor is not permitted to write partner field(s): "
                f"{','.join(sorted(unauthorized_fields))}"
            )

        # Step 4: find unmatched columns whose name starts with
        # '<object field name>_' for an object field with no JSON schema.
        # match_column needs the schema to know which property columns an
        # object field has, so it can't match any column to such a field.
        # For each field found, add an error saying the field has no JSON
        # schema, which tells the moderator more than the "Unknown or
        # invalid sheet columns" error from step 3 does.
        object_fields_without_schema = sorted(
            field.name
            for field in contributor_fields
            if field.type == PartnerField.OBJECT
            and not cls.parse_json_schema(field)
        )
        # Only unmatched columns are checked. A column that already matched
        # some field is not counted as meant for a schema-less object field,
        # even if its name happens to start with that object field's name.
        schema_missing_fields = set()
        for column in unmatched_columns:
            for field_name in object_fields_without_schema:
                if column.startswith(f"{field_name}_"):
                    schema_missing_fields.add(field_name)
        if schema_missing_fields:
            mapping_errors.append(
                "Partner field(s) are object type but have no JSON schema "
                "for flattened columns: "
                f"{','.join(sorted(schema_missing_fields))}"
            )

        # Step 5: add an error for each object field the sheet uses that has
        # a list (array) property, because a list doesn't fit in one sheet
        # cell. Object fields the sheet has no columns for are skipped, so a
        # field with a list property that the sheet doesn't touch can't make
        # this function raise.
        for partner_field in contributor_fields:
            if partner_field.type != PartnerField.OBJECT:
                continue

            # The sheet uses this field if (a) step 2 matched a column to
            # it, or (b) an unmatched column's name starts with
            # '<field name>_'. Case (b) is needed because match_column never
            # matches a column to a list property, so a column meant for one
            # ends up in unmatched_columns. Columns that matched another
            # field are not checked in (b), even if their name happens to
            # start with this field's name.
            prefix = f"{partner_field.name}_"
            is_used = partner_field.name in partner_fields_by_name or any(
                column.startswith(prefix) for column in unmatched_columns
            )
            if not is_used:
                continue

            # A field with no JSON schema has no properties to check for
            # lists. Step 4 already reported any unmatched column meant for
            # it.
            schema = cls.parse_json_schema(partner_field)
            if not schema:
                continue

            array_paths = cls.collect_unsupported_array_paths(schema)
            if array_paths:
                mapping_errors.append(
                    "Partner field "
                    f"'{partner_field.name}' has unsupported array "
                    "properties: "
                    f"{','.join(sorted(array_paths))}"
                )

        # Step 6: if mapping_errors has any messages, raise one ValueError
        # containing all of them. Otherwise return the two dicts, which the
        # processor uses to read each row's values.
        cls._raise_validation_errors(mapping_errors)
        return column_mappings, partner_fields_by_name

    @staticmethod
    def build_record_from_row(
        row: List[str],
        header_map: Mapping[str, int],
    ) -> Dict[str, object]:
        record = {}
        for field_name, col_idx in header_map.items():
            value = row[col_idx] if col_idx < len(row) else None
            record[field_name] = (
                value.strip() if isinstance(value, str) else value
            )
        return record

    @staticmethod
    def row_has_values(record: Mapping[str, object]) -> bool:
        return any(
            value is not None and (not isinstance(value, str) or value.strip())
            for value in record.values()
        )

    @classmethod
    def row_has_existing_outcome(cls, record: Mapping[str, object]) -> bool:
        return (
            not cls.is_cell_empty(record.get("moderation_id"))
            or not cls.is_cell_empty(record.get("error"))
        )

    @staticmethod
    def is_cell_empty(value: object) -> bool:
        if value is None:
            return True
        if isinstance(value, str) and not value.strip():
            return True
        return False

    @classmethod
    def parse_cell_value(cls, value: object, partner_field: PartnerField):
        parser = CELL_PARSERS.get(partner_field.type)
        if not parser:
            raise ValueError(
                f"Unsupported partner field type '{partner_field.type}'."
            )
        return parser(value)

    @classmethod
    def parse_leaf_cell_value(cls, value: object, leaf_schema: dict):
        schema_type = leaf_schema.get("type")

        validator = LEAF_TYPE_VALIDATORS.get(schema_type)
        if validator:
            return validator(value)

        if schema_type == "string" or "enum" in leaf_schema:
            return str(value).strip()

        raise ValueError(
            f"Unsupported JSON schema type '{schema_type}'."
        )

    @staticmethod
    def set_nested_value(
        target: dict,
        path_segments: List[str],
        value: object,
    ) -> None:
        current = target
        for segment in path_segments[:-1]:
            current = current.setdefault(segment, {})
        current[path_segments[-1]] = value

    @classmethod
    def build_patch_raw_data(
        cls,
        record: Mapping[str, object],
        column_mappings: Mapping[str, ColumnMapping],
    ) -> Dict[str, object]:
        raw_data = {}
        object_values = {}
        parse_errors = []

        for column_name, mapping in column_mappings.items():
            cell_value = record.get(column_name)
            if cls.is_cell_empty(cell_value):
                continue

            partner_field = mapping.partner_field
            try:
                if mapping.path_segments is None:
                    raw_data[partner_field.name] = cls.parse_cell_value(
                        cell_value,
                        partner_field,
                    )
                else:
                    nested = object_values.setdefault(partner_field.name, {})
                    parsed_value = cls.parse_leaf_cell_value(
                        cell_value,
                        mapping.leaf_schema,
                    )
                    cls.set_nested_value(
                        nested,
                        mapping.path_segments,
                        parsed_value,
                    )
            except ValueError as error:
                parse_errors.append(f"{column_name}: {error}")

        for field_name, nested_value in object_values.items():
            raw_data[field_name] = nested_value

        if parse_errors:
            cls._raise_validation_errors(parse_errors)

        if not raw_data:
            raise ValueError("No partner field values provided.")

        return raw_data
