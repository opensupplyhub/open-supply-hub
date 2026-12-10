"""
Runs the baseline and the candidate on every seed.

For each seed and each matcher the runner builds a fresh instance, checks its
features, fits it on that seed's train and val partitions only, scores that
seed's test partition only, and measures every slice twice: pair grades for
each pair, and one moderation outcome for each item (judged on all of the
item's candidates). The result holds numbers and matcher metadata, never
pair data.
"""
import hashlib
import json
import logging
import os
from dataclasses import dataclass, field
from typing import Any, Dict, Optional, Sequence

import numpy as np

from facility_dedupe_evaluation.harness.dataset import Dataset
from facility_dedupe_evaluation.harness.matcher import (
    MatcherError,
    load_matcher,
)
from facility_dedupe_evaluation.harness.metrics import (
    assign_item_outcomes,
    evaluate_items,
    evaluate_pairs,
)
from facility_dedupe_evaluation.harness.slices import (
    item_index,
    item_slice_masks,
    slice_masks,
)
from facility_dedupe_evaluation.harness.splits import (
    DEFAULT_RATIOS,
    make_splits,
    top_countries,
)

logger = logging.getLogger(__name__)

DEFAULT_SEEDS = (20261, 20262, 20263)
ROLES = ('baseline', 'candidate')

_MATCHERS = 'facility_dedupe_evaluation.matchers'
BASELINE_SPEC = f'{_MATCHERS}.gazetteer.matcher:GazetteerMatcher'
BASELINE_CONFIG_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    'matchers', 'gazetteer', 'baseline.json')


def load_config_file(path: Optional[str]) -> Dict[str, Any]:
    if not path:
        return {}
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def config_hash(config: Dict[str, Any]) -> str:
    canonical = json.dumps(config, sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(canonical.encode('utf-8')).hexdigest()


@dataclass(frozen=True)
class MatcherSpec:
    spec: str
    config: Dict[str, Any] = field(default_factory=dict)


def default_baseline() -> MatcherSpec:
    return MatcherSpec(BASELINE_SPEC, load_config_file(BASELINE_CONFIG_PATH))


def _run_matcher(spec: MatcherSpec, seed: int, train, val, test, regions):
    matcher = load_matcher(spec.spec, spec.config)
    if hasattr(matcher, 'set_seed'):
        matcher.set_seed(seed)
    matcher.fit(train, val)
    thr = matcher.thresholds()
    scores = np.asarray(matcher.score(test), dtype=float).reshape(-1)
    if len(scores) != len(test):
        raise MatcherError(
            f'{matcher.name}: score() returned {len(scores)} scores for '
            f'{len(test)} pairs')
    score_metrics = getattr(matcher, 'score_metrics', True)
    index, first = item_index(test)
    outcomes, has_true_match = assign_item_outcomes(
        scores, test.labels, index, len(first), thr)
    item_masks = item_slice_masks(test, index, first, regions)
    slices = {}
    for name, mask in slice_masks(test, regions).items():
        items = item_masks[name]
        slices[name] = {
            'pairs': evaluate_pairs(scores[mask], test.labels[mask], thr,
                                    score_metrics=score_metrics),
            'items': evaluate_items(outcomes[items], has_true_match[items]),
        }
    info = {
        'name': matcher.name,
        'feature_names': list(matcher.feature_names),
        'checked_by_harness': getattr(matcher, 'checked_by_harness', True),
        'score_metrics': score_metrics,
    }
    return info, {
        'thresholds': {'auto': thr.auto,
                       'candidate_floor': thr.candidate_floor},
        'slices': slices,
    }


def evaluate(dataset: Dataset, candidate: MatcherSpec,
             baseline: Optional[MatcherSpec] = None,
             seeds: Sequence[int] = DEFAULT_SEEDS,
             ratios: Sequence[float] = DEFAULT_RATIOS) -> Dict[str, Any]:
    roles = ROLES
    specs = {
        'baseline': baseline or default_baseline(),
        'candidate': candidate,
    }
    # Build every matcher once before anything is trained, so a bad spec or
    # config fails the run immediately. Each seed builds its own fresh
    # instance below.
    for spec in specs.values():
        load_matcher(spec.spec, spec.config)

    pairs = dataset.pairs
    regions = top_countries(pairs, n=None)  # every country, largest first
    splits = make_splits(pairs, seeds, ratios)

    matchers = {role: {'spec': s.spec, 'config': s.config,
                       'config_sha256': config_hash(s.config)}
                for role, s in specs.items()}
    per_seed = {}
    for seed in seeds:
        train, val, test = splits[seed]
        logger.info('seed %s: train=%d val=%d test=%d', seed, len(train),
                    len(val), len(test))
        seed_result = {'partition_sizes': {
            'train': len(train), 'val': len(val), 'test': len(test)}}
        for role in roles:
            info, result = _run_matcher(specs[role], seed, train, val, test,
                                        regions)
            matchers[role].update(info)
            seed_result[role] = result
        per_seed[seed] = seed_result

    labels = pairs.labels
    _, first = item_index(pairs)
    return {
        'dataset': {
            'pairs': len(pairs),
            'items': len(first),
            'confirmed': int(labels.sum()),
            'rejected': int(len(labels) - labels.sum()),
            'merge_rows': int(pairs.is_merge.sum()),
            'facility_key_source': dataset.facility_key_source,
            'item_key_source': dataset.item_key_source,
        },
        'roles': list(roles),
        'seeds': list(seeds),
        'ratios': list(ratios),
        'regions': regions,
        'matchers': matchers,
        'per_seed': per_seed,
    }
