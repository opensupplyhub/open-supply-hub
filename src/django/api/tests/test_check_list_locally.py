import json
import os
import tempfile
from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from waffle.testutils import override_switch

from api.list_automation.auto_approval import (
    SWITCH as AUTO_APPROVAL_SWITCH,
)

from api.models import (
    Contributor,
    FacilityList,
    FacilityListItem,
    ListErrorTag,
    Source,
    User,
)


@override_settings(ENVIRONMENT='Local')
class CheckListLocallyTest(TestCase):
    '''
    The stand-in checks exist so a list someone uploaded can be opened in
    guided moderation. These tests drive the command the way a developer
    would, and assert on the tags that land on the rows rather than on the
    payload it builds on the way.
    '''

    def setUp(self):
        self.user = User.objects.create(email='contributor@example.com')
        self.contributor = Contributor.objects.create(
            admin=self.user,
            name='Test Contributor',
            contrib_type=Contributor.OTHER_CONTRIB_TYPE,
        )
        self.facility_list = FacilityList.objects.create(
            header='country,name,address',
            file_name='list.csv',
            name='Uploaded List',
        )
        self.source = Source.objects.create(
            facility_list=self.facility_list,
            source_type=Source.LIST,
            is_active=True,
            is_public=True,
            contributor=self.contributor,
        )

    def row(self, row_index, name, address, country_code='BD'):
        return FacilityListItem.objects.create(
            name=name,
            address=address,
            country_code=country_code,
            sector=['Apparel'],
            row_index=row_index,
            status=FacilityListItem.PARSED,
            source=self.source,
            raw_data=f'{country_code},{name},{address}',
        )

    def check(self, **kwargs):
        out = StringIO()
        call_command(
            'check_list_locally', self.facility_list.pk, stdout=out, **kwargs
        )
        return out.getvalue()

    def tags_on(self, item):
        item.refresh_from_db()
        return sorted(tag.error_tag.code for tag in item.error_tags.all())

    def temp_path(self):
        handle, path = tempfile.mkstemp(suffix='.json')
        os.close(handle)
        self.addCleanup(os.unlink, path)
        return path

    def test_a_clean_row_is_left_alone(self):
        item = self.row(0, 'Everbright Textiles Ltd', '12 Mirpur Road, Dhaka')

        self.check()

        self.assertEqual(self.tags_on(item), [])

    def test_a_po_box_address_is_caught(self):
        item = self.row(0, 'Dhaka Knitwear', 'PO Box 4417, Dhaka')

        self.check()

        self.assertIn('address_po_box', self.tags_on(item))

    def test_po_box_is_caught_however_it_is_punctuated(self):
        spellings = ('P.O. Box 9', 'po box 9', 'GPO Box 9', 'Post Office Box')
        items = [
            self.row(index, f'Mill {index}', f'{spelling}, Dhaka')
            for index, spelling in enumerate(spellings)
        ]

        self.check()

        for item in items:
            self.assertIn(
                'address_po_box', self.tags_on(item), item.address
            )

    def test_a_missing_name_and_a_missing_address_are_caught(self):
        no_name = self.row(0, '', '45 Nguyen Trai, Ho Chi Minh City')
        no_address = self.row(1, 'Shree Garments', '')

        self.check()

        self.assertIn('missing_name', self.tags_on(no_name))
        self.assertIn('missing_address', self.tags_on(no_address))

    def test_a_blank_row_is_one_tag_and_not_four(self):
        # Telling a contributor their blank row is missing a name, an
        # address and a country is three sentences saying nothing they
        # cannot see.
        item = self.row(0, '', '', country_code='')

        self.check()

        self.assertEqual(self.tags_on(item), ['empty_row'])

    def test_a_phone_number_in_a_published_column_is_caught(self):
        item = self.row(
            0, 'Contact: Li Wei, +86 139 0000 1111', '88 Zhongshan Rd'
        )

        self.check()

        self.assertIn('pii', self.tags_on(item))

    def test_a_street_number_is_not_mistaken_for_a_phone_number(self):
        item = self.row(0, 'Everbright Textiles', '1200 Mirpur Road, 1216')

        self.check()

        self.assertNotIn('pii', self.tags_on(item))

    def test_an_email_address_is_caught(self):
        item = self.row(0, 'Mills Ltd', 'sales@example.com, Dhaka Road 4')

        self.check()

        self.assertIn('pii', self.tags_on(item))

    def test_a_name_in_another_script_is_noted(self):
        item = self.row(0, '上海纺织有限公司', '88 Zhongshan Road, Shanghai')

        self.check()

        self.assertIn('non_roman_characters', self.tags_on(item))

    def test_an_accented_roman_name_is_not(self):
        # Besancon written properly is Roman script, not another one.
        item = self.row(0, 'Textiles Besançon', '12 Rue de la Paix, Besançon')

        self.check()

        self.assertEqual(self.tags_on(item), [])

    def test_several_addresses_in_one_cell_are_noted(self):
        item = self.row(0, 'Two Sites Ltd', '12 Mirpur Road; 9 Gulshan Ave')

        self.check()

        self.assertIn('multiple_addresses', self.tags_on(item))

    def test_a_name_on_two_rows_is_noted_on_both(self):
        first = self.row(0, 'Delta Mills', '12 Mirpur Road, Dhaka')
        second = self.row(1, 'delta mills', '9 Gulshan Avenue, Dhaka')
        other = self.row(2, 'Everbright Ltd', '4 Banani Road, Dhaka')

        self.check()

        self.assertIn('repeated_names', self.tags_on(first))
        self.assertIn('repeated_names', self.tags_on(second))
        self.assertNotIn('repeated_names', self.tags_on(other))

    def test_the_severity_it_sends_is_the_one_the_catalog_holds(self):
        # A stand-in that disagrees with the catalog reports drift that is
        # not there, which is worse than no stand-in at all. Read from the
        # payload rather than from the absence of a warning: a test that
        # only checks nothing was printed passes just as well when nothing
        # could have been.
        self.row(0, 'Dhaka Knitwear', 'PO Box 4417, Dhaka')
        self.row(1, 'Mills Ltd', 'Dhaka Road')
        path = self.temp_path()

        self.check(write=path)

        with open(path) as written:
            payload = json.load(written)
        sent = {
            tag['code']: tag['severity']
            for row in payload['rows'] for tag in row['tags']
        }
        catalog = dict(
            ListErrorTag.objects
            .filter(code__in=sent)
            .values_list('code', 'severity')
        )
        self.assertEqual(
            sent,
            {
                code: (
                    'must_fix'
                    if severity == ListErrorTag.Severity.MUST_FIX
                    else 'internal_note'
                )
                for code, severity in catalog.items()
            },
        )
        # Both halves of the axis, so this cannot pass by sending one
        # severity for everything.
        self.assertEqual(sorted(set(sent.values())), [
            'internal_note', 'must_fix',
        ])

    def test_it_refuses_a_code_the_catalog_has_retired(self):
        # The ingest silently drops a tag whose code is not active. Sending
        # one anyway would lose a verdict with nothing in the output to say
        # a row had been judged and the judgment thrown away.
        self.row(0, 'Dhaka Knitwear', 'PO Box 4417, Dhaka')
        ListErrorTag.objects.filter(code='address_po_box').update(
            is_active=False
        )

        with self.assertRaises(CommandError) as caught:
            self.check()

        self.assertIn('address_po_box', str(caught.exception))

    def test_it_covers_every_row_including_the_clean_ones(self):
        # The ingest refuses a payload that does not cover the whole list:
        # a run that skipped rows cannot be told from one that found them
        # clean. A rules pass that only emitted tagged rows would be
        # refused outright.
        self.row(0, 'Everbright Textiles Ltd', '12 Mirpur Road, Dhaka')
        self.row(1, 'Dhaka Knitwear', 'PO Box 4417, Dhaka')

        output = self.check()

        self.assertIn('Checked 2 row(s)', output)

    def test_rows_can_be_marked_as_checks_that_did_not_finish(self):
        item = self.row(0, 'Everbright Textiles Ltd', '12 Mirpur Road, Dhaka')
        self.row(1, 'Dhaka Knitwear', 'PO Box 4417, Dhaka')

        output = self.check(incomplete_rows=1)

        item.refresh_from_db()
        self.assertTrue(item.automated_check_incomplete)
        self.assertIn('did not finish', output)

    def test_it_refuses_more_incomplete_rows_than_the_list_has(self):
        self.row(0, 'Everbright Textiles Ltd', '12 Mirpur Road, Dhaka')

        with self.assertRaises(CommandError) as caught:
            self.check(incomplete_rows=5)

        self.assertIn('between 0 and 1', str(caught.exception))

    def test_it_can_write_the_hand_off_instead_of_applying_it(self):
        item = self.row(0, 'Dhaka Knitwear', 'PO Box 4417, Dhaka')
        path = self.temp_path()

        output = self.check(write=path)

        with open(path) as written:
            payload = json.load(written)
        self.assertEqual(payload['rows'][0]['row'], 2)
        self.assertEqual(
            payload['rows'][0]['tags'][0]['code'], 'address_po_box'
        )
        # Nothing was applied: the file is the whole effect.
        self.assertEqual(self.tags_on(item), [])
        self.assertIn('ingest_list_handoff', output)

    def test_the_row_numbers_it_writes_are_the_pipelines(self):
        # row_index 0 is the first data row, which the pipeline calls row 2
        # because it counts the header. Getting this wrong does not fail,
        # it silently shifts every tag by one.
        self.row(0, 'First', '12 Mirpur Road, Dhaka')
        self.row(1, 'Second', '9 Gulshan Avenue, Dhaka')
        path = self.temp_path()

        self.check(write=path)

        with open(path) as written:
            payload = json.load(written)
        self.assertEqual([row['row'] for row in payload['rows']], [2, 3])

    def test_it_refuses_a_list_with_no_rows(self):
        with self.assertRaises(CommandError) as caught:
            self.check()

        self.assertIn('no rows', str(caught.exception))

    def test_it_refuses_a_list_that_does_not_exist(self):
        with self.assertRaises(CommandError) as caught:
            call_command('check_list_locally', 9999, stdout=StringIO())

        self.assertIn('No facility list', str(caught.exception))

    def test_it_says_so_when_the_catalog_is_missing_a_code(self):
        self.row(0, 'Everbright Textiles Ltd', '12 Mirpur Road, Dhaka')
        ListErrorTag.objects.filter(code='address_po_box').delete()

        with self.assertRaises(CommandError) as caught:
            self.check()

        self.assertIn('address_po_box', str(caught.exception))

    def test_running_it_twice_does_not_double_the_tags(self):
        item = self.row(0, 'Dhaka Knitwear', 'PO Box 4417, Dhaka')

        self.check()
        self.check()

        self.assertEqual(self.tags_on(item), ['address_po_box'])

    def test_it_warns_when_the_list_is_not_waiting_for_a_decision(self):
        # A list the automation approved on its own still has held rows, so
        # a later run is allowed to re-check them - but guided moderation
        # shows it as a list being released, not one awaiting a decision,
        # and a developer who opened it expecting the two sections should
        # be told why they are not there.
        item = self.row(0, 'Dhaka Knitwear', 'PO Box 4417, Dhaka')
        item.status = FacilityListItem.ITEM_PENDING
        item.save()
        self.facility_list.status = FacilityList.APPROVED
        self.facility_list.save()

        output = self.check()

        self.assertIn('not PENDING', output)


