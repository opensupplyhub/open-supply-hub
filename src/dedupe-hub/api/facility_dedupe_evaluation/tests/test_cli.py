import contextlib
import io
import json
import os
import tempfile
import unittest
from datetime import datetime, timezone
from unittest import mock

from facility_dedupe_evaluation.harness import cli
from facility_dedupe_evaluation.tests.fixtures import (
    make_pairs,
    write_pairs_geo_csv,
)

_GAZETTEER = ('facility_dedupe_evaluation.matchers.gazetteer.'
              'matcher:GazetteerMatcher')


class TestCli(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dataset = os.path.join(self.tmp.name, 'pairs.csv')
        write_pairs_geo_csv(self.dataset,
                            make_pairs(n_facilities=150, merges=0))
        self.out = os.path.join(self.tmp.name, 'out')

    def tearDown(self):
        self.tmp.cleanup()

    def test_end_to_end_with_the_gazetteer_as_candidate(self):
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = cli.main([
                '--dataset', self.dataset, '--adapter', 'pairs_geo',
                '--matcher', _GAZETTEER,
                '--matcher-config', cli.BASELINE_CONFIG_PATH,
                '--seeds', '1', '2', '3', '--out', self.out])
        self.assertEqual(code, 0)
        self.assertIn('report.md', stdout.getvalue())
        with open(os.path.join(self.out, 'report.json')) as f:
            report = json.load(f)
        for seed in ('1', '2', '3'):
            per_seed = report['per_seed'][seed]
            for role in ('baseline', 'candidate'):
                slices = per_seed[role]['slices']
                self.assertIn('overall', slices)
                self.assertIn('merge_rows', slices)
                self.assertTrue(any(k.startswith('region:') for k in slices))
                self.assertEqual(slices['merge_rows']['pairs']['n'], 0)
                self.assertEqual(slices['merge_rows']['items']['n'], 0)
        self.assertTrue(report['dataset']['facility_key_source']
                        .startswith('derived'))
        self.assertTrue(report['dataset']['item_key_source']
                        .startswith('derived'))
        with open(os.path.join(self.out, 'report.md')) as f:
            md = f.read()
        self.assertIn('| baseline | gazetteer |', md)

    def test_refuses_output_inside_the_repository(self):
        inside = os.path.join(cli._SOURCE_ROOT, 'tmp-report')
        with self.assertRaises(SystemExit):
            cli.check_out_dir(inside)
        self.assertFalse(os.path.exists(inside))

    def _fake_repo(self):
        """A throwaway repo with the source root inside it, so the default
        report directory lands in the temp dir, not next to the real repo."""
        repo = os.path.join(self.tmp.name, 'workspace', 'repo')
        os.makedirs(os.path.join(repo, '.git'))
        source = os.path.join(repo, 'src', 'dedupe-hub', 'api')
        os.makedirs(source)
        return repo, os.path.realpath(source)

    def test_default_out_dir_is_next_to_the_repository(self):
        repo, source = self._fake_repo()
        when = datetime(2026, 12, 4, 18, 30, 5, tzinfo=timezone.utc)
        with mock.patch.object(cli, '_SOURCE_ROOT', source):
            out = cli.default_out_dir(when)
            self.assertEqual(out, os.path.join(
                os.path.dirname(os.path.realpath(repo)),
                cli.REPORTS_DIR_NAME, '20261204T183005Z'))
            self.assertEqual(cli.check_out_dir(out), out)

    def test_default_without_a_visible_repository(self):
        # Inside the api-app container only the source root is mounted.
        source = os.path.join(self.tmp.name, 'usr', 'local', 'src')
        os.makedirs(source)
        with mock.patch.object(cli, '_SOURCE_ROOT', source), \
                mock.patch.object(cli, '_git_root', return_value=None):
            out = cli.default_out_dir()
        self.assertEqual(os.path.dirname(out),
                         os.path.join(os.path.dirname(source),
                                      cli.REPORTS_DIR_NAME))

    def test_main_writes_to_the_default_when_out_is_omitted(self):
        repo, source = self._fake_repo()
        with mock.patch.object(cli, '_SOURCE_ROOT', source), \
                contextlib.redirect_stdout(io.StringIO()) as stdout:
            cli.main(['--dataset', self.dataset, '--adapter', 'pairs_geo',
                      '--matcher', _GAZETTEER,
                      '--matcher-config', cli.BASELINE_CONFIG_PATH,
                      '--seeds', '1'])
        reports = os.path.join(os.path.dirname(os.path.realpath(repo)),
                               cli.REPORTS_DIR_NAME)
        (run,) = os.listdir(reports)
        self.assertTrue(os.path.isfile(os.path.join(reports, run,
                                                    'report.md')))
        self.assertIn(os.path.join(reports, run), stdout.getvalue())

    def test_accepts_output_outside(self):
        self.assertEqual(cli.check_out_dir(self.out),
                         os.path.realpath(self.out))


if __name__ == '__main__':
    unittest.main()
