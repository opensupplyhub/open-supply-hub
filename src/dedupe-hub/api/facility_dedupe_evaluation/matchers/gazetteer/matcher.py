"""
The Gazetteer matcher: the production model, used as the 3-feature baseline
and as the worked example in ../README.md.

It is built the way production builds it (`gazetteer_train.py`): the same
field definitions (country Exact, name String, address String), the same
`clean` on each record, and a classifier trained on the labeled pairs in
`app/data/training.json`. It does not learn from the evaluation data, so the
model is the same on every seed. By default it also uses the production
thresholds (`GazetteerMatchDefaults`).

Each pair becomes a record per side, dedupe turns the two records into field
distances, and dedupe's regularized logistic regression turns those into
P(match). Blocking and indexing are skipped because the harness supplies the
pairs.

A challenger trained on each seed's data instead lives in
../gazetteer_retrained/.
"""
import json
import logging
import os
from typing import Any, Dict, List, Optional, Sequence, Tuple

import dedupe
import numpy as np
import rlr
from dedupe import serializer
from rlr.crossvalidation import AlphaTester, kFolds, reduceScores

import app
from facility_dedupe_evaluation.harness.matcher import (
    MatcherError,
    Thresholds,
    derive_thresholds,
)
from facility_dedupe_evaluation.harness.schema import (
    Pair,
    PairSet,
)
from app.matching.matcher.gazeteer.gazetteer_match_defaults import (
    GazetteerMatchDefaults,
)
from app.utils.clean import clean

logger = logging.getLogger(__name__)

# The production field definitions (gazetteer_train.py).
PRODUCTION_FIELDS = [
    {'field': 'country', 'type': 'Exact'},
    {'field': 'name', 'type': 'String'},
    {'field': 'address', 'type': 'String'},
]
# The labeled pairs production trains on (gazetteer_train.py).
PRODUCTION_TRAINING_FILE = os.path.join(
    os.path.dirname(os.path.abspath(app.__file__)), 'data', 'training.json')
# `"thresholds": "production"` in the config.
PRODUCTION_THRESHOLDS = 'production'

Record = Dict[str, Optional[str]]


def select_alpha(classifier, examples: np.ndarray,
                 labels: np.ndarray) -> float:
    """rlr's cross-validated choice of regularization (`gridSearch`: same
    search space, folds and scoring), run serially.

    rlr runs the folds on a thread pool that shares one learner: each thread
    sets the learner's alpha and weights and then predicts with whatever
    weights are there, so a fold can be scored with another fold's model and
    the chosen alpha depends on thread timing. Serially, each fold is scored
    with its own model and the result is repeatable."""
    search_space = [.00001, .0001, .001, .01, .1, 1]
    repeats = max(1, int(150 / len(labels)))
    tester = AlphaTester(classifier)
    scores = {alpha: [] for alpha in search_space}
    for _ in range(repeats):
        order = np.random.permutation(labels.size)
        examples, labels = examples[order], labels[order]
        for alpha in search_space:
            for train, validation in kFolds((examples, labels), 3):
                scores[alpha].append(tester(train, validation, alpha))
    return max(search_space, key=lambda a: reduceScores(scores[a]))


def _clean(value: Optional[str]) -> Optional[str]:
    return clean(value) if value else None


def item_record(pair: Pair) -> Record:
    return {'country': _clean(pair.item_country),
            'name': _clean(pair.item_name),
            'address': _clean(pair.item_address)}


def facility_record(pair: Pair) -> Record:
    return {'country': _clean(pair.fac_country),
            'name': _clean(pair.fac_name),
            'address': _clean(pair.fac_address)}


RecordPairs = List[Tuple[Record, Record]]


def read_training_file(path: str) -> Tuple[RecordPairs, np.ndarray]:
    """Record pairs and labels from a dedupe training file, read the way
    `Gazetteer.readTraining` reads it."""
    with open(path, encoding='utf-8') as f:
        training = json.load(f, cls=serializer.dedupe_decoder)
    pairs = list(training['match']) + list(training['distinct'])
    labels = np.array([1] * len(training['match']) +
                      [0] * len(training['distinct']))
    return pairs, labels