class CheckListLocallyEnvironmentTest(TestCase):
    @override_settings(ENVIRONMENT='Staging')
    def test_it_refuses_to_run_outside_a_local_database(self):
        # These verdicts did not come from the pipeline, and on a real
        # database nothing would say so: a contributor would be asked to
        # fix things no check found.
        with self.assertRaises(CommandError) as caught:
            call_command('check_list_locally', 1, stdout=StringIO())

        self.assertIn('local database', str(caught.exception))


class CheckListLocallyAutoApprovalTest(TestCase):
    '''
    The command stands in for the pipeline, so it has to finish a hand-off
    the way the endpoint does - automatic approval included.

    It did not, and the symptom was the one thing a v2 list must not do: a
    locally checked list sat in the moderator's queue with a "Rows to
    approve" section full of rows that nothing held back.
    '''

    def setUp(self):
        self.user = User.objects.create(email='contributor@example.com')
        self.contributor = Contributor.objects.create(
            admin=self.user,
            name='Test Contributor',
            contrib_type=Contributor.OTHER_CONTRIB_TYPE,
        )
        self.facility_list = FacilityList.objects.create(
            header='country,name,address',
            file_name='list.csv',
            name='Uploaded List',
        )
        self.source = Source.objects.create(
            facility_list=self.facility_list,
            source_type=Source.LIST,
            is_active=True,
            is_public=True,
            contributor=self.contributor,
        )

    def row(self, row_index, name, address):
        return FacilityListItem.objects.create(
            name=name,
            address=address,
            country_code='BD',
            sector=['Apparel'],
            row_index=row_index,
            status=FacilityListItem.PARSED,
            source=self.source,
            raw_data=f'BD,{name},{address}',
        )

    def check(self, **kwargs):
        out = StringIO()
        call_command(
            'check_list_locally', self.facility_list.pk, stdout=out, **kwargs
        )
        return out.getvalue()

    @override_switch(AUTO_APPROVAL_SWITCH, active=True)
    def test_a_clean_list_is_approved_without_a_moderator(self):
        clean = self.row(0, 'Everbright Textiles Ltd', '12 Mirpur Road, Dhaka')

        output = self.check()

        self.facility_list.refresh_from_db()
        clean.refresh_from_db()
        self.assertEqual(self.facility_list.status, FacilityList.APPROVED)
        self.assertEqual(clean.status, FacilityListItem.PARSED)
        self.assertIn('Approved automatically', output)

    @override_switch(AUTO_APPROVAL_SWITCH, active=True)
    def test_a_flagged_row_waits_and_the_rest_go_out(self):
        clean = self.row(0, 'Everbright Textiles Ltd', '12 Mirpur Road, Dhaka')
        flagged = self.row(1, 'Dhaka Knitwear', 'PO Box 4417, Dhaka')

        self.check()

        self.facility_list.refresh_from_db()
        clean.refresh_from_db()
        flagged.refresh_from_db()
        # In progress: the clean row went out, the flagged one is held.
        self.assertEqual(self.facility_list.status, FacilityList.IN_PROGRESS)
        self.assertEqual(clean.status, FacilityListItem.PARSED)
        self.assertEqual(flagged.status, FacilityListItem.ITEM_PENDING)

    def test_the_list_still_waits_when_the_switch_is_off(self):
        self.row(0, 'Everbright Textiles Ltd', '12 Mirpur Road, Dhaka')

        output = self.check()

        self.facility_list.refresh_from_db()
        self.assertEqual(self.facility_list.status, FacilityList.PENDING)
        self.assertIn('Not approved automatically', output)
        self.assertIn('turned off', output)

    @override_switch(AUTO_APPROVAL_SWITCH, active=True)
    def test_an_unjudged_row_keeps_the_whole_list_for_a_moderator(self):
        self.row(0, 'Everbright Textiles Ltd', '12 Mirpur Road, Dhaka')
        self.row(1, 'Padma Apparel Works', '48 Gulshan Avenue, Dhaka')

        output = self.check(incomplete_rows=1)

        self.facility_list.refresh_from_db()
        self.assertEqual(self.facility_list.status, FacilityList.PENDING)
        self.assertIn('Not approved automatically', output)
        self.assertIn('no verdict', output)

    @override_switch(AUTO_APPROVAL_SWITCH, active=True)
    def test_a_releasing_list_is_not_called_a_moderator_queue(self):
        '''
        Re-checking an approved list is the contributor's fixes arriving,
        not a verdict being withheld. Saying it is in the moderator queue
        contradicts the APPROVED line printed right after it.
        '''
        clean = self.row(0, 'Everbright Textiles Ltd', '12 Mirpur Road, Dhaka')
        flagged = self.row(1, 'Dhaka Knitwear', 'PO Box 4417, Dhaka')
        self.check()
        self.facility_list.refresh_from_db()
        flagged.refresh_from_db()
        self.assertEqual(self.facility_list.status, FacilityList.IN_PROGRESS)
        self.assertEqual(flagged.status, FacilityListItem.ITEM_PENDING)

        # The contributor repairs the address, and the checks run again.
        flagged.address = '7 Mirpur Road, Dhaka'
        flagged.save()
        output = self.check()

        flagged.refresh_from_db()
        clean.refresh_from_db()
        self.facility_list.refresh_from_db()
        self.assertEqual(flagged.status, FacilityListItem.PARSED)
        # The last held row went out, so the list is finished with.
        self.assertEqual(self.facility_list.status, FacilityList.APPROVED)
        self.assertIn('have been released', output)
        self.assertNotIn('moderator queue', output)
