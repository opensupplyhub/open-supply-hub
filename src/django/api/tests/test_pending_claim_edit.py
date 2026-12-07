import json
from datetime import date
from unittest.mock import patch

from api.constants import (
    FacilityClaimReviewNoteTypes,
    FacilityClaimStatuses,
)
from api.isic_taxonomy.revisions import isic_entry
from api.models import (
    Contributor,
    Facility,
    FacilityClaim,
    FacilityClaimAttachments,
    FacilityClaimReviewNote,
    FacilityList,
    FacilityListItem,
    FacilityMatch,
    Source,
    User,
)
from rest_framework.test import APITestCase
from waffle.testutils import override_switch

from django.contrib.gis.geos import Point
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings

# Minimal valid file contents for each allowed attachment type.
PNG_BYTES = (
    b'\x89PNG\r\n\x1a\n' + b'\x00' * 64
)
PDF_BYTES = b'%PDF-1.4\n%fake minimal pdf\n' + b'\x00' * 32
JPEG_BYTES = b'\xff\xd8\xff\xe0' + b'\x00' * 64
HTML_BYTES = b'<html><script>alert(1)</script></html>'


def make_png(name='document.png'):
    return SimpleUploadedFile(name, PNG_BYTES, content_type='image/png')


def make_pdf(name='document.pdf'):
    return SimpleUploadedFile(name, PDF_BYTES, content_type='application/pdf')


