from django.test import TestCase
from waffle.testutils import override_switch

from api.list_automation.feature import SWITCH as GUIDED_MODERATION_SWITCH
from api.list_automation.moderation import (
    ModerationError,
    add_tag,
    moderation_queryset,
    remove_tag,
    split_sections,
)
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


class GuidedModerationTestBase(TestCase):
    def setUp(self):
        # Guided moderation ships behind a switch and every endpoint under
        # it answers 404 while that switch is off. These tests are about
        # what the feature does once it is on; that it is unreachable while
        # it is off is `test_guided_moderation_switch`, which turns this
        # off again deliberately.
        switch = override_switch(GUIDED_MODERATION_SWITCH, active=True)
        switch.enable()
        self.addCleanup(switch.disable)

        self.user = User.objects.create(email='contributor@example.com')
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
        self.moderator = User.objects.create(email='moderator@example.com')
        self.po_box = ListErrorTag.objects.get(code='address_po_box')
        self.missing_name = ListErrorTag.objects.get(code='missing_name')
        self.spelling = ListErrorTag.objects.get(code='spelling_uncertain')

    def item(self, row_index, name='Test Facility', **kwargs):
        return FacilityListItem.objects.create(
            name=name,
            address=kwargs.pop('address', '1 Test Street'),
            country_code='BD',
            sector=['Apparel'],
            row_index=row_index,
            status=FacilityListItem.PARSED,
            source=self.source,
            raw_data='BD,{},1 Test Street'.format(name),
            **kwargs,
        )

    def tag(self, item, error_tag, field='', **kwargs):
        return FacilityListItemErrorTag.objects.create(
            facility_list_item=item,
            error_tag=error_tag,
            field=field,
            **kwargs,
        )


class SplitSectionsTest(GuidedModerationTestBase):
    def test_a_row_left_with_a_note_is_to_remove(self):
        # A moderator accepts a row by deleting its tags. One still
        # carrying a note has not been accepted, so approving removes it.
        clean = self.item(0)
        note_only = self.item(1)
        self.tag(note_only, self.spelling, field='name')

        to_remove, to_approve = split_sections(
            moderation_queryset(self.source)
        )

        self.assertEqual([i.pk for i in to_remove], [note_only.pk])
        self.assertEqual([i.pk for i in to_approve], [clean.pk])

    def test_on_a_releasing_list_a_note_row_is_read_apart(self):
        note_only = self.item(0)
        self.tag(note_only, self.spelling, field='name')

        to_remove, to_approve = split_sections(
            moderation_queryset(self.source), releasing=True
        )

        self.assertEqual(to_remove, [])
        self.assertEqual([i.pk for i in to_approve], [note_only.pk])

    def test_rows_with_a_critical_tag_are_to_remove(self):
        flagged = self.item(0)
        self.item(1)
        self.tag(flagged, self.po_box, field='address')

        to_remove, to_approve = split_sections(
            moderation_queryset(self.source)
        )

        self.assertEqual([i.pk for i in to_remove], [flagged.pk])
        self.assertEqual(len(to_approve), 1)

    def test_the_queryset_is_ordered_by_row(self):
        second = self.item(1)
        first = self.item(0)

        self.assertEqual(
            [i.pk for i in moderation_queryset(self.source)],
            [first.pk, second.pk],
        )

    def test_rows_of_another_list_are_not_included(self):
        other_list = FacilityList.objects.create(
            header='country,name,address',
            file_name='other.csv',
            name='Other List',
        )
        other_source = Source.objects.create(
            facility_list=other_list,
            source_type=Source.LIST,
            contributor=self.contributor,
        )
        FacilityListItem.objects.create(
            name='Elsewhere',
            address='2 Other Street',
            country_code='BD',
            sector=['Apparel'],
            row_index=0,
            status=FacilityListItem.PARSED,
            source=other_source,
            raw_data='BD,Elsewhere,2 Other Street',
        )
        mine = self.item(0)

        self.assertEqual(
            [i.pk for i in moderation_queryset(self.source)], [mine.pk]
        )


