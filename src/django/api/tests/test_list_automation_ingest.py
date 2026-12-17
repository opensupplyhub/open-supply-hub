from django.test import TestCase

from api.list_automation import IngestError, ingest_handoff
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


def payload(rows, contract_version=1, list_id=None):
    return {
        'contract_version': contract_version,
        'list_id': list_id,
        'prompt_version': '03b',
        'degraded': False,
        'rows': rows,
    }


def prow(row, tags=(), needs_review=False):
    return {
        'row': row,
        'status': 'unchanged',
        'tags': list(tags),
        'needs_review': needs_review,
    }


def ptag(code, severity='must_fix', field='address', note=''):
    return {
        'code': code, 'severity': severity, 'field': field, 'note': note,
    }


class IngestTestBase(TestCase):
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
        self.items = [self._item(index) for index in range(3)]

    def body(self, rows, **kwargs):
        kwargs.setdefault('list_id', self.facility_list.pk)
        return payload(rows, **kwargs)

    def _item(self, row_index):
        return FacilityListItem.objects.create(
            name=f'Facility {row_index}',
            address=f'{row_index} Test Street',
            country_code='BD',
            sector=['Apparel'],
            row_index=row_index,
            status=FacilityListItem.PARSED,
            source=self.source,
            raw_data=f'BD,Facility {row_index},{row_index} Test Street',
        )

    def tags_on(self, item):
        return sorted(
            t.error_tag.code for t in item.error_tags.all()
        )


class IngestAppliesTagsTest(IngestTestBase):
    def test_a_tag_lands_on_the_row_the_payload_names(self):
        ingest_handoff(self.source, self.body([
            prow(2),
            prow(3, [ptag('address_po_box')]),
            prow(4),
        ]))

        self.assertEqual(self.tags_on(self.items[0]), [])
        self.assertEqual(self.tags_on(self.items[1]), ['address_po_box'])
        self.assertEqual(self.tags_on(self.items[2]), [])

    def test_the_tagged_row_is_the_one_flagged(self):
        ingest_handoff(self.source, self.body([
            prow(2), prow(3, [ptag('address_po_box')]), prow(4),
        ]))

        flagged = [
            item.row_index
            for item in FacilityListItem.objects.filter(source=self.source)
            if item.is_flagged
        ]
        self.assertEqual(flagged, [1])

    def test_an_agreeing_severity_reports_no_mismatch(self):
        report = ingest_handoff(self.source, self.body([
            prow(2, [ptag('address_po_box', severity='must_fix')]),
            prow(3), prow(4),
        ]))

        self.assertEqual(report.severity_mismatches, [])
        applied = self.items[0].error_tags.get()
        self.assertEqual(
            applied.error_tag.severity, ListErrorTag.Severity.MUST_FIX
        )

    def test_a_disagreeing_severity_is_reported_but_the_catalog_wins(self):
        # address_po_box is MUST_FIX in the catalog. The payload calling it a
        # note means the two have drifted; it must not quietly change how the
        # row is treated.
        report = ingest_handoff(self.source, self.body([
            prow(2, [ptag('address_po_box', severity='internal_note')]),
            prow(3), prow(4),
        ]))

        self.assertEqual(report.severity_mismatches, ['address_po_box'])
        self.assertTrue(self.items[0].is_flagged)

    def test_an_unknown_severity_is_reported_not_raised(self):
        # The catalog governs criticality, so an unreadable severity changes
        # nothing about the row and must not abort the whole list.
        report = ingest_handoff(self.source, self.body([
            prow(2, [ptag('address_po_box', severity='red')]),
            prow(3), prow(4),
        ]))

        self.assertEqual(report.severity_mismatches, ['address_po_box'])
        self.assertEqual(self.tags_on(self.items[0]), ['address_po_box'])

    def test_tags_are_marked_as_coming_from_the_automated_checks(self):
        ingest_handoff(self.source, self.body([
            prow(2, [ptag('address_po_box')]), prow(3), prow(4),
        ]))

        applied = self.items[0].error_tags.get()
        self.assertEqual(
            applied.source, FacilityListItemErrorTag.Source.AUTOMATED
        )
        self.assertIsNone(applied.created_by)

    def test_field_and_note_are_carried(self):
        ingest_handoff(self.source, self.body([
            prow(2, [ptag('pii', field='name', note='looks personal')]),
            prow(3), prow(4),
        ]))

        applied = self.items[0].error_tags.get()
        self.assertEqual(applied.field, 'name')
        self.assertEqual(applied.note, 'looks personal')

    def test_the_same_code_twice_on_one_field_is_collapsed(self):
        # The unique constraint would otherwise make bulk_create raise.
        ingest_handoff(self.source, self.body([
            prow(2, [ptag('address_po_box'), ptag('address_po_box')]),
            prow(3), prow(4),
        ]))

        self.assertEqual(self.items[0].error_tags.count(), 1)

    def test_the_same_code_on_two_fields_is_kept(self):
        ingest_handoff(self.source, self.body([
            prow(2, [ptag('pii', field='name'), ptag('pii', field='address')]),
            prow(3), prow(4),
        ]))

        self.assertEqual(self.items[0].error_tags.count(), 2)

    def test_the_report_counts_what_happened(self):
        report = ingest_handoff(self.source, self.body([
            prow(2, [ptag('address_po_box')]),
            prow(3, [ptag('pii', field='name')]),
            prow(4, needs_review=True),
        ]))

        self.assertEqual(report.rows, 3)
        self.assertEqual(report.tags_created, 2)
        self.assertEqual(report.incomplete_rows, 1)


