from django.db.models import ProtectedError
from django.db.utils import IntegrityError
from django.test import TestCase

from api.models import (
    Contributor,
    FacilityList,
    FacilityListItem,
    FacilityListItemErrorTag,
    ListErrorTag,
    ListModerationOverride,
    Source,
    User,
)


class ListErrorTagModelTestBase(TestCase):
    def setUp(self):
        self.user = User.objects.create(email='moderator@example.com')
        self.contributor = Contributor.objects.create(
            admin=self.user,
            name='Test Contributor',
            contrib_type=Contributor.OTHER_CONTRIB_TYPE,
        )
        self.facility_list = FacilityList.objects.create(
            header='country,name,address',
            file_name='list.csv',
            name='Test List',
        )
        self.source = Source.objects.create(
            facility_list=self.facility_list,
            source_type=Source.LIST,
            is_active=True,
            is_public=True,
            contributor=self.contributor,
        )
        self.item = FacilityListItem.objects.create(
            name='Test Facility',
            address='1 Test Street',
            country_code='BD',
            sector=['Apparel'],
            row_index=1,
            status=FacilityListItem.PARSED,
            source=self.source,
            raw_data='BD,Test Facility,1 Test Street',
        )
        self.po_box = ListErrorTag.objects.get(code='address_po_box')
        self.spelling = ListErrorTag.objects.get(code='spelling_uncertain')

    def tag(self, item, error_tag, field='', **kwargs):
        return FacilityListItemErrorTag.objects.create(
            facility_list_item=item,
            error_tag=error_tag,
            field=field,
            **kwargs,
        )


class FacilityListItemSectionTest(ListErrorTagModelTestBase):
    def test_a_row_with_no_tags_is_to_approve(self):
        self.assertFalse(self.item.is_flagged)
        self.assertEqual(
            self.item.moderation_section,
            FacilityListItem.SECTION_TO_APPROVE,
        )

    def test_a_critical_tag_moves_the_row_to_remove(self):
        self.tag(self.item, self.po_box, field='address')

        self.assertTrue(self.item.is_flagged)
        self.assertEqual(
            self.item.moderation_section,
            FacilityListItem.SECTION_TO_REMOVE,
        )

    def test_a_non_critical_tag_leaves_the_row_to_approve(self):
        self.tag(self.item, self.spelling, field='name')

        self.assertFalse(self.item.is_flagged)
        self.assertEqual(
            self.item.moderation_section,
            FacilityListItem.SECTION_TO_APPROVE,
        )

    def test_deleting_the_last_critical_tag_moves_the_row_back(self):
        applied = self.tag(self.item, self.po_box, field='address')
        self.tag(self.item, self.spelling, field='name')
        self.assertTrue(self.item.is_flagged)

        applied.delete()
        self.item.refresh_from_db()

        self.assertFalse(self.item.is_flagged)
        self.assertEqual(
            self.item.moderation_section,
            FacilityListItem.SECTION_TO_APPROVE,
        )

    def test_a_row_stays_flagged_while_any_critical_tag_remains(self):
        first = self.tag(self.item, self.po_box, field='address')
        self.tag(
            self.item,
            ListErrorTag.objects.get(code='pii'),
            field='name',
        )

        first.delete()
        self.item.refresh_from_db()

        self.assertTrue(self.item.is_flagged)

    def test_critical_error_tags_excludes_non_critical_ones(self):
        self.tag(self.item, self.po_box, field='address')
        self.tag(self.item, self.spelling, field='name')

        codes = [
            applied.error_tag.code
            for applied in self.item.critical_error_tags
        ]

        self.assertEqual(codes, ['address_po_box'])

    def test_section_is_derived_without_a_query_when_tags_are_prefetched(self):
        self.tag(self.item, self.po_box, field='address')
        item = (
            FacilityListItem.objects
            .prefetch_related('error_tags__error_tag')
            .get(pk=self.item.pk)
        )

        with self.assertNumQueries(0):
            self.assertTrue(item.is_flagged)


