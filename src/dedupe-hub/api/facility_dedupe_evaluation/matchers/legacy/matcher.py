"""
Legacy: how production decides today. Each pair's score is the confidence
the production Gazetteer gave it, cut at the production thresholds.

Merge rows have no legacy confidence (legacy never proposed the match, and a
duplicate facility was created), so they score NaN and count as missed.

This is a reference scorer, not a model: it is the one matcher allowed to
read `legacy_confidence`, it learns nothing, and its thresholds are not
configurable.
"""
from typing import Any, Dict, Optional

import numpy as np

from facility_dedupe_evaluation.harness.matcher import Thresholds
from facility_dedupe_evaluation.harness.schema import PairSet
from app.matching.matcher.gazeteer.gazetteer_match_defaults import (
    GazetteerMatchDefaults,
)


class LegacyMatcher:
    name = 'legacy'
    feature_names = ['legacy_confidence']
    reference_scorer = True

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        if config:
            raise ValueError('the legacy matcher takes no config')

    def fit(self, train: PairSet, val: PairSet) -> None:
        pass

    def score(self, pairs: PairSet) -> np.ndarray:
        return pairs.legacy_confidence.copy()

    def thresholds(self) -> Thresholds:
        return Thresholds(
            auto=GazetteerMatchDefaults.AUTOMATIC_THRESHOLD,
            candidate_floor=GazetteerMatchDefaults.GAZETTEER_THRESHOLD)
