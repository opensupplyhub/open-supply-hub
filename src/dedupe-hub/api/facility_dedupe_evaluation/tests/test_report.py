import json
import tempfile
import unittest

from facility_dedupe_evaluation.harness.report import (
    ITEM_METRIC_TEXT,
    PAIR_REPORT_METRICS,
    PAIR_METRIC_TEXT,
    mean_spread,
    render_html,
    render_markdown,
    slice_label,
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

    def test_writes_four_files(self):
        self.assertEqual(sorted(self.paths),
                         ['config.json', 'report.html', 'report.json',
                          'report.md'])

    def test_json_keeps_every_metric(self):
        report = json.loads(self.text['report.json'])
        overall = report['summary']['candidate']['overall']
        self.assertIn('mcc', overall['pairs']['metrics'])
        self.assertIn('auto_precision', overall['items']['metrics'])

    def test_html_is_a_standalone_page_with_the_same_numbers(self):
        page = self.text['report.html']
        self.assertTrue(page.startswith('<!DOCTYPE html>'))
        self.assertTrue(page.rstrip().endswith('</html>'))
        self.assertNotIn('<script', page)
        self.assertNotIn('http', page)  # nothing loaded from elsewhere
        for seed in (1, 2, 3):
            self.assertIn(f'<th>seed {seed}</th>', page)

    def test_html_escapes_text(self):
        results = dict(self.results)
        results['matchers'] = {
            role: dict(m, name='<b>&') for role, m in
            self.results['matchers'].items()}
        page = render_html(results, 'now')
        self.assertIn('&lt;b&gt;&amp;', page)
        self.assertNotIn('<b>&', page)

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
        # One row per matcher, one column per measure, in both sections.
        for header in (
                [PAIR_METRIC_TEXT[m][0] for m in PAIR_REPORT_METRICS],
                [label for label, _ in ITEM_METRIC_TEXT.values()]):
            columns = ' | '.join(header)
            self.assertIn(f'| matcher | {columns} |', md)
            self.assertIn(f'| matcher | seed | {columns} |', md)
        for role in ('baseline', 'candidate'):
            self.assertIn(f'\n| {role} | ', md)
            self.assertIn(f'\n| {role} | 1 | ', md)

    def test_json_has_summary_and_string_seed_keys(self):
        report = json.loads(self.text['report.json'])
        self.assertEqual(sorted(report['per_seed']), ['1', '2', '3'])
        overall = report['summary']['candidate']['overall']
        self.assertEqual(
            overall['pairs']['metrics']['auto_precision']['n'], 3)
        self.assertIn('automated_mistake', overall['pairs']['grades'])
        self.assertIn('multiple_above_threshold',
                      overall['items']['outcomes'])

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
        labels = {slice_label(name) for name in slices}
        self.assertEqual(len(labels), len(slices))  # no two share a title
        for label in labels:
            self.assertIn(f'### {label}\n', md)


if __name__ == '__main__':
    unittest.main()
