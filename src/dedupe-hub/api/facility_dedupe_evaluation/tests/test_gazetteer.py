import os
import unittest

import numpy as np

from facility_dedupe_evaluation.harness.matcher import (
    MatcherError,
    Thresholds,
    check_features,
)
from facility_dedupe_evaluation.harness.runner import (
    default_baseline,
    load_config_file,
)
from facility_dedupe_evaluation.harness.splits import (
    make_splits,
)
from facility_dedupe_evaluation.matchers.gazetteer.matcher import (  # noqa: E501
    PRODUCTION_FIELDS,
    PRODUCTION_TRAINING_FILE,
    GazetteerMatcher,
    read_training_file,
)
from facility_dedupe_evaluation.matchers.gazetteer_retrained import matcher as retrained_matcher  # noqa: E501
from facility_dedupe_evaluation.matchers.gazetteer_retrained.matcher import (  # noqa: E501
    GazetteerRetrainedMatcher,
)
from facility_dedupe_evaluation.tests.fixtures import make_pairs

RETRAINED_CONFIG = os.path.join(
    os.path.dirname(os.path.abspath(retrained_matcher.__file__)),
    'retrained.json')


class _GazetteerCase(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        pairs = make_pairs(n_facilities=200, merges=0)
        cls.splits = make_splits(pairs, [7, 8])
        cls.train, cls.val, cls.test = cls.splits[7]

    def _fitted(self, cls, config, seed=7, train=None, val=None):
        matcher = cls(config)
        matcher.set_seed(seed)
        matcher.fit(train or self.train, val or self.val)
        return matcher

    def _assert_separates(self, matcher):
        scores = matcher.score(self.test)
        labels = self.test.labels
        self.assertEqual(scores.shape, (len(self.test),))
        self.assertGreater(np.nanmean(scores[labels == 1]),
                           np.nanmean(scores[labels == 0]) + 0.3)


class TestProductionGazetteer(_GazetteerCase):
    """matchers/gazetteer: the production model, the default baseline."""

    def setUp(self):
        self.config = default_baseline().config

    def test_baseline_config_is_production(self):
        self.assertEqual(self.config['fields'], PRODUCTION_FIELDS)
        self.assertEqual(self.config['thresholds'], 'production')
        matcher = GazetteerMatcher(self.config)
        self.assertEqual(matcher.feature_names,
                         ['country', 'name', 'address'])
        check_features(matcher)

    def test_trains_on_the_production_training_file(self):
        pairs, labels = read_training_file(PRODUCTION_TRAINING_FILE)
        self.assertEqual(len(pairs), len(labels))
        self.assertTrue(0 < labels.sum() < len(labels))
        got_pairs, got_labels = GazetteerMatcher(self.config) \
            .training_pairs(self.train)
        self.assertEqual(len(got_pairs), len(pairs))
        np.testing.assert_array_equal(got_labels, labels)

    def test_evaluation_data_does_not_change_the_model(self):
        other_train, other_val, _ = self.splits[8]
        a = self._fitted(GazetteerMatcher, self.config, seed=7)
        b = self._fitted(GazetteerMatcher, self.config, seed=8,
                         train=other_train, val=other_val)
        np.testing.assert_array_equal(a.score(self.test),
                                      b.score(self.test))

    def test_uses_production_thresholds(self):
        thr = self._fitted(GazetteerMatcher, self.config).thresholds()
        self.assertEqual(thr, Thresholds(auto=0.8, candidate_floor=0.5))

    def test_threshold_policy_is_derived_on_val(self):
        config = dict(self.config,
                      thresholds=load_config_file(RETRAINED_CONFIG)
                      ['thresholds'])
        thr = self._fitted(GazetteerMatcher, config).thresholds()
        self.assertTrue(0.0 <= thr.candidate_floor < thr.auto <= 1.0)

    def test_confirmed_pairs_outscore_rejected_pairs(self):
        self._assert_separates(self._fitted(GazetteerMatcher, self.config))

    def test_use_before_fit_fails(self):
        matcher = GazetteerMatcher(self.config)
        with self.assertRaises(MatcherError):
            matcher.score(self.test)
        with self.assertRaises(MatcherError):
            matcher.thresholds()

    def test_bad_config_fails(self):
        with self.assertRaises(MatcherError):
            GazetteerMatcher({'thresholds': 'production',
                              'fields': [{'field': 'confidence',
                                          'type': 'Price'}]})
        with self.assertRaises(MatcherError):
            GazetteerMatcher({})


class TestRetrainedGazetteer(_GazetteerCase):
    """matchers/gazetteer_retrained: the challenger trained per seed."""

    def setUp(self):
        self.config = load_config_file(RETRAINED_CONFIG)

    def test_trains_on_the_seed_train_pairs(self):
        pairs, labels = GazetteerRetrainedMatcher(self.config) \
            .training_pairs(self.train)
        self.assertEqual(len(pairs), len(self.train))
        np.testing.assert_array_equal(labels, self.train.labels)

    def test_different_training_data_changes_the_model(self):
        other_train, other_val, _ = self.splits[8]
        a = self._fitted(GazetteerRetrainedMatcher, self.config, seed=7)
        b = self._fitted(GazetteerRetrainedMatcher, self.config, seed=8,
                         train=other_train, val=other_val)
        self.assertFalse(np.array_equal(a.score(self.test),
                                        b.score(self.test)))

    def test_same_seed_is_repeatable(self):
        a = self._fitted(GazetteerRetrainedMatcher, self.config)
        b = self._fitted(GazetteerRetrainedMatcher, self.config)
        np.testing.assert_array_equal(a.score(self.test),
                                      b.score(self.test))

    def test_instances_do_not_share_a_classifier(self):
        # dedupe 1.9.4 declares the classifier on the class; training a
        # second instance must not change the first one's scores.
        first = self._fitted(GazetteerRetrainedMatcher, self.config)
        before = first.score(self.test)
        self._fitted(GazetteerRetrainedMatcher, self.config, seed=99,
                     train=self.val, val=self.train)
        np.testing.assert_array_equal(before, first.score(self.test))

    def test_thresholds_are_derived_from_val(self):
        thr = self._fitted(GazetteerRetrainedMatcher,
                           self.config).thresholds()
        self.assertTrue(0.0 <= thr.candidate_floor < thr.auto <= 1.0)

    def test_confirmed_pairs_outscore_rejected_pairs(self):
        self._assert_separates(
            self._fitted(GazetteerRetrainedMatcher, self.config))

    def test_production_thresholds_are_refused(self):
        with self.assertRaises(MatcherError):
            GazetteerRetrainedMatcher(dict(self.config,
                                           thresholds='production'))


if __name__ == '__main__':
    unittest.main()
