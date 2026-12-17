"""
The breakdowns a report shows, for pairs and for the items they belong to.
There is one region slice per item country in the whole dataset (not per
split), largest first, so each seed reports the same regions; a country with
nothing in a seed's test partition is n/a there.

An item belongs to the region of its country and to the merge-row slice when
any of its pairs is a merge row.
"""
from collections import OrderedDict
from typing import Dict, Sequence, Tuple

import numpy as np

from facility_dedupe_evaluation.harness.schema import PairSet

OVERALL = 'overall'
MERGE = 'merge_rows'
REGION_PREFIX = 'region:'


def _masks(countries: np.ndarray, is_merge: np.ndarray,
           regions: Sequence[str]) -> Dict[str, np.ndarray]:
    masks = OrderedDict()
    masks[OVERALL] = np.ones(len(countries), dtype=bool)
    for country in regions:
        masks[REGION_PREFIX + country] = countries == country
    masks[MERGE] = np.asarray(is_merge, dtype=bool).copy()
    return masks


def slice_masks(pairs: PairSet,
                regions: Sequence[str]) -> Dict[str, np.ndarray]:
    """Pair masks, one per slice."""
    return _masks(pairs.countries, pairs.is_merge, regions)


def item_index(pairs: PairSet) -> Tuple[np.ndarray, np.ndarray]:
    """(index, first): pair i belongs to item index[i]; first[k] is the
    position of item k's first pair. Items are numbered by sorted key."""
    if any(key is None for key in pairs.item_keys):
        raise ValueError('pairs have no item_key; load datasets through '
                         'dataset.load_dataset')
    _, first, index = np.unique(pairs.item_keys.astype(str),
                                return_index=True, return_inverse=True)
    return index.reshape(-1), first


def item_slice_masks(pairs: PairSet, index: np.ndarray, first: np.ndarray,
                     regions: Sequence[str]) -> Dict[str, np.ndarray]:
    """Item masks, one per slice, with the same names as slice_masks."""
    merge = np.bincount(index, weights=pairs.is_merge.astype(float),
                        minlength=len(first)) > 0
    return _masks(pairs.countries[first], merge, regions)
