import unittest
from collections import Counter

from facility_dedupe_evaluation.harness.splits import (
    OTHER,
    country_buckets,
    facility_groups,
    make_splits,
    top_countries,
)
from facility_dedupe_evaluation.tests.fixtures import make_pairs

SEEDS = [1, 2, 3]


def _facilities(part):
    ids = set()
    for p in part:
        ids.add(p.facility_id)
        if p.merged_facility_id:
            ids.add(p.merged_facility_id)
    return ids


class TestSplits(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.pairs = make_pairs(n_facilities=400, merges=15)
        cls.splits = make_splits(cls.pairs, SEEDS)

    def test_same_input_gives_identical_splits(self):
        again = make_splits(self.pairs, SEEDS)
        for seed in SEEDS:
            for a, b in zip(self.splits[seed], again[seed]):
                self.assertEqual(a.pair_ids, b.pair_ids)

    def test_seeds_give_different_splits(self):
        tests = [set(self.splits[s][2].pair_ids) for s in SEEDS]
        self.assertNotEqual(tests[0], tests[1])
        self.assertNotEqual(tests[1], tests[2])

    def test_every_pair_in_exactly_one_partition(self):
        for seed in SEEDS:
            ids = [pid for part in self.splits[seed] for pid in part.pair_ids]
            self.assertEqual(sorted(ids), sorted(self.pairs.pair_ids))

    def test_no_facility_in_two_partitions(self):
        # Includes the merged facility of merge rows: a merge links two
        # facilities, so both stay with all their other pairs.
        for seed in SEEDS:
            train, val, test = (_facilities(p) for p in self.splits[seed])
            self.assertFalse(train & val)
            self.assertFalse(train & test)
            self.assertFalse(val & test)

    def test_merge_rows_join_groups(self):
        merge = next(p for p in self.pairs if p.is_merge)
        group = next(g for g in facility_groups(self.pairs)
                     if any(self.pairs[i].pair_id == merge.pair_id
                            for i in g))
        members = {self.pairs[i].facility_id for i in group}
        self.assertIn(merge.merged_facility_id, members)

    def test_no_item_in_two_partitions(self):
        # Every candidate of an item stays together, so the item is judged
        # on all of them.
        self.assertLess(len(set(self.pairs.item_keys)), len(self.pairs))
        for seed in SEEDS:
            train, val, test = ({p.item_key for p in part}
                                for part in self.splits[seed])
            self.assertFalse(train & val)
            self.assertFalse(train & test)
            self.assertFalse(val & test)

    def test_ratios_are_close_to_target(self):
        n = len(self.pairs)
        for seed in SEEDS:
            sizes = [len(p) / n for p in self.splits[seed]]
            for size, target in zip(sizes, (0.70, 0.15, 0.15)):
                self.assertAlmostEqual(size, target, delta=0.03)

    def test_label_and_country_are_stratified(self):
        buckets = country_buckets(self.pairs, top_countries(self.pairs))
        overall = Counter(zip(self.pairs.labels.tolist(), buckets))
        index = {pid: i for i, pid in enumerate(self.pairs.pair_ids)}
        for seed in SEEDS:
            test = self.splits[seed][2]
            rows = [index[pid] for pid in test.pair_ids]
            part = Counter((int(self.pairs.labels[i]), buckets[i])
                           for i in rows)
            for stratum, count in overall.items():
                if count < 40:
                    continue  # too small to hold to a share
                self.assertAlmostEqual(part[stratum] / count, 0.15,
                                       delta=0.08, msg=str(stratum))

    def test_top_countries_and_other_bucket(self):
        top = top_countries(self.pairs, 3)
        self.assertEqual(len(top), 3)
        buckets = set(country_buckets(self.pairs, top))
        self.assertEqual(buckets, set(top) | {OTHER})

    def test_bad_ratios_fail(self):
        with self.assertRaises(ValueError):
            make_splits(self.pairs, [1], ratios=(0.5, 0.5, 0.5))


if __name__ == '__main__':
    unittest.main()
