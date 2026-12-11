import csv
import os
import tempfile
import unittest

import numpy as np

from facility_dedupe_evaluation.harness.dataset import ITEM_KEY_DERIVED
from facility_dedupe_evaluation.harness.matcher import (
    MatcherError,
    Thresholds,
)
from facility_dedupe_evaluation.harness.runner import (
    MatcherSpec,
    evaluate,
)
from facility_dedupe_evaluation.harness.splits import (
    make_splits,
)
from facility_dedupe_evaluation.tests.fixtures import make_dataset

_HERE = 'facility_dedupe_evaluation.tests.test_runner'
_PRECOMPUTED = ('facility_dedupe_evaluation.matchers.'
                'precomputed.matcher:PrecomputedScoresMatcher')
SEEDS = [11, 12, 13]


class RecordingMatcher:
    """Remembers what each instance was fit and scored on."""
    instances = []
    name = 'recording'
    feature_names = ['name']

    def __init__(self, config):
        self.seed = None
        self.fit_ids = None
        self.score_ids = []
        RecordingMatcher.instances.append(self)

    def set_seed(self, seed):
        self.seed = seed

    def fit(self, train, val):
        if self.fit_ids is not None:
            raise AssertionError('fit twice: instances must be fresh')
        self.fit_ids = set(train.pair_ids) | set(val.pair_ids)

    def score(self, pairs):
        self.score_ids.append(set(pairs.pair_ids))
        return np.where(pairs.labels == 1, 0.9, 0.1)

    def thresholds(self):
        return Thresholds(0.8, 0.5)


class PerfectMatcher(RecordingMatcher):
    name = 'perfect'

    def score(self, pairs):
        return pairs.labels.astype(float)


class HalfMatcher(RecordingMatcher):
    """Finds only every other CONFIRMED pair: worse recall, no false
    matches."""
    name = 'half'

    def score(self, pairs):
        even = np.array([int(pid[1:]) % 2 == 0 for pid in pairs.pair_ids])
        return np.where((pairs.labels == 1) & even, 0.9, 0.1)


class WrongLengthMatcher(RecordingMatcher):
    def score(self, pairs):
        return np.zeros(len(pairs) + 1)


