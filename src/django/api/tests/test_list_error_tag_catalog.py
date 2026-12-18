from django.db.utils import IntegrityError
from django.test import TestCase

from api.models import ListErrorTag


class ListErrorTagCatalogTest(TestCase):
    '''
    The catalog is seeded by migration 0241, so these assertions are about
    the shipped data as much as the model.
    '''

    def test_migration_seeds_the_catalog(self):
        # The twenty the pipeline emits, and `possible_duplicate`, which
        # OS Hub works out itself when a review is handed off.
        self.assertEqual(ListErrorTag.objects.count(), 21)

    def test_the_eight_must_fix_codes_are_critical(self):
        critical = set(
            ListErrorTag.objects
            .filter(is_critical=True)
            .values_list('code', flat=True)
        )
        self.assertEqual(
            critical,
            {
                'empty_row', 'missing_name', 'missing_address',
                'missing_country', 'unknown_country', 'address_po_box',
                'pii', 'too_long',
            },
        )

    def test_every_critical_tag_has_contributor_facing_wording(self):
        # A critical tag with no feedback_text would silently drop that row's
        # reason from the feedback email, which is the one thing the email
        # exists to carry.
        for tag in ListErrorTag.objects.filter(is_critical=True):
            self.assertNotEqual(tag.feedback_text.strip(), '', tag.code)

    def test_non_critical_tags_carry_no_contributor_wording(self):
        for tag in ListErrorTag.objects.filter(is_critical=False):
            self.assertEqual(tag.feedback_text, '', tag.code)

    def test_severity_matches_criticality_as_seeded(self):
        for tag in ListErrorTag.objects.all():
            expected = (
                ListErrorTag.Severity.MUST_FIX if tag.is_critical
                else ListErrorTag.Severity.INTERNAL_NOTE
            )
            self.assertEqual(tag.severity, expected, tag.code)

    def test_code_is_unique(self):
        with self.assertRaises(IntegrityError):
            ListErrorTag.objects.create(code='pii', label='Duplicate')