class IngestRefusesMisalignedPayloadTest(IngestTestBase):
    def test_a_payload_row_with_no_item_is_refused(self):
        with self.assertRaisesMessage(IngestError, 'no matching list item'):
            ingest_handoff(self.source, self.body([
                prow(2), prow(3), prow(4), prow(5),
            ]))

    def test_a_payload_that_misses_an_item_is_refused(self):
        with self.assertRaisesMessage(IngestError, 'not in the payload'):
            ingest_handoff(self.source, self.body([prow(2), prow(3)]))

    def test_an_off_by_one_payload_is_refused_not_applied(self):
        # The failure this guards: rows numbered from 1 instead of 2 line up
        # with two of the three items, so a looser ingest would write two
        # tags onto the wrong rows and say nothing.
        with self.assertRaises(IngestError):
            ingest_handoff(self.source, self.body([
                prow(1, [ptag('address_po_box')]),
                prow(2, [ptag('pii', field='name')]),
                prow(3),
            ]))

        self.assertEqual(FacilityListItemErrorTag.objects.count(), 0)

    def test_nothing_is_written_when_the_payload_is_refused(self):
        ingest_handoff(self.source, self.body([
            prow(2, [ptag('address_po_box')]), prow(3), prow(4),
        ]))
        self.assertEqual(FacilityListItemErrorTag.objects.count(), 1)

        with self.assertRaises(IngestError):
            ingest_handoff(self.source, self.body([prow(2), prow(3)]))

        # The atomic block rolled back, so the earlier tag is still there.
        self.assertEqual(FacilityListItemErrorTag.objects.count(), 1)

    def test_an_unsupported_contract_version_is_refused(self):
        with self.assertRaisesMessage(IngestError, 'contract_version'):
            ingest_handoff(
                self.source,
                self.body([prow(2), prow(3), prow(4)], contract_version=2),
            )

    def test_a_payload_with_no_rows_key_is_refused(self):
        with self.assertRaisesMessage(IngestError, 'no rows'):
            ingest_handoff(self.source, {'contract_version': 1})


