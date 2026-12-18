from unittest.mock import patch

from django.core import mail
from django.test import override_settings
from rest_framework.test import APITestCase
from waffle.testutils import override_switch

from api.mail import notify_facility_list_complete
from api.models import (
    Contributor,
    FacilityList,
    FacilityListItem,
    ListCleaningRun,
    ListCleaningSuggestion,
    ListErrorTag,
    ListItemTag,
    ListModeration,
    ListPendingRow,
    Source,
    User,
)
from api.services import list_moderation
from api.services.list_cleaning import (
    SWITCH_NAME as CLEANING_SWITCH,
    record_decisions,
    start_run,
    submit_run,
)
from api.services.list_moderation import (
    AUTO_SWITCH,
    GUIDED_SWITCH,
    ModerationError,
)

PO_BOX_ROW = 1
CLEAN_ROW = 0


@override_settings(LIST_CLEANING_RUNNER='stub')
@override_switch(CLEANING_SWITCH, active=True)
@override_switch(GUIDED_SWITCH, active=True)
class ListModerationTestBase(APITestCase):
    def setUp(self):
        # Approval hands rows to AWS Batch; the tests only check that
        # it was asked to.
        patcher = patch('api.services.list_moderation.service._process')
        self.process = patcher.start()
        self.addCleanup(patcher.stop)
        self.user = User.objects.create(email='owner@example.com')
        self.contributor = Contributor.objects.create(
            admin=self.user, name='Owner',
            contrib_type=Contributor.OTHER_CONTRIB_TYPE)
        self.stranger = User.objects.create(email='other@example.com')
        Contributor.objects.create(
            admin=self.stranger, name='Other',
            contrib_type=Contributor.OTHER_CONTRIB_TYPE)
        self.moderator = User.objects.create(
            email='admin@example.com', is_superuser=True, is_staff=True)
        Contributor.objects.create(
            admin=self.moderator, name='Admin',
            contrib_type=Contributor.OTHER_CONTRIB_TYPE)

        self.list = FacilityList.objects.create(
            header='country,name,address,number_of_workers',
            file_name='list.csv', name='Spring list')
        self.source = Source.objects.create(
            source_type=Source.LIST, facility_list=self.list,
            contributor=self.contributor)
        rows = [
            ('Viet Nam', 'Thanh Cong Textile',
             '36 Tay Thanh Street, Ho Chi Minh City, Vietnam', '1200'),
            ('Bangladesh', 'ABC Garments', 'PO Box 41, Dhaka', '500'),
            ('India', 'Sunrise Mills',
             '12 Industrial Estate Road, Tiruppur 641604', '300'),
        ]
        self.items = []
        for idx, (country, name, address, workers) in enumerate(rows):
            self.items.append(FacilityListItem.objects.create(
                source=self.source, row_index=idx,
                raw_data=f'"{country}","{name}","{address}","{workers}"',
                raw_json={'country': country, 'name': name,
                          'address': address,
                          'number_of_workers': workers},
                name=name, address=address, country_code='VN',
                sector=['Apparel'], status=FacilityListItem.PARSED))

    def submit(self):
        """The contributor's review, submitted without fixing anything."""
        run = start_run(self.list)
        self.assertEqual(run.status, ListCleaningRun.COMPLETE)
        if not run.is_closed:
            submit_run(run, self.user)
        run.refresh_from_db()
        return run

    def rows(self):
        payload = list_moderation.moderation_payload(self.list)
        return {r['id']: r for r in payload['rows']}

    def url(self, suffix=''):
        return f'/api/list-moderation/{self.list.id}/{suffix}'


