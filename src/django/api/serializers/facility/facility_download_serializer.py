import copy
from typing import Any, Dict, Iterable, List

from django.db.models.manager import BaseManager
from rest_framework.serializers import ListSerializer

from api.constants import (
    CLAIMED_DOWNLOAD_FIELDS_MAPPING,
    MASKED_CONTRIBUTOR_LABEL,
)
from api.csv_download import (
    CLAIMED_DOWNLOAD_FIELDS,
    format_download_claimed_fields,
)
from api.helpers.helpers import prefix_a_an
from api.models.facility.facility_manager_index_new import (
    FacilityIndexNewManager,
)
from api.models.partner_field import PartnerField
from api.serializers.facility.data_center_download_helper import (
    DATA_CENTER_INFORMATION_HEADER,
    DataCenterDownloadHelper,
)
from api.serializers.facility.facility_download_serializer_base import (
    FacilityDownloadSerializerBase,
)
from api.serializers.facility.mit_living_wage_download_helper import (
    MIT_LIVING_WAGE_DOWNLOAD_HEADERS,
    MITLivingWageDownloadHelper,
)
from api.serializers.facility.partner_field_helper import (
    apply_schema_defaults,
    build_object_field_cells,
    build_primitive_field_cell,
    get_cached_all_partner_fields,
    group_extended_fields_by_name,
    partner_field_property_paths,
)
from api.serializers.facility.wage_indicator_download_helper import (
    WAGE_INDICATOR_DOWNLOAD_HEADERS,
    WageIndicatorDownloadHelper,
)
from api.serializers.facility.zone_set_download_helper import (
    ZoneSetDownloadHelper,
)
from api.partner_fields.mit_living_wage_provider import MITLivingWageProvider
from api.partner_fields.wage_indicator_provider import WageIndicatorProvider


class FacilityDownloadListSerializer(ListSerializer):
    """Serializes one page of a full facility download.

    Lets the child serializer load per-page data (data center provenance,
    zone-set partner field values) in a few queries before the rows are
    built one facility at a time.
    """

    def to_representation(self, data):
        facilities = data.all() if isinstance(data, BaseManager) else data
        self.child.prefetch_data_center_provenance(facilities)
        self.child.prefetch_zone_values(facilities)
        return super().to_representation(facilities)