class TestRunner(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.dataset = make_dataset(n_facilities=150, merges=8)
        RecordingMatcher.instances = []
        cls.results = evaluate(
            cls.dataset, MatcherSpec(f'{_HERE}:RecordingMatcher'),
            baseline=MatcherSpec(f'{_HERE}:RecordingMatcher'), seeds=SEEDS)
        cls.probes = [m for m in RecordingMatcher.instances
                      if m.seed is None]
        cls.instances = [m for m in RecordingMatcher.instances
                         if m.seed is not None]
        cls.splits = make_splits(cls.dataset.pairs, SEEDS)

    def test_fresh_instance_per_seed_fit_on_train_val_scored_on_test(self):
        # Two roles use the recording matcher: 2 per seed, plus one
        # up-front feature check per role that is never trained.
        self.assertEqual(len(self.instances), 2 * len(SEEDS))
        self.assertEqual(len(self.probes), 2)
        self.assertTrue(all(m.fit_ids is None for m in self.probes))
        for m in self.instances:
            train, val, test = self.splits[m.seed]
            self.assertEqual(m.fit_ids,
                             set(train.pair_ids) | set(val.pair_ids))
            self.assertEqual(m.score_ids, [set(test.pair_ids)])
            self.assertFalse(m.fit_ids & set(test.pair_ids))

    def test_thresholds_recorded_per_seed(self):
        for seed in SEEDS:
            for role in ('baseline', 'candidate'):
                self.assertIn('auto',
                              self.results['per_seed'][seed][role]
                              ['thresholds'])

    def test_results_hold_every_slice_for_every_role(self):
        slices = self.results['per_seed'][SEEDS[0]]['candidate']['slices']
        self.assertIn('overall', slices)
        self.assertIn('merge_rows', slices)
        for country in set(self.dataset.pairs.countries):
            self.assertIn(f'region:{country}', slices)
        self.assertNotIn('region:OTHER', slices)
        self.assertEqual(self.results['dataset']['merge_rows'], 8)

    def test_score_length_is_checked(self):
        with self.assertRaises(MatcherError):
            evaluate(self.dataset,
                     MatcherSpec(f'{_HERE}:WrongLengthMatcher'),
                     baseline=MatcherSpec(f'{_HERE}:RecordingMatcher'),
                     seeds=[1])


class TestBaselineAndCandidate(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        dataset = make_dataset(n_facilities=300, merges=60)
        cls.results = evaluate(
            dataset, MatcherSpec(f'{_HERE}:PerfectMatcher'),
            baseline=MatcherSpec(f'{_HERE}:HalfMatcher'), seeds=SEEDS)

    def test_only_baseline_and_candidate_run(self):
        self.assertEqual(self.results['roles'], ['baseline', 'candidate'])
        self.assertEqual(sorted(self.results['matchers']),
                         ['baseline', 'candidate'])

    def test_candidate_and_baseline_are_measured_on_every_slice(self):
        for seed in SEEDS:
            per_seed = self.results['per_seed'][seed]
            self.assertEqual(list(per_seed['candidate']['slices']),
                             list(per_seed['baseline']['slices']))
            merge = per_seed['candidate']['slices']['merge_rows']
            self.assertGreater(merge['pairs']['n'], 0)
            self.assertGreater(merge['items']['n'], 0)
            self.assertEqual(merge['pairs']['metrics']['auto_recall'], 1.0)

    def test_item_outcomes_cover_every_test_item(self):
        for seed in SEEDS:
            for role in ('baseline', 'candidate'):
                result = self.results['per_seed'][seed][role]
                items = result['slices']['overall']['items']
                self.assertEqual(sum(items['outcomes'].values()),
                                 items['n'])
                pairs = result['slices']['overall']['pairs']
                self.assertLessEqual(items['n'], pairs['n'])
        # The perfect matcher auto-matches every true match, so an item
        # with two true matches is multiple_above_threshold.
        total = sum(self.results['per_seed'][s]['candidate']['slices']
                    ['overall']['items']['outcomes']
                    ['multiple_above_threshold'] for s in SEEDS)
        self.assertGreater(total, 0)
        self.assertEqual(self.results['dataset']['item_key_source'],
                         ITEM_KEY_DERIVED)


class TestPrecomputed(unittest.TestCase):

    def setUp(self):
        self.dataset = make_dataset(n_facilities=60, merges=2)
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, 'scores.csv')

    def tearDown(self):
        self.tmp.cleanup()

    def _write(self, column, values):
        with open(self.path, 'w', newline='', encoding='utf-8') as f:
            w = csv.writer(f)
            w.writerow(['seed', 'pair_id', column])
            for seed in (1, 2):
                for p in self.dataset.pairs:
                    w.writerow([seed, p.pair_id, values(p)])

    def test_scores_are_flagged_not_checked(self):
        self._write('score', lambda p: 0.9 if p.label else 0.1)
        results = evaluate(self.dataset, MatcherSpec(_PRECOMPUTED, {
            'path': self.path,
            'thresholds': {'auto': 0.8, 'candidate_floor': 0.5}}),
            baseline=MatcherSpec(f'{_HERE}:RecordingMatcher'), seeds=[1, 2])
        info = results['matchers']['candidate']
        self.assertFalse(info['checked_by_harness'])
        overall = results['per_seed'][1]['candidate']['slices']['overall']
        self.assertEqual(overall['pairs']['metrics']['auto_precision'], 1.0)
        self.assertIsNotNone(overall['pairs']['metrics']['pr_auc'])

    def test_decisions_report_no_pr_auc(self):
        self._write('decision',
                    lambda p: 'auto' if p.label else 'new')
        results = evaluate(self.dataset, MatcherSpec(
            _PRECOMPUTED, {'path': self.path}),
            baseline=MatcherSpec(f'{_HERE}:RecordingMatcher'), seeds=[1])
        overall = results['per_seed'][1]['candidate']['slices']['overall']
        self.assertIsNone(overall['pairs']['metrics']['pr_auc'])
        self.assertEqual(overall['pairs']['metrics']['auto_recall'], 1.0)

    def test_missing_rows_fail(self):
        self._write('score', lambda p: 0.5)
        with self.assertRaises(MatcherError):
            evaluate(self.dataset, MatcherSpec(_PRECOMPUTED, {
                'path': self.path,
                'thresholds': {'auto': 0.8, 'candidate_floor': 0.5}}),
                baseline=MatcherSpec(f'{_HERE}:RecordingMatcher'),
                seeds=[3])


if __name__ == '__main__':
    unittest.main()
