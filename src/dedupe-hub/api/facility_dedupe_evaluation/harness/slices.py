"""
The breakdowns a report shows. There is one region slice per item country
in the whole dataset (not per split), largest first, so each seed reports
the same regions; a country with no pairs in a seed's test partition is n/a
there.
"""
from collections import OrderedDict
from typing import Dict, Sequence

import numpy as np

from facility_dedupe_evaluation.harness.schema import PairSet

OVERALL = 'overall'
MERGE = 'merge_rows'
REGION_PREFIX = 'region:'


def slice_masks(pairs: PairSet,
                regions: Sequence[str]) -> Dict[str, np.ndarray]:
    masks = OrderedDict()
    masks[OVERALL] = np.ones(len(pairs), dtype=bool)
    for country in regions:
        masks[REGION_PREFIX + country] = pairs.countries == country
    masks[MERGE] = pairs.is_merge.copy()
    return masks
