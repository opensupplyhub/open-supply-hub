import json
import unittest
from unittest.mock import MagicMock, patch

import numpy as np

from app.matching.matcher.gazeteer import gazetteer_train as module
from app.matching.matcher.gazeteer.gazetteer_train import (
    gazetteer_train,
    log_learned_model,
)

PREFIX = '[Matching] Learned model: '


def make_variable(field):
    variable = MagicMock()
    variable.field = field
    return variable


def make_gazetteer(predicates=None):
    gazetteer = MagicMock()
    gazetteer.predicates = predicates if predicates is not None else {
        'SimplePredicate: (tokenFieldPredicate, name)',
        'SimplePredicate: (firstTokenPredicate, address)',
    }
    gazetteer.data_model._variables = [
        make_variable('country'),
        make_variable('name'),
        make_variable('address'),
    ]
    gazetteer.classifier.weights = np.array([1.5, 2.25, 0.75])
    gazetteer.classifier.bias = -3.5
    gazetteer.classifier.alpha = 0.125
    return gazetteer


class TestLogLearnedModel(unittest.TestCase):
    def logged_payload(self, logs):
        lines = [m for m in logs.output if PREFIX in m]
        self.assertEqual(len(lines), 1)
        return json.loads(lines[0].split(PREFIX, 1)[1])

    def test_logs_one_structured_line(self):
        with patch.object(module.settings, 'git_commit', 'abc123'), \
                patch.object(module.settings, 'env', 'Test'), \
                self.assertLogs(module.logger, level='INFO') as logs:
            log_learned_model(make_gazetteer())

        payload = self.logged_payload(logs)
        self.assertEqual(
            set(payload),
            {'predicates', 'weights', 'bias', 'alpha', 'git_commit', 'env'},
        )
        self.assertEqual(
            payload['weights'],
            {'country': 1.5, 'name': 2.25, 'address': 0.75},
        )
        self.assertEqual(payload['bias'], -3.5)
        self.assertEqual(payload['alpha'], 0.125)
        self.assertEqual(payload['git_commit'], 'abc123')
        self.assertEqual(payload['env'], 'Test')
        self.assertEqual(len(payload['predicates']), 2)

    def test_predicates_are_sorted_regardless_of_input_order(self):
        preds = ['b', 'c', 'a']
        with self.assertLogs(module.logger, level='INFO') as logs1:
            log_learned_model(make_gazetteer(preds))
        with self.assertLogs(module.logger, level='INFO') as logs2:
            log_learned_model(make_gazetteer(list(reversed(preds))))

        first = self.logged_payload(logs1)['predicates']
        second = self.logged_payload(logs2)['predicates']
        # The log holds repr() of each predicate.
        self.assertEqual(first, ["'a'", "'b'", "'c'"])
        self.assertEqual(first, second)

    def test_derived_variables_use_dedupe_variable_name(self):
        gazetteer = make_gazetteer()
        missing = MagicMock(spec=['name'])
        missing.name = '(address: Not Missing)'
        gazetteer.data_model._variables.append(missing)
        gazetteer.classifier.weights = np.array([1.5, 2.25, 0.75, 0.5])

        with self.assertLogs(module.logger, level='INFO') as logs:
            log_learned_model(gazetteer)

        self.assertEqual(
            self.logged_payload(logs)['weights']['(address: Not Missing)'],
            0.5,
        )

    def test_weight_count_mismatch_logs_warning(self):
        gazetteer = make_gazetteer()
        gazetteer.classifier.weights = np.array([1.5, 2.25])

        with self.assertLogs(module.logger, level='INFO') as logs:
            log_learned_model(gazetteer)

        self.assertEqual(len(logs.records), 1)
        self.assertEqual(logs.records[0].levelname, 'WARNING')

    def test_failure_logs_warning_and_does_not_raise(self):
        class BrokenClassifier:
            @property
            def weights(self):
                raise AttributeError('boom')

        gazetteer = make_gazetteer()
        gazetteer.classifier = BrokenClassifier()

        with self.assertLogs(module.logger, level='INFO') as logs:
            log_learned_model(gazetteer)

        self.assertEqual(len(logs.records), 1)
        self.assertEqual(logs.records[0].levelname, 'WARNING')
        self.assertNotIn(PREFIX, logs.output[0])


class TestGazetteerTrainHook(unittest.TestCase):
    def run_train(self, model_settings=None, log_side_effect=None):
        calls = []
        gazetteer = MagicMock()
        gazetteer.train.side_effect = lambda: calls.append('train')
        gazetteer.cleanupTraining.side_effect = \
            lambda: calls.append('cleanup')
        with patch.object(module, 'Gazetteer', return_value=gazetteer), \
                patch.object(module, 'StaticGazetteer',
                             return_value=gazetteer), \
                patch.object(module, 'open', MagicMock(), create=True), \
                patch.object(
                    module, 'log_learned_model',
                    side_effect=lambda g: calls.append('log')) as log_fn:
            gazetteer_train({}, {}, model_settings=model_settings)
        return calls, log_fn

    def test_logged_after_train_and_before_cleanup(self):
        calls, log_fn = self.run_train()
        self.assertEqual(calls, ['train', 'log', 'cleanup'])
        log_fn.assert_called_once()

    def test_not_logged_when_loading_a_saved_model(self):
        calls, log_fn = self.run_train(model_settings=MagicMock())
        self.assertEqual(calls, [])
        log_fn.assert_not_called()


if __name__ == '__main__':
    unittest.main()