class IngestIsIdempotentTest(IngestTestBase):
    def test_re_running_does_not_duplicate_tags(self):
        body = self.body([
            prow(2, [ptag('address_po_box')]), prow(3), prow(4),
        ])
        ingest_handoff(self.source, body)
        ingest_handoff(self.source, body)

        self.assertEqual(self.items[0].error_tags.count(), 1)

    def test_a_tag_the_contributor_fixed_is_removed_on_re_run(self):
        ingest_handoff(self.source, self.body([
            prow(2, [ptag('address_po_box')]), prow(3), prow(4),
        ]))
        ingest_handoff(self.source, self.body([prow(2), prow(3), prow(4)]))

        self.assertEqual(self.tags_on(self.items[0]), [])
        self.assertFalse(self.items[0].is_flagged)

    def test_another_source_is_untouched(self):
        other_list = FacilityList.objects.create(
            header='country,name,address', file_name='other.csv',
            name='Other List',
        )
        other_source = Source.objects.create(
            facility_list=other_list, source_type=Source.LIST,
            is_active=True, is_public=True, contributor=self.contributor,
        )
        other_item = FacilityListItem.objects.create(
            name='Other', address='1 Other Street', country_code='BD',
            sector=['Apparel'], row_index=0,
            status=FacilityListItem.PARSED, source=other_source,
            raw_data='BD,Other,1 Other Street',
        )
        FacilityListItemErrorTag.objects.create(
            facility_list_item=other_item,
            error_tag=ListErrorTag.objects.get(code='pii'),
            field='name',
        )

        ingest_handoff(self.source, self.body([prow(2), prow(3), prow(4)]))

        self.assertEqual(other_item.error_tags.count(), 1)


class IngestProtectsModeratorWorkTest(IngestTestBase):
    def test_a_moderator_tag_is_not_removed_by_a_re_run(self):
        FacilityListItemErrorTag.objects.create(
            facility_list_item=self.items[0],
            error_tag=ListErrorTag.objects.get(code='pii'),
            field='name',
            source=FacilityListItemErrorTag.Source.MODERATOR,
            created_by=self.user,
        )

        ingest_handoff(self.source, self.body([prow(2), prow(3), prow(4)]))

        self.assertEqual(self.tags_on(self.items[0]), ['pii'])

    def deleted_by_a_moderator(self, item, code, field='address'):
        ListModerationOverride.objects.create(
            facility_list_item=item,
            error_tag=ListErrorTag.objects.get(code=code),
            error_tag_code=code,
            field=field,
            was_critical=True,
            action=ListModerationOverride.Action.DELETED,
            moderator=self.user,
        )

    def test_a_tag_a_moderator_deleted_is_not_put_back(self):
        self.deleted_by_a_moderator(self.items[0], 'address_po_box')

        report = ingest_handoff(self.source, self.body([
            prow(2, [ptag('address_po_box')]), prow(3), prow(4),
        ]))

        self.assertEqual(self.tags_on(self.items[0]), [])
        self.assertEqual(report.withheld_from_moderator, 1)

    def test_other_rows_are_still_ingested(self):
        # The whole point: one row's override must not stop the rest of the
        # list being repaired. Blocking the list is how a held row that
        # nobody overrode ends up held for good.
        self.deleted_by_a_moderator(self.items[0], 'address_po_box')

        ingest_handoff(self.source, self.body([
            prow(2, [ptag('address_po_box')]),
            prow(3, [ptag('missing_name')]),
            prow(4),
        ]))

        self.assertEqual(self.tags_on(self.items[0]), [])
        self.assertEqual(self.tags_on(self.items[1]), ['missing_name'])

    def test_only_the_row_the_moderator_touched_is_protected(self):
        # Same code, a different row. The moderator judged one row, not the
        # code, so the other row must still be tagged.
        self.deleted_by_a_moderator(self.items[0], 'address_po_box')

        ingest_handoff(self.source, self.body([
            prow(2, [ptag('address_po_box')]),
            prow(3, [ptag('address_po_box')]),
            prow(4),
        ]))

        self.assertEqual(self.tags_on(self.items[0]), [])
        self.assertEqual(self.tags_on(self.items[1]), ['address_po_box'])

    def test_only_the_field_the_moderator_touched_is_protected(self):
        self.deleted_by_a_moderator(self.items[0], 'pii', field='name')

        ingest_handoff(self.source, self.body([
            prow(2, [ptag('pii', field='name'), ptag('pii', field='address')]),
            prow(3),
            prow(4),
        ]))

        fields = sorted(
            FacilityListItemErrorTag.objects
            .filter(facility_list_item=self.items[0])
            .values_list('field', flat=True)
        )
        self.assertEqual(fields, ['address'])

    def test_a_tag_a_moderator_added_is_still_left_alone(self):
        # ADDED overrides say the moderator put a tag on, not took one off.
        # Those rows must still take new automated tags.
        ListModerationOverride.objects.create(
            facility_list_item=self.items[0],
            error_tag=ListErrorTag.objects.get(code='pii'),
            error_tag_code='pii',
            was_critical=True,
            action=ListModerationOverride.Action.ADDED,
            moderator=self.user,
        )

        ingest_handoff(self.source, self.body([
            prow(2, [ptag('address_po_box')]), prow(3), prow(4),
        ]))

        self.assertEqual(self.tags_on(self.items[0]), ['address_po_box'])


