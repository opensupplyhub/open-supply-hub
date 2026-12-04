import unittest

import numpy as np

from facility_dedupe_evaluation.harness.dataset import Dataset
from facility_dedupe_evaluation.harness.matcher import (
    ConfidenceLeakError,
    MatcherError,
    Thresholds,
    check_features,
    derive_thresholds,
    load_matcher,
)
from facility_dedupe_evaluation.harness.runner import (
    MatcherSpec,
    evaluate,
)
from facility_dedupe_evaluation.tests.fixtures import make_pairs

_HERE = 'facility_dedupe_evaluation.tests.test_matcher'


class LeakyMatcher:
    """Lists the legacy confidence as a feature; must never be trained."""
    name = 'leaky'
    fitted = False

    def __init__(self, config):
        self.feature_names = config.get('features', ['name', 'confidence'])

    def fit(self, train, val):
        LeakyMatcher.fitted = True

    def score(self, pairs):
        return np.zeros(len(pairs))

    def thresholds(self):
        return Thresholds(0.8, 0.5)


class NotAMatcher:
    def __init__(self, config):
        pass


class TestConfidenceGuard(unittest.TestCase):

    def test_feature_named_confidence_fails(self):
        for features in (['confidence'], ['legacy_confidence'],
                         ['name', 'Confidence_bucket']):
            with self.assertRaises(ConfidenceLeakError):
                check_features(LeakyMatcher({'features': features}))

    def test_clean_features_pass(self):
        check_features(LeakyMatcher({'features': ['name', 'address']}))

    def test_evaluation_fails_before_training(self):
        LeakyMatcher.fitted = False
        dataset = Dataset(make_pairs(n_facilities=40), 'provided', 'provided')
        with self.assertRaisesRegex(ConfidenceLeakError, 'never be a model'):
            evaluate(dataset, MatcherSpec(f'{_HERE}:LeakyMatcher', {}),
                     baseline=MatcherSpec(f'{_HERE}:LeakyMatcher',
                                          {'features': ['name']}),
                     seeds=[1])
        self.assertFalse(LeakyMatcher.fitted)


class TestLoader(unittest.TestCase):

    def test_loads_and_passes_config(self):
        m = load_matcher(f'{_HERE}:LeakyMatcher', {'features': ['x']})
        self.assertEqual(m.feature_names, ['x'])

    def test_bad_specs_fail(self):
        for spec in ('no_colon', f'{_HERE}:Missing', 'not.a.module:X',
                     f'{_HERE}:NotAMatcher'):
            with self.assertRaises(MatcherError, msg=spec):
                load_matcher(spec, {})


class TestThresholdPolicy(unittest.TestCase):

    def setUp(self):
        # Ranked: 0.9(1) 0.8(1) 0.7(0) 0.6(1) 0.5(1) 0.4(0) 0.3(1) 0.2(0)
        self.scores = np.array([0.9, 0.8, 0.7, 0.6, 0.5, 0.4, 0.3, 0.2])
        self.labels = np.array([1, 1, 0, 1, 1, 0, 1, 0])

    def test_min_precision_picks_lowest_qualifying_threshold(self):
        thr = derive_thresholds(self.scores, self.labels, {
            'auto': {'rule': 'min_precision', 'value': 0.8},
            'candidate': {'rule': 'min_recall', 'value': 1.0}})
        # precision at 0.5 is 4/5 = 0.8; at 0.3 it is 5/7.
        self.assertEqual(thr.auto, 0.5)
        # recall 1.0 first reached at 0.3; the floor sits just below it.
        self.assertLess(thr.candidate_floor, 0.3)
        self.assertGreater(thr.candidate_floor, 0.29999)

    def test_floor_stays_below_auto(self):
        thr = derive_thresholds(self.scores, self.labels, {
            'auto': {'rule': 'min_precision', 'value': 0.7},
            'candidate': {'rule': 'min_recall', 'value': 0.2}})
        self.assertLess(thr.candidate_floor, thr.auto)

    def test_unreachable_precision_fails(self):
        with self.assertRaises(MatcherError):
            derive_thresholds(np.array([0.9, 0.1]), np.array([0, 1]), {
                'auto': {'rule': 'min_precision', 'value': 0.99},
                'candidate': {'rule': 'min_recall', 'value': 0.5}})

    def test_thresholds_must_be_ordered(self):
        with self.assertRaises(MatcherError):
            Thresholds(auto=0.5, candidate_floor=0.6)


if __name__ == '__main__':
    unittest.main()
