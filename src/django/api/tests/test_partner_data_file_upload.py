import os
from contextlib import contextmanager
from unittest.mock import Mock, patch

from django.contrib.gis.geos import Point
from django.contrib.messages.storage.fallback import FallbackStorage
from django.db import transaction
from django.test import RequestFactory, TestCase, override_settings

from api.admin import PartnerDataFileUploadAdmin, admin_site
from api.models.contributor.contributor import Contributor
from api.models.facility.facility import Facility
from api.models.facility.facility_list import FacilityList
from api.models.facility.facility_list_item import FacilityListItem
from api.models.moderation_event import ModerationEvent
from api.models.partner_data_file_upload import PartnerDataFileUpload
from api.models.partner_field import PartnerField
from api.models.source import Source
from api.models.user import User
from api.tests.test_data import geocoding_data
from api.partner_data_file_upload.batch import (
    submit_partner_data_file_upload_job,
    validate_aws_batch_prerequisites,
)
from api.partner_data_file_upload.errors import format_upload_processing_error
from api.partner_data_file_upload.parsing.parser import PartnerFieldSheetParser
from api.partner_data_file_upload.constants import (
    GOOGLE_SHEETS_HTTP_TIMEOUT_SECONDS,
)
from api.partner_data_file_upload.sheets.client import (
    GoogleSheetClient,
    SheetWorkbook,
)
from api.partner_data_file_upload.parsing.types import SheetProcessingContext
from api.partner_data_file_upload.processing.event_creator import (
    PartnerPatchModerationEventCreator,
)
from api.partner_data_file_upload.processing.processor import (
    PartnerDataFileUploadProcessor,
)

PARTNER_BATCH_SETTINGS = {
    "BATCH_PARTNER_DATA_FILE_UPLOAD_JOB_QUEUE_NAME": (
        "queueTestPartnerDataFileUpload"
    ),
    "BATCH_PARTNER_DATA_FILE_UPLOAD_JOB_DEF_NAME": (
        "jobTestPartnerDataFileUpload"
    ),
}


@contextmanager
def capture_on_commit_callbacks(*, execute=False):
    callbacks = []

    def capture(func, using=None, robust=False):
        callbacks.append(func)

    with patch.object(transaction, "on_commit", side_effect=capture):
        yield callbacks

    if execute:
        for callback in callbacks:
            callback()


