import math
import unittest

import numpy as np

from facility_dedupe_evaluation.harness.matcher import Thresholds
from facility_dedupe_evaluation.harness.metrics import (
    CORRECT_MATCH,
    CORRECTLY_NEW,
    DUPLICATE,
    INCORRECT_MATCH,
    NEEDS_REVIEW,
    OUTCOMES,
    assign_outcomes,
    average_precision,
    evaluate_slice,
)
from facility_dedupe_evaluation.harness.slices import (
    MERGE,
    REGION_PREFIX,
    slice_masks,
)
from facility_dedupe_evaluation.matchers.legacy.matcher import (
    LegacyMatcher,
)
from facility_dedupe_evaluation.tests.fixtures import make_pairs

THR = Thresholds(auto=0.8, candidate_floor=0.5)


class TestOutcomes(unittest.TestCase):

    def test_each_rule(self):
        scores = np.array([0.9, 0.9, 0.6, 0.6, 0.2, 0.2, np.nan, 0.5, 0.8])
        labels = np.array([1, 0, 1, 0, 0, 1, 1, 0, 1])
        self.assertEqual(list(assign_outcomes(scores, labels, THR)), [
            CORRECT_MATCH, INCORRECT_MATCH, NEEDS_REVIEW, NEEDS_REVIEW,
            CORRECTLY_NEW, DUPLICATE,
            DUPLICATE,      # no score: never matched, never reviewed
            CORRECTLY_NEW,  # the floor itself is not review (> floor)
            CORRECT_MATCH,  # auto is inclusive (>= auto)
        ])

    def test_every_pair_counted_once_overall_and_per_region(self):
        pairs = make_pairs(n_facilities=150, merges=5)
        rng = np.random.default_rng(0)
        scores = rng.random(len(pairs))
        scores[::17] = np.nan
        regions = ['MX', 'US', 'BD']
        for name, mask in slice_masks(pairs, regions).items():
            result = evaluate_slice(scores[mask], pairs.labels[mask], THR)
            self.assertEqual(sum(result['outcomes'].values()), result['n'],
                             name)
            self.assertEqual(result['n'], int(mask.sum()))
            review = result['needs_review_by_label']
            self.assertEqual(review['confirmed'] + review['rejected'],
                             result['outcomes'][NEEDS_REVIEW])
        # Regions (top ones + OTHER) partition the pairs.
        region_total = sum(
            int(m.sum()) for n, m in slice_masks(pairs, regions).items()
            if n.startswith(REGION_PREFIX))
        self.assertEqual(region_total, len(pairs))


class TestLegacyMergeRows(unittest.TestCase):

    def test_merge_rows_are_legacy_duplicates(self):
        pairs = make_pairs(n_facilities=30, merges=4)
        legacy = LegacyMatcher({})
        scores = legacy.score(pairs)
        mask = slice_masks(pairs, [])[MERGE]
        result = evaluate_slice(scores[mask], pairs.labels[mask],
                                legacy.thresholds())
        self.assertEqual(result['n'], 4)
        self.assertEqual(result['outcomes'][DUPLICATE], 4)
        self.assertEqual(result['metrics']['auto_recall'], 0.0)


class TestMetrics(unittest.TestCase):

    def test_hand_computed_case(self):
        # auto: 0.95 (1), 0.9 (1), 0.85 (0) -> tp=2 fp=1
        # not auto: 0.7 (1), 0.4 (0), 0.3 (1), 0.1 (0) -> fn=2 tn=2
        scores = np.array([0.95, 0.9, 0.85, 0.7, 0.4, 0.3, 0.1])
        labels = np.array([1, 1, 0, 1, 0, 1, 0])
        m = evaluate_slice(scores, labels, THR)['metrics']
        self.assertAlmostEqual(m['auto_precision'], 2 / 3)
        self.assertAlmostEqual(m['auto_recall'], 2 / 4)
        self.assertAlmostEqual(m['candidate_recall'], 3 / 4)
        mcc = (2 * 2 - 1 * 2) / math.sqrt(3 * 4 * 3 * 4)
        self.assertAlmostEqual(m['mcc'], mcc)
        ap = (1 / 4) * (1 + 1 + 3 / 4 + 4 / 6)
        self.assertAlmostEqual(m['pr_auc'], ap)

    def test_average_precision_ranks_missing_scores_last(self):
        self.assertAlmostEqual(
            average_precision(np.array([np.nan, 0.9]), np.array([1, 0])),
            0.5)

    def test_average_precision_treats_ties_as_one_cut(self):
        self.assertAlmostEqual(
            average_precision(np.array([0.5, 0.5]), np.array([1, 0])), 0.5)

    def test_undefined_metrics_are_none(self):
        result = evaluate_slice(np.array([0.1, 0.2]), np.array([0, 0]), THR)
        m = result['metrics']
        self.assertIsNone(m['auto_precision'])  # nothing auto-matched
        self.assertIsNone(m['auto_recall'])     # no CONFIRMED pairs
        self.assertIsNone(m['pr_auc'])
        self.assertEqual(evaluate_slice(np.array([]), np.array([]),
                                        THR)['n'], 0)

    def test_decision_only_has_no_pr_auc(self):
        result = evaluate_slice(np.array([1.0, 0.0]), np.array([1, 0]),
                                THR, score_metrics=False)
        self.assertIsNone(result['metrics']['pr_auc'])
        self.assertEqual(result['metrics']['auto_precision'], 1.0)

    def test_outcome_names_are_stable(self):
        self.assertEqual(OUTCOMES, ('correct_match', 'incorrect_match',
                                    'needs_review', 'correctly_new',
                                    'duplicate'))


if __name__ == '__main__':
    unittest.main()