class IngestRecordsIncompleteChecksTest(IngestTestBase):
    def test_a_row_the_model_never_judged_is_marked(self):
        ingest_handoff(self.source, self.body([
            prow(2, needs_review=True), prow(3), prow(4),
        ]))
        self.items[0].refresh_from_db()
        self.items[1].refresh_from_db()

        self.assertTrue(self.items[0].automated_check_incomplete)
        self.assertFalse(self.items[1].automated_check_incomplete)

    def test_being_unjudged_does_not_by_itself_flag_the_row(self):
        # It is the absence of a verdict, not an error in the data, so it
        # must not reach the contributor as something to fix.
        ingest_handoff(self.source, self.body([
            prow(2, needs_review=True), prow(3), prow(4),
        ]))

        self.assertFalse(self.items[0].is_flagged)
        self.assertEqual(self.tags_on(self.items[0]), [])

    def test_the_mark_is_cleared_when_a_later_run_judges_the_row(self):
        ingest_handoff(self.source, self.body([
            prow(2, needs_review=True), prow(3), prow(4),
        ]))
        ingest_handoff(self.source, self.body([prow(2), prow(3), prow(4)]))
        self.items[0].refresh_from_db()

        self.assertFalse(self.items[0].automated_check_incomplete)


class IngestSkipsRetiredCodesTest(IngestTestBase):
    def test_a_retired_code_is_skipped_and_reported(self):
        ListErrorTag.objects.filter(code='address_po_box').update(
            is_active=False
        )

        report = ingest_handoff(self.source, self.body([
            prow(2, [ptag('address_po_box')]), prow(3), prow(4),
        ]))

        self.assertEqual(self.tags_on(self.items[0]), [])
        self.assertEqual(report.skipped_codes, ['address_po_box'])

    def test_an_unknown_code_is_skipped_and_reported(self):
        report = ingest_handoff(self.source, self.body([
            prow(2, [ptag('invented_code')]), prow(3), prow(4),
        ]))

        self.assertEqual(report.skipped_codes, ['invented_code'])
        self.assertEqual(self.tags_on(self.items[0]), [])


class IngestChecksTheListIdTest(IngestTestBase):
    '''
    Without this check the only thing tying a hand-off to a list is that the
    row counts agree, so a mix-up upstream writes one list's tags onto
    another's rows with every alignment check passing.
    '''

    def test_the_list_primary_key_is_accepted(self):
        ingest_handoff(self.source, payload(
            [prow(2), prow(3), prow(4)], list_id=self.facility_list.pk
        ))

    def test_the_list_uuid_is_accepted(self):
        ingest_handoff(self.source, payload(
            [prow(2), prow(3), prow(4)],
            list_id=str(self.facility_list.uuid),
        ))

    def test_another_lists_id_is_refused(self):
        other = FacilityList.objects.create(
            header='country,name,address', file_name='other.csv',
            name='Other List',
        )

        with self.assertRaisesMessage(IngestError, 'different list'):
            ingest_handoff(self.source, payload(
                [prow(2, [ptag('address_po_box')]), prow(3), prow(4)],
                list_id=other.pk,
            ))

        self.assertEqual(FacilityListItemErrorTag.objects.count(), 0)

    def test_a_missing_list_id_is_refused(self):
        with self.assertRaisesMessage(IngestError, 'no list_id'):
            ingest_handoff(self.source, payload(
                [prow(2), prow(3), prow(4)], list_id=None
            ))


