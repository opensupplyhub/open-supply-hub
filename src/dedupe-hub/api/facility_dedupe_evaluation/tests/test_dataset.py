import os
import tempfile
import unittest
from dataclasses import replace

from facility_dedupe_evaluation.adapters import ADAPTERS
from facility_dedupe_evaluation.harness.dataset import (
    ITEM_KEY_DERIVED,
    KEY_DERIVED,
    KEY_PROVIDED,
    derived_facility_key,
    derived_item_key,
    load_dataset,
    resolve_facility_keys,
    resolve_item_keys,
)
from facility_dedupe_evaluation.harness.schema import (
    SchemaError,
)
from facility_dedupe_evaluation.tests.fixtures import (
    make_pairs,
    write_pairs_geo_csv,
)


class TestPairsGeoAdapter(unittest.TestCase):

    def setUp(self):
        self.pairs = make_pairs(n_facilities=20, merges=0)
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, 'pairs_geo.csv')
        write_pairs_geo_csv(self.path, self.pairs)

    def tearDown(self):
        self.tmp.cleanup()

    def test_maps_columns_to_the_canonical_schema(self):
        read = list(ADAPTERS['pairs_geo'](self.path))
        self.assertEqual(len(read), len(self.pairs))
        source, pair = self.pairs[0], read[0]
        self.assertEqual(pair.pair_id, source.pair_id)
        self.assertEqual(pair.label, source.label)
        self.assertEqual(pair.item_name, source.item_name)  # raw, not clean
        self.assertEqual(pair.fac_address, source.fac_address)
        self.assertFalse(pair.is_merge)
        self.assertIsNone(pair.facility_id)

    def test_load_derives_facility_keys(self):
        dataset = load_dataset(self.path, ADAPTERS['pairs_geo'])
        self.assertEqual(dataset.facility_key_source, KEY_DERIVED)
        # Pairs of the same source facility get the same derived key.
        by_source = {}
        for source, pair in zip(self.pairs, dataset.pairs):
            by_source.setdefault(source.facility_id, set()).add(
                pair.facility_id)
        self.assertTrue(all(len(keys) == 1 for keys in by_source.values()))
        self.assertEqual(len(by_source), len(
            {p.facility_id for p in dataset.pairs}))

    def test_unknown_status_fails(self):
        with open(self.path, encoding='utf-8') as f:
            text = f.read().replace('REJECTED', 'PENDING', 1)
        with open(self.path, 'w', encoding='utf-8') as f:
            f.write(text)
        with self.assertRaises(SchemaError):
            load_dataset(self.path, ADAPTERS['pairs_geo'])


class TestFacilityKeyRules(unittest.TestCase):

    def setUp(self):
        self.pairs = list(make_pairs(n_facilities=10, merges=2))
        self.plain = [p for p in self.pairs if not p.is_merge]

    def test_rule_1_provided_ids_are_used(self):
        resolved, source = resolve_facility_keys(self.pairs)
        self.assertEqual(source, KEY_PROVIDED)
        self.assertEqual([p.facility_id for p in resolved],
                         [p.facility_id for p in self.pairs])

    def test_rule_2_partial_ids_fail(self):
        mixed = [replace(p, facility_id=None) if i % 2 else p
                 for i, p in enumerate(self.plain)]
        with self.assertRaisesRegex(SchemaError, 'Either every pair'):
            resolve_facility_keys(mixed)

    def test_rule_3_merge_rows_without_ids_fail(self):
        no_ids = [replace(p, facility_id=None) for p in self.pairs]
        with self.assertRaisesRegex(SchemaError, 'merge rows'):
            resolve_facility_keys(no_ids)

    def test_rule_4_derived_key_ignores_case_and_spacing(self):
        no_ids = [replace(p, facility_id=None) for p in self.plain]
        resolved, source = resolve_facility_keys(no_ids)
        self.assertEqual(source, KEY_DERIVED)
        p = no_ids[0]
        shouty = replace(p, fac_name='  ' + p.fac_name.upper() + ' ',
                         fac_address=p.fac_address.replace(' ', '  '))
        self.assertEqual(derived_facility_key(p),
                         derived_facility_key(shouty))
        self.assertEqual(resolved[0].facility_id, derived_facility_key(p))


class TestItemKeyRules(unittest.TestCase):

    def setUp(self):
        self.pairs = [replace(p, item_key=None)
                      for p in make_pairs(n_facilities=10, merges=2)]

    def test_rule_1_provided_ids_are_used(self):
        with_ids = [replace(p, facility_list_item_id=f'I{i}')
                    for i, p in enumerate(self.pairs)]
        resolved, source = resolve_item_keys(with_ids)
        self.assertEqual(source, KEY_PROVIDED)
        self.assertEqual([p.item_key for p in resolved],
                         [f'I{i}' for i in range(len(with_ids))])

    def test_rule_2_partial_ids_fail(self):
        mixed = [replace(p, facility_list_item_id='I1') if i % 2 else p
                 for i, p in enumerate(self.pairs)]
        with self.assertRaisesRegex(SchemaError, 'Either every pair'):
            resolve_item_keys(mixed)

    def test_rule_3_derived_key_ignores_case_and_spacing(self):
        resolved, source = resolve_item_keys(self.pairs)
        self.assertEqual(source, ITEM_KEY_DERIVED)
        p = self.pairs[0]
        shouty = replace(p, item_name=' ' + p.item_name.upper(),
                         item_address=p.item_address.replace(' ', '  '),
                         fac_name='another facility')
        self.assertEqual(derived_item_key(p), derived_item_key(shouty))
        self.assertEqual(resolved[0].item_key, derived_item_key(p))

    def test_loader_sets_item_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'pairs_geo.csv')
            write_pairs_geo_csv(path, make_pairs(n_facilities=20, merges=0))
            dataset = load_dataset(path, ADAPTERS['pairs_geo'])
        self.assertEqual(dataset.item_key_source, ITEM_KEY_DERIVED)
        self.assertTrue(all(dataset.pairs.item_keys))


if __name__ == '__main__':
    unittest.main()
