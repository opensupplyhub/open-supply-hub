import math
import unittest

import numpy as np

from facility_dedupe_evaluation.harness.matcher import Thresholds
from facility_dedupe_evaluation.harness.metrics import (
    AUTOMATED_MISTAKE,
    AUTOMATED_SUCCESS,
    CORRECT_MATCH,
    CORRECTLY_NEW,
    DUPLICATE,
    GRADES,
    HUMAN_MODERATED,
    INCORRECT_MATCH,
    MULTIPLE,
    NEEDS_REVIEW,
    OUTCOMES,
    assign_grades,
    assign_item_outcomes,
    average_precision,
    evaluate_items,
    evaluate_pairs,
)
from facility_dedupe_evaluation.harness.slices import (
    REGION_PREFIX,
    item_index,
    item_slice_masks,
    slice_masks,
)
from facility_dedupe_evaluation.tests.fixtures import make_pairs

THR = Thresholds(auto=0.8, candidate_floor=0.5)


class TestGrades(unittest.TestCase):

    def test_each_rule_and_boundary(self):
        scores = np.array([0.9, 0.9, 0.6, 0.6, 0.2, 0.2, np.nan, np.nan,
                           0.5, 0.5, 0.8, 0.8])
        labels = np.array([1, 0, 1, 0, 0, 1, 0, 1, 0, 1, 1, 0])
        self.assertEqual(list(assign_grades(scores, labels, THR)), [
            AUTOMATED_SUCCESS, AUTOMATED_MISTAKE,
            HUMAN_MODERATED, HUMAN_MODERATED,
            AUTOMATED_SUCCESS, AUTOMATED_MISTAKE,
            AUTOMATED_SUCCESS, AUTOMATED_MISTAKE,  # no score: below floor
            AUTOMATED_SUCCESS, AUTOMATED_MISTAKE,  # the floor is not review
            AUTOMATED_SUCCESS, AUTOMATED_MISTAKE,  # auto is inclusive
        ])

    def test_every_pair_graded_once_overall_and_per_region(self):
        pairs = make_pairs(n_facilities=150, merges=5)
        rng = np.random.default_rng(0)
        scores = rng.random(len(pairs))
        scores[::17] = np.nan
        regions = sorted(set(pairs.countries))
        for name, mask in slice_masks(pairs, regions).items():
            result = evaluate_pairs(scores[mask], pairs.labels[mask], THR)
            self.assertEqual(sum(result['grades'].values()), result['n'],
                             name)
            self.assertEqual(result['n'], int(mask.sum()))
            for grade in GRADES:
                split = result['grades_by_label'][grade]
                self.assertEqual(split['confirmed'] + split['rejected'],
                                 result['grades'][grade])
        region_total = sum(
            int(m.sum()) for n, m in slice_masks(pairs, regions).items()
            if n.startswith(REGION_PREFIX))
        self.assertEqual(region_total, len(pairs))


class TestPairMetrics(unittest.TestCase):

    def test_hand_computed_case(self):
        # auto: 0.95 (1), 0.9 (1), 0.85 (0) -> tp=2 fp=1
        # not auto: 0.7 (1), 0.4 (0), 0.3 (1), 0.1 (0) -> fn=2 tn=2
        scores = np.array([0.95, 0.9, 0.85, 0.7, 0.4, 0.3, 0.1])
        labels = np.array([1, 1, 0, 1, 0, 1, 0])
        m = evaluate_pairs(scores, labels, THR)['metrics']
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
        result = evaluate_pairs(np.array([0.1, 0.2]), np.array([0, 0]), THR)
        m = result['metrics']
        self.assertIsNone(m['auto_precision'])  # nothing auto-matched
        self.assertIsNone(m['auto_recall'])     # no CONFIRMED pairs
        self.assertIsNone(m['pr_auc'])
        self.assertEqual(evaluate_pairs(np.array([]), np.array([]),
                                        THR)['n'], 0)

    def test_decision_only_has_no_pr_auc(self):
        result = evaluate_pairs(np.array([1.0, 0.0]), np.array([1, 0]),
                                THR, score_metrics=False)
        self.assertIsNone(result['metrics']['pr_auc'])
        self.assertEqual(result['metrics']['auto_precision'], 1.0)