class IngestPreservesRetiredCodeTagsTest(IngestTestBase):
    def test_a_retired_codes_tags_survive_a_re_ingest(self):
        # is_active=False promises tags already applied keep resolving. A
        # blanket clear would un-flag every row carrying the retired code.
        ingest_handoff(self.source, self.body([
            prow(2, [ptag('address_po_box')]), prow(3), prow(4),
        ]))
        self.assertTrue(self.items[0].is_flagged)

        ListErrorTag.objects.filter(code='address_po_box').update(
            is_active=False
        )
        ingest_handoff(self.source, self.body([
            prow(2), prow(3), prow(4),
        ]))

        self.assertEqual(self.tags_on(self.items[0]), ['address_po_box'])
        self.assertTrue(self.items[0].is_flagged)

    def test_active_code_tags_are_still_cleared(self):
        ingest_handoff(self.source, self.body([
            prow(2, [ptag('address_po_box')]), prow(3), prow(4),
        ]))
        ingest_handoff(self.source, self.body([
            prow(2), prow(3), prow(4),
        ]))

        self.assertEqual(self.tags_on(self.items[0]), [])


class IngestRefusesMalformedPayloadTest(IngestTestBase):
    '''
    Every malformed payload must leave as IngestError. A caller reporting a
    bad hand-off should not also have to catch KeyError and TypeError.
    '''

    def assert_refused(self, body, message):
        with self.assertRaisesMessage(IngestError, message):
            ingest_handoff(self.source, body)

    def test_a_duplicate_row_number_is_refused(self):
        self.assert_refused(
            self.body([
                prow(2, [ptag('address_po_box')]),
                prow(2, [ptag('address_po_box')]),
                prow(3), prow(4),
            ]),
            'more than once',
        )

    def test_a_row_without_a_row_number_is_refused(self):
        self.assert_refused(
            self.body([{'tags': []}, prow(3), prow(4)]),
            'no row number',
        )

    def test_a_row_number_that_is_a_string_is_refused(self):
        self.assert_refused(
            self.body([{'row': '2', 'tags': []}, prow(3), prow(4)]),
            'not an integer',
        )

    def test_rows_that_are_not_a_list_is_refused(self):
        self.assert_refused(
            self.body({'2': []}), 'not a list'
        )

    def test_a_row_that_is_not_an_object_is_refused(self):
        self.assert_refused(
            self.body(['nonsense', prow(3), prow(4)]), 'not an object'
        )

    def test_a_tag_without_a_code_is_refused(self):
        self.assert_refused(
            self.body([
                {'row': 2, 'tags': [{'severity': 'must_fix'}]},
                prow(3), prow(4),
            ]),
            'no code',
        )

    def test_a_tag_that_is_not_an_object_is_refused(self):
        self.assert_refused(
            self.body([
                {'row': 2, 'tags': ['nonsense']}, prow(3), prow(4),
            ]),
            'tag is not an object',
        )

    def test_an_over_long_field_is_refused(self):
        self.assert_refused(
            self.body([
                prow(2, [ptag('pii', field='x' * 101)]), prow(3), prow(4),
            ]),
            'over the 100',
        )

    def test_a_payload_that_is_not_an_object_is_refused(self):
        self.assert_refused(['nonsense'], 'not an object')


class IngestHandlesModeratorTagCollisionTest(IngestTestBase):
    def test_a_payload_tag_a_moderator_already_applied_does_not_collide(self):
        # The moderator's tag survives the clear, so recreating it from the
        # payload would break the unique constraint.
        FacilityListItemErrorTag.objects.create(
            facility_list_item=self.items[0],
            error_tag=ListErrorTag.objects.get(code='address_po_box'),
            field='address',
            source=FacilityListItemErrorTag.Source.MODERATOR,
            created_by=self.user,
        )

        report = ingest_handoff(self.source, self.body([
            prow(2, [ptag('address_po_box', field='address')]),
            prow(3), prow(4),
        ]))

        self.assertEqual(self.items[0].error_tags.count(), 1)
        self.assertEqual(
            self.items[0].error_tags.get().source,
            FacilityListItemErrorTag.Source.MODERATOR,
        )
        self.assertEqual(report.collided_with_moderator, 1)