class FacilityListItemErrorTagConstraintTest(ListErrorTagModelTestBase):
    def test_the_same_tag_cannot_be_applied_twice_to_the_same_field(self):
        self.tag(self.item, self.po_box, field='address')

        with self.assertRaises(IntegrityError):
            self.tag(self.item, self.po_box, field='address')

    def test_the_same_tag_may_apply_to_two_different_fields(self):
        pii = ListErrorTag.objects.get(code='pii')
        self.tag(self.item, pii, field='name')
        self.tag(self.item, pii, field='address')

        self.assertEqual(self.item.error_tags.count(), 2)

    def test_row_level_tags_collapse_on_the_empty_field(self):
        # Two row-level tags of the same code must collide. This is the case
        # a nullable `field` would silently allow through, since NULL != NULL.
        self.tag(self.item, self.po_box)

        with self.assertRaises(IntegrityError):
            self.tag(self.item, self.po_box)

    def test_deleting_the_item_deletes_its_tags(self):
        self.tag(self.item, self.po_box, field='address')
        item_id = self.item.id

        self.item.delete()

        self.assertFalse(
            FacilityListItemErrorTag.objects
            .filter(facility_list_item_id=item_id)
            .exists()
        )

    def test_a_catalog_entry_in_use_cannot_be_deleted(self):
        self.tag(self.item, self.po_box, field='address')

        with self.assertRaises(ProtectedError):
            self.po_box.delete()


class ListModerationOverrideTest(ListErrorTagModelTestBase):
    def override(self, action, tag, **kwargs):
        return ListModerationOverride.objects.create(
            facility_list_item=self.item,
            error_tag=tag,
            error_tag_code=tag.code,
            was_critical=tag.is_critical,
            action=action,
            moderator=self.user,
            **kwargs,
        )

    def test_an_override_records_the_code_and_criticality_at_the_time(self):
        record = self.override(
            ListModerationOverride.Action.DELETED, self.po_box
        )

        self.assertEqual(record.error_tag_code, 'address_po_box')
        self.assertTrue(record.was_critical)
        self.assertEqual(record.moderator, self.user)

    def test_the_code_survives_the_catalog_entry_being_deleted(self):
        record = self.override(
            ListModerationOverride.Action.DELETED, self.spelling
        )
        self.spelling.delete()
        record.refresh_from_db()

        self.assertIsNone(record.error_tag)
        self.assertEqual(record.error_tag_code, 'spelling_uncertain')
        self.assertFalse(record.was_critical)

    def test_the_record_survives_the_moderator_account_being_deleted(self):
        record = self.override(
            ListModerationOverride.Action.ADDED, self.po_box
        )
        # Contributor.admin PROTECTs the user, so drop it first - the point
        # of the assertion is the override's SET_NULL, not Contributor's.
        self.contributor.delete()
        self.user.delete()
        record.refresh_from_db()

        self.assertIsNone(record.moderator)
        self.assertEqual(record.error_tag_code, 'address_po_box')

    def test_overrides_are_ordered_oldest_first(self):
        first = self.override(
            ListModerationOverride.Action.DELETED, self.po_box
        )
        second = self.override(
            ListModerationOverride.Action.ADDED, self.spelling
        )

        self.assertEqual(
            list(ListModerationOverride.objects.all()), [first, second]
        )

    def test_both_directions_of_override_are_representable(self):
        self.override(ListModerationOverride.Action.DELETED, self.po_box)
        self.override(ListModerationOverride.Action.ADDED, self.spelling)

        self.assertEqual(
            ListModerationOverride.objects
            .filter(action=ListModerationOverride.Action.DELETED)
            .count(),
            1,
        )
        self.assertEqual(
            ListModerationOverride.objects
            .filter(action=ListModerationOverride.Action.ADDED)
            .count(),
            1,
        )
