import os
import base64
import json
from django.core.management.base import BaseCommand
import logging
from google.oauth2 import service_account
from googleapiclient.discovery import build
from api.models.facility.facility import Facility
from api.models.moderation_event import ModerationEvent
from api.models.contributor.contributor import Contributor
from api.models.user import User
from api.moderation_event_actions.creation.moderation_event_creator \
    import ModerationEventCreator
from api.moderation_event_actions.creation.location_contribution \
    .location_contribution import LocationContribution
from api.moderation_event_actions.creation.dtos.create_moderation_event_dto \
    import CreateModerationEventDTO
from api.moderation_event_actions.approval.add_production_location \
    import AddProductionLocation
from api.moderation_event_actions.approval.update_production_location \
    import UpdateProductionLocation
from api.partner_data_file_upload.parsing.parser \
    import PartnerFieldSheetParser
from api.partner_data_file_upload.sheets.client import GoogleSheetClient
from django.db import transaction
import secrets


class AddProductionLocationWithOsID(AddProductionLocation):
    def __init__(
        self,
        moderation_event: ModerationEvent,
        moderator: User,
        os_id: str = None
    ) -> None:
        super().__init__(moderation_event, moderator)
        self.__os_id = os_id

    def _get_os_id(self, _: str) -> str:
        return self.__os_id


logger = logging.getLogger(__name__)

# Columns this command maps into raw_data itself, plus the sheet's own
# bookkeeping columns. Anything else is offered to the contributor's
# partner fields.
CORE_COLUMNS = frozenset({
    "os_id",
    "rba_id",
    "name",
    "address",
    "country",
    "lat",
    "lng",
    "sector",
    "facility_type",
    "processing_type",
    "product_type",
    "parent_company_os_id",
    "error",
})

# Keys this command writes into raw_data itself. A partner field with
# one of these names would overwrite the value the command just set, so
# the column is rejected up front rather than silently winning.
RESERVED_RAW_DATA_KEYS = frozenset({
    "source",
    "rba_id",
    "name",
    "address",
    "country",
    "coordinates",
    "sector",
    "location_type",
    "processing_type",
    "product_type",
    "parent_company_os_id",
})


def build_column_range(sheet_name, columns, start_row, end_row):
    """Return the A1 range covering every column of the sheet.

    Column letters are base-26, so a sheet wider than Z still reads
    every column instead of stopping at the 26th.
    """
    first_column = GoogleSheetClient.column_letter(0)
    last_column = GoogleSheetClient.column_letter(len(columns) - 1)

    return f"{sheet_name}!{first_column}{start_row}:{last_column}{end_row}"


def validate_partner_field_columns(partner_field_columns, fields):
    """Raise if a partner column cannot be loaded from the sheet."""
    unmatched = []
    reserved = set()

    for column in partner_field_columns:
        mapping = PartnerFieldSheetParser.match_column(column, fields)

        if mapping is None:
            unmatched.append(column)
        elif mapping.partner_field.name in RESERVED_RAW_DATA_KEYS:
            reserved.add(mapping.partner_field.name)

    if unmatched:
        raise ValueError(
            "Unknown columns, or columns the contributor is not "
            f"authorized to write: {','.join(sorted(unmatched))}"
        )

    if reserved:
        raise ValueError(
            "Partner field(s) would overwrite data this command sets "
            "itself and cannot be loaded from a sheet: "
            f"{','.join(sorted(reserved))}"
        )


def build_partner_field_raw_data(record, partner_field_columns, fields):
    """Return the nested partner-field values for one row.

    Flattened sheet columns (``gleif_lei_site_lei``) become the nested
    shape the moderation event expects (``{"gleif_lei": {"site_lei": ...}}``),
    reusing the same parser the partner data file upload uses so both
    routes agree on column naming and cell parsing.
    """
    if not partner_field_columns:
        return {}

    mappings = {}

    for column in partner_field_columns:
        mapping = PartnerFieldSheetParser.match_column(column, fields)

        if mapping is not None:
            mappings[column] = mapping

    if not mappings:
        return {}

    # build_patch_raw_data rejects a row with no partner values at all,
    # which is legitimate here: a sheet may carry partner columns that are
    # empty for some rows, and those rows still have core fields to load.
    if all(
        PartnerFieldSheetParser.is_cell_empty(record.get(column))
        for column in mappings
    ):
        return {}

    return PartnerFieldSheetParser.build_patch_raw_data(record, mappings)


