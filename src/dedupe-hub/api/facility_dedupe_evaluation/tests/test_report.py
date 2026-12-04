import json
import tempfile
import unittest

from facility_dedupe_evaluation.harness.report import (
    mean_spread,
    render_markdown,
    summarize,
    write_report,
)
from facility_dedupe_evaluation.harness.runner import (
    MatcherSpec,
    evaluate,
)
from facility_dedupe_evaluation.tests.fixtures import (
    FIXTURE_MARKER,
    make_dataset,
)

_RECORDING = ('facility_dedupe_evaluation.tests.test_runner:'
              'RecordingMatcher')


class TestMeanSpread(unittest.TestCase):

    def test_sample_std(self):
        ms = mean_spread([1.0, 2.0, 3.0])
        self.assertAlmostEqual(ms['mean'], 2.0)
        self.assertAlmostEqual(ms['std'], 1.0)
        self.assertEqual(ms['n'], 3)

    def test_missing_values_are_left_out(self):
        self.assertEqual(mean_spread([None, 0.5]),
                         {'mean': 0.5, 'std': None, 'n': 1})
        self.assertEqual(mean_spread([None]),
                         {'mean': None, 'std': None, 'n': 0})


class TestReport(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        dataset = make_dataset(n_facilities=120, merges=6)
        cls.results = evaluate(dataset, MatcherSpec(_RECORDING),
                               baseline=MatcherSpec(_RECORDING),
                               seeds=[1, 2, 3])
        cls.tmp = tempfile.TemporaryDirectory()
        cls.paths = write_report(cls.results, cls.tmp.name)
        cls.text = {}
        for name, path in cls.paths.items():
            with open(path, encoding='utf-8') as f:
                cls.text[name] = f.read()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_writes_three_files(self):
        self.assertEqual(sorted(self.paths),
                         ['config.json', 'report.json', 'report.md'])

    def test_no_pair_text_or_ids_reach_any_file(self):
        for name, text in self.text.items():
            self.assertNotIn(FIXTURE_MARKER, text, name)
            self.assertNotIn('FAC0', text, name)   # facility ids
            self.assertNotIn('P0000', text, name)  # pair ids

    def test_markdown_shows_each_seed_and_mean_spread(self):
        md = self.text['report.md']
        for seed in (1, 2, 3):
            self.assertIn(f'seed {seed}', md)
        self.assertIn('±', md)
        for role in ('legacy', 'baseline', 'candidate'):
            self.assertIn(f'| {role} | auto_precision |', md)
            self.assertIn(f'| {role} | duplicate |', md)

    def test_json_has_summary_and_string_seed_keys(self):
        report = json.loads(self.text['report.json'])
        self.assertEqual(sorted(report['per_seed']), ['1', '2', '3'])
        overall = report['summary']['candidate']['overall']
        self.assertEqual(overall['metrics']['auto_precision']['n'], 3)
        self.assertIn('duplicate', overall['outcomes'])

    def test_without_legacy_confidence_the_report_says_so(self):
        results = evaluate(make_dataset(legacy_confidence=False,
                                        n_facilities=40, merges=4),
                           MatcherSpec(_RECORDING),
                           baseline=MatcherSpec(_RECORDING), seeds=[1, 2])
        md = render_markdown(results, 'now')
        self.assertIn('Legacy confidence: absent; legacy and the legacy '
                      'band slice were skipped', md)
        self.assertNotIn('| legacy |', md)
        self.assertNotIn('### legacy_band_0.5_0.9', md)
        self.assertNotIn('legacy', summarize(results))

    def test_config_records_what_reproduces_the_run(self):
        config = json.loads(self.text['config.json'])
        self.assertEqual(config['seeds'], [1, 2, 3])
        self.assertEqual(len(config['matchers']['candidate']
                             ['config_sha256']), 64)
        self.assertEqual(sorted(config['thresholds']), ['1', '2', '3'])

    def test_report_json_has_no_timestamp(self):
        self.assertNotIn('generated_at', self.text['report.json'])
        self.assertIn('generated_at', self.text['config.json'])

    def test_every_slice_has_a_section(self):
        md = render_markdown(self.results, 'now')
        slices = summarize(self.results)['candidate']
        for name in slices:
            self.assertIn(f'### {name}\n', md)


if __name__ == '__main__':
    unittest.main()