class PartnerDataFileUploadTest(TestCase):
    def setUp(self):
        self.user = User.objects.create(email="partner-upload@test.com")
        self.contributor = Contributor.objects.create(
            admin=self.user,
            name="Test Contributor",
            contrib_type=Contributor.OTHER_CONTRIB_TYPE,
        )
        self.string_field = PartnerField.objects.create(
            name="custom_partner_field",
            type=PartnerField.STRING,
            label="Custom Partner Field",
        )
        self.object_field = PartnerField.objects.create(
            name="partner_object_field",
            type=PartnerField.OBJECT,
            label="Partner Object Field",
            json_schema={
                "type": "object",
                "properties": {
                    "metric_group": {
                        "type": "object",
                        "properties": {
                            "reporting_year": {"type": "integer"},
                        },
                    },
                },
            },
        )
        self.contributor.partner_fields.add(
            self.string_field,
            self.object_field,
        )

        facility_list = FacilityList.objects.create(
            header="header",
            file_name="one",
            name="Test Facility List",
        )
        source = Source.objects.create(
            source_type=Source.LIST,
            facility_list=facility_list,
            contributor=self.contributor,
        )
        list_item = FacilityListItem.objects.create(
            name="Test Facility",
            address="123 Example Street",
            country_code="US",
            sector=["Apparel"],
            row_index=1,
            status=FacilityListItem.CONFIRMED_MATCH,
            source=source,
        )
        self.facility = Facility.objects.create(
            name=list_item.name,
            address=list_item.address,
            country_code=list_item.country_code,
            location=Point(-75.158, 39.961),
            created_from=list_item,
        )

    def _admin_request(self):
        request = RequestFactory().get("/")
        request.user = self.user
        request.session = {}
        setattr(request, "_messages", FallbackStorage(request))
        return request

    @patch("api.partner_data_file_upload.sheets.client.build")
    @patch(
        "api.partner_data_file_upload.sheets.client."
        "google_auth_httplib2.AuthorizedHttp"
    )
    @patch("api.partner_data_file_upload.sheets.client.httplib2.Http")
    @patch(
        "api.partner_data_file_upload.sheets.client.service_account."
        "Credentials.from_service_account_info"
    )
    def test_google_sheet_client_from_env_uses_http_timeout(
        self,
        mock_from_service_account_info,
        mock_http,
        mock_authorized_http,
        mock_build,
    ):
        mock_from_service_account_info.return_value = Mock()
        mock_build.return_value = Mock()
        with patch.dict(
            os.environ,
            {"GOOGLE_SERVICE_ACCOUNT_CREDS_BASE64": "e30="},
        ):
            GoogleSheetClient.from_env()

        mock_http.assert_called_once_with(
            timeout=GOOGLE_SHEETS_HTTP_TIMEOUT_SECONDS,
        )
        mock_authorized_http.assert_called_once()
        mock_build.assert_called_once_with(
            "sheets",
            "v4",
            http=mock_authorized_http.return_value,
        )

    def test_column_letter_supports_multi_letter_columns(self):
        self.assertEqual(GoogleSheetClient.column_letter(0), "A")
        self.assertEqual(GoogleSheetClient.column_letter(25), "Z")
        self.assertEqual(GoogleSheetClient.column_letter(26), "AA")
        self.assertEqual(GoogleSheetClient.column_letter(27), "AB")
        self.assertEqual(GoogleSheetClient.column_letter(701), "ZZ")

    def test_load_workbook_uses_sheet_column_count_for_range(self):
        mock_service = Mock()
        mock_service.spreadsheets.return_value.get.return_value.execute.return_value = {  # noqa: E501
            "sheets": [
                {
                    "properties": {
                        "title": "Partner Data",
                        "sheetId": 0,
                        "gridProperties": {"columnCount": 30},
                    }
                }
            ]
        }
        mock_service.spreadsheets.return_value.values.return_value.get.return_value.execute.return_value = {  # noqa: E501
            "values": [["os_id", "custom_partner_field"]]
        }
        client = GoogleSheetClient(mock_service)
        link = "https://docs.google.com/spreadsheets/d/abc123/edit"

        client.load_workbook(link)

        get_values_kwargs = (
            mock_service.spreadsheets.return_value.values.return_value
            .get.call_args.kwargs
        )
        self.assertEqual(get_values_kwargs["range"], "Partner Data!A:AD")

    def test_ensure_tracking_columns_expands_grid_when_sheet_is_full(self):
        mock_service = Mock()
        headers = [f"field_{index}" for index in range(23)]
        workbook = SheetWorkbook(
            spreadsheet_id="sheet-123",
            sheet_name="90_valid_10000_rows",
            tab_id=7,
            column_count=23,
            headers=headers,
            rows=[],
        )
        client = GoogleSheetClient(mock_service)

        column_indexes = client.ensure_tracking_columns(workbook)

        batch_update_kwargs = (
            mock_service.spreadsheets.return_value.batchUpdate.call_args.kwargs
        )
        self.assertEqual(
            batch_update_kwargs["spreadsheetId"],
            "sheet-123",
        )
        self.assertEqual(
            batch_update_kwargs["body"]["requests"][0][
                "updateSheetProperties"
            ]["properties"]["gridProperties"]["columnCount"],
            25,
        )
        self.assertEqual(workbook.column_count, 25)
        self.assertEqual(column_indexes["error"], 23)
        self.assertEqual(column_indexes["moderation_id"], 24)
        update_calls = (
            mock_service.spreadsheets.return_value.values.return_value
            .update.call_args_list
        )
        self.assertEqual(len(update_calls), 2)
        self.assertEqual(
            update_calls[0].kwargs["range"],
            "90_valid_10000_rows!X1",
        )
        self.assertEqual(
            update_calls[1].kwargs["range"],
            "90_valid_10000_rows!Y1",
        )

    def test_ensure_tracking_columns_skips_grid_expand_when_room_exists(self):
        mock_service = Mock()
        workbook = SheetWorkbook(
            spreadsheet_id="sheet-123",
            sheet_name="Partner Data",
            tab_id=1,
            column_count=26,
            headers=["os_id", "custom_partner_field"],
            rows=[],
        )
        client = GoogleSheetClient(mock_service)

        column_indexes = client.ensure_tracking_columns(workbook)

        mock_service.spreadsheets.return_value.batchUpdate.assert_not_called()
        self.assertEqual(workbook.column_count, 26)
        self.assertEqual(column_indexes["error"], 2)
        self.assertEqual(column_indexes["moderation_id"], 3)

    def test_ensure_tracking_columns_skips_writes_for_existing_columns(
        self,
    ):
        mock_service = Mock()
        workbook = SheetWorkbook(
            spreadsheet_id="sheet-123",
            sheet_name="Partner Data",
            tab_id=1,
            column_count=26,
            headers=["os_id", "error", "moderation_id"],
            rows=[],
        )
        client = GoogleSheetClient(mock_service)

        column_indexes = client.ensure_tracking_columns(workbook)

        mock_service.spreadsheets.return_value.batchUpdate.assert_not_called()
        mock_service.spreadsheets.return_value.values.return_value.update.assert_not_called()  # noqa: E501
        self.assertEqual(column_indexes["error"], 1)
        self.assertEqual(column_indexes["moderation_id"], 2)

    @override_settings(
        BATCH_PARTNER_DATA_FILE_UPLOAD_JOB_QUEUE_NAME=None,
        BATCH_PARTNER_DATA_FILE_UPLOAD_JOB_DEF_NAME=(
            "jobTestPartnerDataFileUpload"
        ),
    )
    def test_batch_validate_requires_partner_queue_setting(self):
        with self.assertRaises(ValueError) as context:
            validate_aws_batch_prerequisites()

        self.assertIn(
            "BATCH_PARTNER_DATA_FILE_UPLOAD_JOB_QUEUE_NAME",
            str(context.exception),
        )

    @override_settings(**PARTNER_BATCH_SETTINGS)
    @patch("api.admin.submit_partner_data_file_upload_job")
    def test_admin_create_persists_processing_before_batch_submit(
        self,
        mock_submit_job,
    ):
        mock_submit_job.return_value = "job-456"
        request = self._admin_request()
        upload = PartnerDataFileUpload(
            google_drive_file_link=(
                "https://docs.google.com/spreadsheets/d/test-sheet"
            ),
            contributor=self.contributor,
        )
        admin = PartnerDataFileUploadAdmin(
            PartnerDataFileUpload,
            admin_site,
        )

        with capture_on_commit_callbacks(execute=True):
            admin.save_model(request, upload, Mock(), change=False)

        saved = PartnerDataFileUpload.objects.get(pk=upload.pk)
        self.assertEqual(
            saved.status,
            PartnerDataFileUpload.Status.PROCESSING,
        )
        self.assertEqual(saved.batch_job_id, "job-456")
        mock_submit_job.assert_called_once_with(upload.pk)

    @override_settings(**PARTNER_BATCH_SETTINGS)
    @patch("api.admin.submit_partner_data_file_upload_job")
    def test_admin_create_marks_failed_when_batch_submit_fails(
        self,
        mock_submit_job,
    ):
        mock_submit_job.side_effect = ValueError(
            "AWS credentials are not configured."
        )
        request = self._admin_request()
        upload = PartnerDataFileUpload(
            google_drive_file_link=(
                "https://docs.google.com/spreadsheets/d/test-sheet"
            ),
            contributor=self.contributor,
        )
        admin = PartnerDataFileUploadAdmin(
            PartnerDataFileUpload,
            admin_site,
        )

        with capture_on_commit_callbacks(execute=True):
            admin.save_model(request, upload, Mock(), change=False)

        saved = PartnerDataFileUpload.objects.get(pk=upload.pk)
        self.assertEqual(saved.status, PartnerDataFileUpload.Status.FAILED)
        self.assertTrue(
            saved.processing_error.startswith("Contact developers:")
        )

    @override_settings(**PARTNER_BATCH_SETTINGS)
    @patch("api.partner_data_file_upload.batch.boto3.client")
    @patch("api.partner_data_file_upload.batch.boto3.Session")
    def test_batch_submit_uses_partner_queue_and_parameter(
        self,
        mock_session,
        mock_client,
    ):
        mock_session.return_value.get_credentials.return_value = Mock(
            access_key="key",
            secret_key="secret",
        )
        mock_session.return_value.get_credentials.return_value.get_frozen_credentials.return_value = Mock(  # noqa: E501
            access_key="key",
            secret_key="secret",
        )
        mock_client.return_value.submit_job.return_value = {"jobId": "job-123"}

        job_id = submit_partner_data_file_upload_job(
            "00000000-0000-0000-0000-000000000001"
        )

        self.assertEqual(job_id, "job-123")
        submit_kwargs = mock_client.return_value.submit_job.call_args.kwargs
        self.assertEqual(
            submit_kwargs["jobQueue"],
            "queueTestPartnerDataFileUpload",
        )
        self.assertEqual(
            submit_kwargs["jobDefinition"],
            "jobTestPartnerDataFileUpload",
        )
        self.assertEqual(
            submit_kwargs["parameters"],
            {"queueentryuuid": "00000000-0000-0000-0000-000000000001"},
        )

    def test_format_upload_processing_error_prefixes_infrastructure(
        self,
    ):
        message = format_upload_processing_error(
            ValueError("AWS credentials are not configured.")
        )
        self.assertTrue(message.startswith("Contact developers:"))

    def test_format_upload_processing_error_keeps_sheet_validation_plain(self):
        message = format_upload_processing_error(
            ValueError("Sheet contains duplicate headers: os_id")
        )
        self.assertFalse(message.startswith("Contact developers:"))

    def test_validate_headers_rejects_duplicate_and_invalid_headers(self):
        with self.assertRaises(ValueError) as context:
            PartnerFieldSheetParser.build_header_map(["os_id", "os_id"])

        self.assertIn("duplicate headers", str(context.exception))

        header_map = PartnerFieldSheetParser.build_header_map(
            ["os_id", "Bad-Column"]
        )
        with self.assertRaises(ValueError) as context:
            PartnerFieldSheetParser.validate_headers(header_map)

        self.assertIn("snake_case", str(context.exception))

    def test_build_column_mappings_rejects_unauthorized_partner_field(self):
        """
        build_column_mappings raises ValueError for a column named after a
        partner field that is not assigned to the contributor.

        The same is true for inactive fields, so there is no separate test
        for them: build_column_mappings only matches columns against fields
        assigned to the contributor, so an unassigned field can't match,
        whether it is active or inactive. This test covers the sheet upload
        only. The API (PATCH /api/v1/production-locations/{os_id}/) rejects
        unassigned fields in PermissionProcessor, and
        test_location_contribution_strategy.py tests that.
        """
        unauthorized = PartnerField.objects.create(
            name="unauthorized_field",
            type=PartnerField.STRING,
            label="Unauthorized Field",
        )

        with self.assertRaises(ValueError) as context:
            PartnerFieldSheetParser.build_column_mappings(
                [unauthorized.name],
                self.contributor,
            )

        self.assertIn("not authorized", str(context.exception))

    def test_build_patch_raw_data_builds_scalar_and_nested_values(self):
        mappings, _ = PartnerFieldSheetParser.build_column_mappings(
            [
                "custom_partner_field",
                "partner_object_field_metric_group_reporting_year",
            ],
            self.contributor,
        )
        raw_data = PartnerFieldSheetParser.build_patch_raw_data(
            {
                "os_id": self.facility.id,
                "custom_partner_field": "test value",
                "partner_object_field_metric_group_reporting_year": "2024",
            },
            mappings,
        )

        self.assertEqual(raw_data["custom_partner_field"], "test value")
        self.assertEqual(
            raw_data["partner_object_field"],
            {"metric_group": {"reporting_year": 2024}},
        )

    def test_create_rejects_unknown_os_id(self):
        mappings, _ = PartnerFieldSheetParser.build_column_mappings(
            ["custom_partner_field"],
            self.contributor,
        )
        creator = PartnerPatchModerationEventCreator(Mock())

        with self.assertRaises(ValueError) as context:
            creator.create(
                self.contributor,
                {
                    "os_id": "US0000000UNKNOWN",
                    "custom_partner_field": "test value",
                },
                mappings,
            )

        self.assertIn("was not found", str(context.exception))

    def test_row_has_existing_outcome_detects_moderation_id_or_error(self):
        self.assertTrue(
            PartnerFieldSheetParser.row_has_existing_outcome(
                {
                    "os_id": self.facility.id,
                    "moderation_id": "existing-moderation-id",
                }
            )
        )
        self.assertTrue(
            PartnerFieldSheetParser.row_has_existing_outcome(
                {
                    "os_id": self.facility.id,
                    "error": "existing error",
                }
            )
        )
        self.assertFalse(
            PartnerFieldSheetParser.row_has_existing_outcome(
                {
                    "os_id": self.facility.id,
                    "custom_partner_field": "value",
                }
            )
        )
        self.assertFalse(
            PartnerFieldSheetParser.row_has_existing_outcome(
                {
                    "os_id": self.facility.id,
                    "moderation_id": "",
                    "error": "   ",
                }
            )
        )

    def test_process_rows_skips_rows_with_existing_outcome(self):
        mock_sheets = Mock()
        processor = PartnerDataFileUploadProcessor(mock_sheets)
        processor.event_creator = Mock()
        processor.event_creator.create.return_value = "new-moderation-id"

        workbook = SheetWorkbook(
            spreadsheet_id="sheet-123",
            sheet_name="Partner Data",
            tab_id=1,
            column_count=5,
            headers=[
                "os_id",
                "custom_partner_field",
                "error",
                "moderation_id",
            ],
            rows=[
                ["", "", "", ""],
                [
                    self.facility.id,
                    "value1",
                    "",
                    "existing-moderation-id",
                ],
                [self.facility.id, "value2", "existing error", ""],
                [self.facility.id, "value3", "", ""],
            ],
        )
        header_map = PartnerFieldSheetParser.build_header_map(
            workbook.headers,
        )
        mappings, partner_fields = (
            PartnerFieldSheetParser.build_column_mappings(
                ["custom_partner_field"],
                self.contributor,
            )
        )
        context = SheetProcessingContext(
            workbook=workbook,
            data_columns=["custom_partner_field"],
            header_map=header_map,
            column_mappings=mappings,
            partner_fields_by_name=partner_fields,
            tracking_columns={"error": 2, "moderation_id": 3},
            cols_count=4,
        )
        upload = PartnerDataFileUpload.objects.create(
            google_drive_file_link=(
                "https://docs.google.com/spreadsheets/d/test-sheet"
            ),
            contributor=self.contributor,
            status=PartnerDataFileUpload.Status.PROCESSING,
        )

        stats = processor._process_rows(upload, context)

        self.assertEqual(stats["rows_skipped_empty"], 1)
        self.assertEqual(stats["rows_skipped_existing"], 2)
        self.assertEqual(stats["rows_succeeded"], 1)
        self.assertEqual(stats["rows_failed"], 0)
        processor.event_creator.create.assert_called_once()
        mock_sheets.mark_row.assert_called_once()

    def _add_inactive_fields(self):
        """
        Create two partner fields with active=False and assign both to
        self.contributor, as for a spotlight partner whose fields are not
        public yet:
        - 'inactive_spotlight_field': a text field
        - 'inactive_spotlight_object': an object field with one integer
          property, 'score'
        Returns both fields.
        """
        # PartnerField.objects only returns fields with active=True, so
        # create these through get_all_including_inactive(), which returns
        # all fields.
        all_fields = PartnerField.objects.get_all_including_inactive()
        inactive_string = all_fields.create(
            name="inactive_spotlight_field",
            type=PartnerField.STRING,
            label="Inactive Spotlight Field",
            active=False,
        )
        inactive_object = all_fields.create(
            name="inactive_spotlight_object",
            type=PartnerField.OBJECT,
            label="Inactive Spotlight Object",
            active=False,
            json_schema={
                "type": "object",
                "properties": {
                    "score": {"type": "integer"},
                },
            },
        )
        # add() inserts rows straight into the table that links
        # contributors to fields, so it works for inactive fields.
        # Reading contributor.partner_fields afterwards would still return
        # only the active ones.
        self.contributor.partner_fields.add(inactive_string, inactive_object)
        return inactive_string, inactive_object

    def test_build_column_mappings_accepts_assigned_inactive_fields(self):
        """
        OSDEV-4009 acceptance criterion 1: build_column_mappings matches
        every column of a sheet with one active field column and two
        inactive field columns, without raising. One of the inactive columns
        is the 'score' property of the inactive object field. Before this
        change, build_column_mappings raised "Unknown or invalid sheet
        columns" for both inactive columns.
        """
        self._add_inactive_fields()

        mappings, partner_fields = (
            PartnerFieldSheetParser.build_column_mappings(
                [
                    "custom_partner_field",
                    "inactive_spotlight_field",
                    "inactive_spotlight_object_score",
                ],
                self.contributor,
            )
        )

        self.assertEqual(
            set(mappings),
            {
                "custom_partner_field",
                "inactive_spotlight_field",
                "inactive_spotlight_object_score",
            },
        )
        self.assertEqual(
            set(partner_fields),
            {
                "custom_partner_field",
                "inactive_spotlight_field",
                "inactive_spotlight_object",
            },
        )

    def test_build_column_mappings_active_only_unchanged(self):
        """
        OSDEV-4009 acceptance criterion 2: when the contributor also has
        inactive fields assigned, build_column_mappings matches a sheet
        with columns for active fields only, exactly as it did before this
        change.
        """
        self._add_inactive_fields()

        mappings, partner_fields = (
            PartnerFieldSheetParser.build_column_mappings(
                [
                    "custom_partner_field",
                    "partner_object_field_metric_group_reporting_year",
                ],
                self.contributor,
            )
        )

        self.assertEqual(
            set(partner_fields),
            {"custom_partner_field", "partner_object_field"},
        )
        self.assertEqual(len(mappings), 2)

    def _add_inactive_object_with_array(self):
        """
        Create the inactive object field 'inactive_list_object' and assign
        it to self.contributor. Its schema has two properties: 'score' (an
        integer) and 'certifications' (an array of strings). Sheet uploads
        refuse object fields that have an array property, because a list
        doesn't fit in one sheet cell. Returns the field.
        """
        field = PartnerField.objects.get_all_including_inactive().create(
            name="inactive_list_object",
            type=PartnerField.OBJECT,
            label="Inactive List Object",
            active=False,
            json_schema={
                "type": "object",
                "properties": {
                    "score": {"type": "integer"},
                    "certifications": {
                        "type": "array",
                        "items": {"type": "string"},
                    },
                },
            },
        )
        self.contributor.partner_fields.add(field)
        return field

    def test_unused_inactive_array_field_does_not_block_upload(self):
        """
        build_column_mappings does not raise for a sheet whose only column
        is the active field 'custom_partner_field', even though the
        contributor also has 'inactive_list_object', which has an array
        property. The array check used to look at every field assigned to
        the contributor. Once inactive fields were included in that list,
        'inactive_list_object' would have made every upload for this
        contributor fail, including uploads with no column for it.
        """
        self._add_inactive_object_with_array()

        mappings, partner_fields = (
            PartnerFieldSheetParser.build_column_mappings(
                ["custom_partner_field"],
                self.contributor,
            )
        )

        self.assertEqual(set(mappings), {"custom_partner_field"})
        self.assertEqual(set(partner_fields), {"custom_partner_field"})

    def test_used_array_field_is_still_rejected(self):
        """
        build_column_mappings still raises the "unsupported array
        properties" error when the sheet has a column for
        'inactive_list_object' ('inactive_list_object_score'), because that
        field also has an array property, 'certifications'.
        """
        self._add_inactive_object_with_array()

        with self.assertRaises(ValueError) as context:
            PartnerFieldSheetParser.build_column_mappings(
                ["custom_partner_field", "inactive_list_object_score"],
                self.contributor,
            )

        self.assertIn("unsupported array", str(context.exception))
        self.assertIn("inactive_list_object", str(context.exception))

    def _add_active_object_with_array(self):
        """
        Create the active object field 'active_list_object' and assign it to
        self.contributor. Its schema matches 'inactive_list_object' from
        _add_inactive_object_with_array: 'score' (an integer) and
        'certifications' (an array of strings). Returns the field.
        """
        field = PartnerField.objects.create(
            name="active_list_object",
            type=PartnerField.OBJECT,
            label="Active List Object",
            json_schema={
                "type": "object",
                "properties": {
                    "score": {"type": "integer"},
                    "certifications": {
                        "type": "array",
                        "items": {"type": "string"},
                    },
                },
            },
        )
        self.contributor.partner_fields.add(field)
        return field

    def test_unused_active_array_field_does_not_block_upload(self):
        """
        build_column_mappings does not raise for a sheet whose only column
        is 'custom_partner_field', even though the contributor also has the
        active field 'active_list_object', which has an array property.

        This is a change in behaviour for active fields. Before OSDEV-4009,
        the array check looked at every field assigned to the contributor,
        so 'active_list_object' made every sheet upload for this
        contributor fail, including sheets with no column for it. Now only
        fields the sheet has a column for are checked.
        test_unused_inactive_array_field_does_not_block_upload covers the
        same case for an inactive field.
        """
        # Step 1: assign self.contributor the active field
        # 'active_list_object', which has the array property
        # 'certifications'.
        self._add_active_object_with_array()

        # Step 2: call build_column_mappings for a sheet with no column for
        # 'active_list_object'.
        mappings, partner_fields = (
            PartnerFieldSheetParser.build_column_mappings(
                ["custom_partner_field"],
                self.contributor,
            )
        )

        # Step 3: check that no error was raised and that the only column
        # was matched to 'custom_partner_field'.
        self.assertEqual(set(mappings), {"custom_partner_field"})
        self.assertEqual(set(partner_fields), {"custom_partner_field"})

    def test_used_active_array_field_is_still_rejected(self):
        """
        build_column_mappings still raises the "unsupported array
        properties" error when the sheet has a column for the active field
        'active_list_object' ('active_list_object_score'), because that
        field also has an array property, 'certifications'.
        test_used_array_field_is_still_rejected covers the same case for an
        inactive field.
        """
        # Step 1: assign self.contributor the active field
        # 'active_list_object', which has the array property
        # 'certifications'.
        self._add_active_object_with_array()

        # Step 2: call build_column_mappings for a sheet with the column
        # 'active_list_object_score', which fills the 'score' property of
        # 'active_list_object', and check that it raises.
        with self.assertRaises(ValueError) as context:
            PartnerFieldSheetParser.build_column_mappings(
                ["custom_partner_field", "active_list_object_score"],
                self.contributor,
            )

        # Step 3: check that the error is the array error and names
        # 'active_list_object'.
        self.assertIn("unsupported array", str(context.exception))
        self.assertIn("active_list_object", str(context.exception))

    def test_column_aimed_at_array_property_gets_array_error(self):
        """
        A column for the array property itself,
        'inactive_list_object_certifications', matches no field, because
        sheet uploads don't create columns for array properties.
        build_column_mappings still adds the "unsupported array properties"
        error naming 'inactive_list_object', next to the "Unknown or invalid
        sheet columns" error, so the moderator learns why the column was
        refused.
        """
        self._add_inactive_object_with_array()

        with self.assertRaises(ValueError) as context:
            PartnerFieldSheetParser.build_column_mappings(
                ["inactive_list_object_certifications"],
                self.contributor,
            )

        self.assertIn("unsupported array", str(context.exception))

    def _add_esg_fields(self, esg_schema):
        """
        Create two partner fields and assign both to self.contributor:
        - 'esg': an inactive object field with the JSON schema esg_schema
          (pass None for a field that has no schema yet)
        - 'esg_rating': an active text field
        'esg_rating' is a separate field. Its name only happens to start
        with 'esg_', which is also how the column names for the properties
        of 'esg' start.
        """
        esg = PartnerField.objects.get_all_including_inactive().create(
            name="esg",
            type=PartnerField.OBJECT,
            label="ESG",
            active=False,
            json_schema=esg_schema,
        )
        esg_rating = PartnerField.objects.create(
            name="esg_rating",
            type=PartnerField.STRING,
            label="ESG Rating",
        )
        self.contributor.partner_fields.add(esg, esg_rating)

    def test_other_fields_column_does_not_count_as_using_array_field(self):
        """
        The sheet's only column is 'esg_rating', and it matches the text
        field 'esg_rating'. The array check must not treat the object field
        'esg' as used by the sheet just because the column name starts with
        'esg_'. If it did, the array property of 'esg' ('scores') would make
        build_column_mappings raise for a sheet that only fills
        'esg_rating'.
        """
        self._add_esg_fields({
            "type": "object",
            "properties": {
                "scores": {"type": "array", "items": {"type": "integer"}},
            },
        })

        mappings, _ = PartnerFieldSheetParser.build_column_mappings(
            ["esg_rating"],
            self.contributor,
        )

        self.assertEqual(
            mappings["esg_rating"].partner_field.name,
            "esg_rating",
        )

    def test_other_fields_column_does_not_count_as_using_schemaless_field(
        self,
    ):
        """
        The same situation as
        test_other_fields_column_does_not_count_as_using_array_field, for
        the missing-schema check: 'esg' is an inactive object field with no
        JSON schema yet, for example one still being set up.
        build_column_mappings must not raise the "no JSON schema" error for
        'esg' when the sheet's only column, 'esg_rating', matches the text
        field 'esg_rating'.
        """
        self._add_esg_fields(None)

        mappings, _ = PartnerFieldSheetParser.build_column_mappings(
            ["esg_rating"],
            self.contributor,
        )

        self.assertEqual(set(mappings), {"esg_rating"})

    def test_build_column_mappings_ambiguous_column_goes_to_exact_name(self):
        """
        If a column name matches a standalone (text or number) field's name
        and also an object field's sub-column, e.g. `audit_score` as a text
        field and as `audit` -> `score`, the standalone field gets the
        column.

        match_column gives a column to the first matching field in the list
        from get_contributor_partner_fields. Both fields here are active, so
        their order comes from the sort by name from Z to A, which puts
        'audit_score' before 'audit'.

        'audit' is created first on purpose. Without an ORDER BY, Postgres
        usually returns rows in the order they were created, so if the Z to
        A sort were removed, 'audit' would most likely be returned first and
        this test would fail. Postgres doesn't guarantee that order, so the
        test is very likely, but not certain, to catch a removed sort.

        The direct_data_load management command also sorts by name from Z
        to A, so it gives this column to the same field. Its matching test
        is
        test_an_ambiguous_column_resolves_as_in_the_sheet_upload in
        test_direct_data_load_partner_fields.py.
        """
        # Step 1: create the object field 'audit' (with the property
        # 'score') before the text field 'audit_score' (the docstring
        # explains why), and assign both to self.contributor.
        audit = PartnerField.objects.create(
            name="audit",
            type=PartnerField.OBJECT,
            label="Audit",
            json_schema={
                "type": "object",
                "properties": {"score": {"type": "string"}},
            },
        )
        audit_score = PartnerField.objects.create(
            name="audit_score",
            type=PartnerField.STRING,
            label="Audit Score",
        )
        self.contributor.partner_fields.add(audit, audit_score)

        # Step 2: call build_column_mappings for a sheet whose only column
        # is 'audit_score'. That name matches the text field 'audit_score'
        # and also the 'score' property of 'audit'.
        mappings, _ = PartnerFieldSheetParser.build_column_mappings(
            ["audit_score"],
            self.contributor,
        )

        # Step 3: check the column was matched to the text field
        # 'audit_score'. path_segments is None for a standalone field; a
        # match to 'audit' would have path_segments ['score'].
        self.assertEqual(
            mappings["audit_score"].partner_field.name,
            "audit_score",
        )
        self.assertIsNone(mappings["audit_score"].path_segments)

    def test_active_object_keeps_column_over_inactive_standalone_field(self):
        """
        If a column name matches the property of an active object field and
        also the name of an inactive standalone (text or number) field, the
        active object field gets the column.

        'wages_amount' is the column name for property 'amount' of the
        active object field 'wages', and also the name of an inactive text
        field. Before inactive fields were included, the column could only
        go to 'wages'. get_contributor_partner_fields puts active fields
        first so that it still does. With a sort by name alone,
        'wages_amount' would come before 'wages' and take the column, so
        this test fails if active fields stop coming first.
        """
        # Step 1: create the active object field 'wages' (with the integer
        # property 'amount') and the inactive text field 'wages_amount',
        # and assign both to self.contributor.
        wages = PartnerField.objects.create(
            name="wages",
            type=PartnerField.OBJECT,
            label="Wages",
            json_schema={
                "type": "object",
                "properties": {"amount": {"type": "integer"}},
            },
        )
        wages_amount = (
            PartnerField.objects.get_all_including_inactive().create(
                name="wages_amount",
                type=PartnerField.STRING,
                label="Wages Amount",
                active=False,
            )
        )
        self.contributor.partner_fields.add(wages, wages_amount)

        # Step 2: call build_column_mappings for a sheet whose only column
        # is 'wages_amount'. That name matches the 'amount' property of
        # 'wages' and also the inactive text field 'wages_amount'.
        mappings, _ = PartnerFieldSheetParser.build_column_mappings(
            ["wages_amount"],
            self.contributor,
        )

        # Step 3: check the column was matched to the 'amount' property of
        # the active object field 'wages': the field is 'wages' and
        # path_segments is ['amount'].
        self.assertEqual(mappings["wages_amount"].partner_field.name, "wages")
        self.assertEqual(mappings["wages_amount"].path_segments, ["amount"])

    @patch("api.geocoding.requests.get")
    def test_create_moderation_event_for_inactive_field(self, mock_get):
        """
        OSDEV-4009: a sheet row with values for inactive fields becomes an
        UPDATE ModerationEvent whose raw_data contains those values. The
        test runs build_column_mappings, then the processor's event creator
        (PartnerPatchModerationEventCreator) with the real
        ModerationEventCreator, which runs the same permission and type
        checks as the API. It calls the event creator directly instead of
        processor.process, so reading the Google Sheet and looping over its
        rows are not covered here. The row loop is covered by
        test_process_rows_skips_rows_with_existing_outcome.

        Why this test exists:
        test_process_rows_skips_rows_with_existing_outcome replaces the
        event creator with a Mock and only checks that it was called.
        ModerationEventCreator is tested separately in
        test_location_contribution_strategy.py, where it already accepted
        inactive fields. But before this change, build_column_mappings
        refused inactive field columns, so their values never reached
        ModerationEventCreator, and no test ran the two together with an
        inactive field. This test does, so it fails if inactive field values
        stop reaching the moderation event.
        """
        # Step 1: replace the Google geocoding request with a canned US
        # address. The real ModerationEventCreator ends with
        # GeocodingProcessor, which geocodes the facility's address because
        # the row has no lat/lng. Without this, the test calls Google, and in
        # CI that call finds no address and the event is refused.
        mock_get.return_value = Mock(ok=True, status_code=200)
        mock_get.return_value.json.return_value = geocoding_data

        # Step 2: assign self.contributor the two inactive fields from
        # _add_inactive_fields, in addition to the two active fields
        # assigned in setUp.
        self._add_inactive_fields()

        # Step 3: call build_column_mappings for a sheet with three
        # columns: the active field 'custom_partner_field', the inactive
        # field 'inactive_spotlight_field', and
        # 'inactive_spotlight_object_score', which is the 'score' property
        # of the inactive object field 'inactive_spotlight_object'.
        mappings, _ = PartnerFieldSheetParser.build_column_mappings(
            [
                "custom_partner_field",
                "inactive_spotlight_field",
                "inactive_spotlight_object_score",
            ],
            self.contributor,
        )

        # Step 4: create a PartnerDataFileUploadProcessor. Its event
        # creator uses the real ModerationEventCreator. The Google Sheets
        # client is a Mock, because this test never reads or writes a
        # sheet.
        processor = PartnerDataFileUploadProcessor(Mock())

        # Step 5: pass one sheet row, as a dict of column name to cell
        # value, to the event creator. It runs the permission and type
        # checks and saves a ModerationEvent.
        moderation_id = processor.event_creator.create(
            self.contributor,
            {
                "os_id": self.facility.id,
                "custom_partner_field": "active value",
                "inactive_spotlight_field": "inactive value",
                "inactive_spotlight_object_score": "7",
            },
            mappings,
        )

        # Step 6: load the saved ModerationEvent and check that it is for
        # self.facility and that its raw_data contains both inactive
        # values: the text 'inactive value' unchanged, and the score
        # converted from the string '7' to the integer 7, nested under
        # 'inactive_spotlight_object'.
        event = ModerationEvent.objects.get(uuid=moderation_id)
        self.assertEqual(event.os_id, self.facility.id)
        self.assertEqual(
            event.raw_data["inactive_spotlight_field"],
            "inactive value",
        )
        self.assertEqual(
            event.raw_data["inactive_spotlight_object"],
            {"score": 7},
        )