class Command(BaseCommand):
    help = "Load data directly into the database from a google sheet."

    def add_arguments(self, parser):
        parser.add_argument(
            "--user_id",
            type=int,
            help="The ID of the user performing the data load.",
            required=True,
        )
        parser.add_argument(
            "--contributor_email",
            type=str,
            help="The email of the contributor that uploads the data.",
            required=True,
        )
        parser.add_argument(
            "--contributor_type",
            type=str,
            help="The type of contributor.",
            default="Auditor / Certification Scheme / Service Provider",
        )
        parser.add_argument(
            "--contributor_name",
            type=str,
            help="The name of the contributor.",
        )
        parser.add_argument(
            "--sheet_id",
            type=str,
            help="The ID of the Google Sheet to load data from.",
            required=True,
        )
        parser.add_argument(
            "--tab_id",
            type=int,
            help="The numeric ID of the Google Sheet tab to load data from.",
            required=True,
        )
        parser.add_argument(
            "--sheet_name",
            type=str,
            help="The name of the Google Sheet to load data from.",
            required=True
        )
        parser.add_argument(
            "--start_row",
            type=int,
            help="The row number to start from (1-based index).",
            default=2,
            required=False,
        )
        parser.add_argument(
            "--end_row",
            type=int,
            help="The row number to stop reading from (1-based index).",
            required=True,
        )
        parser.add_argument(
            "--columns",
            type=str,
            help="Comma-separated list of columns to read from.",
            required=True,
        )
        parser.add_argument(
            '--re_geocode',
            dest='re_geocode',
            action='store_true',
            help="Force re-geocoding of addresses every time.",
        )
        parser.set_defaults(re_geocode=False)
        parser.add_argument(
            '--skip_existing',
            dest='skip_existing',
            action='store_true',
            help="Skip existing facilities in the database.",
        )
        parser.set_defaults(skip_existing=False)

    def handle(self, *args, **options):
        user_id = options["user_id"]

        try:
            user = User.objects.get(id=user_id)
        except User.DoesNotExist:
            raise ValueError(f"User with ID '{user_id}' does not exist.")

        contributor_email = options["contributor_email"]

        try:
            cont_user = User.objects.get(
                email=options["contributor_email"])
        except User.DoesNotExist:
            logger.info(
                f"Contributor '{contributor_email}' does not exist."
            )
            cont_user = self.__create_user(
                contributor_email,
                options.get("contributor_name"),
                options.get("contributor_type"),
            )

        if not cont_user:
            raise ValueError(
                f"User '{contributor_email}' does not exist" +
                "or could not be created."
            )

        if not cont_user.has_contributor:
            raise ValueError(
                f"User '{contributor_email}' has no contributor profile."
            )

        contributor = cont_user.contributor
        columns = []

        for col in options["columns"].split(","):
            columns.append(col.strip())

        if not columns:
            raise ValueError("No columns specified for data loading.")

        # Columns the command does not handle itself are offered to the
        # contributor's partner fields. Inactive fields are included so a
        # partner can be loaded before their field goes live, matching the
        # v1 API (see PermissionProcessor).
        partner_field_columns = [
            col for col in columns if col not in CORE_COLUMNS
        ]
        # Active fields first, then name descending, as the sheet upload
        # orders them: one column can match two fields (a string field
        # 'audit_score' and property 'score' of an object field 'audit'),
        # and the first match wins. Without an order the database picks,
        # and the two routes could map the same column to different
        # fields. Keep this order identical to the sheet upload's.
        contributor_partner_fields = list(
            contributor.all_partner_fields_including_inactive
            .order_by("-active", "-name")
        )

        if partner_field_columns:
            validate_partner_field_columns(
                partner_field_columns, contributor_partner_fields
            )

            logger.info(
                f"Partner field columns: '{','.join(partner_field_columns)}'"
            )

        SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]

        base64_gdrive_creds = os.getenv("GOOGLE_SERVICE_ACCOUNT_CREDS_BASE64")

        if base64_gdrive_creds is None:
            raise ValueError("Google Service Account credentials not found!")

        decoded_creds = base64.b64decode(base64_gdrive_creds).decode("utf-8")

        credentials = service_account.Credentials.from_service_account_info(
            info=json.loads(decoded_creds),
            scopes=SCOPES,
        )
        logger.info("Initialized Google service account credentials")

        sheet_id = options["sheet_id"]

        logger.info(
            f"Starting data load from Google Sheet with ID: {sheet_id}")

        service = build(
            "sheets",
            "v4",
            credentials=credentials,
        )

        logger.info("Built Google Sheets service")
        col_range = build_column_range(
            options["sheet_name"],
            columns,
            options["start_row"],
            options["end_row"],
        )

        logger.info(
            f"Fetching data from sheet ID: '{sheet_id}' range: '{col_range}'"
        )

        result = service.spreadsheets().values().get(
            spreadsheetId=sheet_id,
            range=col_range,
        ).execute()

        logger.info(
            f"Fetched data from sheet ID: '{sheet_id}' range: '{col_range}'"
        )

        rows = result.get("values", [])

        if not rows:
            raise ValueError(
                "No data found in the spreadsheet."
            )

        logger.info(f"Data fetched successfully: '{len(rows)}' rows")
        row_idx = options["start_row"] - 1

        for row in rows:
            row_idx += 1
            logger.info(f"Processing row: '{row_idx}'")
            record = {}

            for col_idx, column in enumerate(columns):
                record[column] = None

                if col_idx < len(row):
                    record[column] = row[col_idx]

            facility = None

            if "os_id" not in record:
                raise ValueError(
                    "Column 'os_id' is required" +
                    f"but not found, row: '{row_idx}'"
                )

            try:
                facility = Facility.objects.get(id=record["os_id"])
            except Facility.DoesNotExist:
                logger.info(
                    "Facility does not exist" +
                    f" os_id: '{record['os_id']}' row: '{row_idx}'."
                )

            if options["skip_existing"] and facility:
                logger.info(
                    "Skipping facility with os_id: " +
                    f"'{record['os_id']}' row: '{row_idx}'."
                )
                continue

            raw_data = {
                "source": ModerationEvent.Source.API.value,
            }

            if "rba_id" in record and record["rba_id"]:
                raw_data["rba_id"] = record["rba_id"]

            if "name" in record and record["name"]:
                raw_data["name"] = record["name"]

            if "address" in record and record["address"]:
                raw_data["address"] = record["address"]

            if "country" in record and record["country"]:
                raw_data["country"] = record["country"].replace(
                    '\u00a0', ' ')  # fix non-breaking space

            has_lat_lng = "lat" in record and "lng" in record

            if has_lat_lng and record["lat"] and record["lng"]:
                raw_data["coordinates"] = {
                    "lat": record["lat"],
                    "lng": record["lng"],
                }

            if not options["re_geocode"] and facility and facility.location:
                raw_data["coordinates"] = {
                    "lat": facility.location.coords[1],
                    "lng": facility.location.coords[0],
                }
                logger.info(
                    f"Setting coordinates ID: '{facility.id}' row: '{row_idx}'"
                )
            else:
                os_id = record["os_id"]
                logger.info(
                    f"Geocoding ID: '{os_id}' row: '{row_idx}'"
                )

            if "sector" in record and record["sector"]:
                raw_data["sector"] = record["sector"]

            if "facility_type" in record and record["facility_type"]:
                facility_type = record["facility_type"].split(",")
                raw_data["location_type"] = [
                    f_type.strip() for f_type in facility_type
                ]

            if "processing_type" in record and record["processing_type"]:
                processing_type = record["processing_type"].split(",")
                raw_data["processing_type"] = [
                    p_type.strip() for p_type in processing_type
                ]

            if "product_type" in record and record["product_type"]:
                product_type = record["product_type"].split(",")
                raw_data["product_type"] = [
                    p_type.strip() for p_type in product_type
                ]

            has_parent_company = "parent_company_os_id" in record

            if has_parent_company and record["parent_company_os_id"]:
                pc_os_id = record["parent_company_os_id"].split(",")
                raw_data["parent_company_os_id"] = [
                    p_id.strip() for p_id in pc_os_id
                ]

            try:
                raw_data.update(
                    build_partner_field_raw_data(
                        record,
                        partner_field_columns,
                        contributor_partner_fields,
                    )
                )
            except ValueError as error:
                # An unparseable cell is a problem with this row, not
                # with the load. Report it the way moderation errors are
                # reported and carry on with the remaining rows.
                _report_row_error(
                    service=service,
                    spreadsheet_id=sheet_id,
                    tab_id=options["tab_id"],
                    row_idx=row_idx,
                    columns=columns,
                    errors={
                        "detail": "Invalid partner field value.",
                        "errors": [{
                            "field": "partner_fields",
                            "detail": str(error),
                        }],
                    },
                )
                continue

            me_creator = ModerationEventCreator(
                LocationContribution(),
            )
            req_types = ModerationEvent.RequestType
            event_dto = CreateModerationEventDTO(
                contributor=contributor,
                raw_data=raw_data,
                request_type=req_types.CREATE.value
            )

            if facility:
                event_dto.os = facility
                event_dto.request_type = req_types.UPDATE.value

            try:
                ec_result = me_creator.perform_event_creation(event_dto)
            except Exception as error:
                logger.error(
                    "Error creating event" +
                    f"row:'{row_idx}': err: '{str(error)}'"
                )
                break

            if ec_result.errors:
                _report_row_error(
                    service=service,
                    spreadsheet_id=sheet_id,
                    tab_id=options["tab_id"],
                    row_idx=row_idx,
                    columns=columns,
                    errors=ec_result.errors,
                )
                continue
            elif "error" in record and record["error"]:
                _mark_row(
                    service=service,
                    spreadsheet_id=sheet_id,
                    tab_id=options["tab_id"],
                    row_index=row_idx - 1,
                    num_columns=len(columns),
                    col_index=columns.index("error"),
                    message="",
                )

            processor = AddProductionLocationWithOsID(
                ec_result.moderation_event,
                user,
                record.get("os_id"),
            )

            if facility:
                processor = UpdateProductionLocation(
                    ec_result.moderation_event,
                    user,
                    facility.id,
                )

            try:
                item = processor.process_moderation_event()
                logger.info(
                    f"Processed row: '{row_idx}' ID: '{item.facility_id}'"
                )
            except Exception as error:
                ModerationEvent.objects.filter(
                    uuid=ec_result.moderation_event.uuid
                ).update(
                    status=ModerationEvent.Status.REJECTED.value,
                    action_reason_text_cleaned="direct upload error",
                    action_reason_text_raw="<p>direct upload error</p>\n"
                )
                logger.error(
                    f"Error processing row '{row_idx}': '{str(error)}'"
                )
                raise

    def __create_user(self, email, name, contrib_type):
        if not name:
            raise ValueError(
                "Contributor name is required when creating a new user."
            )

        if not contrib_type:
            raise ValueError(
                "Contributor type is required when creating a new user."
            )

        logger.info(
            f"Creating new user with email: '{email}', name: '{name}', " +
            f"contributor type: '{contrib_type}'."
        )

        with transaction.atomic():
            user = User.objects._create_user(
                email=email,
                password=secrets.token_urlsafe(16),
                is_superuser=False,
                is_staff=False,
                is_active=True,
                should_receive_newsletter=False,
                has_agreed_to_terms_of_service=True,
            )
            contributor = Contributor(
                name=name,
                description="Created automatically",
                contrib_type=contrib_type,
                admin=user,
            )
            contributor.save()
            return user

        return None


