"""
The contract between the harness and a matcher. See ../matchers/README.md.
"""
import importlib
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

import numpy as np

try:
    from typing import Protocol, runtime_checkable
except ImportError:  # pragma: no cover
    from typing_extensions import Protocol, runtime_checkable

from facility_dedupe_evaluation.harness.schema import PairSet


class ConfidenceLeakError(ValueError):
    """A learned matcher would see the legacy confidence as a feature."""


class MatcherError(ValueError):
    """A matcher could not be loaded or broke the contract."""


@dataclass(frozen=True)
class Thresholds:
    """auto: a score at or above it is matched automatically.
    candidate_floor: a score above it, and below auto, goes to review.
    Anything else (including no score) becomes a new facility."""
    auto: float
    candidate_floor: float

    def __post_init__(self):
        if not self.candidate_floor < self.auto:
            raise MatcherError(
                f'candidate_floor ({self.candidate_floor}) must be below '
                f'auto ({self.auto})')


@runtime_checkable
class Matcher(Protocol):
    name: str
    feature_names: List[str]

    def fit(self, train: PairSet, val: PairSet) -> None:
        ...

    def score(self, pairs: PairSet) -> np.ndarray:
        ...

    def thresholds(self) -> Thresholds:
        ...


def check_features(matcher: Any) -> None:
    """Fail before training if a learned matcher uses the legacy
    confidence. Reference scorers (the legacy matcher) are exempt: scoring
    with confidence is what they are for."""
    if getattr(matcher, 'reference_scorer', False):
        return
    leaked = [f for f in matcher.feature_names if 'confidence' in f.lower()]
    if leaked:
        raise ConfidenceLeakError(
            f'Matcher {matcher.name!r} lists {leaked} as features. The legacy '
            'confidence is the score being compared against and must never '
            'be a model feature.')


def load_matcher(spec: str, config: Optional[Dict[str, Any]] = None):
    """Build a matcher from 'package.module:ClassName' and its config."""
    module_name, sep, class_name = spec.partition(':')
    if not sep or not module_name or not class_name:
        raise MatcherError(f'{spec!r}: expected "package.module:ClassName"')
    try:
        cls = getattr(importlib.import_module(module_name), class_name)
    except (ImportError, AttributeError) as error:
        raise MatcherError(f'{spec!r}: {error}') from error
    matcher = cls(config or {})
    if not isinstance(matcher, Matcher):
        raise MatcherError(
            f'{spec!r} does not implement name, feature_names, fit, score '
            'and thresholds')
    return matcher


def _threshold_for(scores, labels, rule: str, value: float) -> float:
    """The threshold that satisfies a rule on validation pairs.

    min_precision: the lowest threshold whose auto-matches reach precision
        >= value (maximising recall at that precision).
    min_recall: the highest threshold that still keeps recall >= value.
    """
    ok = ~np.isnan(scores)
    scores, labels = scores[ok], labels[ok]
    positives = labels.sum()
    if positives == 0:
        raise MatcherError('validation set has no CONFIRMED pairs')
    order = np.argsort(-scores, kind='stable')
    s, y = scores[order], labels[order]
    tp = np.cumsum(y)
    k = np.arange(1, len(s) + 1)
    # Only cut between distinct scores: everything tied with s[i] is in.
    last_of_tie = np.r_[s[1:] != s[:-1], True]
    precision, recall = tp / k, tp / positives
    if rule == 'min_precision':
        hits = np.flatnonzero(last_of_tie & (precision >= value))
        if len(hits) == 0:
            raise MatcherError(
                f'no threshold reaches precision {value} on validation')
        return float(s[hits[-1]])
    if rule == 'min_recall':
        hits = np.flatnonzero(last_of_tie & (recall >= value))
        return float(s[hits[0]])
    raise MatcherError(f'unknown threshold rule {rule!r}')


def derive_thresholds(val_scores: np.ndarray, val_labels: np.ndarray,
                      policy: Dict[str, Dict[str, Any]]) -> Thresholds:
    """Apply a threshold policy, e.g.
    {"auto": {"rule": "min_precision", "value": 0.95},
     "candidate": {"rule": "min_recall", "value": 0.95}}.

    `auto` is inclusive (score >= auto), so the chosen score itself is the
    threshold. `candidate_floor` is exclusive (score > floor), so it is set
    just below the chosen score."""
    scores = np.asarray(val_scores, dtype=float)
    labels = np.asarray(val_labels, dtype=int)
    auto = _threshold_for(scores, labels, policy['auto']['rule'],
                          policy['auto']['value'])
    floor = _threshold_for(scores, labels, policy['candidate']['rule'],
                           policy['candidate']['value'])
    floor = float(np.nextafter(floor, -np.inf))
    if floor >= auto:
        # The review band would be empty: everything that reaches the
        # candidate rule is already auto-matched.
        floor = float(np.nextafter(auto, -np.inf))
    return Thresholds(auto=auto, candidate_floor=floor)
