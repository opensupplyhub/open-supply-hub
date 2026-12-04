"""
Reads a CSV whose columns are already the canonical schema's field names
(see harness/schema.py). `label` may be CONFIRMED/REJECTED or 1/0, and
`is_merge` true/false or 1/0. Empty optional cells become None.
"""
from typing import Iterator

from facility_dedupe_evaluation.adapters._common import (
    flag,
    label,
    optional_float,
    optional_text,
    read_csv,
    text,
)
from facility_dedupe_evaluation.harness.schema import Pair


def read(path: str) -> Iterator[Pair]:
    for row in read_csv(path):
        yield Pair(
            pair_id=text(row['pair_id']),
            label=label(row['label']),
            legacy_confidence=optional_float(row.get('legacy_confidence')),
            is_merge=flag(row.get('is_merge')),
            facility_id=optional_text(row.get('facility_id')),
            merged_facility_id=optional_text(row.get('merged_facility_id')),
            facility_list_item_id=optional_text(
                row.get('facility_list_item_id')),
            item_name=text(row['item_name']),
            item_address=text(row['item_address']),
            item_country=text(row['item_country']).upper(),
            item_lat=optional_float(row.get('item_lat')),
            item_lng=optional_float(row.get('item_lng')),
            fac_name=text(row['fac_name']),
            fac_address=text(row['fac_address']),
            fac_country=text(row['fac_country']).upper(),
            fac_lat=optional_float(row.get('fac_lat')),
            fac_lng=optional_float(row.get('fac_lng')),
        )
