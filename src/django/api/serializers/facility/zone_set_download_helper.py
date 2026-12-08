'''
Fills the download cells of partner fields that a zone set feeds
(OSDEV-4070).

A contributed partner field has `ExtendedField` rows, which the search
index copies into `FacilityIndex.extended_fields`, so the download
serializer reads its cells straight off the row. A zone-set field has
no rows: its value is the zone of the set that covers the location,
resolved by `ZoneSetProvider` when the location page or the v1
endpoint is served. The download listed such a field's columns (it is
active and available in downloads) but filled them from
`extended_fields`, where nothing is, so every cell was empty.

This helper resolves the zones for a page of download rows and
returns, per facility, entries shaped like the `extended_fields`
entries of a contributed field (`{"field_name", "value": {"raw_value"
| "raw_values"}}`), so the serializer's existing cell-building path
(schema defaults, dotted columns, value joining) applies unchanged.
The value of each zone comes from `ZoneSetProvider.zone_value`, the
contributor rule from the provider too, and the set's location
filters from `ZoneSet.filters_condition`, so a download cell and the
location page always agree.

Cost: one query per zone set per page (a correlated `ST_Covers`
subquery over the page's rows, answered from the zones' spatial
index, returning each covering zone's value), instead of one per row
per set. Measured on a production-sized database at about 1.5 ms per row
for the two production sets together. `get_entries` falls back to
loading a single facility so a caller that skips `prefetch` (one row
at a time) is still correct, just slower.
'''
from typing import Any, Dict, Iterable, List, Optional, Sequence

from django.db.models import OuterRef, Subquery

from api.models.facility.facility_index import FacilityIndex
from api.models.zone_set import Zone
from api.partner_fields.zone_set_provider import (
    ZoneSetProvider,
    get_active_zone_sets_for_fields,
)

# One entry list per partner field name, shaped like `extended_fields`.
ZoneEntries = Dict[str, List[Dict[str, Any]]]


class ZoneSetDownloadHelper:
    '''
    Per-download cache of the zone-set values of the facilities in a
    download, keyed by facility id.

    Built once per serializer instance with the partner fields the
    download lists. Which of those an active zone set feeds is looked
    up on first use, not at construction, so a serializer that never
    builds a row (header-only calls, the row-builder unit tests)
    makes no query; the lookup honours the `enable_zone_sets` switch
    and skips sets whose field no contributor holds, as the location
    page does.
    '''

    # Facilities per zone query. A download page is at most 250 rows;
    # the bulk export command hands over 50,000 at a time, which would
    # make one very long-running statement per set.
    CHUNK_SIZE = 500

    def __init__(self, partner_fields: Iterable[Any]) -> None:
        self.__field_names: List[str] = [
            field.name for field in partner_fields
        ]
        self.__providers: Optional[List[ZoneSetProvider]] = None
        self.__entries_by_facility: Dict[str, ZoneEntries] = {}

    def prefetch(self, facilities: Iterable[Any]) -> None:
        '''
        Resolve the zone-set values of every facility in `facilities`
        that is not cached yet, in `CHUNK_SIZE` batches. Makes no query
        when no listed field is fed by an active zone set.
        '''
        providers = self.__get_providers()
        if not providers:
            return
        ids = [
            facility.id for facility in facilities
            if facility.id not in self.__entries_by_facility
        ]
        for start in range(0, len(ids), self.CHUNK_SIZE):
            self.__load(ids[start:start + self.CHUNK_SIZE], providers)

    def reset(self) -> None:
        '''
        Drop every cached facility entry. The bulk export reuses one
        serializer across every batch of the whole table and never
        revisits a facility, so it clears the cache between batches
        rather than carrying every row of the table in memory.

        The providers (which sets are active, their filters, who holds
        the field) are kept on purpose: an export's header row is fixed
        when it starts, and one file should reflect one configuration
        rather than switch halfway through if a set is changed while
        the export runs.
        '''
        self.__entries_by_facility.clear()

    def get_entries(self, facility: Any) -> ZoneEntries:
        '''
        The zone-set entries of one facility, by partner field name,
        loading them if `prefetch` has not. Empty for a facility
        outside every zone, or when no listed field is fed by a zone
        set.
        '''
        if facility.id not in self.__entries_by_facility:
            providers = self.__get_providers()
            if not providers:
                return {}
            self.__load([facility.id], providers)
        return self.__entries_by_facility.get(facility.id, {})

    def __get_providers(self) -> List[ZoneSetProvider]:
        if self.__providers is None:
            zone_sets = get_active_zone_sets_for_fields(self.__field_names)
            providers = [ZoneSetProvider(zone_set) for zone_set in zone_sets]
            self.__providers = [
                provider for provider in providers
                if provider.has_contributor()
            ]
        return self.__providers

    def __load(
        self,
        facility_ids: Sequence[str],
        providers: List[ZoneSetProvider],
    ) -> None:
        for facility_id in facility_ids:
            self.__entries_by_facility.setdefault(facility_id, {})
        for provider in providers:
            self.__load_zone_set(facility_ids, provider)

    def __load_zone_set(
        self,
        facility_ids: Sequence[str],
        provider: ZoneSetProvider,
    ) -> None:
        '''
        Resolve one zone set for the facilities in one statement: the
        value of the covering zone of each row (lowest `feature_index`,
        as `ZoneSet.resolve_zone`), restricted by the set's location
        filters. Selecting the value rather than the zone id keeps the
        lookup and the value in one read, so a zone-set re-upload
        committing in between cannot leave a row with a zone that no
        longer exists.
        '''
        zone_set = provider.zone_set
        covering_zone_value = Subquery(
            Zone.objects.filter(
                zone_set_id=zone_set.id,
                geom__covers=OuterRef('location'),
            )
            .order_by('feature_index', 'piece_index')
            .values('value')[:1]
        )
        queryset = FacilityIndex.objects.filter(id__in=facility_ids)
        filters_q = zone_set.filters_condition()
        if filters_q is not None:
            queryset = queryset.filter(filters_q)
        field_name = provider.field_name
        for facility_id, zone_value in queryset.annotate(
            covering_zone_value=covering_zone_value,
        ).values_list('id', 'covering_zone_value'):
            if zone_value is None:
                continue
            value = provider.zone_value(Zone(value=zone_value))
            # A zone whose feature carried no usable value serves
            # nothing on the page; served here, the schema defaults
            # (a maps link, a footnote) would fill a row with no data.
            if not value.get('raw_value') and not value.get('raw_values'):
                continue
            self.__entries_by_facility[facility_id].setdefault(
                field_name, []
            ).append({'field_name': field_name, 'value': value})
