"""
Precomputed scores: for a model that cannot run inside the harness (another
language, an external service). It reads what that model produced instead
of training anything.

The harness cannot check such a model for leakage (it may have trained on a
seed's test facilities) or for features (it may have used the legacy
confidence), so every report marks it "not checked by harness".

Config:
    {
      "path": "/abs/path/scores.csv",
      "name": "my-external-model",              # optional
      "feature_names": ["name", "address"],     # optional, as declared
      "thresholds": {"auto": 0.9, "candidate_floor": 0.6}  # score files only
    }

The CSV has `seed` and `pair_id`, plus either:
- `score`: P(match) in [0, 1]; the thresholds above apply, or
- `decision`: auto / review / new. No thresholds are needed, and metrics
  that need a score (PR-AUC) are reported as n/a.

Every test pair of every seed must have a row.
"""
import csv
import math
from typing import Any, Dict, Optional

import numpy as np

from facility_dedupe_evaluation.harness.matcher import (
    MatcherError,
    Thresholds,
)
from facility_dedupe_evaluation.harness.schema import PairSet

# Decisions become scores that land on the right side of fixed thresholds.
_DECISION_SCORES = {'auto': 1.0, 'review': 0.5, 'new': 0.0}
_DECISION_THRESHOLDS = Thresholds(auto=0.75, candidate_floor=0.25)


class PrecomputedScoresMatcher:
    checked_by_harness = False

    def __init__(self, config: Dict[str, Any]):
        if 'path' not in config:
            raise MatcherError('precomputed config needs a "path"')
        self.name = config.get('name', 'precomputed')
        self.feature_names = list(config.get('feature_names', []))
        self._path = config['path']
        self._config_thresholds = config.get('thresholds')
        self._seed: Optional[int] = None
        self._scores: Dict[str, float] = {}
        self.score_metrics = True

    def set_seed(self, seed: int) -> None:
        self._seed = seed

    def fit(self, train: PairSet, val: PairSet) -> None:
        if self._seed is None:
            raise MatcherError('set_seed() must be called before fit()')
        with open(self._path, newline='', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            columns = set(reader.fieldnames or [])
            by_decision = 'decision' in columns and 'score' not in columns
            if not by_decision and 'score' not in columns:
                raise MatcherError(
                    f'{self._path}: needs a "score" or "decision" column')
            for row in reader:
                if int(row['seed']) != self._seed:
                    continue
                if by_decision:
                    decision = row['decision'].strip().lower()
                    if decision not in _DECISION_SCORES:
                        raise MatcherError(
                            f'unknown decision {row["decision"]!r}')
                    value = _DECISION_SCORES[decision]
                else:
                    value = float(row['score']) if row['score'] else math.nan
                self._scores[row['pair_id']] = value
        self.score_metrics = not by_decision
        if by_decision:
            self._thresholds = _DECISION_THRESHOLDS
        else:
            if not self._config_thresholds:
                raise MatcherError(
                    'a score file needs "thresholds" in the config')
            self._thresholds = Thresholds(**self._config_thresholds)

    def score(self, pairs: PairSet) -> np.ndarray:
        missing = [pid for pid in pairs.pair_ids if pid not in self._scores]
        if missing:
            raise MatcherError(
                f'{self._path}: {len(missing)} test pairs of seed '
                f'{self._seed} have no row')
        return np.array([self._scores[pid] for pid in pairs.pair_ids],
                        dtype=float)

    def thresholds(self) -> Thresholds:
        return self._thresholds