class AddTagTest(GuidedModerationTestBase):
    def test_adding_a_critical_tag_moves_the_row_to_remove(self):
        item = self.item(0)

        result = add_tag(
            self.source, [item.pk], 'address_po_box', self.moderator,
            field='address',
        )

        self.assertEqual(result.changed, [item.pk])
        self.assertEqual(result.unchanged, [])
        item.refresh_from_db()
        self.assertTrue(item.is_flagged)

    def test_adding_records_one_override(self):
        item = self.item(0)

        add_tag(self.source, [item.pk], 'address_po_box', self.moderator)

        override = ListModerationOverride.objects.get()
        self.assertEqual(override.facility_list_item_id, item.pk)
        self.assertEqual(override.error_tag_code, 'address_po_box')
        self.assertEqual(override.action, ListModerationOverride.Action.ADDED)
        self.assertTrue(override.was_critical)
        self.assertEqual(override.moderator_id, self.moderator.pk)

    def test_the_tag_is_attributed_to_the_moderator(self):
        item = self.item(0)

        add_tag(self.source, [item.pk], 'address_po_box', self.moderator)

        applied = FacilityListItemErrorTag.objects.get()
        self.assertEqual(
            applied.source, FacilityListItemErrorTag.Source.MODERATOR
        )
        self.assertEqual(applied.created_by_id, self.moderator.pk)

    def test_adding_a_tag_the_row_already_has_records_nothing(self):
        item = self.item(0)
        self.tag(item, self.po_box, field='address')

        result = add_tag(
            self.source, [item.pk], 'address_po_box', self.moderator,
            field='address',
        )

        self.assertEqual(result.changed, [])
        self.assertEqual(result.unchanged, [item.pk])
        self.assertEqual(ListModerationOverride.objects.count(), 0)
        self.assertEqual(FacilityListItemErrorTag.objects.count(), 1)

    def test_the_same_code_on_a_different_field_is_a_new_tag(self):
        item = self.item(0)
        self.tag(item, self.po_box, field='address')

        result = add_tag(
            self.source, [item.pk], 'address_po_box', self.moderator,
            field='address_line_2',
        )

        self.assertEqual(result.changed, [item.pk])
        self.assertEqual(FacilityListItemErrorTag.objects.count(), 2)

    def test_several_rows_at_once(self):
        first, second = self.item(0), self.item(1)

        result = add_tag(
            self.source, [first.pk, second.pk], 'missing_name',
            self.moderator,
        )

        self.assertCountEqual(result.changed, [first.pk, second.pk])
        self.assertEqual(ListModerationOverride.objects.count(), 2)

    def test_a_mixed_batch_reports_both_outcomes(self):
        already, fresh = self.item(0), self.item(1)
        self.tag(already, self.po_box)

        result = add_tag(
            self.source, [already.pk, fresh.pk], 'address_po_box',
            self.moderator,
        )

        self.assertEqual(result.changed, [fresh.pk])
        self.assertEqual(result.unchanged, [already.pk])

    def test_a_non_critical_tag_leaves_the_row_in_to_approve(self):
        item = self.item(0)

        add_tag(self.source, [item.pk], 'spelling_uncertain', self.moderator)

        item.refresh_from_db()
        self.assertFalse(item.is_flagged)
        self.assertFalse(ListModerationOverride.objects.get().was_critical)

    def test_an_unknown_code_is_refused(self):
        item = self.item(0)

        with self.assertRaises(ModerationError):
            add_tag(self.source, [item.pk], 'not_a_code', self.moderator)

        self.assertEqual(FacilityListItemErrorTag.objects.count(), 0)

    def test_a_retired_code_is_refused(self):
        item = self.item(0)
        ListErrorTag.objects.filter(code='address_po_box').update(
            is_active=False
        )

        with self.assertRaises(ModerationError):
            add_tag(self.source, [item.pk], 'address_po_box', self.moderator)

    def test_a_decided_list_can_no_longer_be_tagged(self):
        # Its rows have been removed or handed on to matching, so a tag
        # added now moves a row between sections that no longer mean
        # anything, and writes an override recorded as a judgement made
        # while the list was being moderated.
        item = self.item(0)
        self.facility_list.status = FacilityList.APPROVED
        self.facility_list.save()

        with self.assertRaises(ModerationError):
            add_tag(self.source, [item.pk], 'address_po_box', self.moderator)

        self.assertEqual(ListModerationOverride.objects.count(), 0)

    def test_a_row_of_another_list_is_refused(self):
        other_list = FacilityList.objects.create(
            header='country,name,address',
            file_name='other.csv',
            name='Other List',
        )
        other_source = Source.objects.create(
            facility_list=other_list,
            source_type=Source.LIST,
            contributor=self.contributor,
        )
        stranger = FacilityListItem.objects.create(
            name='Elsewhere',
            address='2 Other Street',
            country_code='BD',
            sector=['Apparel'],
            row_index=0,
            status=FacilityListItem.PARSED,
            source=other_source,
            raw_data='BD,Elsewhere,2 Other Street',
        )
        mine = self.item(0)

        with self.assertRaises(ModerationError):
            add_tag(
                self.source, [mine.pk, stranger.pk], 'address_po_box',
                self.moderator,
            )

        # The whole batch is refused, so the row that was on the list is
        # untouched too.
        self.assertEqual(FacilityListItemErrorTag.objects.count(), 0)


