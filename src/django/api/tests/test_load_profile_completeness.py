import csv
import os
import tempfile
from datetime import date
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase

from api.models import FacilityProfileCompleteness
from api.profile_completeness import COMPONENT_KEYS, level_for_score
from api.tests.profile_completeness_test_base import (
    COMPONENT_VALUES,
    ProfileCompletenessTestBase,
)


class LevelForScoreTest(SimpleTestCase):
    def test_levels_follow_the_cutoffs(self):
        self.assertEqual(level_for_score(0), 1)
        self.assertEqual(level_for_score(0.449), 1)
        self.assertEqual(level_for_score(0.45), 2)
        self.assertEqual(level_for_score(0.699), 2)
        self.assertEqual(level_for_score(0.70), 3)
        self.assertEqual(level_for_score(1), 3)
        self.assertIsNone(level_for_score(None))


class LoadProfileCompletenessCommandTest(ProfileCompletenessTestBase):
    def setUp(self):
        super().setUp()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def _write_csv(self, name, header, rows):
        path = os.path.join(self.tmp.name, name)
        with open(path, 'w', newline='', encoding='utf-8') as csv_file:
            writer = csv.writer(csv_file)
            writer.writerow(header)
            writer.writerows(rows)
        return path

    def _scores_file(self, rows=None):
        header = ['facility_id', 'final_data_quality_score'] + list(
            COMPONENT_KEYS
        )
        values = [COMPONENT_VALUES[key] for key in COMPONENT_KEYS]
        if rows is None:
            rows = [
                [self.facility.id, 0.627] + values,
                ['XX0000000UNKNOWN', 0.2] + values,
            ]
        return self._write_csv('scores.csv', header, rows)

    def _run(self, **options):
        out = StringIO()
        call_command('load_profile_completeness', stdout=out, **options)
        return out.getvalue()

    def test_loads_scores_and_skips_unknown_ids(self):
        output = self._run(
            scores_file=self._scores_file(),
            scorer_version='v111126',
            run_date=date(2026, 11, 12),
        )

        run = FacilityProfileCompleteness.objects.get()
        self.assertEqual(run.facility_id, self.facility.id)
        self.assertEqual(run.run_date, date(2026, 11, 12))
        self.assertEqual(run.score, 0.627)
        self.assertEqual(run.level, 2)
        self.assertEqual(run.components['recency_score'], 0.84)
        self.assertEqual(run.scorer_version, 'v111126')
        self.assertIn('1 match a production location here, 1 do not', output)
        self.assertIn('Loaded for 2026-11-12', output)
        self.assertIn('XX0000000UNKNOWN', output)

    def test_same_run_date_updates_and_new_run_date_adds(self):
        self._run(
            scores_file=self._scores_file(), run_date=date(2026, 11, 11)
        )
        self._run(
            scores_file=self._scores_file(),
            scorer_version='v2',
            run_date=date(2026, 11, 11),
        )
        run = FacilityProfileCompleteness.objects.get()
        self.assertEqual(run.scorer_version, 'v2')

        self._run(
            scores_file=self._scores_file(), run_date=date(2026, 12, 1)
        )
        self.assertEqual(FacilityProfileCompleteness.objects.count(), 2)

    def test_loads_files_larger_than_one_batch(self):
        other = self._make_facility('US2026001BBBBBB')
        values = [COMPONENT_VALUES[key] for key in COMPONENT_KEYS]
        path = self._scores_file([
            [self.facility.id, 0.5] + values,
            [other.id, 0.9] + values,
        ])
        with patch(
            'api.management.commands.load_profile_completeness.BATCH_SIZE',
            1,
        ):
            self._run(scores_file=path, run_date=date(2026, 11, 11))
        self.assertEqual(FacilityProfileCompleteness.objects.count(), 2)

    def test_dry_run_changes_nothing(self):
        output = self._run(scores_file=self._scores_file(), dry_run=True)
        self.assertEqual(FacilityProfileCompleteness.objects.count(), 0)
        self.assertIn('Nothing was changed', output)

    def test_requires_the_scores_file(self):
        with self.assertRaises(CommandError):
            self._run()

    def test_rejects_missing_columns(self):
        path = self._write_csv(
            'bad.csv', ['facility_id', 'final_data_quality_score'], []
        )
        with self.assertRaisesMessage(CommandError, 'missing the column'):
            self._run(scores_file=path)

    def test_rejects_out_of_range_score(self):
        values = [COMPONENT_VALUES[key] for key in COMPONENT_KEYS]
        path = self._scores_file([[self.facility.id, 1.4] + values])
        with self.assertRaisesMessage(CommandError, 'outside 0 to 1'):
            self._run(scores_file=path)
        self.assertEqual(FacilityProfileCompleteness.objects.count(), 0)
