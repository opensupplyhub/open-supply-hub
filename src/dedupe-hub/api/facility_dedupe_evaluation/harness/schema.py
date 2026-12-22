"""
The canonical pair schema every adapter produces and every matcher reads.

A pair is one labeled decision: a candidate record (the "item", a
`facility_list_item` in the app) compared with an existing facility (the
"fac" side, `api_facility`). For a merge row the item side is itself a
facility, named by `merged_facility_id`.

See ../adapters/README.md for how a source file is mapped into this schema.
"""
import re
from dataclasses import dataclass, replace
from typing import Iterable, List, Optional, Sequence

import numpy as np

CONFIRMED = 1
REJECTED = 0

_COUNTRY = re.compile(r'^[A-Z]{2}$')


class SchemaError(ValueError):
    """A dataset does not satisfy the canonical schema."""


@dataclass(frozen=True)
class Pair:
    pair_id: str
    label: int
    is_merge: bool
    # Canonical side: `api_facility.id` (an OS ID). None until the dataset
    # loader resolves it (see dataset.py) when a source has no IDs.
    facility_id: Optional[str]
    item_name: str
    item_address: str
    item_country: str
    fac_name: str
    fac_address: str
    fac_country: str
    item_lat: Optional[float] = None
    item_lng: Optional[float] = None
    fac_lat: Optional[float] = None
    fac_lng: Optional[float] = None
    # Merge rows only: the facility that was merged into `facility_id`.
    merged_facility_id: Optional[str] = None
    # Candidate side: `api_facilitylistitem.id`, when the source has it.
    facility_list_item_id: Optional[str] = None
    # The item this pair belongs to; every candidate of one item shares it.
    # Set by the dataset loader (see dataset.py), never by an adapter.
    item_key: Optional[str] = None

    def with_facility_id(self, facility_id: str) -> 'Pair':
        return replace(self, facility_id=facility_id)

    def with_item_key(self, item_key: str) -> 'Pair':
        return replace(self, item_key=item_key)


def validate_pair(pair: Pair) -> None:
    where = f'pair {pair.pair_id!r}'
    if not pair.pair_id:
        raise SchemaError('pair_id is empty')
    if pair.label not in (CONFIRMED, REJECTED):
        raise SchemaError(f'{where}: label must be 0 or 1')
    for field in ('item_country', 'fac_country'):
        if not _COUNTRY.match(getattr(pair, field) or ''):
            raise SchemaError(
                f'{where}: {field} must be an upper-case ISO-2 code')
    if not pair.is_merge and pair.merged_facility_id is not None:
        raise SchemaError(
            f'{where}: merged_facility_id is only for merge rows')


class PairSet:
    """An ordered, immutable collection of pairs plus numpy views of the
    columns the harness slices and scores on."""

    def __init__(self, pairs: Iterable[Pair]):
        self._pairs: List[Pair] = list(pairs)
        self.labels = np.array([p.label for p in self._pairs], dtype=int)
        self.is_merge = np.array([p.is_merge for p in self._pairs],
                                 dtype=bool)
        self.countries = np.array([p.item_country for p in self._pairs],
                                  dtype=object)
        self.item_keys = np.array([p.item_key for p in self._pairs],
                                  dtype=object)

    def __len__(self) -> int:
        return len(self._pairs)

    def __iter__(self):
        return iter(self._pairs)

    def __getitem__(self, i: int) -> Pair:
        return self._pairs[i]

    @property
    def pair_ids(self) -> List[str]:
        return [p.pair_id for p in self._pairs]

    def subset(self, indices: Sequence[int]) -> 'PairSet':
        return PairSet(self._pairs[int(i)] for i in indices)

    def validate(self) -> None:
        seen = set()
        for pair in self._pairs:
            validate_pair(pair)
            if pair.pair_id in seen:
                raise SchemaError(f'duplicate pair_id {pair.pair_id!r}')
            seen.add(pair.pair_id)