class PendingClaimEditTest(APITestCase):
    def setUp(self):
        self.email = 'claimant@example.com'
        self.password = 'example123'
        self.user = User.objects.create(email=self.email)
        self.user.set_password(self.password)
        self.user.save()

        self.contributor = Contributor.objects.create(
            name='Claimant Contributor', admin=self.user
        )

        self.other_email = 'other@example.com'
        self.other_user = User.objects.create(email=self.other_email)
        self.other_user.set_password(self.password)
        self.other_user.save()

        self.other_contributor = Contributor.objects.create(
            name='Other Contributor', admin=self.other_user
        )

        self.superuser_email = 'admin@example.com'
        self.superuser = User.objects.create_superuser(
            email=self.superuser_email, password=self.password
        )

        self.facility_list = FacilityList.objects.create(
            header='header', file_name='one', name='list'
        )
        self.source = Source.objects.create(
            facility_list=self.facility_list,
            source_type=Source.LIST,
            is_active=True,
            is_public=True,
            contributor=self.contributor,
        )
        self.list_item = FacilityListItem.objects.create(
            name='name',
            address='address',
            country_code='US',
            sector=['Apparel'],
            source=self.source,
            row_index=1,
            status=FacilityListItem.CONFIRMED_MATCH,
        )
        self.facility = Facility.objects.create(
            name='name',
            address='address',
            country_code='US',
            location=Point(0, 0),
            created_from=self.list_item,
        )
        FacilityMatch.objects.create(
            status=FacilityMatch.CONFIRMED,
            facility=self.facility,
            results='',
            facility_list_item=self.list_item,
        )

        self.claim = FacilityClaim.objects.create(
            facility=self.facility,
            contributor=self.contributor,
            contact_person='Original Name',
            job_title='Original Title',
            status=FacilityClaimStatuses.PENDING,
        )

        self.pending_url = f'/api/facility-claims/{self.claim.id}/pending/'
        self.attachments_url = (
            f'/api/facility-claims/{self.claim.id}/attachments/'
        )

    def login(self, email=None):
        self.client.post(
            '/user-login/',
            {'email': email or self.email, 'password': self.password},
            format='json',
        )

    def add_attachment(self, name='existing.png'):
        return FacilityClaimAttachments.objects.create(
            claim=self.claim,
            file_name=name,
            claim_attachment=make_png(name),
        )

    # ------------------------------------------------------------------
    # Guard matrix: PATCH /pending/
    # ------------------------------------------------------------------

    @override_switch('claim_a_facility', active=True)
    def test_patch_requires_login(self):
        response = self.client.patch(
            self.pending_url, {'your_name': 'New'}, format='json'
        )
        self.assertEqual(401, response.status_code)

    @override_switch('claim_a_facility', active=True)
    def test_owner_can_patch_pending_claim(self):
        self.login()
        response = self.client.patch(
            self.pending_url,
            {'your_name': 'Updated Name', 'your_title': 'Updated Title'},
            format='json',
        )
        self.assertEqual(200, response.status_code)

        self.claim.refresh_from_db()
        self.assertEqual('Updated Name', self.claim.contact_person)
        self.assertEqual('Updated Title', self.claim.job_title)

    @override_switch('claim_a_facility', active=True)
    def test_partial_update_leaves_other_fields_untouched(self):
        self.login()
        response = self.client.patch(
            self.pending_url, {'your_name': 'Only Name'}, format='json'
        )
        self.assertEqual(200, response.status_code)

        self.claim.refresh_from_db()
        self.assertEqual('Only Name', self.claim.contact_person)
        self.assertEqual('Original Title', self.claim.job_title)

    @override_switch('claim_a_facility', active=True)
    def test_null_clears_optional_numeric_and_date_fields(self):
        # In a partial PATCH omitted means "unchanged", so null is the
        # only way a claimant can clear these values (e.g. unchecking
        # an emissions section in the edit UI).
        self.claim.energy_coal = 1000
        self.claim.opening_date = date(2020, 1, 1)
        self.claim.estimated_annual_throughput = 5000
        self.claim.facility_workers_count = '50'
        self.claim.save()

        self.login()
        response = self.client.patch(
            self.pending_url,
            {
                'energy_coal': None,
                'opening_date': None,
                'estimated_annual_throughput': None,
                'number_of_workers': None,
            },
            format='json',
        )
        self.assertEqual(200, response.status_code)

        self.claim.refresh_from_db()
        self.assertIsNone(self.claim.energy_coal)
        self.assertIsNone(self.claim.opening_date)
        self.assertIsNone(self.claim.estimated_annual_throughput)
        self.assertIsNone(self.claim.facility_workers_count)

        self.assertIsNone(response.data['energy_coal'])
        self.assertIsNone(response.data['opening_date'])
        self.assertIsNone(response.data['estimated_annual_throughput'])
        self.assertIsNone(response.data['number_of_workers'])

    @override_switch('claim_a_facility', active=True)
    def test_null_is_rejected_for_non_clearable_fields(self):
        self.login()
        response = self.client.patch(
            self.pending_url, {'your_name': None}, format='json'
        )
        self.assertEqual(400, response.status_code)

        self.claim.refresh_from_db()
        self.assertEqual('Original Name', self.claim.contact_person)

    @override_switch('claim_a_facility', active=True)
    def test_stranger_gets_404_not_403(self):
        self.login(self.other_email)
        response = self.client.patch(
            self.pending_url, {'your_name': 'Hacked'}, format='json'
        )
        self.assertEqual(404, response.status_code)

        self.claim.refresh_from_db()
        self.assertEqual('Original Name', self.claim.contact_person)

    @override_switch('claim_a_facility', active=True)
    def test_decided_claims_are_not_editable(self):
        self.login()
        for status in (
            FacilityClaimStatuses.APPROVED,
            FacilityClaimStatuses.DENIED,
            FacilityClaimStatuses.REVOKED,
        ):
            self.claim.status = status
            self.claim.save()
            response = self.client.patch(
                self.pending_url, {'your_name': 'Too Late'}, format='json'
            )
            self.assertEqual(404, response.status_code)

    @override_switch('claim_a_facility', active=True)
    def test_patch_rejects_invalid_url(self):
        self.login()
        response = self.client.patch(
            self.pending_url,
            {'your_business_website': 'not a url'},
            format='json',
        )
        self.assertEqual(400, response.status_code)

    @override_switch('claim_a_facility', active=True)
    def test_patch_cannot_change_status(self):
        self.login()
        response = self.client.patch(
            self.pending_url,
            {'your_name': 'Fine', 'status': FacilityClaimStatuses.APPROVED},
            format='json',
        )
        self.assertEqual(200, response.status_code)
        self.claim.refresh_from_db()
        self.assertEqual(FacilityClaimStatuses.PENDING, self.claim.status)

    # ------------------------------------------------------------------
    # GET /pending/
    # ------------------------------------------------------------------

    @override_switch('claim_a_facility', active=True)
    def test_get_pending_claim_uses_form_field_names(self):
        self.login()
        self.add_attachment()

        response = self.client.get(self.pending_url)
        self.assertEqual(200, response.status_code)
        data = json.loads(response.content)

        self.assertEqual('Original Name', data['your_name'])
        self.assertEqual('Original Title', data['your_title'])
        self.assertEqual(FacilityClaimStatuses.PENDING, data['status'])
        self.assertEqual(1, len(data['attachments']))
        attachment = data['attachments'][0]
        self.assertIn('id', attachment)
        self.assertIn('file_name', attachment)
        # No storage URL anywhere in the payload.
        self.assertNotIn('claim_attachment', attachment)

    # ------------------------------------------------------------------
    # ISIC values (OSDEV-3740)
    # ------------------------------------------------------------------

    @override_switch('claim_a_facility', active=True)
    def test_get_pending_claim_returns_stored_isic(self):
        self.claim.isic_4 = [isic_entry('1410', '4')]
        self.claim.save()

        self.login()
        response = self.client.get(self.pending_url)

        self.assertEqual(200, response.status_code)
        data = json.loads(response.content)
        self.assertEqual([isic_entry('1410', '4')], data['isic_4'])
        self.assertIsNone(data['isic_5'])

    @override_switch('claim_a_facility', active=True)
    def test_patch_saves_isic_codes(self):
        self.login()
        response = self.client.patch(
            self.pending_url,
            {'isic_4': ['class:1410'], 'isic_5': ['class:1104']},
            format='json',
        )

        self.assertEqual(200, response.status_code)
        self.claim.refresh_from_db()
        self.assertEqual([isic_entry('1410', '4')], self.claim.isic_4)
        self.assertEqual([isic_entry('1104', '5')], self.claim.isic_5)
        self.assertEqual([isic_entry('1410', '4')], response.data['isic_4'])

    @override_switch('claim_a_facility', active=True)
    def test_patch_rejects_isic_values_that_are_not_codes(self):
        self.login()
        for value in (
            ['class:9999'],
            [{'value': 'class:1410', 'label': 'Manufacture of apparel'}],
        ):
            with self.subTest(value=value):
                response = self.client.patch(
                    self.pending_url, {'isic_4': value}, format='json'
                )
                self.assertEqual(400, response.status_code)
                self.assertIn('isic_4', response.json())

        self.claim.refresh_from_db()
        self.assertIsNone(self.claim.isic_4)

    @override_switch('claim_a_facility', active=True)
    def test_patch_empty_isic_list_clears_and_omitted_list_keeps(self):
        self.claim.isic_4 = [isic_entry('1410', '4')]
        self.claim.isic_5 = [isic_entry('1104', '5')]
        self.claim.save()

        self.login()
        response = self.client.patch(
            self.pending_url, {'isic_4': []}, format='json'
        )

        self.assertEqual(200, response.status_code)
        self.claim.refresh_from_db()
        self.assertIsNone(self.claim.isic_4)
        self.assertEqual([isic_entry('1104', '5')], self.claim.isic_5)

    @override_switch('claim_a_facility', active=True)
    def test_unchanged_isic_is_not_a_change(self):
        from django.core import mail as django_mail

        # The edit form sends both lists on every save: empty for a claim
        # without ISIC, the stored codes for a claim with them.
        self.claim.isic_5 = [isic_entry('1104', '5')]
        self.claim.save()

        self.login()
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.patch(
                self.pending_url,
                {
                    'your_name': 'Original Name',
                    'isic_4': [],
                    'isic_5': ['class:1104'],
                },
                format='json',
            )

        self.assertEqual(200, response.status_code)
        self.claim.refresh_from_db()
        self.assertIsNone(self.claim.isic_4)
        self.assertIsNone(self.claim.claimant_updated_at)
        self.assertEqual(0, len(django_mail.outbox))

    # ------------------------------------------------------------------
    # POST /attachments/
    # ------------------------------------------------------------------

    @override_switch('claim_a_facility', active=True)
    def test_owner_can_add_attachments(self):
        self.login()
        response = self.client.post(
            self.attachments_url,
            {'files': [make_png(), make_pdf()]},
            format='multipart',
        )
        self.assertEqual(200, response.status_code)
        self.assertEqual(
            2,
            FacilityClaimAttachments.objects.filter(
                claim=self.claim
            ).count(),
        )

    @override_switch('claim_a_facility', active=True)
    def test_attachment_keys_are_opaque(self):
        self.login()
        self.client.post(
            self.attachments_url,
            {'files': [make_png('my-passport-jane-doe.png')]},
            format='multipart',
        )
        attachment = FacilityClaimAttachments.objects.get(claim=self.claim)
        # Original name preserved for display...
        self.assertEqual('my-passport-jane-doe.png', attachment.file_name)
        # ...but never in the storage key.
        self.assertNotIn('passport', attachment.claim_attachment.name)
        self.assertNotIn('jane', attachment.claim_attachment.name)
        self.assertTrue(
            attachment.claim_attachment.name.endswith('.png')
        )

    @override_switch('claim_a_facility', active=True)
    def test_attachment_cap_applies_to_claim_lifetime(self):
        self.login()
        for i in range(19):
            self.add_attachment(name=f'file-{i}.png')

        # 19 existing + 2 new exceeds the cap of 20.
        response = self.client.post(
            self.attachments_url,
            {'files': [make_png('a.png'), make_png('b.png')]},
            format='multipart',
        )
        self.assertEqual(400, response.status_code)

        # 19 existing + 1 new is allowed.
        response = self.client.post(
            self.attachments_url,
            {'files': [make_png('a.png')]},
            format='multipart',
        )
        self.assertEqual(200, response.status_code)

    @override_switch('claim_a_facility', active=True)
    def test_attachment_content_must_match_extension(self):
        self.login()
        fake_pdf = SimpleUploadedFile(
            'report.pdf', HTML_BYTES, content_type='application/pdf'
        )
        response = self.client.post(
            self.attachments_url,
            {'files': [fake_pdf]},
            format='multipart',
        )
        self.assertEqual(400, response.status_code)
        self.assertEqual(
            0,
            FacilityClaimAttachments.objects.filter(
                claim=self.claim
            ).count(),
        )

    @override_switch('claim_a_facility', active=True)
    def test_attachment_extension_allowlist(self):
        self.login()
        executable = SimpleUploadedFile(
            'malware.exe', b'MZ' + b'\x00' * 32,
            content_type='application/octet-stream',
        )
        response = self.client.post(
            self.attachments_url,
            {'files': [executable]},
            format='multipart',
        )
        self.assertEqual(400, response.status_code)

    @override_switch('claim_a_facility', active=True)
    def test_stranger_cannot_add_attachments(self):
        self.login(self.other_email)
        response = self.client.post(
            self.attachments_url,
            {'files': [make_png()]},
            format='multipart',
        )
        self.assertEqual(404, response.status_code)

    # ------------------------------------------------------------------
    # DELETE /attachments/{id}/
    # ------------------------------------------------------------------

    @override_switch('claim_a_facility', active=True)
    def test_owner_can_delete_own_attachment(self):
        self.login()
        attachment = self.add_attachment()
        response = self.client.delete(
            f'{self.attachments_url}{attachment.id}/'
        )
        self.assertEqual(200, response.status_code)
        self.assertFalse(
            FacilityClaimAttachments.objects.filter(
                pk=attachment.id
            ).exists()
        )

    @override_switch('claim_a_facility', active=True)
    def test_stranger_cannot_delete_attachment(self):
        attachment = self.add_attachment()
        self.login(self.other_email)
        response = self.client.delete(
            f'{self.attachments_url}{attachment.id}/'
        )
        self.assertEqual(404, response.status_code)
        self.assertTrue(
            FacilityClaimAttachments.objects.filter(
                pk=attachment.id
            ).exists()
        )

    # ------------------------------------------------------------------
    # GET /attachments/{id}/download/
    # ------------------------------------------------------------------

    @override_switch('claim_a_facility', active=True)
    def test_owner_can_download_attachment(self):
        self.login()
        attachment = self.add_attachment()
        response = self.client.get(
            f'{self.attachments_url}{attachment.id}/download/'
        )
        self.assertEqual(302, response.status_code)

    @override_switch('claim_a_facility', active=True)
    def test_superuser_can_download_attachment(self):
        attachment = self.add_attachment()
        self.login(self.superuser_email)
        response = self.client.get(
            f'{self.attachments_url}{attachment.id}/download/'
        )
        self.assertEqual(302, response.status_code)

    @override_switch('claim_a_facility', active=True)
    def test_stranger_cannot_download_attachment(self):
        attachment = self.add_attachment()
        self.login(self.other_email)
        response = self.client.get(
            f'{self.attachments_url}{attachment.id}/download/'
        )
        self.assertEqual(404, response.status_code)

    @override_switch('claim_a_facility', active=True)
    def test_anonymous_cannot_download_attachment(self):
        attachment = self.add_attachment()
        response = self.client.get(
            f'{self.attachments_url}{attachment.id}/download/'
        )
        self.assertEqual(401, response.status_code)

    @override_switch('claim_a_facility', active=True)
    def test_download_of_non_roman_filename_sends_header_safe_disposition(
        self
    ):
        '''
        OSDEV-3600: S3 rejected the presigned request outright when the
        Content-Disposition could not be encoded as ISO-8859-1.
        '''
        self.login()
        attachment = self.add_attachment(
            name='işyeri-açma-ve-çalıştırma-ruhsatı.png'
        )

        with patch(
            'api.helpers.attachment_download.default_storage'
        ) as storage:
            storage.url.return_value = 'https://example.test/signed'
            response = self.client.get(
                f'{self.attachments_url}{attachment.id}/download/'
            )

        self.assertEqual(302, response.status_code)
        disposition = storage.url.call_args.kwargs['parameters'][
            'ResponseContentDisposition'
        ]
        # Would raise UnicodeEncodeError before the fix.
        disposition.encode('latin-1')
        self.assertIn("filename*=UTF-8''", disposition)

    # ------------------------------------------------------------------
    # Moderator claim details payload
    # ------------------------------------------------------------------

    @override_switch('claim_a_facility', active=True)
    def test_claim_details_payload_has_no_storage_urls(self):
        self.add_attachment()
        self.login(self.superuser_email)
        response = self.client.get(
            f'/api/facility-claims/{self.claim.id}/'
        )
        self.assertEqual(200, response.status_code)
        data = json.loads(response.content)
        self.assertEqual(1, len(data['attachments']))
        self.assertNotIn('claim_attachment', data['attachments'][0])
        self.assertIn('id', data['attachments'][0])

    @override_switch('claim_a_facility', active=True)
    def test_claim_details_payload_has_storage_key_for_pipeline(self):
        # OSDEV-3374: the automated-claims pipeline reads attachments
        # directly from S3 via IAM, so the staff-facing details payload
        # carries the opaque object key (never a URL, never the
        # uploader's filename) plus claimant_updated_at for the
        # edited-since-processed check.
        attachment = self.add_attachment()
        self.login(self.superuser_email)
        response = self.client.get(
            f'/api/facility-claims/{self.claim.id}/'
        )
        self.assertEqual(200, response.status_code)
        data = json.loads(response.content)

        self.assertIn('claimant_updated_at', data)

        payload_attachment = data['attachments'][0]
        self.assertEqual(
            attachment.claim_attachment.name,
            payload_attachment['storage_key'],
        )
        self.assertNotIn('http', payload_attachment['storage_key'])
        # The claimant-facing payload must NOT expose the key.
        self.login()
        response = self.client.get(self.pending_url)
        self.assertNotIn(
            'storage_key', json.loads(response.content)['attachments'][0]
        )

    # ------------------------------------------------------------------
    # "Shown on profile" choices for website and phone (OSDEV-2680)
    # ------------------------------------------------------------------

    @override_switch('claim_a_facility', active=True)
    def test_get_pending_claim_returns_profile_visibility_choices(self):
        self.claim.facility_website_publicly_visible = True
        self.claim.save()

        self.login()
        response = self.client.get(self.pending_url)

        self.assertEqual(200, response.status_code)
        data = json.loads(response.content)
        self.assertTrue(data['facility_website_publicly_visible'])
        self.assertFalse(data['facility_phone_number_publicly_visible'])

    @override_switch('claim_a_facility', active=True)
    def test_patch_saves_profile_visibility_choices(self):
        self.login()
        response = self.client.patch(
            self.pending_url,
            {
                'facility_website_publicly_visible': True,
                'facility_phone_number_publicly_visible': True,
            },
            format='json',
        )
        self.assertEqual(200, response.status_code, response.content)

        self.claim.refresh_from_db()
        self.assertTrue(self.claim.facility_website_publicly_visible)
        self.assertTrue(self.claim.facility_phone_number_publicly_visible)

    @override_switch('claim_a_facility', active=True)
    def test_patch_without_visibility_choices_keeps_them(self):
        # A partial PATCH must not reset an omitted choice to the create
        # serializer's default of False.
        self.claim.facility_website_publicly_visible = True
        self.claim.facility_phone_number_publicly_visible = True
        self.claim.save()

        self.login()
        response = self.client.patch(
            self.pending_url, {'your_name': 'Only Name'}, format='json'
        )
        self.assertEqual(200, response.status_code, response.content)

        self.claim.refresh_from_db()
        self.assertTrue(self.claim.facility_website_publicly_visible)
        self.assertTrue(self.claim.facility_phone_number_publicly_visible)

    @override_switch('claim_a_facility', active=True)
    def test_claim_details_payload_has_profile_visibility_choices(self):
        self.claim.facility_website = 'https://facility.com'
        self.claim.facility_website_publicly_visible = True
        self.claim.facility_phone_number = '+1-555-1234'
        self.claim.save()

        self.login(self.superuser_email)
        response = self.client.get(
            f'/api/facility-claims/{self.claim.id}/'
        )

        self.assertEqual(200, response.status_code)
        data = json.loads(response.content)
        self.assertEqual('https://facility.com', data['facility_website'])
        self.assertTrue(data['facility_website_publicly_visible'])
        self.assertEqual('+1-555-1234', data['facility_phone_number'])
        self.assertFalse(data['facility_phone_number_publicly_visible'])

    # ------------------------------------------------------------------
    # Cascade fix (previously on_delete=PROTECT)
    # ------------------------------------------------------------------

    @override_switch('claim_a_facility', active=True)
    def test_deleting_claim_with_attachments_succeeds(self):
        attachment = self.add_attachment()
        # Under PROTECT this raised ProtectedError and aborted facility
        # deletion whenever a claim carried attachments.
        self.claim.delete()
        self.assertFalse(
            FacilityClaimAttachments.objects.filter(
                pk=attachment.id
            ).exists()
        )

    @override_switch('claim_a_facility', active=True)
    def test_failed_file_cleanup_reports_storage_key(self):
        # The post_delete cleanup fires after the row is gone, so the
        # report is the last record of which S3 object was orphaned —
        # it must carry the storage key, not just the attachment id.
        attachment = self.add_attachment()
        storage_key = attachment.claim_attachment.name
        # Captured before the delete: Django sets pk=None on the
        # instance delete() is called on.
        claim_id = self.claim.id
        attachment_id = attachment.id

        with patch(
            'django.db.models.fields.files.FieldFile.delete',
            side_effect=Exception('simulated storage outage'),
        ), patch('api.signals.report_error_to_rollbar') as report:
            self.claim.delete()

        report.assert_called_once()
        extra = report.call_args.kwargs['extra_data']
        self.assertEqual(storage_key, extra['storage_key'])
        self.assertEqual(attachment_id, extra['attachment_id'])
        self.assertEqual(claim_id, extra['claim_id'])
        self.assertEqual('existing.png', extra['file_name'])


