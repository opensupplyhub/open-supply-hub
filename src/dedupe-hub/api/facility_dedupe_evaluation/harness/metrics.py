"""
Metrics and moderation outcomes for scored pairs. Numbers only: nothing here
sees a pair's text.

Moderation outcomes (every pair gets exactly one):
- correct_match:   CONFIRMED and auto-matched
- incorrect_match: REJECTED and auto-matched
- needs_review:    scored above the candidate floor but below auto
                   (counted again by label in needs_review_by_label)
- correctly_new:   REJECTED, neither auto-matched nor sent to review
- duplicate:       CONFIRMED, neither auto-matched nor sent to review, so a
                   duplicate facility would be created
"""
import math
from typing import Dict, Optional

import numpy as np

from facility_dedupe_evaluation.harness.matcher import Thresholds

CORRECT_MATCH = 'correct_match'
INCORRECT_MATCH = 'incorrect_match'
NEEDS_REVIEW = 'needs_review'
CORRECTLY_NEW = 'correctly_new'
DUPLICATE = 'duplicate'
OUTCOMES = (CORRECT_MATCH, INCORRECT_MATCH, NEEDS_REVIEW, CORRECTLY_NEW,
            DUPLICATE)

METRICS = ('auto_precision', 'auto_recall', 'candidate_recall', 'mcc',
           'pr_auc')


def decisions(scores: np.ndarray, thr: Thresholds):
    """(auto, review) boolean arrays. A missing score (NaN) is neither."""
    scores = np.asarray(scores, dtype=float)
    scored = ~np.isnan(scores)
    with np.errstate(invalid='ignore'):
        auto = scored & (scores >= thr.auto)
        review = scored & ~auto & (scores > thr.candidate_floor)
    return auto, review


def assign_outcomes(scores: np.ndarray, labels: np.ndarray,
                    thr: Thresholds) -> np.ndarray:
    labels = np.asarray(labels, dtype=int)
    auto, review = decisions(scores, thr)
    positive = labels == 1
    out = np.empty(len(labels), dtype=object)
    out[auto & positive] = CORRECT_MATCH
    out[auto & ~positive] = INCORRECT_MATCH
    out[review] = NEEDS_REVIEW
    rest = ~auto & ~review
    out[rest & ~positive] = CORRECTLY_NEW
    out[rest & positive] = DUPLICATE
    return out


def _ratio(num: float, den: float) -> Optional[float]:
    return None if den == 0 else float(num) / float(den)


def _mcc(tp, fp, tn, fn) -> Optional[float]:
    den = math.sqrt((tp + fp) * (tp + fn) * (tn + fp) * (tn + fn))
    return None if den == 0 else (tp * tn - fp * fn) / den


def average_precision(scores: np.ndarray,
                      labels: np.ndarray) -> Optional[float]:
    """PR-AUC as average precision. Pairs with no score rank last."""
    labels = np.asarray(labels, dtype=int)
    positives = int(labels.sum())
    if positives == 0:
        return None
    s = np.where(np.isnan(scores), -np.inf, np.asarray(scores, dtype=float))
    order = np.argsort(-s, kind='stable')
    s, y = s[order], labels[order]
    tp = np.cumsum(y)
    k = np.arange(1, len(s) + 1)
    # Evaluate precision once per distinct score (ties are one cut).
    last_of_tie = np.r_[s[1:] != s[:-1], True]
    tp_cut, k_cut = tp[last_of_tie], k[last_of_tie]
    recall_gain = np.diff(np.r_[0, tp_cut]) / positives
    return float(np.sum(recall_gain * tp_cut / k_cut))


def evaluate_slice(scores: np.ndarray, labels: np.ndarray, thr: Thresholds,
                   score_metrics: bool = True) -> Dict:
    """Metrics and outcome counts for one slice. `score_metrics=False`
    (decision-only matchers) reports PR-AUC as None."""
    scores = np.asarray(scores, dtype=float)
    labels = np.asarray(labels, dtype=int)
    n = len(labels)
    outcomes = assign_outcomes(scores, labels, thr)
    counts = {o: int(np.sum(outcomes == o)) for o in OUTCOMES}
    assert sum(counts.values()) == n, 'every pair needs exactly one outcome'

    auto, review = decisions(scores, thr)
    positive = labels == 1
    tp = int(np.sum(auto & positive))
    fp = int(np.sum(auto & ~positive))
    fn = int(np.sum(~auto & positive))
    tn = int(np.sum(~auto & ~positive))
    candidate_tp = int(np.sum((auto | review) & positive))
    review_mask = outcomes == NEEDS_REVIEW
    return {
        'n': n,
        'confirmed': int(positive.sum()),
        'rejected': int((~positive).sum()),
        'metrics': {
            'auto_precision': _ratio(tp, tp + fp),
            'auto_recall': _ratio(tp, tp + fn),
            'candidate_recall': _ratio(candidate_tp, int(positive.sum())),
            'mcc': _mcc(tp, fp, tn, fn),
            'pr_auc': (average_precision(scores, labels)
                       if score_metrics else None),
        },
        'outcomes': counts,
        'outcome_rates': {o: _ratio(c, n) for o, c in counts.items()},
        'needs_review_by_label': {
            'confirmed': int(np.sum(review_mask & positive)),
            'rejected': int(np.sum(review_mask & ~positive)),
        },
    }