class FacilityDownloadSerializer(FacilityDownloadSerializerBase):
    """Builds CSV headers and rows for full (non-embed) facility downloads."""

    class Meta(FacilityDownloadSerializerBase.Meta):
        list_serializer_class = FacilityDownloadListSerializer

    CLAIMED_FIELDS_HEADERS = [
        header for header, _ in CLAIMED_DOWNLOAD_FIELDS_MAPPING
    ]

    PARTNER_FIELD_HEADER_SEPARATOR = "."
    PARTNER_FIELD_VALUE_SEPARATOR = "|"

    def __init__(
        self,
        *args,
        partner_fields: List[PartnerField] | None = None,
        **kwargs,
    ) -> None:
        """Cache partner fields and wage helpers once per download instance.

        Pass ``partner_fields`` to override the active download fields loaded
        from cache (used in tests).
        """
        super().__init__(*args, **kwargs)
        self.__mit_living_wage_helper = MITLivingWageDownloadHelper()
        self.__wage_indicator_helper = WageIndicatorDownloadHelper()
        self.__data_center_helper = DataCenterDownloadHelper(
            self.masked_contributors
        )

        partner_fields_override = partner_fields is not None
        fields = (
            partner_fields
            if partner_fields_override
            else [
                field
                for field in get_cached_all_partner_fields()
                if field.active and field.available_in_data_downloads
            ]
        )
        fields = sorted(fields, key=lambda field: field.name)
        self.__default_partner_fields = [
            field
            for field in fields
            if (
                partner_fields_override
                or not getattr(field, "system_field", False)
            )
        ]
        self.__system_partner_fields = {
            field.name
            for field in fields
            if getattr(field, "system_field", False)
        }
        # Fills the columns of the fields above that a zone set feeds
        # (OSDEV-4070); it looks the sets up on first use, so a
        # header-only serializer makes no query.
        self.__zone_set_helper = ZoneSetDownloadHelper(
            self.__default_partner_fields
        )

    def get_headers(self) -> List[str]:
        """Return the ordered CSV column headers for a full download."""
        return [
            *self.COMMON_HEADERS,
            "contributor (list)",
            *self.EXTENDED_FIELDS_HEADERS,
            *self.CLAIMED_FIELDS_HEADERS,
            self.IS_CLOSED_HEADER,
            *self.get_partner_fields_headers(),
            *self.get_mit_living_wage_headers(),
            *self.get_wage_indicator_headers(),
            DATA_CENTER_INFORMATION_HEADER,
        ]

    def get_row(self, facility: FacilityIndexNewManager) -> List[str]:
        """Return one CSV row for a facility, aligned with ``get_headers``."""
        return [
            *self.get_common_row(facility),
            self.get_contributors(facility),
            *self.get_extended_fields(facility.extended_fields),
            *self.get_claimed_fields(facility),
            self.get_is_closed(facility),
            *self.get_partner_fields_row(facility.extended_fields, facility),
            *self.get_mit_living_wage_row(facility),
            *self.get_wage_indicator_row(facility),
            self.get_data_center_information(facility),
        ]

    def get_contributors(self, facility: FacilityIndexNewManager) -> str:
        """Return pipe-separated contributor names, marking the claimer when
        present.

        Masked (trade union) contributors are relabeled to a neutral
        "Other" - their name, id and list metadata never reach the download.
        """
        masked = self.masked_contributors
        contributors = []
        claim = facility.approved_claim
        if claim is not None:
            claim_name = (
                MASKED_CONTRIBUTOR_LABEL
                if masked.should_mask(claim["contributor"])
                else claim["contributor"]["name"]
            )
            contributors.append("{} (Claimed)".format(claim_name))

        for contributor in facility.contributors:
            if masked.should_mask(contributor):
                contributors.append(MASKED_CONTRIBUTOR_LABEL)
            elif contributor["should_display_associations"]:
                contributors.append(contributor["name"])
            else:
                contributors.append(prefix_a_an(contributor["contrib_type"]))
        return "|".join(contributors)

    def get_claimed_fields(
        self, facility: FacilityIndexNewManager
    ) -> List[str]:
        """Return claim columns from ``approved_claim``, or empty strings when
        unclaimed."""
        claimed_fields = [""] * len(CLAIMED_DOWNLOAD_FIELDS)
        claim = facility.approved_claim
        if claim:
            format_download_claimed_fields(claim, claimed_fields)
        return claimed_fields

    def get_partner_fields_headers(self) -> List[str]:
        """Return partner-field headers; object schemas expand to dotted
        paths."""
        headers: List[str] = []
        for partner_field in self.__default_partner_fields:
            paths = partner_field_property_paths(partner_field)
            if paths:
                for path in paths:
                    headers.append(
                        self.PARTNER_FIELD_HEADER_SEPARATOR.join(
                            (partner_field.name, *path)
                        )
                    )
            else:
                headers.append(partner_field.name)
        return headers

    def get_partner_fields_row(
        self,
        extended_fields: List[Dict[str, Any]],
        facility: FacilityIndexNewManager | None = None,
    ) -> List[str]:
        """Return partner-field cells aligned with
        ``get_partner_fields_headers``.

        Contributed values come from ``extended_fields``. When ``facility``
        is given, the values of the fields a zone set feeds are added from
        the zone covering its location (see ``ZoneSetDownloadHelper``);
        they take the same shape, so one path builds every cell.
        """
        grouped = group_extended_fields_by_name(extended_fields)
        if facility is not None:
            zone_entries = self.__zone_set_helper.get_entries(facility)
            for field_name, entries in zone_entries.items():
                grouped.setdefault(field_name, []).extend(entries)
        separator = self.PARTNER_FIELD_VALUE_SEPARATOR
        row: List[str] = []

        for partner_field in self.__default_partner_fields:
            entries = copy.deepcopy(grouped.get(partner_field.name, []))

            for entry in entries:
                if not isinstance(entry, dict):
                    continue

                value = entry.get("value", {})

                if not isinstance(value, dict):
                    continue

                if "raw_values" not in value:
                    continue

                raw_values = value.get("raw_values", {})

                if not isinstance(raw_values, dict):
                    continue

                schema = partner_field.json_schema

                if not isinstance(schema, dict):
                    continue

                entry["value"]["raw_values"] = apply_schema_defaults(
                    raw_values,
                    schema,
                )

            paths = partner_field_property_paths(partner_field)

            if paths:
                row.extend(build_object_field_cells(entries, paths, separator))
            else:
                row.append(build_primitive_field_cell(entries, separator))

        return row

    def get_mit_living_wage_headers(self) -> List[str]:
        """Return MIT living wage columns when that system partner field is
        active."""
        field_name = MITLivingWageProvider.FIELD_NAME
        if field_name not in self.__system_partner_fields:
            return []
        return MIT_LIVING_WAGE_DOWNLOAD_HEADERS

    def get_mit_living_wage_row(
        self, facility: FacilityIndexNewManager
    ) -> List[str]:
        """Return MIT living wage cells, or empty strings when data is
        unavailable."""
        field_name = MITLivingWageProvider.FIELD_NAME
        if field_name not in self.__system_partner_fields:
            return []
        return self.__mit_living_wage_helper.get_cells(facility)

    def get_wage_indicator_headers(self) -> List[str]:
        """Return wage indicator columns when that system partner field is
        active."""
        field_name = WageIndicatorProvider.FIELD_NAME
        if field_name not in self.__system_partner_fields:
            return []
        return WAGE_INDICATOR_DOWNLOAD_HEADERS

    def get_wage_indicator_row(
        self, facility: FacilityIndexNewManager
    ) -> List[str]:
        """Return wage indicator cells, or empty strings when data is
        unavailable."""
        field_name = WageIndicatorProvider.FIELD_NAME
        if field_name not in self.__system_partner_fields:
            return []
        return self.__wage_indicator_helper.get_cells(facility)

    def prefetch_zone_values(
        self, facilities: Iterable[FacilityIndexNewManager]
    ) -> None:
        """Resolve the zone-set partner field values of a page of
        facilities in one query per zone set, so ``get_partner_fields_row``
        doesn't query per row."""
        self.__zone_set_helper.prefetch(facilities)

    def reset_zone_values(self) -> None:
        """Drop the cached zone-set values, so a long-lived serializer
        (the bulk export command) holds at most one batch of them."""
        self.__zone_set_helper.reset()

    def prefetch_data_center_provenance(
        self, facilities: Iterable[FacilityIndexNewManager]
    ) -> None:
        """Load the data center provenance for a page of facilities in one
        query, so ``get_data_center_information`` doesn't query per row."""
        self.__data_center_helper.prefetch_provenance(facilities)

    def get_data_center_information(
        self, facility: FacilityIndexNewManager
    ) -> str:
        """Return the JSON-encoded `data_center_information` cell, or an
        empty string for a facility that is not a data center."""
        return self.__data_center_helper.get_cell(facility)
