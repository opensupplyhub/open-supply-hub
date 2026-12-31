from rest_framework.fields import BooleanField

from api.constants import FacilitiesQueryParams

# The same spellings FacilityQueryParamsSerializer.claimed (a DRF
# BooleanField) accepts, so a value that passes validation is never
# silently ignored here.
CLAIMED_TRUE_VALUES = frozenset(
    str(v).lower() for v in BooleanField.TRUE_VALUES
)
CLAIMED_FALSE_VALUES = frozenset(
    str(v).lower() for v in BooleanField.FALSE_VALUES
)


def apply_claimed_filter(facilities_queryset, params):
    """
    Narrow a FacilityIndex queryset by the `claimed` query param.

    `claimed=true` keeps facilities with at least one approved claim;
    `claimed=false` keeps those with none. Any other value, or no value,
    leaves the queryset unchanged: FacilityQueryParamsSerializer rejects
    bad values on the endpoints that validate their params. `yes`/`no`,
    `on`/`off` and the other DRF boolean spellings work too.

    An unclaimed facility stores an empty `approved_claim_ids` array (the
    column is NOT NULL).
    """
    raw_value = params.get(FacilitiesQueryParams.CLAIMED, None)
    if raw_value is None:
        return facilities_queryset

    value = str(raw_value).strip().lower()

    if value in CLAIMED_TRUE_VALUES:
        return facilities_queryset.exclude(approved_claim_ids=[])
    if value in CLAIMED_FALSE_VALUES:
        return facilities_queryset.filter(approved_claim_ids=[])
    return facilities_queryset
