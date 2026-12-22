"""
Gazetteer retrained: a challenger. The production Gazetteer model (same
fields, cleaning and classifier; see ../gazetteer/) trained on each seed's
train pairs instead of `app/data/training.json`, with thresholds derived on
that seed's val pairs.

Against the baseline it answers: how much better is the production model's
design with more (and more representative) training data, before any new
attributes are added?
"""
from typing import Any, Dict

from facility_dedupe_evaluation.harness.matcher import (
    MatcherError,
)
from facility_dedupe_evaluation.matchers.gazetteer.matcher import (  # noqa: E501
    PRODUCTION_THRESHOLDS,
    GazetteerMatcher,
    facility_record,
    item_record,
)


class GazetteerRetrainedMatcher(GazetteerMatcher):
    name = 'gazetteer_retrained'

    def __init__(self, config: Dict[str, Any]):
        super().__init__(config)
        if self.policy == PRODUCTION_THRESHOLDS:
            raise MatcherError(
                'gazetteer_retrained needs a threshold policy: a model '
                'trained on new data has new score levels, so the '
                'production thresholds do not apply to it')

    def training_pairs(self, train):
        records = [(item_record(p), facility_record(p)) for p in train]
        return records, train.labels

    def training_seed(self) -> int:
        # A different model per split, so the split seed matters too.
        return self._seed * 1000003 + self.random_state
