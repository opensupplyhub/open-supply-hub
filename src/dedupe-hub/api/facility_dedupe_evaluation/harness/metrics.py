"""
Measures for scored pairs and the items they belong to. Numbers only:
nothing here sees a pair's text.

Pair grades (every pair gets exactly one), from the matcher's score against
its own thresholds:
- automated_success: CONFIRMED and auto-matched, or REJECTED and scored at
                     or below the candidate floor (or not scored)
- human_moderated:   scored above the candidate floor but below auto,
                     whatever the label
- automated_mistake: CONFIRMED and scored at or below the candidate floor
                     (or not scored), or REJECTED and auto-matched

Item outcomes (every item gets exactly one, judged on all of its candidates;
an item "has a true match" when any of its pairs is CONFIRMED):
- multiple_above_threshold: two or more candidates auto-matched, so a
                            moderator still has to choose
- correct_match:            exactly one candidate auto-matched, CONFIRMED
- incorrect_match:          exactly one candidate auto-matched, REJECTED
- needs_review:             none auto-matched, at least one above the
                            candidate floor
- correctly_new:            nothing above the floor and no true match
- duplicate:                nothing above the floor but a true match, so a
                            duplicate facility would be created
"""
import math
from typing import Dict, Optional

import numpy as np

from facility_dedupe_evaluation.harness.matcher import Thresholds

AUTOMATED_SUCCESS = 'automated_success'
HUMAN_MODERATED = 'human_moderated'
AUTOMATED_MISTAKE = 'automated_mistake'
GRADES = (AUTOMATED_SUCCESS, HUMAN_MODERATED, AUTOMATED_MISTAKE)

CORRECT_MATCH = 'correct_match'
INCORRECT_MATCH = 'incorrect_match'
MULTIPLE = 'multiple_above_threshold'
NEEDS_REVIEW = 'needs_review'
CORRECTLY_NEW = 'correctly_new'
DUPLICATE = 'duplicate'
OUTCOMES = (CORRECT_MATCH, INCORRECT_MATCH, MULTIPLE, NEEDS_REVIEW,
            CORRECTLY_NEW, DUPLICATE)
# Outcomes also counted by whether the item has a true match.
SPLIT_OUTCOMES = (MULTIPLE, NEEDS_REVIEW)

# Pair metrics (all of them) and item metrics (no score ranking, no MCC).
METRICS = ('auto_precision', 'auto_recall', 'candidate_recall', 'mcc',
           'pr_auc')
ITEM_METRICS = ('auto_precision', 'auto_recall', 'candidate_recall')


def decisions(scores: np.ndarray, thr: Thresholds):
    """(auto, review) boolean arrays. A missing score (NaN) is neither."""
    scores = np.asarray(scores, dtype=float)
    scored = ~np.isnan(scores)
    with np.errstate(invalid='ignore'):
        auto = scored & (scores >= thr.auto)
        review = scored & ~auto & (scores > thr.candidate_floor)
    return auto, review


def assign_grades(scores: np.ndarray, labels: np.ndarray,
                  thr: Thresholds) -> np.ndarray:
    positive = np.asarray(labels, dtype=int) == 1
    auto, review = decisions(scores, thr)
    out = np.empty(len(positive), dtype=object)
    out[auto & positive] = AUTOMATED_SUCCESS
    out[auto & ~positive] = AUTOMATED_MISTAKE
    out[review] = HUMAN_MODERATED
    rest = ~auto & ~review
    out[rest & ~positive] = AUTOMATED_SUCCESS
    out[rest & positive] = AUTOMATED_MISTAKE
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


def _by_label(mask: np.ndarray, positive: np.ndarray) -> Dict[str, int]:
    return {'confirmed': int(np.sum(mask & positive)),
            'rejected': int(np.sum(mask & ~positive))}


def evaluate_pairs(scores: np.ndarray, labels: np.ndarray, thr: Thresholds,
                   score_metrics: bool = True) -> Dict:
    """Metrics and grades for one slice of pairs. `score_metrics=False`
    (decision-only matchers) reports PR-AUC as None."""
    scores = np.asarray(scores, dtype=float)
    labels = np.asarray(labels, dtype=int)
    n = len(labels)
    grades = assign_grades(scores, labels, thr)
    counts = {g: int(np.sum(grades == g)) for g in GRADES}
    assert sum(counts.values()) == n, 'every pair needs exactly one grade'

    auto, review = decisions(scores, thr)
    positive = labels == 1
    tp = int(np.sum(auto & positive))
    fp = int(np.sum(auto & ~positive))
    fn = int(np.sum(~auto & positive))
    tn = int(np.sum(~auto & ~positive))
    candidate_tp = int(np.sum((auto | review) & positive))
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
        'grades': counts,
        'grade_rates': {g: _ratio(c, n) for g, c in counts.items()},
        'grades_by_label': {g: _by_label(grades == g, positive)
                            for g in GRADES},
    }


def assign_item_outcomes(scores: np.ndarray, labels: np.ndarray,
                         item_index: np.ndarray, n_items: int,
                         thr: Thresholds):
    """One outcome per item, judged on all of its candidate pairs.

    `item_index[i]` is the item (0..n_items-1) that pair i belongs to.
    Returns (outcomes, has_true_match), both indexed by item."""
    positive = np.asarray(labels, dtype=int) == 1
    auto, review = decisions(scores, thr)
    item_index = np.asarray(item_index, dtype=int)

    def per_item(mask):
        return np.bincount(item_index, weights=mask.astype(float),
                           minlength=n_items).astype(int)

    n_auto = per_item(auto)
    n_auto_confirmed = per_item(auto & positive)
    n_review = per_item(review)
    has_true_match = per_item(positive) > 0

    out = np.empty(n_items, dtype=object)
    out[has_true_match] = DUPLICATE
    out[~has_true_match] = CORRECTLY_NEW
    out[(n_auto == 0) & (n_review > 0)] = NEEDS_REVIEW
    single = n_auto == 1
    out[single & (n_auto_confirmed == 1)] = CORRECT_MATCH
    out[single & (n_auto_confirmed == 0)] = INCORRECT_MATCH
    out[n_auto >= 2] = MULTIPLE
    return out, has_true_match


def evaluate_items(outcomes: np.ndarray, has_true_match: np.ndarray) -> Dict:
    """Outcome counts and item metrics for one slice of items."""
    outcomes = np.asarray(outcomes, dtype=object)
    has_true_match = np.asarray(has_true_match, dtype=bool)
    n = len(outcomes)
    counts = {o: int(np.sum(outcomes == o)) for o in OUTCOMES}
    assert sum(counts.values()) == n, 'every item needs exactly one outcome'

    true_items = int(has_true_match.sum())
    correct = counts[CORRECT_MATCH]
    caught_outcomes = (CORRECT_MATCH, MULTIPLE, NEEDS_REVIEW)
    caught = int(np.sum(np.isin(outcomes, caught_outcomes)
                        & has_true_match))
    return {
        'n': n,
        'with_true_match': true_items,
        'without_true_match': n - true_items,
        'metrics': {
            'auto_precision': _ratio(correct,
                                     correct + counts[INCORRECT_MATCH]),
            'auto_recall': _ratio(correct, true_items),
            'candidate_recall': _ratio(caught, true_items),
        },
        'outcomes': counts,
        'outcome_rates': {o: _ratio(c, n) for o, c in counts.items()},
        'outcomes_by_true_match': {
            o: {'true_match': int(np.sum((outcomes == o) & has_true_match)),
                'no_true_match': int(np.sum((outcomes == o)
                                            & ~has_true_match))}
            for o in SPLIT_OUTCOMES},
    }