class GuidedModerationTest(ListModerationTestBase):
    def test_unfixed_critical_error_starts_in_remove(self):
        self.submit()
        rows = self.rows()
        flagged = rows[self.items[PO_BOX_ROW].id]
        self.assertEqual(flagged['section'], 'remove')
        self.assertEqual([t['code'] for t in flagged['tags']],
                         ['address_po_box'])
        self.assertEqual(flagged['tags'][0]['source'], 'listbot')
        self.assertEqual(rows[self.items[CLEAN_ROW].id]['section'],
                         'approve')
        # Nothing is removed and nothing approved by seeding.
        self.list.refresh_from_db()
        self.assertEqual(self.list.status, FacilityList.PENDING)
        self.assertFalse(FacilityListItem.objects.filter(
            source=self.source,
            status=FacilityListItem.ITEM_REMOVED).exists())

    def test_seeding_is_idempotent_and_respects_a_deleted_tag(self):
        self.submit()
        self.rows()
        item = self.items[PO_BOX_ROW]
        list_moderation.set_tags(
            self.list, [item.id], 'address_po_box', 'remove',
            self.moderator)
        rows = self.rows()
        self.assertEqual(rows[item.id]['section'], 'approve')
        self.assertEqual(
            ListItemTag.objects.filter(facility_list_item=item).count(), 1)
        record = ListItemTag.objects.get(facility_list_item=item)
        self.assertEqual(record.removed_by, self.moderator)
        self.assertIsNotNone(record.removed_at)

    def test_moderator_tag_moves_a_row_to_remove(self):
        self.submit()
        item = self.items[CLEAN_ROW]
        result = list_moderation.set_tags(
            self.list, [item.id], 'address_too_few', 'add',
            self.moderator, note='no street')
        self.assertEqual(result['rows'][0]['section'], 'remove')
        tag = ListItemTag.objects.get(facility_list_item=item)
        self.assertEqual(tag.source, ListItemTag.MODERATOR)
        self.assertEqual(tag.added_by, self.moderator)

    def test_a_tag_says_which_cell_it_is_about(self):
        self.submit()
        rows = self.rows()
        po_box = rows[self.items[PO_BOX_ROW].id]['tags'][0]
        self.assertEqual(po_box['field'], 'address')
        # A moderator can pin a tag to one cell as well.
        self.client.force_authenticate(self.moderator)
        response = self.client.post(self.url('tag-rows/'), {
            'item_ids': [self.items[CLEAN_ROW].id], 'tag': 'spelling_name',
            'action': 'add', 'field': 'address'}, format='json')
        self.assertEqual(response.status_code, 200)
        tag = response.json()['rows'][0]['tags'][0]
        self.assertEqual((tag['code'], tag['field']),
                         ('spelling_name', 'address'))
        # A tag added with no cell sits in the column it is about.
        response = self.client.post(self.url('tag-rows/'), {
            'item_ids': [self.items[CLEAN_ROW].id],
            'tag': 'spelling_parent_company', 'action': 'add'},
            format='json')
        fields = {t['code']: t['field']
                  for t in response.json()['rows'][0]['tags']}
        self.assertEqual(fields['spelling_parent_company'],
                         'parent_company')

    def test_feedback_email_is_drafted_and_sent_without_a_decision(self):
        from django.core import mail
        self.submit()
        self.rows()
        mail.outbox.clear()
        self.client.force_authenticate(self.moderator)
        draft = self.client.post(
            self.url('feedback-email/'), {}, format='json').json()
        self.assertIn('PO box in address', draft['body'])
        self.assertIn('Row 3', draft['body'])
        self.assertEqual(len(mail.outbox), 0)
        response = self.client.post(self.url('feedback-email/'), {
            'send': True, 'subject': draft['subject'],
            'body': draft['body'] + '\nEdited.'}, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, [draft['to']])
        self.assertTrue(mail.outbox[0].body.endswith('Edited.'))
        sent = response.json()['feedback_emails']
        self.assertEqual(len(sent), 1)
        # Only the email: the list is still waiting for its decision.
        self.list.refresh_from_db()
        self.assertEqual(self.list.status, FacilityList.PENDING)

    def test_a_finding_takes_the_tag_for_its_column(self):
        known = set(ListErrorTag.objects.values_list('code', flat=True))
        tag_code = list_moderation.service._tag_code
        self.assertEqual(tag_code('pii', 'name', known), 'pii_name')
        self.assertEqual(
            tag_code('spelling', 'sector_product_type', known),
            'spelling_spt')
        self.assertEqual(
            tag_code('address_po_box', 'address', known), 'address_po_box')
        self.assertEqual(tag_code('something_new', 'name', known),
                         'something_new')

    def test_tags_cannot_change_while_the_review_is_open(self):
        start_run(self.list)
        with self.assertRaises(ModerationError):
            list_moderation.set_tags(
                self.list, [self.items[CLEAN_ROW].id], 'address_too_few',
                'add', self.moderator)
        payload = list_moderation.moderation_payload(self.list)
        self.assertEqual(payload['state'], 'review_open')

    def test_approve_removes_tagged_rows_and_sends_one_email(self):
        self.submit()
        self.rows()
        preview = list_moderation.build_email(self.list, 'approve')
        self.assertIn('PO box', preview['body'])
        self.assertIn('Row 3: ABC Garments', preview['body'])
        self.assertEqual(preview['to'], 'owner@example.com')

        list_moderation.decide(
            self.list, ListModeration.APPROVED, self.moderator,
            subject='Edited subject', body='Edited body')
        self.list.refresh_from_db()
        self.assertEqual(self.list.status, FacilityList.APPROVED)
        self.assertEqual(self.list.status_change_by, self.moderator)
        self.items[PO_BOX_ROW].refresh_from_db()
        self.items[CLEAN_ROW].refresh_from_db()
        self.assertEqual(self.items[PO_BOX_ROW].status,
                         FacilityListItem.ITEM_REMOVED)
        self.assertEqual(self.items[CLEAN_ROW].status,
                         FacilityListItem.PARSED)
        self.process.assert_called_once()
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].subject, 'Edited subject')
        self.assertEqual(mail.outbox[0].body, 'Edited body')
        record = ListModeration.objects.get(facility_list=self.list)
        self.assertEqual(record.mode, ListModeration.GUIDED)
        self.assertEqual(record.rows_removed, 1)
        self.assertEqual(record.decided_by, self.moderator)

        # The "list complete" email that follows processing is not a
        # second email to the contributor.
        notify_facility_list_complete(self.list.id)
        self.assertEqual(len(mail.outbox), 1)

        with self.assertRaises(ModerationError):
            list_moderation.decide(
                self.list, ListModeration.REJECTED, self.moderator)

    def test_rows_with_notes_are_for_review_and_unread_rows_apart(self):
        unread = FacilityListItem.objects.create(
            source=self.source, row_index=3, raw_data='"x"',
            sector=[], status=FacilityListItem.ERROR_PARSING)
        self.submit()
        ListErrorTag.objects.filter(code='address_po_box').update(
            is_critical=False)
        payload = list_moderation.moderation_payload(self.list)
        rows = {r['id']: r for r in payload['rows']}
        # Every finding is a tag. One that is not critical is enough to
        # put the row in front of the moderator.
        row = rows[self.items[PO_BOX_ROW].id]
        self.assertEqual(row['section'], 'review')
        self.assertEqual(row['notes'], [])
        self.assertEqual(
            [(t['code'], t['is_critical']) for t in row['tags']],
            [('address_po_box', False)])
        self.assertEqual(rows[unread.id]['section'], 'unread')
        self.assertEqual(payload['counts']['review'], 1)
        self.assertEqual(payload['counts']['unread'], 1)
        self.assertEqual(payload['counts']['remove'], 0)
        self.assertEqual(payload['counts']['load'], 2)

        # "Approve" on the row records that a moderator has read it.
        list_moderation.set_tags(
            self.list, [row['id']], list_moderation.REVIEWED_TAG, 'add',
            self.moderator)
        row = self.rows()[row['id']]
        self.assertEqual(row['section'], 'approve')
        self.assertTrue(row['reviewed'])

        # A row still in review blocks the approval of the list: nothing
        # with an unread note goes onto OS Hub.
        list_moderation.set_tags(
            self.list, [row['id']], list_moderation.REVIEWED_TAG,
            'remove', self.moderator)
        with self.assertRaises(ModerationError):
            list_moderation.decide(
                self.list, ListModeration.APPROVED, self.moderator)
        list_moderation.set_tags(
            self.list, [row['id']], list_moderation.REVIEWED_TAG, 'add',
            self.moderator)
        record = list_moderation.decide(
            self.list, ListModeration.APPROVED, self.moderator)
        self.assertEqual(record.rows_approved, 3)
        unread.refresh_from_db()
        self.assertEqual(unread.status, FacilityListItem.ERROR_PARSING)

    def test_recheck_shows_which_errors_remain(self):
        run = self.submit()
        flagged = self.items[PO_BOX_ROW]
        self.assertEqual(self.rows()[flagged.id]['section'], 'remove')
        # The contributor's address is corrected after the first checks.
        flagged.raw_json = {**flagged.raw_json,
                            'address': '41 Mirpur Road, Dhaka 1216'}
        flagged.save()
        clean = self.items[CLEAN_ROW]
        clean.raw_json = {**clean.raw_json, 'address': 'PO Box 9, Hanoi'}
        clean.save()

        self.client.force_authenticate(self.moderator)
        response = self.client.post(self.url('recheck/'), {}, format='json')
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload['recheck']['status'], 'complete')
        self.assertEqual(payload['recheck']['summary'],
                         {'remain': 0, 'cleared': 1, 'new': 1})
        rows = {r['id']: r for r in payload['rows']}
        tag = [t for t in rows[flagged.id]['tags']
               if t['code'] == 'address_po_box'][0]
        # Nothing is deleted for the moderator: the tag is marked.
        self.assertEqual(tag['recheck'], 'cleared')
        self.assertEqual(rows[flagged.id]['section'], 'remove')
        self.assertEqual(rows[clean.id]['section'], 'remove')
        # The contributor's own review run is still the list's latest.
        self.assertEqual(self.list.cleaning_runs.count(), 1)
        self.assertEqual(self.list.cleaning_runs.first().id, run.id)

        self.client.post(self.url('recheck/'), {}, format='json')
        response = self.client.post(self.url('recheck/'), {}, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('limit', str(response.json()))

    def test_reject_loads_nothing(self):
        self.submit()
        list_moderation.decide(
            self.list, ListModeration.REJECTED, self.moderator,
            reason='Most addresses are incomplete.')
        self.list.refresh_from_db()
        self.source.refresh_from_db()
        self.assertEqual(self.list.status, FacilityList.REJECTED)
        self.assertFalse(self.source.is_active)
        self.process.assert_not_called()
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('Most addresses are incomplete.',
                      mail.outbox[0].body)
        self.assertFalse(FacilityListItem.objects.filter(
            source=self.source,
            status=FacilityListItem.ITEM_REMOVED).exists())

    def test_list_complete_email_still_sent_for_other_lists(self):
        notify_facility_list_complete(self.list.id)
        self.assertEqual(len(mail.outbox), 1)

    def test_endpoints_are_for_moderators(self):
        self.submit()
        self.client.force_authenticate(self.user)
        self.assertEqual(self.client.get(self.url()).status_code, 403)
        self.assertEqual(
            self.client.post(self.url('decide/'),
                             {'decision': 'approve'},
                             format='json').status_code, 403)
        self.client.force_authenticate(self.moderator)
        response = self.client.get(self.url())
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data['columns'], [
            'country', 'name', 'address', 'number_of_workers'])
        self.assertEqual(data['counts']['total'], 3)
        self.assertEqual(data['counts']['remove'], 1)

    def test_tag_rows_preview_and_decide_over_the_api(self):
        self.submit()
        self.client.force_authenticate(self.moderator)
        item = self.items[CLEAN_ROW]
        response = self.client.post(self.url('tag-rows/'), {
            'item_ids': [item.id], 'tag': 'multiple_addresses',
            'action': 'add'}, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['counts']['remove'], 2)
        preview = self.client.post(
            self.url('email-preview/'), {'decision': 'approve'},
            format='json').json()
        self.assertIn('Multiple addresses in one row', preview['body'])
        response = self.client.post(self.url('decide/'), {
            'decision': 'approve', 'subject': preview['subject'],
            'body': preview['body']}, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['state'], 'decided')
        self.assertEqual(len(mail.outbox), 1)

    def test_remove_a_row_by_hand_put_it_back_and_log_both(self):
        self.submit()
        self.client.force_authenticate(self.moderator)
        item = self.items[CLEAN_ROW]
        body = {'item_ids': [item.id], 'tag': 'removed_by_moderator'}
        data = self.client.post(self.url('tag-rows/'), {
            **body, 'action': 'add'}, format='json').json()
        self.assertTrue(data['rows'][0]['removed'])
        self.assertEqual(data['rows'][0]['section'], 'remove')
        self.assertEqual(data['counts']['removed'], 1)
        self.assertEqual(data['counts']['remove'], 1)
        preview = self.client.post(
            self.url('email-preview/'), {'decision': 'approve'},
            format='json').json()
        self.assertIn('Removed by a moderator', preview['body'])
        data = self.client.post(self.url('tag-rows/'), {
            **body, 'action': 'remove'}, format='json').json()
        self.assertFalse(data['rows'][0]['removed'])
        self.assertEqual(data['counts']['removed'], 0)
        self.assertEqual(
            [e['action'] for e in data['log']], ['deleted', 'added'])
        self.assertEqual(data['log'][0]['by'], self.moderator.email)
        self.assertEqual(
            len(self.client.get(self.url()).json()['log']), 2)

    @override_switch(GUIDED_SWITCH, active=False)
    def test_switch_off(self):
        self.client.force_authenticate(self.moderator)
        self.assertEqual(self.client.get(self.url()).status_code, 400)

    def test_tag_wording_is_editable(self):
        self.client.force_authenticate(self.moderator)
        response = self.client.post('/api/list-moderation/tags/', {
            'code': 'address_po_box', 'email_text': 'New wording.',
            'is_critical': False}, format='json')
        self.assertEqual(response.status_code, 200)
        tag = ListErrorTag.objects.get(code='address_po_box')
        self.assertEqual(tag.email_text, 'New wording.')
        self.assertFalse(tag.is_critical)
        # A tag that is no longer critical no longer holds a row back:
        # the row is shown for review, and loads with the list.
        self.submit()
        self.assertEqual(
            self.rows()[self.items[PO_BOX_ROW].id]['section'], 'review')
        response = self.client.post('/api/list-moderation/tags/', {
            'code': 'wrong_sector', 'label': 'Wrong sector',
            'email_text': 'Check the sector.'}, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(
            ListErrorTag.objects.filter(code='wrong_sector').exists())


@override_switch(AUTO_SWITCH, active=True)
class AutoApprovalTest(ListModerationTestBase):
    def auto_approve(self):
        run = self.submit()
        return list_moderation.on_run_closed(run.id)

    def test_a_value_edited_in_the_review_still_waits_for_a_moderator(
            self):
        run = start_run(self.list)
        held = self.items[PO_BOX_ROW]
        finding = run.suggestions.get(
            facility_list_item=held, code='address_po_box')
        record_decisions(run, [{
            'id': finding.id, 'decision': ListCleaningSuggestion.EDITED,
            'value': 'Dhaka'}], self.user)
        submit_run(run, self.user)
        list_moderation.on_run_closed(run.id)
        held.refresh_from_db()
        # The edit is kept, but nothing checked it, so the row is held.
        self.assertEqual(held.address, 'Dhaka')
        self.assertEqual(held.status, FacilityListItem.ITEM_REMOVED)
        self.assertEqual(held.pending_row.state, ListPendingRow.PENDING)
        row = self.rows()[held.id]
        self.assertEqual([t['code'] for t in row['tags']],
                         ['address_po_box'])
        self.assertIn('changed this in their review',
                      row['tags'][0]['note'])
        self.assertEqual(row['edits'], [{
            'field': 'address', 'old': 'PO Box 41, Dhaka',
            'new': 'Dhaka', 'where': 'review'}])

    def test_renaming_one_repeated_name_sends_the_other_to_a_moderator(
            self):
        # Two rows with one name at different addresses.
        first, second = self.items[CLEAN_ROW], self.items[2]
        for item in (first, second):
            item.name = 'Same Name Mills'
            item.raw_json['name'] = 'Same Name Mills'
            item.raw_data = item.raw_data.replace(
                item.raw_data.split('","')[1], 'Same Name Mills')
            item.save()
        self.auto_approve()
        tagged = {i.id: [t['code'] for t in self.rows()[i.id]['tags']]
                  for i in (first, second)}
        self.assertEqual(tagged, {first.id: ['repeated_names'],
                                  second.id: ['repeated_names']})
        self.assertEqual(list_moderation.queue()['rows'], [])
        result = list_moderation.fix_pending_row(
            self.list, first.id, {'name': 'Same Name Mills - Unit A'},
            self.user)
        # The other row was never touched, but its name is unique now.
        self.assertEqual(result['also_sent'], [second.id])
        waiting = {r['id']: r for r in list_moderation.queue()['rows']}
        self.assertIn('no longer repeated',
                      waiting[second.id]['pending']['ask_note'])
        # Neither row is on OS Hub until a moderator clears the tag.
        second.refresh_from_db()
        self.assertEqual(second.status, FacilityListItem.ITEM_REMOVED)

    def test_possible_duplicates_are_held_and_one_is_kept(self):
        # The same location written twice: "Ltd" and capitals differ.
        first, second = self.items[CLEAN_ROW], self.items[2]
        for item, name in ((first, 'Sunrise Mills Ltd'),
                           (second, 'SUNRISE MILLS')):
            item.name = name
            item.address = '12 Industrial Estate Road, Tiruppur 641604'
            item.raw_json.update(name=name, address=item.address)
            item.raw_data = f'"India","{name}","{item.address}","300"'
            item.save()
        self.auto_approve()
        rows = self.rows()
        for item in (first, second):
            item.refresh_from_db()
            self.assertEqual(item.status, FacilityListItem.ITEM_REMOVED)
            self.assertIn('possible_duplicate',
                          [t['code'] for t in rows[item.id]['tags']])
        # The moderator keeps the first and removes the second.
        result = list_moderation.set_tags(
            self.list, [first.id], 'possible_duplicate', 'remove',
            self.moderator)
        self.assertEqual(result['released'], [first.id])
        list_moderation.set_tags(
            self.list, [second.id], 'removed_by_moderator', 'add',
            self.moderator)
        second.refresh_from_db()
        self.assertEqual(second.pending_row.state, ListPendingRow.REMOVED)
        self.assertEqual(second.status, FacilityListItem.ITEM_REMOVED)
        shown = list_moderation.pending_payload(self.list)
        self.assertNotIn(second.id, [r['id'] for r in shown['rows']])
        # The contributor is shown it as removed, with the reason.
        self.assertEqual([r['id'] for r in shown['removed']], [second.id])
        self.assertEqual(
            [t['code'] for t in shown['removed'][0]['tags']],
            ['possible_duplicate'])
        # Putting it back makes it pending again, not live.
        list_moderation.set_tags(
            self.list, [second.id], 'removed_by_moderator', 'remove',
            self.moderator)
        second.refresh_from_db()
        self.assertEqual(second.pending_row.state, ListPendingRow.PENDING)
        self.assertEqual(second.status, FacilityListItem.ITEM_REMOVED)

    def test_staff_see_every_list_and_every_pending_row(self):
        self.auto_approve()
        self.client.force_authenticate(self.moderator)
        data = self.client.get('/api/list-moderation/lists/').json()
        entry = [e for e in data['lists']
                 if e['id'] == self.list.id][0]
        self.assertEqual(entry['status'], 'APPROVED')
        self.assertEqual(entry['mode'], 'auto')
        self.assertEqual(entry['rows'], len(self.items))
        self.assertGreater(entry['pending'], 0)
        self.assertEqual(entry['sent'], 0)
        self.assertEqual(entry['tagged'], entry['pending'])
        found = self.client.get(
            '/api/list-moderation/lists/?search=no-such-list').json()
        self.assertEqual(found['lists'], [])
        sent = self.client.get('/api/list-moderation/queue/').json()
        self.assertEqual(sent['rows'], [])
        every = self.client.get(
            '/api/list-moderation/queue/?scope=pending').json()
        self.assertEqual(len(every['rows']), entry['pending'])
        self.client.force_authenticate(self.stranger)
        self.assertEqual(self.client.get(
            '/api/list-moderation/lists/').status_code, 403)

    def test_clean_rows_load_and_flagged_rows_are_pending(self):
        record = self.auto_approve()
        self.assertIsNotNone(record)
        self.list.refresh_from_db()
        self.assertEqual(self.list.status, FacilityList.APPROVED)
        self.assertIsNone(self.list.status_change_by)
        self.assertEqual(record.mode, ListModeration.AUTO)
        self.assertEqual(record.rows_pending, 1)
        held = self.items[PO_BOX_ROW]
        held.refresh_from_db()
        # Held with the status processing already skips: not on OS Hub.
        self.assertEqual(held.status, FacilityListItem.ITEM_REMOVED)
        self.assertEqual(held.pending_row.state, ListPendingRow.PENDING)
        self.items[CLEAN_ROW].refresh_from_db()
        self.assertEqual(self.items[CLEAN_ROW].status,
                         FacilityListItem.PARSED)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('pending', mail.outbox[0].body)

    def test_rows_with_notes_and_rows_sent_to_a_moderator_stay_pending(self):
        ListErrorTag.objects.filter(code='address_po_box').update(
            is_critical=False)
        record = self.auto_approve()
        held = self.items[PO_BOX_ROW]
        held.refresh_from_db()
        # Only a note on the row, and it is still not approved.
        self.assertEqual(record.rows_pending, 1)
        self.assertEqual(record.rows_approved, 2)
        self.assertEqual(held.status, FacilityListItem.ITEM_REMOVED)
        self.assertIn('Row 3', record.email_body)
        reasons = list_moderation.pending_payload(self.list)['rows'][0]
        self.assertEqual([t['code'] for t in reasons['tags']],
                         ['address_po_box'])

        # The contributor fixes the address and sends it to a moderator:
        # the fix alone does not release it.
        list_moderation.ask_moderator(self.list, held.id, self.user)
        result = list_moderation.fix_pending_row(
            self.list, held.id,
            {'address': '41 Mirpur Road, Dhaka 1216'}, self.user)
        self.assertFalse(result['released'])
        held.refresh_from_db()
        self.assertEqual(held.status, FacilityListItem.ITEM_REMOVED)

        # The moderator reads the note and approves the row.
        result = list_moderation.set_tags(
            self.list, [held.id], list_moderation.REVIEWED_TAG, 'add',
            self.moderator)
        self.assertEqual(result['released'], [held.id])
        held.refresh_from_db()
        self.assertEqual(held.status, FacilityListItem.PARSED)

    @override_switch(AUTO_SWITCH, active=False)
    def test_switch_off_leaves_the_list_for_a_moderator(self):
        self.assertIsNone(self.auto_approve())
        self.list.refresh_from_db()
        self.assertEqual(self.list.status, FacilityList.PENDING)

    def test_incomplete_checks_leave_the_list_for_a_moderator(self):
        run = self.submit()
        run.pipeline = {'degraded': True, 'model_error_rows': [3]}
        run.save(update_fields=['pipeline'])
        self.assertIsNone(list_moderation.on_run_closed(run.id))
        self.list.refresh_from_db()
        self.assertEqual(self.list.status, FacilityList.PENDING)

    def test_contributor_fix_goes_to_a_moderator_not_onto_os_hub(self):
        self.auto_approve()
        held = self.items[PO_BOX_ROW]
        calls = self.process.call_count
        # Still a PO box: the row stays with the contributor.
        result = list_moderation.fix_pending_row(
            self.list, held.id, {'address': 'PO Box 99, Dhaka'},
            self.user)
        self.assertFalse(result['sent'])
        self.assertIn('still find', ' '.join(result['errors']))
        self.assertEqual(list_moderation.queue()['rows'], [])
        # The rules find nothing more: a moderator has the last word.
        result = list_moderation.fix_pending_row(
            self.list, held.id,
            {'address': '14 Mirpur Road, Dhaka 1216'}, self.user)
        self.assertTrue(result['sent'], result['errors'])
        self.assertFalse(result['released'])
        self.assertEqual(self.process.call_count, calls)
        held.refresh_from_db()
        self.assertEqual(held.status, FacilityListItem.ITEM_REMOVED)
        self.assertEqual(held.address, '14 Mirpur Road, Dhaka 1216')
        self.assertEqual(held.pending_row.state, ListPendingRow.PENDING)
        self.assertEqual([t['code'] for t in result['row']['tags']],
                         ['address_po_box'])
        waiting = list_moderation.queue()['rows']
        self.assertEqual([r['id'] for r in waiting], [held.id])
        note = waiting[0]['pending']['ask_note']
        self.assertEqual(waiting[0]['edits'], [{
            'field': 'address', 'old': 'PO Box 41, Dhaka',
            'new': '14 Mirpur Road, Dhaka 1216', 'where': 'pending'}])
        self.assertIn('14 Mirpur Road', note)
        self.assertIn('no longer find', note)
        # The moderator deletes the tag and the row goes onto OS Hub.
        result = list_moderation.set_tags(
            self.list, [held.id], 'address_po_box', 'remove',
            self.moderator)
        self.assertEqual(result['released'], [held.id])
        held.refresh_from_db()
        self.assertEqual(held.status, FacilityListItem.PARSED)
        self.assertEqual(held.pending_row.released_how,
                         ListPendingRow.MODERATOR)

    def test_tagging_a_live_row_pulls_it_back_to_pending(self):
        self.auto_approve()
        live = next(i for i in self.items
                    if i.status == FacilityListItem.PARSED)
        result = list_moderation.set_tags(
            self.list, [live.id], 'spelling_name', 'add', self.moderator)
        self.assertEqual(result['held'], [live.id])
        live.refresh_from_db()
        self.assertEqual(live.status, FacilityListItem.ITEM_REMOVED)
        self.assertEqual(live.pending_row.state, ListPendingRow.PENDING)
        self.assertEqual(result['rows'][0]['section'], 'remove')
        # Deleting the tag puts it back on OS Hub.
        result = list_moderation.set_tags(
            self.list, [live.id], 'spelling_name', 'remove',
            self.moderator)
        self.assertEqual(result['released'], [live.id])
        live.refresh_from_db()
        self.assertEqual(live.status, FacilityListItem.PARSED)

    def test_ask_a_moderator_then_tag_deleted_releases_the_row(self):
        self.auto_approve()
        held = self.items[PO_BOX_ROW]
        list_moderation.ask_moderator(
            self.list, held.id, self.user, note='This is the real address')
        waiting = list_moderation.queue()['rows']
        self.assertEqual([r['id'] for r in waiting], [held.id])
        self.assertEqual(waiting[0]['pending']['ask_note'],
                         'This is the real address')
        result = list_moderation.set_tags(
            self.list, [held.id], 'address_po_box', 'remove',
            self.moderator)
        self.assertEqual(result['released'], [held.id])
        held.refresh_from_db()
        self.assertEqual(held.status, FacilityListItem.PARSED)
        self.assertEqual(held.pending_row.review_outcome,
                         ListPendingRow.RELEASED)
        self.assertEqual(list_moderation.queue()['rows'], [])

    def test_moderator_keeps_the_tag(self):
        self.auto_approve()
        held = self.items[PO_BOX_ROW]
        list_moderation.ask_moderator(self.list, held.id, self.user)
        row = list_moderation.keep_pending(
            self.list, held.id, self.moderator)
        self.assertEqual(row['pending']['review_outcome'], 'kept')
        held.refresh_from_db()
        self.assertEqual(held.status, FacilityListItem.ITEM_REMOVED)
        self.assertEqual(list_moderation.queue()['rows'], [])

    def test_owner_endpoints(self):
        self.auto_approve()
        held = self.items[PO_BOX_ROW]
        self.client.force_authenticate(self.stranger)
        self.assertEqual(
            self.client.get(self.url('pending/')).status_code, 404)
        self.client.force_authenticate(self.user)
        data = self.client.get(self.url('pending/')).json()
        self.assertEqual(data['counts']['pending'], 1)
        self.assertEqual(data['rows'][0]['id'], held.id)
        status = self.client.get(self.url('status/')).json()
        self.assertEqual(status['pending_count'], 1)
        self.assertFalse(status['can_moderate'])
        response = self.client.post(self.url('pending-ask/'), {
            'item_id': held.id, 'note': 'please look'}, format='json')
        self.assertEqual(response.status_code, 200)
        response = self.client.post(self.url('pending-fix/'), {
            'item_id': held.id,
            'values': {'address': '14 Mirpur Road, Dhaka 1216'}},
            format='json')
        self.assertEqual(response.status_code, 200)
        # A fix goes to a moderator; it never releases the row itself.
        self.assertFalse(response.json()['released'])
        self.assertTrue(response.json()['sent'])
        # The contributor cannot reach the moderator endpoints.
        self.assertEqual(
            self.client.post(self.url('pending-keep/'),
                             {'item_id': held.id},
                             format='json').status_code, 403)

    def test_report_counts_overrides(self):
        self.auto_approve()
        held = self.items[PO_BOX_ROW]
        list_moderation.set_tags(
            self.list, [held.id], 'address_po_box', 'remove',
            self.moderator)
        report = list_moderation.report()
        self.assertEqual(report['totals']['lists_auto'], 1)
        self.assertEqual(report['totals']['overrides'], 1)
        self.assertEqual(report['totals']['rows_live'], 3)
        by_code = {t['code']: t for t in report['tags']}
        self.assertEqual(
            by_code['address_po_box']['deleted_by_moderator'], 1)
