from io import StringIO

from django.core.management import call_command
from django.test import TestCase

from api.models import (
    FacilityList,
    FacilityListItem,
    FacilityListItemErrorTag,
    ListModerationOverride,
)


class SeedGuidedModerationDemoTest(TestCase):
    '''
    The demo command exists to be run, so these tests run it. It goes through
    the real ingest rather than writing tags directly, which is the point of
    it: a demo that took a shortcut would not show the path that ships.
    '''

    def seed(self, **kwargs):
        out = StringIO()
        call_command('seed_guided_moderation_demo', stdout=out, **kwargs)
        return out.getvalue()

    def test_it_creates_a_list_with_rows_and_tags(self):
        output = self.seed()

        facility_list = FacilityList.objects.get()
        items = FacilityListItem.objects.filter(
            source__facility_list=facility_list
        )
        self.assertEqual(items.count(), 10)
        self.assertGreater(FacilityListItemErrorTag.objects.count(), 0)
        self.assertIn(str(facility_list.pk), output)

    def test_every_tag_is_attributed_to_the_automated_checks(self):
        self.seed()

        sources = set(
            FacilityListItemErrorTag.objects.values_list('source', flat=True)
        )
        self.assertEqual(
            sources, {FacilityListItemErrorTag.Source.AUTOMATED}
        )
        # Seeding is not moderating, so the override log stays empty.
        self.assertEqual(ListModerationOverride.objects.count(), 0)

    def test_it_produces_both_sections(self):
        self.seed()

        items = list(
            FacilityListItem.objects
            .prefetch_related('error_tags__error_tag')
            .all()
        )
        flagged = [item for item in items if item.is_flagged]

        self.assertGreater(len(flagged), 0, 'nothing to remove')
        self.assertLess(len(flagged), len(items), 'nothing to approve')

    def test_a_row_the_checks_did_not_finish_is_marked(self):
        self.seed()

        self.assertEqual(
            FacilityListItem.objects.filter(
                automated_check_incomplete=True
            ).count(),
            1,
        )

    def test_the_tags_land_on_the_rows_they_describe(self):
        self.seed()

        po_box = FacilityListItemErrorTag.objects.get(
            error_tag__code='address_po_box'
        )
        self.assertIn('PO Box', po_box.facility_list_item.address)

        missing_name = FacilityListItemErrorTag.objects.get(
            error_tag__code='missing_name'
        )
        self.assertEqual(missing_name.facility_list_item.name, '')

    def test_it_can_be_run_twice(self):
        self.seed()
        self.seed(name='Second demo list')

        self.assertEqual(FacilityList.objects.count(), 2)
        # The contributor is reused rather than duplicated.
        self.assertEqual(
            FacilityListItem.objects.filter(
                source__contributor__name='Demo Contributor'
            ).count(),
            20,
        )

    def test_the_name_can_be_chosen(self):
        self.seed(name='A named demo list')

        self.assertEqual(
            FacilityList.objects.get().name, 'A named demo list'
        )