class PendingClaimNotificationAndListTest(APITestCase):
    def setUp(self):
        self.email = 'claimant2@example.com'
        self.password = 'example123'
        self.user = User.objects.create(email=self.email)
        self.user.set_password(self.password)
        self.user.save()
        self.contributor = Contributor.objects.create(
            name='Claimant Two', admin=self.user
        )

        self.facility_list = FacilityList.objects.create(
            header='header', file_name='two', name='list-two'
        )
        self.source = Source.objects.create(
            facility_list=self.facility_list,
            source_type=Source.LIST,
            is_active=True,
            is_public=True,
            contributor=self.contributor,
        )
        self.list_item = FacilityListItem.objects.create(
            name='name two',
            address='address two',
            country_code='US',
            sector=['Apparel'],
            source=self.source,
            row_index=1,
            status=FacilityListItem.CONFIRMED_MATCH,
        )
        self.facility = Facility.objects.create(
            name='name two',
            address='address two',
            country_code='US',
            location=Point(0, 0),
            created_from=self.list_item,
        )
        FacilityMatch.objects.create(
            status=FacilityMatch.CONFIRMED,
            facility=self.facility,
            results='',
            facility_list_item=self.list_item,
        )
        self.claim = FacilityClaim.objects.create(
            facility=self.facility,
            contributor=self.contributor,
            contact_person='Someone',
            job_title='Something',
            status=FacilityClaimStatuses.PENDING,
        )
        self.pending_url = f'/api/facility-claims/{self.claim.id}/pending/'
        self.attachments_url = (
            f'/api/facility-claims/{self.claim.id}/attachments/'
        )
        self.claimed_url = '/api/facilities/claimed/'

    def login(self):
        self.client.post(
            '/user-login/',
            {'email': self.email, 'password': self.password},
            format='json',
        )

    @override_switch('claim_a_facility', active=True)
    def test_patch_stamps_claimant_updated_at_and_sends_email(self):
        from django.core import mail as django_mail

        self.login()
        self.assertIsNone(self.claim.claimant_updated_at)

        # The notification is deferred with transaction.on_commit;
        # TestCase never commits, so capture and execute the callbacks.
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.patch(
                self.pending_url, {'your_name': 'Someone Else'}, format='json'
            )
        self.assertEqual(200, response.status_code)

        self.claim.refresh_from_db()
        self.assertIsNotNone(self.claim.claimant_updated_at)

        self.assertEqual(1, len(django_mail.outbox))
        message = django_mail.outbox[0]
        self.assertIn(str(self.claim.id), message.subject)
        # Changed fields are named by their readable label, not the
        # model field name.
        self.assertIn('Updated Contact person', message.body)
        self.assertNotIn('contact_person', message.body)
        self.assertIn(
            f'/dashboard/claims/{self.claim.id}', message.body
        )
        # The notification carries names and a link, never documents.
        self.assertEqual([], message.attachments)

    @override_switch('claim_a_facility', active=True)
    def test_noop_patch_sends_no_email_and_no_stamp(self):
        from django.core import mail as django_mail

        self.login()
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.patch(
                self.pending_url, {'your_name': 'Someone'}, format='json'
            )
        self.assertEqual(200, response.status_code)
        self.claim.refresh_from_db()
        self.assertIsNone(self.claim.claimant_updated_at)
        self.assertEqual(0, len(django_mail.outbox))

    @override_switch('claim_a_facility', active=True)
    def test_visibility_change_is_described_in_the_notice(self):
        from django.core import mail as django_mail

        self.claim.facility_phone_number_publicly_visible = True
        self.claim.save()

        self.login()
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.patch(
                self.pending_url,
                {
                    'facility_website_publicly_visible': True,
                    'facility_phone_number_publicly_visible': False,
                },
                format='json',
            )
        self.assertEqual(200, response.status_code, response.content)

        self.assertEqual(1, len(django_mail.outbox))
        body = django_mail.outbox[0].body
        self.assertIn('Website shown on profile: No → Yes', body)
        self.assertIn('Phone number shown on profile: Yes → No', body)
        self.assertNotIn('facility_website_publicly_visible', body)

        # Moderators read the same lines in the claim review timeline.
        note = FacilityClaimReviewNote.objects.get(
            claim=self.claim,
            note_type=FacilityClaimReviewNoteTypes.CLAIMANT_UPDATE,
        )
        self.assertIn('Website shown on profile: No → Yes', note.note)
        self.assertIn('Phone number shown on profile: Yes → No', note.note)

    def test_notice_lines_use_the_claim_change_labels(self):
        from api.mail import describe_pending_claim_changes

        self.claim.point_of_contact_publicly_visible = True

        self.assertEqual(
            [
                'Updated Not_a_model_field',
                "Updated Contact person's job title",
                'Contact person shown on profile: No → Yes',
            ],
            describe_pending_claim_changes(
                self.claim,
                [
                    'point_of_contact_publicly_visible',
                    'job_title',
                    'Not_a_model_field',
                ],
            ),
        )

    @override_switch('claim_a_facility', active=True)
    def test_attachment_add_stamps_and_notifies(self):
        from django.core import mail as django_mail

        self.login()
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                self.attachments_url,
                {'files': [make_png('proof.png')]},
                format='multipart',
            )
        self.assertEqual(200, response.status_code)
        self.claim.refresh_from_db()
        self.assertIsNotNone(self.claim.claimant_updated_at)
        self.assertEqual(1, len(django_mail.outbox))
        self.assertIn('proof.png', django_mail.outbox[0].body)

    def message_claimant_as(self, author_email):
        """A message to the claimant, as the message-claimant action
        records it."""
        author = User.objects.create_superuser(
            email=author_email, password=self.password
        )
        FacilityClaimReviewNote.objects.create(
            claim=self.claim,
            author=author,
            note='Please send a clearer document.',
            note_type=FacilityClaimReviewNoteTypes.CLAIMANT_MESSAGE,
        )
        return author

    def notice_recipients(self):
        from django.core import mail as django_mail

        self.assertEqual(1, len(django_mail.outbox))
        return django_mail.outbox[0].to

    def edit_contact_person(self):
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.patch(
                self.pending_url, {'your_name': 'Someone Else'}, format='json'
            )
        self.assertEqual(200, response.status_code)

    @override_switch('claim_a_facility', active=True)
    @override_settings(
        NOTIFICATION_EMAIL_TO='notices@example.com',
        CLAIM_INBOX_EMAIL='claims@example.com',
    )
    def test_notice_goes_only_to_notification_address_before_feedback(self):
        self.login()
        self.edit_contact_person()
        self.assertEqual(['notices@example.com'], self.notice_recipients())

    @override_switch('claim_a_facility', active=True)
    @override_settings(
        NOTIFICATION_EMAIL_TO='notices@example.com',
        CLAIM_INBOX_EMAIL='claims@example.com',
    )
    def test_edit_after_moderator_message_also_reaches_claims_address(self):
        self.message_claimant_as('moderator@example.com')
        self.login()
        self.edit_contact_person()
        self.assertEqual(
            ['notices@example.com', 'claims@example.com'],
            self.notice_recipients(),
        )

    @override_switch('claim_a_facility', active=True)
    @override_settings(
        NOTIFICATION_EMAIL_TO='notices@example.com',
        CLAIM_INBOX_EMAIL='claims@example.com',
    )
    def test_new_document_after_moderator_message_reaches_claims_address(
        self,
    ):
        self.message_claimant_as('moderator@example.com')
        self.login()
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                self.attachments_url,
                {'files': [make_png('proof.png')]},
                format='multipart',
            )
        self.assertEqual(200, response.status_code)
        self.assertEqual(
            ['notices@example.com', 'claims@example.com'],
            self.notice_recipients(),
        )

    @override_switch('claim_a_facility', active=True)
    @override_settings(
        NOTIFICATION_EMAIL_TO='notices@example.com',
        CLAIM_INBOX_EMAIL='claims@example.com',
    )
    def test_removed_document_after_moderator_message_reaches_claims_address(
        self,
    ):
        from django.core import mail as django_mail

        self.message_claimant_as('moderator@example.com')
        self.login()
        with self.captureOnCommitCallbacks(execute=True):
            added = self.client.post(
                self.attachments_url,
                {'files': [make_png('proof.png')]},
                format='multipart',
            )
        self.assertEqual(200, added.status_code)
        attachment = FacilityClaimAttachments.objects.get(claim=self.claim)
        django_mail.outbox.clear()

        with self.captureOnCommitCallbacks(execute=True):
            removed = self.client.delete(
                f'{self.attachments_url}{attachment.id}/'
            )
        self.assertEqual(200, removed.status_code)
        self.assertEqual(
            ['notices@example.com', 'claims@example.com'],
            self.notice_recipients(),
        )

    @override_switch('claim_a_facility', active=True)
    @override_settings(
        NOTIFICATION_EMAIL_TO='notices@example.com',
        CLAIM_INBOX_EMAIL='claims@example.com',
        CLAIMS_AUTOMATION_ACCOUNT_EMAIL='Automation@Example.com',
    )
    def test_automation_message_alone_does_not_reach_claims_address(self):
        self.message_claimant_as('automation@example.com')
        self.login()
        self.edit_contact_person()
        self.assertEqual(['notices@example.com'], self.notice_recipients())

    @override_switch('claim_a_facility', active=True)
    @override_settings(
        NOTIFICATION_EMAIL_TO='notices@example.com',
        CLAIM_INBOX_EMAIL='claims@example.com',
        CLAIMS_AUTOMATION_ACCOUNT_EMAIL='automation@example.com',
    )
    def test_moderator_message_counts_beside_an_automation_message(self):
        self.message_claimant_as('automation@example.com')
        self.message_claimant_as('moderator@example.com')
        self.login()
        self.edit_contact_person()
        self.assertEqual(
            ['notices@example.com', 'claims@example.com'],
            self.notice_recipients(),
        )

    @override_switch('claim_a_facility', active=True)
    @override_settings(
        NOTIFICATION_EMAIL_TO='notices@example.com',
        CLAIM_INBOX_EMAIL='claims@example.com',
    )
    def test_internal_note_alone_does_not_reach_claims_address(self):
        moderator = User.objects.create_superuser(
            email='moderator@example.com', password=self.password
        )
        FacilityClaimReviewNote.objects.create(
            claim=self.claim,
            author=moderator,
            note='Looked at this.',
            note_type=FacilityClaimReviewNoteTypes.INTERNAL,
        )
        self.login()
        self.edit_contact_person()
        self.assertEqual(['notices@example.com'], self.notice_recipients())

    @override_switch('claim_a_facility', active=True)
    @override_settings(
        NOTIFICATION_EMAIL_TO='claims@example.com',
        CLAIM_INBOX_EMAIL='claims@example.com',
    )
    def test_notice_is_not_sent_twice_to_one_address(self):
        self.message_claimant_as('moderator@example.com')
        self.login()
        self.edit_contact_person()
        self.assertEqual(['claims@example.com'], self.notice_recipients())

    @override_switch('claim_a_facility', active=True)
    @override_settings(
        NOTIFICATION_EMAIL_TO='notices@example.com',
        CLAIM_INBOX_EMAIL='',
        CLAIM_FROM_EMAIL='claims@example.com',
    )
    def test_no_claims_inbox_configured_sends_to_notification_only(self):
        # The sender of claim emails is never used as a recipient.
        self.message_claimant_as('moderator@example.com')
        self.login()
        self.edit_contact_person()
        self.assertEqual(['notices@example.com'], self.notice_recipients())

    @override_switch('claim_a_facility', active=True)
    def test_claimed_list_defaults_to_approved_only(self):
        self.login()
        response = self.client.get(self.claimed_url)
        self.assertEqual(200, response.status_code)
        self.assertEqual(0, len(json.loads(response.content)))

    @override_switch('claim_a_facility', active=True)
    def test_claimed_list_statuses_param_includes_pending(self):
        self.login()
        response = self.client.get(
            f'{self.claimed_url}?statuses=PENDING,APPROVED'
        )
        self.assertEqual(200, response.status_code)
        data = json.loads(response.content)
        self.assertEqual(1, len(data))
        self.assertEqual(FacilityClaimStatuses.PENDING, data[0]['status'])
        self.assertIn('claimant_updated_at', data[0])

    @override_switch('claim_a_facility', active=True)
    def test_claimed_list_rejects_invalid_status(self):
        self.login()
        response = self.client.get(f'{self.claimed_url}?statuses=BOGUS')
        self.assertEqual(400, response.status_code)
