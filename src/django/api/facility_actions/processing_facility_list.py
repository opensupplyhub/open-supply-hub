import logging
import traceback
from typing import Any, Dict, Optional, Set, List, Union

from django.contrib.gis.geos import Point
from django.db import transaction
from django.utils import timezone

from api.constants import FileHeaderField, ProcessingAction
from api.extended_fields import (
    create_extendedfields_for_single_item,
    create_partner_extendedfields_for_single_item,
)
from api.helpers.data_center import extract_provenance
from api.partner_fields.list_upload import (
    build_partner_column_mappings,
    partner_values_for_row,
)
from api.helpers.helpers import exact_duplicate_key
from api.facility_actions.processing_facility import ProcessingFacility
from api.models.facility.facility_list import FacilityList
from api.models.facility.facility_list_item import FacilityListItem
from api.models.source import Source
from api.views.fields.create_nonstandard_fields import (
    create_nonstandard_fields
)
from contricleaner.lib.dto.list_dto import ListDTO
from contricleaner.lib.dto.row_dto import RowDTO
from oar.rollbar import report_error_to_rollbar

log = logging.getLogger(__name__)


class ProcessingFacilityList(ProcessingFacility):
    '''
    Class to process a facility list.
    '''

    def __init__(self, processing_input: Dict[str, Any]) -> None:
        self.__facility_list: FacilityList = processing_input['facility_list']
        # It can be None if there are CC internal errors.
        self.__contri_cleaner_processed_data: Union[ListDTO, None] = \
            processing_input.get('contri_cleaner_processed_data')
        self.__parsing_started: str = processing_input['parsing_started']
        # It can be None if there aren't CC internal errors.
        self.__internal_errors: Union[List[Dict], None] = \
            processing_input.get('internal_errors')

    def process_facility(self) -> None:
        if self.__internal_errors:
            self.__handle_cc_internal_errors()
            return
        if self.__contri_cleaner_processed_data.errors:
            self.__handle_list_level_errors()
            return

        rows = self.__contri_cleaner_processed_data.rows
        header_row_keys = rows[0].raw_json.keys()
        header_str = ','.join(header_row_keys)

        self.__facility_list.header = header_str
        # A parse that gets this far succeeded, so errors left by an
        # earlier attempt on the same list (an operator re-running the
        # parse step) no longer describe it. The cleaning endpoint and
        # the list page both read this field as "the last parse failed".
        self.__facility_list.parsing_errors = []
        self.__facility_list.save()

        create_nonstandard_fields(
            header_row_keys,
            self.__facility_list.source.contributor
        )

        # OSDEV-4092: work out once which columns carry partner
        # (Spotlight) field values for this contributor. Empty for every
        # contributor without partner fields, which is almost all of them.
        # Every row's keys, not just the first row's: the CSV parser
        # builds each row with `dict(zip(header, values))`, which
        # truncates a short line, so a ragged first row would hide a
        # column from the whole file.
        self.__partner_column_mappings = build_partner_column_mappings(
            self.__facility_list.source.contributor,
            {key for row in rows for key in row.raw_json.keys()},
        )
        # Hold the matched fields so the per-row creation does not rebuild
        # `all_partner_fields_including_inactive`, which is a fresh query
        # every time it is read, once for each row of the list.
        self.__partner_fields = list({
            mapping.partner_field.id: mapping.partner_field
            for mapping in self.__partner_column_mappings.values()
        }.values())

        is_geocoded: bool = False
        parsed_items: Set[str] = set()

        for idx, row in enumerate(rows):
            # Created a partially filled FacilityListItem to save valid data
            # and to provide an item for saving any errors that may exist
            # below.
            item = self._create_facility_list_item(
                self.__facility_list.source, row, idx, header_str
            )
            log.info(f'[List Upload] FacilityListItem created. Id {item.id}!')

            self.__handle_row_errors(item, row)

            if item.status != FacilityListItem.ERROR_PARSING:
                item.sector = row.sector
                item.country_code = row.country_code
                item.name = row.name
                item.clean_name = row.clean_name
                item.address = row.address
                item.clean_address = row.clean_address
                try:
                    self.__process_valid_item(item, row)
                except Exception as e:
                    self.__handle_processing_exception(item, e)

            self.__finalize_item_processing(item, is_geocoded, parsed_items)

        self.__start_list_cleaning()

    def __start_list_cleaning(self) -> None:
        '''
        OSDEV-3726: kick off the contributor-facing list-cleaning run now
        that rows exist with ids to attach results to. Gated by the
        `enable_list_cleaning_feedback` switch inside `start_run`, and never
        allowed to break the parse step.
        '''
        from api.services.list_cleaning import fail_to_start, start_run
        try:
            # The parse runs inside the list-create transaction, so a
            # database error here is kept to its own savepoint: without
            # one it would abort the outer transaction and roll the
            # parsed rows back while the parse looked to have succeeded.
            with transaction.atomic():
                run = start_run(self.__facility_list)
        except Exception as e:
            error_message = (
                f'[List Upload] Could not start list cleaning run: {e}'
            )
            log.error(error_message)
            report_error_to_rollbar(
                message=error_message,
                extra_data={'affected_list': str(self.__facility_list)}
            )
            # Leave a FAILED run behind, so the contributor's dialog
            # shows "checks unavailable" instead of waiting for a run
            # that will never come. Its own savepoint, and never a
            # reason to fail the parse.
            try:
                with transaction.atomic():
                    fail_to_start(self.__facility_list)
            except Exception as record_error:
                log.error(
                    '[List Upload] Could not record the failed list '
                    f'cleaning start either: {record_error}'
                )
            return
        if run is not None:
            log.info(
                f'[List Upload] List cleaning run {run.id} started for '
                f'FacilityList {self.__facility_list.id} '
                f'({run.runner}, {run.status}).'
            )

    @staticmethod
    def _create_facility_list_item(
        source: Source, row: RowDTO, idx: int, header_str: str
    ) -> FacilityListItem:
        return FacilityListItem.objects.create(
            row_index=idx,
            raw_data=','.join(f'"{value}"' for value in row.raw_json.values()),
            raw_json=row.raw_json,
            raw_header=header_str,
            sector=[],
            source=source,
            **extract_provenance(row.raw_json),
        )

    def __handle_cc_internal_errors(self) -> None:
        self.__facility_list.parsing_errors = self.__internal_errors
        self.__facility_list.save()
        log.error(
            '[List Upload] CC Internal Errors: '
            f'{self.__internal_errors}'
        )

    def __handle_list_level_errors(self) -> None:
        self.__facility_list.parsing_errors = \
            self.__contri_cleaner_processed_data.errors
        self.__facility_list.save()
        log.error(
            '[List Upload] CC List-Level Errors: '
            f'{self.__contri_cleaner_processed_data.errors}'
        )

    def __handle_row_errors(self, item: FacilityListItem, row: RowDTO) -> None:
        if row.errors:
            stringified_cc_err_messages = '\n'.join(
                [f"{error['message']}" for error in row.errors]
            )
            log.error(
                f'[List Upload] CC Parsing Error: '
                f'{stringified_cc_err_messages}'
            )
            log.info(f'[List Upload] FacilityListItem Id: {item.id}')
            item.status = FacilityListItem.ERROR_PARSING
            item.processing_results.append(
                {
                    'action': ProcessingAction.PARSE,
                    'started_at': self.__parsing_started,
                    'error': True,
                    'message': str(stringified_cc_err_messages),
                    'trace': traceback.format_exc(),
                    'finished_at': str(timezone.now()),
                }
            )

    def __process_valid_item(
        self, item: FacilityListItem, row: RowDTO
    ) -> None:
        lat: Optional[float] = row.fields.get(FileHeaderField.LAT)
        lng: Optional[float] = row.fields.get(FileHeaderField.LNG)

        if lat and lng:
            item.geocoded_point = Point(lng, lat)
            self.is_geocoded = True

        # OSDEV-4092: read and check the partner (Spotlight) values
        # first. Writing the ordinary extended fields and only then
        # failing the row would leave those rows behind with a NULL
        # facility forever, since a failed item is never matched.
        #
        # They are read from `row.raw_json` rather than `row.fields`:
        # ContriCleaner builds `fields` from the keys its serializers
        # emit, and a partner field column matches none of them, so it
        # never reaches `fields`. `raw_json` is the row as parsed, keyed
        # by the file's own headers.
        partner_values, partner_errors = partner_values_for_row(
            row.raw_json,
            self.__partner_column_mappings,
        )
        if partner_errors:
            # Matches the v1 API, which rejects a contribution whose
            # partner value does not validate rather than storing it
            # without that value.
            self.__handle_partner_field_errors(item, partner_errors)
            return

        create_extendedfields_for_single_item(item, row.fields)

        if partner_values:
            create_partner_extendedfields_for_single_item(
                item,
                partner_values,
                self.__partner_fields,
            )

    def __handle_partner_field_errors(
        self, item: FacilityListItem, errors: List[str]
    ) -> None:
        message = '\n'.join(errors)
        log.error(f'[List Upload] Partner field error: {message}')
        log.info(f'[List Upload] FacilityListItem Id: {item.id}')
        item.status = FacilityListItem.ERROR_PARSING
        item.processing_results.append(
            {
                'action': ProcessingAction.PARSE,
                'started_at': self.__parsing_started,
                'error': True,
                'message': message,
                'trace': '',
                'finished_at': str(timezone.now()),
            }
        )

    def __handle_processing_exception(
        self, item: FacilityListItem, exception: Exception
    ) -> None:
        error_message = (
            f'[List Upload] Creation of ExtendedField error: {exception}'
        )
        log.error(error_message)
        report_error_to_rollbar(
            message=error_message,
            extra_data={'affected_list': str(self.__facility_list)}
        )
        log.info(f'[List Upload] FacilityListItem Id: {item.id}')

        item.status = FacilityListItem.ERROR_PARSING
        item.processing_results.append(
            {
                'action': ProcessingAction.PARSE,
                'started_at': self.__parsing_started,
                'error': True,
                'message': str(exception),
                'trace': traceback.format_exc(),
                'finished_at': str(timezone.now()),
            }
        )

    def __finalize_item_processing(
        self, item: FacilityListItem, is_geocoded: bool, parsed_items: Set[str]
    ) -> None:
        if item.status != FacilityListItem.ERROR_PARSING:
            item.status = FacilityListItem.PARSED
            item.processing_results.append(
                {
                    'action': ProcessingAction.PARSE,
                    'started_at': self.__parsing_started,
                    'error': False,
                    'finished_at': str(timezone.now()),
                    'is_geocoded': is_geocoded,
                }
            )

            core_fields = exact_duplicate_key(
                item.country_code, item.clean_name, item.clean_address
            )
            if core_fields in parsed_items:
                item.status = FacilityListItem.DUPLICATE
            else:
                parsed_items.add(core_fields)
        item.save()
