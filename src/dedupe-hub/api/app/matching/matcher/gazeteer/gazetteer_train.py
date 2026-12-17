import json
import os
import logging
from datetime import datetime
from typing import BinaryIO, Union
from typing import Dict

from dedupe import Gazetteer, StaticGazetteer
from app.config import settings
from app.utils.constants import BASE_DIR

logger = logging.getLogger(__name__)


def log_learned_model(gazetteer: Gazetteer) -> None:
    """
    Log the blocking predicates and classifier weights that dedupe just
    learned, as one structured INFO line. dedupe re-learns its predicates on
    every cold start without a fixed seed, so this is the only record of what
    blocking and scoring a given process actually used.

    Logging must never break training, so any failure is downgraded to a
    WARNING.
    """
    try:
        classifier = gazetteer.classifier
        # Weight i belongs to the data model's variable i; name each one so
        # the log does not depend on field order. Primary fields use their
        # field name (country, name, address); derived variables (missing
        # indicators, interactions) use dedupe's own variable name.
        variables = gazetteer.data_model._variables
        weights = list(classifier.weights)
        if len(variables) != len(weights):
            raise ValueError(
                f'{len(weights)} weights for {len(variables)} variables'
            )
        payload = {
            'predicates': sorted(repr(p) for p in gazetteer.predicates),
            'weights': {
                getattr(v, 'field', None) or v.name: float(w)
                for v, w in zip(variables, weights)
            },
            'bias': float(classifier.bias),
            'alpha': float(classifier.alpha),
            'git_commit': settings.git_commit,
            'env': settings.env,
        }
        logger.info(f'[Matching] Learned model: {json.dumps(payload)}')
    except Exception as e:
        logger.warning(f'[Matching] Could not log learned model: {e!r}')


def gazetteer_train(
    messy: Dict[str, Dict[str, str]],
    canonical: Dict[str, Dict[str, str]],
    model_settings: BinaryIO or None = None,
    should_index: bool = False
) -> Union[Gazetteer, StaticGazetteer]:
    """
    Train and return a dedupe.Gazetteer using the specified messy and canonical
    dictionaries. The messy and canonical objects should have the same
    structure:
      - The key is a unique ID
      - The value is another dictionary of field:value pairs. This dictionary
        must contain at least 'country', 'name', and 'address' keys.

    Reads a training.json file containing positive and negative matches.
    """
    if model_settings:
        gazetteer = StaticGazetteer(model_settings)
    else:
        fields = [
            {'field': 'country', 'type': 'Exact'},
            {'field': 'name', 'type': 'String'},
            {'field': 'address', 'type': 'String'},
        ]

        gazetteer = Gazetteer(fields)
        gazetteer.sample(messy, canonical, 15000)
        training_file = os.path.join(BASE_DIR, 'data',
                                     'training.json')
        with open(training_file) as tf:
            gazetteer.readTraining(tf)
        gazetteer.train()
        log_learned_model(gazetteer)
        gazetteer.cleanupTraining()

    if should_index:
        index_start = datetime.now()
        logger.info('Indexing started')
        gazetteer.index(canonical)
        index_duration = datetime.now() - index_start
        logger.info(f'Indexing finished ({index_duration})')
        logger.info('Cleanup training')

    return gazetteer
