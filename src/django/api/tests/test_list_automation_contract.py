from django.test import TestCase

from api.list_automation import (
    ROW_NUMBER_OFFSET,
    SEVERITY_FROM_PIPELINE,
    row_index_for,
    row_number_for,
)
from api.models import ListErrorTag


class RowNumberingTest(TestCase):
    '''
    The pipeline's row 2 is the first data row; row_index 0 is the first data
    row. An error here shifts every tag on every list.
    '''

    def test_the_first_data_row_maps_to_row_index_zero(self):
        self.assertEqual(row_index_for(2), 0)

    def test_the_second_data_row_maps_to_row_index_one(self):
        self.assertEqual(row_index_for(3), 1)

    def test_the_mapping_round_trips(self):
        for index in range(0, 50):
            self.assertEqual(row_index_for(row_number_for(index)), index)


class SeverityTableTest(TestCase):
    def test_every_pipeline_severity_maps_to_a_catalog_choice(self):
        choices = {c for c, _ in ListErrorTag.Severity.choices}
        for spelling, mapped in SEVERITY_FROM_PIPELINE.items():
            self.assertIn(mapped, choices, spelling)

    def test_the_table_covers_what_the_pipeline_emits(self):
        self.assertEqual(
            set(SEVERITY_FROM_PIPELINE), {'must_fix', 'internal_note'}
        )

    def test_the_offset_is_two(self):
        self.assertEqual(ROW_NUMBER_OFFSET, 2)
