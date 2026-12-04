import os
import tempfile
import unittest
from dataclasses import replace

from facility_dedupe_evaluation.adapters import ADAPTERS
from facility_dedupe_evaluation.harness.dataset import (
    CONFIDENCE_ABSENT,
    CONFIDENCE_PROVIDED,
    KEY_DERIVED,
    KEY_PROVIDED,
    derived_facility_key,
    legacy_confidence_source,
    load_dataset,
    resolve_facility_keys,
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
        self.assertAlmostEqual(pair.legacy_confidence,
                               source.legacy_confidence)
        self.assertEqual(pair.item_name, source.item_name)  # raw, not clean
        self.assertEqual(pair.fac_address, source.fac_address)
        self.assertFalse(pair.is_merge)
        self.assertIsNone(pair.facility_id)

    def test_load_derives_facility_keys(self):
        dataset = load_dataset(self.path, ADAPTERS['pairs_geo'])
        self.assertEqual(dataset.facility_key_source, KEY_DERIVED)
        self.assertEqual(dataset.legacy_confidence_source,
                         CONFIDENCE_PROVIDED)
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


class TestLegacyConfidenceRules(unittest.TestCase):

    def setUp(self):
        self.pairs = list(make_pairs(n_facilities=10, merges=2))
        self.plain = [p for p in self.pairs if not p.is_merge]

    def test_rule_1_every_non_merge_pair_has_one(self):
        # Merge rows never have one, and do not count against the rule.
        self.assertTrue(any(p.is_merge for p in self.pairs))
        self.assertEqual(legacy_confidence_source(self.pairs),
                         CONFIDENCE_PROVIDED)

    def test_rule_2_partial_confidence_fails(self):
        mixed = [replace(p, legacy_confidence=None)
                 if i % 2 and not p.is_merge else p
                 for i, p in enumerate(self.pairs)]
        with self.assertRaisesRegex(SchemaError, 'non-merge pairs have'):
            legacy_confidence_source(mixed)

    def test_rule_2_one_missing_is_enough_to_fail(self):
        one_missing = [replace(self.plain[0], legacy_confidence=None)] + \
            self.pairs[1:]
        with self.assertRaises(SchemaError):
            legacy_confidence_source(one_missing)

    def test_rule_3_no_confidence_is_absent(self):
        none = [replace(p, legacy_confidence=None) for p in self.pairs]
        # Legacy is optional, so a dataset without it is normal: no warning.
        with self.assertNoLogs(level='WARNING'):
            self.assertEqual(legacy_confidence_source(none),
                             CONFIDENCE_ABSENT)

    def test_load_fails_on_a_partially_empty_confidence_column(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'pairs_geo.csv')
            mixed = [replace(p, legacy_confidence=None) if i % 2 else p
                     for i, p in enumerate(self.plain)]
            write_pairs_geo_csv(path, mixed)
            with self.assertRaisesRegex(SchemaError, 'legacy_confidence'):
                load_dataset(path, ADAPTERS['pairs_geo'])


if __name__ == '__main__':
    unittest.main()