def _report_row_error(
        service,
        spreadsheet_id,
        tab_id,
        row_idx,
        columns,
        errors):
    """Log a row-level error and mark that row red in the sheet.

    The log is written first and unconditionally, because marking the
    sheet is the part that can fail: a row still costs only itself
    rather than the whole load, which is the point of reporting it
    here instead of letting the error escape.

    Returns False when the row could not be marked, either because the
    sheet carries no 'error' column to write to or because the Sheets
    API rejected the update.
    """
    message = json.dumps(errors)
    logger.error(f"Error in row '{row_idx}': '{message}'")

    if "error" not in columns:
        return False

    try:
        _mark_row(
            service=service,
            spreadsheet_id=spreadsheet_id,
            tab_id=tab_id,
            row_index=row_idx - 1,
            # The highlight ends at the last supplied column. Reaching
            # past it would exceed the grid on a sheet trimmed to
            # exactly these columns, and the Sheets API rejects the
            # whole batch, losing the error cell with it.
            num_columns=len(columns),
            col_index=columns.index("error"),
            message=message,
            format={
                "backgroundColor": {
                    "red": 1.0,
                    "green": 0.8,
                    "blue": 0.8,
                },
            },
        )
    except Exception as error:
        logger.error(
            f"Could not mark row '{row_idx}' in the sheet: '{error}'"
        )
        return False

    return True