def _items(rows):
    """rows: (item, score, label) -> scores, labels, index, n_items."""
    names = sorted({r[0] for r in rows})
    index = np.array([names.index(r[0]) for r in rows])
    return (np.array([r[1] for r in rows], dtype=float),
            np.array([r[2] for r in rows]), index, len(names))


class TestItemOutcomes(unittest.TestCase):

    def test_each_rule(self):
        scores, labels, index, n = _items([
            ('a', 0.9, 1), ('a', 0.3, 0),               # one auto, true
            ('b', 0.9, 0), ('b', 0.6, 1),               # one auto, false
            ('c', 0.9, 1), ('c', 0.85, 0),              # two auto
            ('d', 0.9, 0), ('d', 0.8, 0),               # two auto, no true
            ('e', 0.6, 0), ('e', 0.2, 1),               # review only
            ('f', 0.2, 0), ('f', np.nan, 0),            # nothing, no true
            ('g', 0.5, 1),                              # nothing, true
            ('h', 0.9, 1), ('h', 0.95, 1),              # two true, both auto
        ])
        outcomes, has_true = assign_item_outcomes(scores, labels, index, n,
                                                  THR)
        self.assertEqual(list(outcomes), [
            CORRECT_MATCH, INCORRECT_MATCH, MULTIPLE, MULTIPLE,
            NEEDS_REVIEW, CORRECTLY_NEW, DUPLICATE, MULTIPLE])
        self.assertEqual(list(has_true),
                         [True, True, True, False, True, False, True, True])

        result = evaluate_items(outcomes, has_true)
        self.assertEqual(result['n'], 8)
        self.assertEqual(result['with_true_match'], 6)
        self.assertEqual(result['outcomes_by_true_match'][MULTIPLE],
                         {'true_match': 2, 'no_true_match': 1})
        m = result['metrics']
        self.assertAlmostEqual(m['auto_precision'], 1 / 2)
        self.assertAlmostEqual(m['auto_recall'], 1 / 6)
        # caught: a (correct), c and h (multiple), e (review); b's true
        # match was not the one auto-matched, so it is not caught.
        self.assertAlmostEqual(m['candidate_recall'], 4 / 6)

    def test_every_item_counted_once_overall_and_per_region(self):
        pairs = make_pairs(n_facilities=150, merges=5)
        rng = np.random.default_rng(0)
        scores = rng.random(len(pairs))
        scores[::17] = np.nan
        index, first = item_index(pairs)
        self.assertLess(len(first), len(pairs))  # some items have several
        outcomes, has_true = assign_item_outcomes(
            scores, pairs.labels, index, len(first), THR)
        regions = sorted(set(pairs.countries))
        masks = item_slice_masks(pairs, index, first, regions)
        for name, mask in masks.items():
            result = evaluate_items(outcomes[mask], has_true[mask])
            self.assertEqual(sum(result['outcomes'].values()), result['n'],
                             name)
        region_total = sum(int(m.sum()) for n, m in masks.items()
                           if n.startswith(REGION_PREFIX))
        self.assertEqual(region_total, len(first))
        self.assertEqual(int(masks['merge_rows'].sum()),
                         int(pairs.is_merge.sum()))

    def test_empty_slice(self):
        result = evaluate_items(np.array([], dtype=object),
                                np.array([], dtype=bool))
        self.assertEqual(result['n'], 0)
        self.assertIsNone(result['metrics']['auto_precision'])

    def test_outcome_names_are_stable(self):
        self.assertEqual(OUTCOMES, (
            'correct_match', 'incorrect_match', 'multiple_above_threshold',
            'needs_review', 'correctly_new', 'duplicate'))
        self.assertEqual(GRADES, ('automated_success', 'human_moderated',
                                  'automated_mistake'))


if __name__ == '__main__':
    unittest.main()
