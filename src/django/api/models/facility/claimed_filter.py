from api.constants import (
    FacilitiesQueryParams,
    FacilityClaimStatusFilterValues,
)


def apply_claimed_filter(facilities_queryset, params):
    """
    Narrow a FacilityIndex queryset by the `claim_status` query param.

    `claim_status=claimed` keeps facilities with at least one approved
    claim; `claim_status=unclaimed` keeps those with none. Both, neither or
    no value leaves the queryset unchanged, as does an unknown value:
    FacilityQueryParamsSerializer rejects those on the endpoints that
    validate their params. The name and values match the v1
    production-locations API's `claim_status` (OSDEV-2877).

    An unclaimed facility stores an empty `approved_claim_ids` array (the
    column is NOT NULL).
    """
    values = {
        str(value).strip().lower()
        for value in params.getlist(FacilitiesQueryParams.CLAIM_STATUS)
    }
    wants_claimed = FacilityClaimStatusFilterValues.CLAIMED in values
    wants_unclaimed = FacilityClaimStatusFilterValues.UNCLAIMED in values

    if wants_claimed and not wants_unclaimed:
        return facilities_queryset.exclude(approved_claim_ids=[])
    if wants_unclaimed and not wants_claimed:
        return facilities_queryset.filter(approved_claim_ids=[])
    return facilities_queryset