def _mark_row(
        service,
        spreadsheet_id,
        tab_id,
        row_index,
        num_columns,
        col_index,
        message,
        format={}):
    """
    Highlights the specified row in red and sets an error message.
    - service: Google Sheets API service object
    - spreadsheet_id: The spreadsheet ID
    - tab_id: The numeric sheet ID (not the name)
    - row_index: Zero-based row index to highlight
    - num_columns: Number of columns to highlight (e.g., len(columns))
    - col_index: Zero-based column index to write the error message
    - message: The error message to write
    - format: a dictionary containing the formatting to be applied to the row
    """
    requests = [
        {
            "repeatCell": {
                "range": {
                    "sheetId": tab_id,
                    "startRowIndex": row_index,
                    "endRowIndex": row_index + 1,
                    "startColumnIndex": 0,
                    "endColumnIndex": num_columns,
                },
                "cell": {
                    "userEnteredFormat": format,
                },
                "fields": "userEnteredFormat.backgroundColor",
            }
        },
        {
            "updateCells": {
                "rows": [
                    {
                        "values": [
                            {
                                "userEnteredValue": {
                                    "stringValue": message,
                                }
                            }
                        ]
                    }
                ],
                "fields": "userEnteredValue",
                "start": {
                    "sheetId": tab_id,
                    "rowIndex": row_index,
                    "columnIndex": col_index,
                }
            }
        }
    ]
    body = {"requests": requests}
    service.spreadsheets().batchUpdate(
        spreadsheetId=spreadsheet_id, body=body
    ).execute()
