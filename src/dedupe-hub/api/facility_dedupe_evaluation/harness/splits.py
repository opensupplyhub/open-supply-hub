"""
Seeded train/val/test splits, grouped by facility and stratified by label
and country.

Grouping: every pair of one facility lands in the same partition, so a model
is always tested on facilities it never saw. A merge row links its two
facilities, so both (and all their other pairs) form one group. Every pair
of one item also lands together, so each item is judged on all of its
candidates; an item compared with two facilities joins their groups.

Stratification: each pair has a stratum (label, country bucket), where the
bucket is one of the dataset's top countries or OTHER. Groups are dealt out
greedily to whichever partition is furthest below its target share of the
group's strata. The same pairs and seed always give the same split.
"""
from collections import Counter, defaultdict
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

from facility_dedupe_evaluation.harness.schema import PairSet

DEFAULT_RATIOS = (0.70, 0.15, 0.15)
TOP_COUNTRIES = 10
OTHER = 'OTHER'

Split = Tuple[PairSet, PairSet, PairSet]


def top_countries(pairs: PairSet,
                  n: Optional[int] = TOP_COUNTRIES) -> List[str]:
    """The n most frequent item countries (all of them when n is None),
    ties broken by code so the result never depends on input order."""
    counts = Counter(pairs.countries.tolist())
    ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    return [country for country, _ in ranked[:n]]


def country_buckets(pairs: PairSet, top: Sequence[str]) -> np.ndarray:
    top = set(top)
    return np.array([c if c in top else OTHER for c in pairs.countries],
                    dtype=object)


class _UnionFind:
    def __init__(self):
        self.parent = {}

    def find(self, x):
        self.parent.setdefault(x, x)
        root = x
        while self.parent[root] != root:
            root = self.parent[root]
        while self.parent[x] != root:
            self.parent[x], x = root, self.parent[x]
        return root

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            # Deterministic: the smaller key becomes the root.
            if rb < ra:
                ra, rb = rb, ra
            self.parent[rb] = ra


def facility_groups(pairs: PairSet) -> List[List[int]]:
    """Pair indices grouped by connected facility and item, in a
    deterministic order (sorted by the group's root key)."""
    uf = _UnionFind()
    for pair in pairs:
        if pair.facility_id is None or pair.item_key is None:
            raise ValueError(
                f'pair {pair.pair_id!r} has no facility_id or item_key; load '
                'datasets through dataset.load_dataset')
        facility = 'f:' + pair.facility_id
        uf.find(facility)
        uf.union(facility, 'i:' + pair.item_key)
        if pair.merged_facility_id:
            uf.union(facility, 'f:' + pair.merged_facility_id)
    members = defaultdict(list)
    for i, pair in enumerate(pairs):
        members[uf.find('f:' + pair.facility_id)].append(i)
    return [members[root] for root in sorted(members)]


def _assign(groups, strata, ratios, rng) -> np.ndarray:
    n_strata = int(strata.max()) + 1 if len(strata) else 0
    target = np.outer(ratios, np.bincount(strata, minlength=n_strata))
    filled = np.zeros_like(target, dtype=float)
    partition = np.empty(len(strata), dtype=int)

    order = rng.permutation(len(groups))
    # Largest groups first (stable, so ties keep the seeded order): they are
    # hardest to place, and small groups then even out the remainder.
    order = sorted(order, key=lambda g: -len(groups[g]))
    for g in order:
        idx = groups[g]
        need = np.bincount(strata[idx], minlength=n_strata)
        # Remaining room per partition for this group's strata, relative to
        # each partition's target size so 15% partitions are not starved.
        room = ((target - filled) * (need > 0)).sum(axis=1) / ratios
        p = int(np.argmax(room))
        partition[idx] = p
        filled[p] += need
    return partition


def make_splits(pairs: PairSet, seeds: Sequence[int],
                ratios: Sequence[float] = DEFAULT_RATIOS) -> Dict[int, Split]:
    ratios = np.asarray(ratios, dtype=float)
    if len(ratios) != 3 or not np.isclose(ratios.sum(), 1.0) or \
            (ratios <= 0).any():
        raise ValueError('ratios must be three positive shares summing to 1')

    buckets = country_buckets(pairs, top_countries(pairs))
    keyed = [(int(label), bucket)
             for label, bucket in zip(pairs.labels, buckets)]
    index = {k: i for i, k in enumerate(sorted(set(keyed)))}
    strata = np.array([index[k] for k in keyed], dtype=int)
    groups = facility_groups(pairs)

    splits = {}
    for seed in seeds:
        rng = np.random.default_rng(seed)
        partition = _assign(groups, strata, ratios, rng)
        splits[seed] = tuple(
            pairs.subset(np.flatnonzero(partition == p)) for p in range(3))
    return splits
