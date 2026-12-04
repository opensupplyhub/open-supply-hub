"""
Reads the `pairs_geo` export: one row per moderated match, with the legacy
confidence and both sides' name, address, country and coordinates.

Source columns -> canonical fields:
    match_id                     -> pair_id
    status (CONFIRMED/REJECTED)  -> label
    confidence                   -> legacy_confidence
    item_name, item_address      -> item_name, item_address (raw)
    item_country, item_lat/lng   -> item_country, item_lat/lng
    fac_name, fac_address        -> fac_name, fac_address
    fac_country, fac_lat/lng     -> fac_country, fac_lat/lng

Not used: item_clean_name and item_clean_address (matchers clean the raw
values themselves, the way production does).

The export has no facility IDs and no merge rows, so facility_id is left
empty and the dataset loader derives the grouping key (see
harness/dataset.py).
"""
from typing import Iterator

from facility_dedupe_evaluation.adapters._common import (
    label,
    optional_float,
    read_csv,
    text,
)
from facility_dedupe_evaluation.harness.schema import Pair


def read(path: str) -> Iterator[Pair]:
    for row in read_csv(path):
        yield Pair(
            pair_id=text(row['match_id']),
            label=label(row['status']),
            legacy_confidence=optional_float(row['confidence']),
            is_merge=False,
            facility_id=None,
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