class RemoveTagTest(GuidedModerationTestBase):
    def test_deleting_the_last_critical_tag_moves_the_row_to_approve(self):
        item = self.item(0)
        self.tag(item, self.po_box, field='address')

        result = remove_tag(
            self.source, [item.pk], 'address_po_box', self.moderator
        )

        self.assertEqual(result.changed, [item.pk])
        item.refresh_from_db()
        self.assertFalse(item.is_flagged)

    def test_a_row_with_another_critical_tag_stays_in_to_remove(self):
        item = self.item(0)
        self.tag(item, self.po_box, field='address')
        self.tag(item, self.missing_name, field='name')

        remove_tag(self.source, [item.pk], 'address_po_box', self.moderator)

        item.refresh_from_db()
        self.assertTrue(item.is_flagged)

    def test_deleting_records_one_override(self):
        item = self.item(0)
        self.tag(item, self.po_box, field='address')

        remove_tag(self.source, [item.pk], 'address_po_box', self.moderator)

        override = ListModerationOverride.objects.get()
        self.assertEqual(
            override.action, ListModerationOverride.Action.DELETED
        )
        self.assertEqual(override.error_tag_code, 'address_po_box')
        self.assertEqual(override.field, 'address')
        self.assertTrue(override.was_critical)

    def test_deleting_a_tag_the_row_does_not_have_records_nothing(self):
        item = self.item(0)

        result = remove_tag(
            self.source, [item.pk], 'address_po_box', self.moderator
        )

        self.assertEqual(result.changed, [])
        self.assertEqual(result.unchanged, [item.pk])
        self.assertEqual(ListModerationOverride.objects.count(), 0)

    def test_an_automated_tag_can_be_overruled(self):
        item = self.item(0)
        self.tag(
            item,
            self.po_box,
            field='address',
            source=FacilityListItemErrorTag.Source.AUTOMATED,
        )

        remove_tag(self.source, [item.pk], 'address_po_box', self.moderator)

        self.assertEqual(FacilityListItemErrorTag.objects.count(), 0)
        self.assertEqual(ListModerationOverride.objects.count(), 1)

    def test_no_field_clears_the_code_from_every_column(self):
        item = self.item(0)
        self.tag(item, self.po_box, field='address')
        self.tag(item, self.po_box, field='address_line_2')

        remove_tag(self.source, [item.pk], 'address_po_box', self.moderator)

        self.assertEqual(FacilityListItemErrorTag.objects.count(), 0)
        # One row of evidence per tag deleted, each naming its own column.
        self.assertCountEqual(
            ListModerationOverride.objects.values_list('field', flat=True),
            ['address', 'address_line_2'],
        )

    def test_a_field_clears_only_that_column(self):
        item = self.item(0)
        self.tag(item, self.po_box, field='address')
        self.tag(item, self.po_box, field='address_line_2')

        remove_tag(
            self.source, [item.pk], 'address_po_box', self.moderator,
            field='address',
        )

        remaining = FacilityListItemErrorTag.objects.get()
        self.assertEqual(remaining.field, 'address_line_2')

    def test_several_rows_at_once(self):
        first, second = self.item(0), self.item(1)
        self.tag(first, self.po_box)
        self.tag(second, self.po_box)

        result = remove_tag(
            self.source, [first.pk, second.pk], 'address_po_box',
            self.moderator,
        )

        self.assertCountEqual(result.changed, [first.pk, second.pk])
        self.assertEqual(FacilityListItemErrorTag.objects.count(), 0)

    def test_a_retired_code_can_still_be_cleared(self):
        # Retiring a code leaves the rows already carrying it flagged. If
        # deleting it needed an active entry those rows would be stuck in
        # "to remove" with no way out, since the page no longer offers the
        # code either.
        item = self.item(0)
        self.tag(item, self.po_box, field='address')
        ListErrorTag.objects.filter(code='address_po_box').update(
            is_active=False
        )

        result = remove_tag(
            self.source, [item.pk], 'address_po_box', self.moderator
        )

        self.assertEqual(result.changed, [item.pk])
        item.refresh_from_db()
        self.assertFalse(item.is_flagged)

    def test_a_decided_list_can_no_longer_have_a_tag_cleared(self):
        item = self.item(0)
        self.tag(item, self.po_box)
        self.facility_list.status = FacilityList.REJECTED
        self.facility_list.save()

        with self.assertRaises(ModerationError):
            remove_tag(
                self.source, [item.pk], 'address_po_box', self.moderator
            )

        self.assertEqual(item.error_tags.count(), 1)

    def test_an_unknown_code_is_still_refused(self):
        item = self.item(0)

        with self.assertRaises(ModerationError):
            remove_tag(self.source, [item.pk], 'not_a_code', self.moderator)
