"""
The breakdowns a report shows. Region slices are fixed from the whole
dataset (not per split), so each seed reports the same regions. The legacy
band slice exists only when the dataset has legacy confidence.
"""
from collections import OrderedDict
from typing import Dict, Sequence

import numpy as np

from facility_dedupe_evaluation.harness.schema import PairSet
from facility_dedupe_evaluation.harness.splits import OTHER

OVERALL = 'overall'
BAND = 'legacy_band_0.5_0.9'
MERGE = 'merge_rows'
REGION_PREFIX = 'region:'

# The legacy confidence band where moderation decisions concentrate.
# Inclusive on both ends. Merge rows have no legacy confidence, so they are
# never in the band.
BAND_LOW = 0.5
BAND_HIGH = 0.9


def slice_masks(pairs: PairSet, regions: Sequence[str],
                legacy_band: bool = True) -> Dict[str, np.ndarray]:
    masks = OrderedDict()
    masks[OVERALL] = np.ones(len(pairs), dtype=bool)
    if legacy_band:
        conf = pairs.legacy_confidence
        with np.errstate(invalid='ignore'):
            masks[BAND] = (conf >= BAND_LOW) & (conf <= BAND_HIGH)
    regions = list(regions)
    for country in regions:
        masks[REGION_PREFIX + country] = pairs.countries == country
    masks[REGION_PREFIX + OTHER] = ~np.isin(pairs.countries, regions)
    masks[MERGE] = pairs.is_merge.copy()
    return masks
