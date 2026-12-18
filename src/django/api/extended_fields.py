import math
import re
from api.models import Contributor, ExtendedField, ProductType
from api.facility_type_processing_type import (
    get_facility_and_processing_type,
)
from api.isic_taxonomy.isic_lookup import (
    full_entry,
    is_single_level,
    match_isic,
)


def extract_int_range_value(value):
    """
    Excel workbooks mat contain decimal values for number_of_workers. Matching
    the decimal in the regex then using int(float(x)) ensures that a plain
    integer is extracted.
    """
    values = [int(float(x)) for x
              in re.findall(r'([0-9.]+)', str(value).replace(',', ''))]
    return {"min": min(values, default=0), "max": max(values, default=0)}


MAX_PRODUCT_TYPE_COUNT = 50


def get_matched_values(field_value, sector):
    results = []
    for value in field_value:
        result = get_facility_and_processing_type(value, sector)
        results.append(result)
    return results


def get_facility_and_processing_type_extendfield_value(
    field_value, sector,
    is_claim_edit=False
):
    if is_claim_edit:
        field_value_capitalized = []

        if isinstance(field_value, list):
            field_value_capitalized = (
                [value.capitalize() for value in field_value]
            )

        if isinstance(field_value, str):
            separated_vals = field_value.split("|")
            field_value_capitalized = (
                [value.strip().capitalize() for value in separated_vals]
            )

        raw_values = '|'.join(field_value_capitalized)
        results = get_matched_values(field_value_capitalized, sector)
    else:
        processed_values = field_value.get('processed_values')
        raw_values = field_value.get('raw_values')
        results = get_matched_values(processed_values, sector)

    return {
        'raw_values': raw_values,
        'matched_values': results,
    }


def get_non_empty_matched_values(matched_values, match_value_index):
    # matched_values entries are tuples:
    # (field_type, match_type, facility_type, processing_type)
    def is_valid_value(value):
        return value and len(value) > match_value_index \
            and value[match_value_index]

    return [
        value[match_value_index]
        for value in matched_values
        if is_valid_value(value)
    ]


def update_claim_fields(claim, claim_fields_to_update):
    changed_claim_fields = []
    for claim_field, claim_value in claim_fields_to_update.items():
        if getattr(claim, claim_field) != claim_value:
            setattr(claim, claim_field, claim_value)
            changed_claim_fields.append(claim_field)

    if changed_claim_fields:
        claim.save(update_fields=changed_claim_fields + ['updated_at'])


# As many values as the v1 API accepts for isic_4, so one cell cannot set
# off thousands of lookups.
MAX_ISIC_VALUES = 15
# The field an ISIC value arrives in says its revision.
ISIC_REVISION_BY_FIELD = {ExtendedField.ISIC_4: '4', ExtendedField.ISIC_5: '5'}
BARE_CODE = re.compile(r'^\s*([A-Za-z]|\d{1,4})\s*$')


def _isic_texts(entry, revision):
    # Values are separated by "|". Many titles contain commas, so commas
    # only split a value made of bare codes ("1311, 1312").
    texts = []
    for part in entry.split('|'):
        pieces = part.split(',')
        if not match_isic(part, revision) and all(
            BARE_CODE.match(piece) or not piece.strip() for piece in pieces
        ):
            texts.extend(piece for piece in pieces if piece.strip())
        elif part.strip():
            texts.append(part)
        if len(texts) >= MAX_ISIC_VALUES:
            break
    return texts[:MAX_ISIC_VALUES]


def get_isic_extendedfield_value(field_value, field_name):
    revision = ISIC_REVISION_BY_FIELD[field_name]
    if field_value is None:
        return {'raw_value': []}

    if isinstance(field_value, list):
        entries = field_value
    else:
        entries = [field_value]

    normalized_entries = []
    matched_values = []
    for entry in entries:
        if entry in (None, '', {}):
            continue
        # A list upload sends text: ISIC codes or titles of the column's
        # revision. Values that match nothing are left out rather than
        # guessed.
        if isinstance(entry, str):
            for text in _isic_texts(entry, revision):
                match = match_isic(text, revision)
                if match:
                    # A copy: match_isic is cached and shares its result.
                    normalized_entries.append(dict(match[0]))
                    matched_values.append([text.strip(), match[1]])
            continue
        if not isinstance(entry, dict) or all_values_empty(entry):
            continue
        # ISIC 5 values are stored with every level filled in, which its
        # index columns rely on. isic_4 objects (v1 API, RBA) are stored as
        # sent, except a single level with a valid code, as the
        # single-location form sends, which gets its parent levels.
        if revision == '5' or is_single_level(entry, revision):
            entry = full_entry(entry, revision)
        if entry:
            normalized_entries.append(entry)

    value = {'raw_value': normalized_entries}
    if matched_values:
        value['matched_values'] = matched_values
    return value


def get_parent_company_extendedfield_value(field_value):
    matches = Contributor.objects.filter_by_name(field_value)

    if matches.exists():
        return {
            'raw_value': field_value,
            'contributor_name': matches[0].name,
            'contributor_id': matches[0].id
        }
    else:
        return {
            'raw_value': field_value,
            'name': field_value
        }