class GazetteerMatcher:
    name = 'gazetteer'

    def __init__(self, config: Dict[str, Any]):
        self.fields: List[Dict[str, Any]] = config.get(
            'fields', PRODUCTION_FIELDS)
        self.feature_names = [f['field'] for f in self.fields]
        unknown = set(self.feature_names) - {'country', 'name', 'address'}
        if unknown:
            raise MatcherError(
                f'gazetteer fields must be country, name or address; got '
                f'{sorted(unknown)}')
        if 'thresholds' not in config:
            raise MatcherError(
                'gazetteer config needs "thresholds": "production" or a '
                'threshold policy')
        self.policy = config['thresholds']
        self.random_state = int(config.get('random_state', 0))
        self._seed = 0
        self._gazetteer = None
        self._thresholds: Optional[Thresholds] = None

    def set_seed(self, seed: int) -> None:
        self._seed = int(seed)

    # What to learn from. Override in a challenger (see gazetteer_retrained).

    def training_pairs(self, train: PairSet) -> Tuple[
            Sequence[Tuple[Record, Record]], np.ndarray]:
        """The production training file. `train` is not used: the
        production model never sees the evaluation data."""
        return read_training_file(PRODUCTION_TRAINING_FILE)

    def training_seed(self) -> int:
        """Seeds the cross-validation shuffle. The production model is the
        same on every split, so only random_state matters."""
        return self.random_state

    # The model.

    def _distances(self, record_pairs) -> np.ndarray:
        return self._gazetteer.data_model.distances(list(record_pairs))

    def _predict(self, distances: np.ndarray) -> np.ndarray:
        scores = np.full(len(distances), np.nan)
        ok = ~np.isnan(distances).any(axis=1)
        if ok.any():
            scores[ok] = self._gazetteer.classifier.predict_proba(
                distances[ok]).reshape(-1)
        return scores

    def fit(self, train: PairSet, val: PairSet) -> None:
        self._gazetteer = dedupe.Gazetteer(self.fields, num_cores=1)
        # dedupe 1.9.4 declares `classifier` on the class, so every
        # Gazetteer shares one. Give this instance its own, or training one
        # instance would overwrite (and leak into) another.
        self._gazetteer.classifier = rlr.RegularizedLogisticRegression()

        record_pairs, labels = self.training_pairs(train)
        distances = self._distances(record_pairs)
        ok = ~np.isnan(distances).any(axis=1)
        if not ok.all():
            # A missing field compares as NaN, which the classifier cannot
            # learn from; such pairs are scored NaN (never matched).
            logger.info('%s: %d training pairs have an empty field and are '
                        'left out of training', self.name, int((~ok).sum()))
        # Cross-validation shuffles with numpy's global generator. Seed it so
        # a run can be repeated exactly, then put the caller's state back.
        classifier = self._gazetteer.classifier
        examples, labels = distances[ok], np.asarray(labels)[ok]
        saved = np.random.get_state()
        np.random.seed(self.training_seed() % 2 ** 32)
        try:
            classifier.alpha = select_alpha(classifier, examples, labels)
        finally:
            np.random.set_state(saved)
        classifier.fit(examples, labels, cv=False)
        logger.info('%s: seed %s, %d training pairs, alpha %s', self.name,
                    self._seed, len(labels), classifier.alpha)

        if self.policy == PRODUCTION_THRESHOLDS:
            self._thresholds = Thresholds(
                auto=GazetteerMatchDefaults.AUTOMATIC_THRESHOLD,
                candidate_floor=GazetteerMatchDefaults.GAZETTEER_THRESHOLD)
        else:
            self._thresholds = derive_thresholds(self.score(val), val.labels,
                                                 self.policy)

    def score(self, pairs: PairSet) -> np.ndarray:
        if self._gazetteer is None:
            raise MatcherError('score() called before fit()')
        return self._predict(self._distances(
            (item_record(p), facility_record(p)) for p in pairs))

    def thresholds(self) -> Thresholds:
        if self._thresholds is None:
            raise MatcherError('thresholds() called before fit()')
        return self._thresholds