def get_parent_company_os_id_extendedfield_value(field_value):

    return {
        'raw_values':  field_value,
    }


def get_product_type_extendedfield_value(field_value):

    return {
        'raw_values':  field_value,
    }


def all_values_empty(value):
    if value is not None:
        if isinstance(value, list):
            return all(v in (None, "") for v in value)
        if isinstance(value, dict):
            return all(v in (None, "") for v in value.values())

    return False


def create_extendedfield(field, field_value, item, contributor):
    extended_field = build_extendedfield(field, field_value, item, contributor)
    if extended_field is not None:
        extended_field.save()


def build_extendedfield(field, field_value, item, contributor):
    """
    The ExtendedField for one raw column value, unsaved, or None when
    the value is empty or unusable. `create_extendedfield` saves it;
    callers that rebuild many at once can bulk-create instead.
    """
    value = extendedfield_value(field, field_value, item)
    if value is None:
        return None
    return ExtendedField(
        contributor=contributor,
        facility_list_item=item,
        field_name=field,
        value=value
    )


def _data_center_value(field, field_value):
    if field in ExtendedField.DATA_CENTER_NUMERICAL_FIELDS:
        field_value = get_integer_or_double_value(field_value)
    return {'raw_value': field_value}


def extendedfield_value(field, field_value, item):
    """
    The stored value for one raw column value, or None when the value is
    empty or unusable. Depends on the item only through its sector (for
    facility and processing types), so callers may cache by field,
    value and sector.
    """
    if field_value is None or field_value == "" \
            or all_values_empty(field_value):
        return None
    if field == ExtendedField.NUMBER_OF_WORKERS:
        return extract_int_range_value(field_value)
    if field == ExtendedField.PARENT_COMPANY:
        return get_parent_company_extendedfield_value(field_value)
    if field == ExtendedField.PARENT_COMPANY_OS_ID:
        return get_parent_company_os_id_extendedfield_value(field_value)
    if field == ExtendedField.PRODUCT_TYPE:
        return get_product_type_extendedfield_value(field_value)
    if field in (ExtendedField.FACILITY_TYPE, ExtendedField.PROCESSING_TYPE):
        return get_facility_and_processing_type_extendfield_value(
            field_value, item.sector)
    if field in (ExtendedField.DUNS_ID, ExtendedField.LEI_ID,
                 ExtendedField.RBA_ID):
        return {'raw_value': field_value}
    if field in ExtendedField.DATA_CENTER_FIELDS:
        return _data_center_value(field, field_value)
    if field in ISIC_REVISION_BY_FIELD:
        normalized_isic = get_isic_extendedfield_value(field_value, field)
        return normalized_isic if normalized_isic.get('raw_value') else None
    return field_value


OBJECT_FIELD_TYPE = "object"


def create_partner_extendedfield(
        field,
        field_value,
        field_type,
        item,
        contributor
):
    if field_value is not None and field_value != "" \
            and not all_values_empty(field_value):
        if field_type == OBJECT_FIELD_TYPE:
            field_value = {
                'raw_values': field_value,
            }
        else:
            field_value = {
                'raw_value': field_value,
            }

        ExtendedField.objects.create(
            contributor=contributor,
            facility_list_item=item,
            field_name=field,
            value=field_value
        )


RAW_DATA_FIELDS = (
    ExtendedField.NUMBER_OF_WORKERS,
    ExtendedField.NATIVE_LANGUAGE_NAME,
    ExtendedField.PARENT_COMPANY,
    ExtendedField.PARENT_COMPANY_OS_ID,
    ExtendedField.PRODUCT_TYPE,
    ExtendedField.FACILITY_TYPE,
    ExtendedField.PROCESSING_TYPE,
    ExtendedField.DUNS_ID,
    ExtendedField.LEI_ID,
    ExtendedField.RBA_ID,
    ExtendedField.ISIC_4,
    ExtendedField.ISIC_5,
) + ExtendedField.DATA_CENTER_FIELDS


def create_extendedfields_for_single_item(
        item,
        raw_data
):
    if item.id is None:
        return False
    contributor = item.source.contributor

    for field in RAW_DATA_FIELDS:
        field_value = raw_data.get(field)
        create_extendedfield(field, field_value, item, contributor)


def create_partner_extendedfields_for_single_item(
    item,
    raw_data,
    partner_fields=None
):
    """
    Store a contribution's partner field values on the list item.

    `partner_fields` lets a caller pass the contributor's fields it has
    already loaded. `all_partner_fields_including_inactive` builds a fresh
    queryset on every access, so a list upload calling this once per row
    would otherwise run one query per row (OSDEV-4092).
    """
    if item.id is None:
        return False

    contributor = item.source.contributor

    if partner_fields is None:
        partner_fields = contributor.all_partner_fields_including_inactive

    for partner_field in partner_fields:
        field = partner_field.name
        field_type = partner_field.type
        field_value = raw_data.get(field)

        create_partner_extendedfield(
            field,
            field_value,
            field_type,
            item,
            contributor
        )


def update_extendedfields_for_list_item(list_item):
    for extended_field in ExtendedField.objects.filter(
            facility_list_item=list_item):
        extended_field.facility = list_item.facility
        extended_field.save()


CLAIM_FIELDS = (
    ('facility_name_english', ExtendedField.NAME),
    ('facility_address', ExtendedField.ADDRESS),
    ('facility_workers_count', ExtendedField.NUMBER_OF_WORKERS),
    ('facility_name_native_language', ExtendedField.NATIVE_LANGUAGE_NAME),
    ('facility_production_types', ExtendedField.PROCESSING_TYPE),
    ('facility_type', ExtendedField.FACILITY_TYPE),
    ('parent_company', ExtendedField.PARENT_COMPANY),
    ('parent_company_name', ExtendedField.PARENT_COMPANY),
    ('facility_product_types', ExtendedField.PRODUCT_TYPE),
    ('isic_4', ExtendedField.ISIC_4),
    ('isic_5', ExtendedField.ISIC_5),
)


def create_extendedfields_for_claim(claim):
    if claim.id is None:
        return False
    c = claim.contributor
    f = claim.facility

    claim_fields_to_update = {}

    for claim_field, extended_field in CLAIM_FIELDS:
        if extended_field == ExtendedField.FACILITY_TYPE:
            # We have unified the facility type and processing type in the UI
            # into a single processing type field but we still want to create a
            # facility type extended field based on processing types selected
            field_value = getattr(claim, 'facility_production_types')
        else:
            field_value = getattr(claim, claim_field)
        if field_value not in (None, "", []):
            if extended_field == ExtendedField.NUMBER_OF_WORKERS:
                field_value = extract_int_range_value(field_value)
            elif extended_field == ExtendedField.PARENT_COMPANY:
                field_value = get_parent_company_extendedfield_value(
                    field_value.name
                    if claim_field == "parent_company" else field_value
                )
            elif extended_field in [ExtendedField.PROCESSING_TYPE,
                                    ExtendedField.FACILITY_TYPE]:
                field_value = (
                    get_facility_and_processing_type_extendfield_value(
                       field_value, claim.sector, True
                    )
                )
                matched_values = field_value.get('matched_values', [])

                if extended_field == ExtendedField.PROCESSING_TYPE:
                    processing_types = list(dict.fromkeys(
                        get_non_empty_matched_values(matched_values, 3)
                    ))
                    claim_fields_to_update['facility_production_types'] = (
                        processing_types if processing_types else None
                    )
                elif extended_field == ExtendedField.FACILITY_TYPE:
                    facility_types = list(dict.fromkeys(
                        get_non_empty_matched_values(matched_values, 2)
                    ))
                    claim_fields_to_update['facility_type'] = (
                        '|'.join(facility_types) if facility_types else None
                    )
            elif extended_field == ExtendedField.PRODUCT_TYPE:
                field_value = get_product_type_extendedfield_value(field_value)
            elif extended_field in ISIC_REVISION_BY_FIELD:
                field_value = get_isic_extendedfield_value(
                    field_value, extended_field,
                )

            try:
                field = ExtendedField.objects.get(facility_claim=claim,
                                                  field_name=extended_field)
                field.value = field_value
                field.save()
            except ExtendedField.DoesNotExist:
                ExtendedField.objects.create(contributor=c,
                                             facility=f,
                                             facility_claim=claim,
                                             field_name=extended_field,
                                             value=field_value)
        else:
            ExtendedField.objects.filter(facility_claim=claim,
                                         field_name=extended_field).delete()

    # Sync claim fields with normalized values resolved for
    # facility/processing type extended fields.
    update_claim_fields(claim, claim_fields_to_update)


def get_product_types():
    product_types = list(ProductType.objects.all()
                         .values_list('value', flat=True))
    ef_values = (ExtendedField.objects.filter(field_name='product_type')
                 .values_list('value__raw_values', flat=True))
    flat_ef_value_titles = [item.title() for sublist in
                            ef_values for item in sublist]
    product_types.extend(flat_ef_value_titles)
    # Converting to a set and back removes duplicates
    product_types = list(set(product_types))
    product_types.sort()
    return product_types


def get_integer_or_double_value(value):
    """
    Return a numeric value as an int when it represents a whole number, as a
    float when it has a fractional part, or as a string when it is not
    numeric.

    Parsing goes through float() first on purpose. int() silently truncates
    float input - int(1.2) returns 1 without raising - so trying int() first
    would corrupt fractional values that arrive as native floats (for example
    a PUE of 1.2 from a JSON API payload) instead of falling through to the
    float branch.
    """
    # Booleans are ints in Python; keep them out of the numeric branches.
    if isinstance(value, bool):
        return str(value)

    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)

    # NaN and Infinity are not valid JSON and cannot be stored in the value
    # JSONField, so keep the original representation instead.
    if not math.isfinite(number):
        return str(value)

    if number.is_integer():
        return int(number)

    return number
