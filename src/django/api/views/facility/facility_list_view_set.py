import operator
import os
import logging
from functools import reduce
from waffle import switch_is_active

from oar.settings import (
    MAX_UPLOADED_FILE_SIZE_IN_BYTES,
    DEBUG
)
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.renderers import JSONRenderer
from rest_framework.exceptions import (
    NotFound,
    PermissionDenied,
    ValidationError
)
from rest_framework.response import Response
from rest_framework.viewsets import ModelViewSet
from django.core.files.uploadedfile import (
    InMemoryUploadedFile,
    TemporaryUploadedFile
)
from django.db import transaction
from django.http import HttpResponse
from django.utils.http import content_disposition_header
from django.db.models import F, Q
from django.utils import timezone

from ...aws_batch import submit_jobs, submit_parse_job
from api.constants import (
    FacilityListItemsQueryParams,
    ProcessingAction,
    APIErrorMessages,
)
from contricleaner.constants import (
    SUPPORTED_FILE_EXTENSIONS,
    UNSUPPORTED_FILE_TYPE_MESSAGE,
)
from api.exceptions import ServiceUnavailableException
from api.list_automation.list_state import settle_status
from api.list_automation.review_requests import withdraw_for
from ...facility_history import create_dissociate_match_change_reason
from ...mail import (
    send_facility_list_rejection_email,
    send_facility_list_submission_confirmation_email,
)
from ...models.contributor.contributor import Contributor
from ...models.facility.facility_list import FacilityList
from ...models.facility.facility_list_item import FacilityListItem
from ...models.facility.facility_match import FacilityMatch
from ...models.facility.list_cleaning_run import (
    ListCleaningEvent,
    ListCleaningRun,
)
from ...models.source import Source
from ...renderers import CSVRenderer
from ...models.user import User
from ...serializers.facility.list_cleaning_serializer import (
    serialize_run,
)
from ...services import list_cleaning
from ...permissions import (
    IsRegisteredAndConfirmed,
    IsSuperuser
)
from ...serializers import (
    FacilityListSerializer,
    FacilityListItemSerializer,
    FacilityListItemsQueryParamsSerializer,
)

log = logging.getLogger(__name__)


NO_COMPLETED_RUN = 'There is no completed run for this list.'


class FacilityListViewSet(ModelViewSet):
    """
    Upload and update facility lists for an authenticated Contributor.
    """
    queryset = FacilityList.objects.select_related('replaced_by')
    serializer_class = FacilityListSerializer
    permission_classes = [IsRegisteredAndConfirmed]
    http_method_names = ['get', 'post', 'head', 'options', 'trace']
    swagger_schema = None

    @transaction.atomic
    def create(self, request):
        """
        Upload a new Facility List.

        ## Request Body

        *Required*

        `file` (`file`): CSV file to upload.

        *Optional*

        `name` (`string`): Name of the uploaded file.

        `description` (`string`): Description of the uploaded file.

        `replaces` (`number`): An optional ID for an existing list to replace
                   with the new list

        ### Sample Response

            {
                "id": 1,
                "name": "list name",
                "description": "list description",
                "file_name": "list-1.csv",
                "is_active": true,
                "is_public": true
            }
        """
        if switch_is_active('disable_list_uploading'):
            raise ServiceUnavailableException(
                APIErrorMessages.MAINTENANCE_MODE
            )
        if 'file' not in request.data:
            raise ValidationError('No file specified.')
        uploaded_file = request.data['file']
        if type(uploaded_file) not in (
                InMemoryUploadedFile, TemporaryUploadedFile):
            raise ValidationError('File not submitted properly.')
        if uploaded_file.size > MAX_UPLOADED_FILE_SIZE_IN_BYTES:
            mb = MAX_UPLOADED_FILE_SIZE_IN_BYTES / (1024*1024)
            raise ValidationError(
                'Uploaded file exceeds the maximum size of {:.1f}MB.'.format(
                    mb))
        extension = os.path.splitext(uploaded_file.name)[1].lower()
        if extension not in SUPPORTED_FILE_EXTENSIONS:
            raise ValidationError(UNSUPPORTED_FILE_TYPE_MESSAGE)

        try:
            contributor = request.user.contributor
        except Contributor.DoesNotExist as exc:
            raise ValidationError(
                'User contributor cannot be None'
            ) from exc

        if 'name' in request.data:
            name = request.data['name']
        else:
            name = os.path.splitext(uploaded_file.name)[0]

        if '|' in name:
            raise ValidationError('Name cannot contain the "|" character.')

        if 'description' in request.data:
            description = request.data['description']
        else:
            description = None

        if description is not None and '|' in description:
            raise ValidationError(
                'Description cannot contain the "|" character.'
            )

        replaces = None
        if 'replaces' in request.data:
            try:
                replaces = int(request.data['replaces'])
            except ValueError as exc:
                raise ValidationError(
                    '"replaces" must be an integer ID.'
                ) from exc
            old_list_qs = FacilityList.objects.filter(
                source__contributor=contributor, pk=replaces)
            if old_list_qs.count() == 0:
                raise ValidationError(
                    f'{replaces} is not a valid FacilityList ID.'
                )
            replaces = old_list_qs[0]
            if FacilityList.objects.filter(replaces=replaces).count() > 0:
                raise ValidationError(
                    f'FacilityList {replaces.pk} has already been replaced.'
                )
            if replaces.status == FacilityList.REJECTED or \
                    not replaces.source.is_active:
                raise ValidationError(
                    f'FacilityList {replaces.pk} cannot be replaced '
                    'because it is inactive, replaced, or rejected.'
                )

        new_list = FacilityList.objects.create(
            name=name,
            description=description,
            file_name=uploaded_file.name,
            file=uploaded_file,
            replaces=replaces,
            match_responsibility=contributor.match_responsibility)
        log.info(f'[List Upload] FacilityList created. ID {new_list.id}.')

        source = Source.objects.create(
            contributor=contributor,
            source_type=Source.LIST,
            facility_list=new_list)
        log.info(f'[List Upload] Source created. ID {source.id}.')

        send_facility_list_submission_confirmation_email(request, new_list)

        if not DEBUG:
            submit_parse_job(new_list)
        elif list_cleaning.feature_enabled():
            # Local development has no AWS Batch. Parse inline so the
            # upload-time review step has something to show; the
            # cleaning run itself starts from the end of the parse.
            self.__parse_inline(new_list)

        serializer = self.get_serializer(new_list)
        return Response(serializer.data)

    @staticmethod
    def __parse_inline(facility_list):
        from ...processing import parse_production_location_list
        try:
            parse_production_location_list(facility_list)
        except Exception as exc:  # noqa: BLE001
            log.exception(
                f'[List Upload] Inline parse failed for list '
                f'{facility_list.id}: {exc}'
            )

    def list(self, request):
        """
        Returns Facility Lists for an authenticated Contributor.

        ## Sample Response
            [
                {
                    "id":16,
                    "name":"11",
                    "description":"list 11",
                    "file_name":"11.csv",
                    "is_active":true,
                    "is_public":true
                },
                {
                    "id":15,
                    "name":"old list 11",
                    "description":"old list 11",
                    "file_name":"11.csv",
                    "is_active":false,
                    "is_public":true
                }
            ]
        """
        try:
            facility_lists = (
                FacilityList
                .objects
                .select_related('replaced_by')
                .filter(source__contributor=request.user.contributor)
                .order_by('-created_at')
            )
        except User.contributor.RelatedObjectDoesNotExist as exc:
            raise ValidationError('User contributor cannot be None') from exc

        return Response(
            self.serializer_class(facility_lists, many=True).data
        )

    def retrieve(self, request, pk):
        """
        Returns data describing a single Facility List.

        ## Sample Response
            {
                "id": 16,
                "name": "list 11",
                "description": "list 11 description",
                "file_name": "11.csv",
                "is_active": true,
                "is_public": true,
                "item_count": 100,
                "item_url": "/api/facility-lists/16/items/"
            }
        """
        try:
            if request.user.is_superuser:
                facility_lists = FacilityList.objects.all()
            else:
                facility_lists = FacilityList.objects.filter(
                    source__contributor=request.user.contributor)

            facility_lists = facility_lists.select_related('replaced_by')

            facility_list = facility_lists.get(pk=pk)
            response_data = self.serializer_class(facility_list).data

            return Response(response_data)
        except FacilityList.DoesNotExist as exc:
            raise NotFound() from exc

    @action(detail=True, methods=['POST'],
            permission_classes=(IsSuperuser,),
            url_path='approve')
    def approve(self, request, pk=None):
        """
        Approve a facility list and trigger batch processing.

        ## Sample Request Body

            {
                "status_change_reason": "The facility data was confirmed."
            }
        """
        try:
            facility_list = self.queryset.get(id=pk)
        except FacilityList.DoesNotExist as exc:
            raise NotFound() from exc

        self._block_while_review_open(facility_list)
        facility_list.status_change_reason = request.data.get('reason', '')
        facility_list.status_change_by = request.user
        facility_list.status = FacilityList.APPROVED
        facility_list.save()

        if facility_list.replaces_id:
            replaced_source = facility_list.replaces.source
            replaced_source.is_active = False
            replaced_source.save()

        if not DEBUG:
            submit_jobs(facility_list)

        return Response(
            self.serializer_class(facility_list).data
        )

    @action(detail=True, methods=['POST'],
            permission_classes=(IsSuperuser,),
            url_path='reject')
    def reject(self, request, pk=None):
        """
        Reject a facility list and send a rejection email.

        ## Sample Request Body

            {
                "status_change_reason": "The CSV is formatted incorrectly."
            }
        """
        try:
            facility_list = self.queryset.select_related('source').get(id=pk)
        except FacilityList.DoesNotExist as exc:
            raise NotFound() from exc

        self._block_while_review_open(facility_list)
        facility_list.status_change_reason = request.data.get('reason', '')
        facility_list.status_change_by = request.user
        facility_list.status = FacilityList.REJECTED
        facility_list.save()

        if facility_list.replaces_id:
            facility_list.replaces = None
            facility_list.save()

        source = facility_list.source
        source.is_active = False
        source.save()

        send_facility_list_rejection_email(request, facility_list)

        return Response(self.serializer_class(facility_list).data)

    @action(detail=True, methods=['get'])
    def items(self, request, pk):
        """
        Returns data about a single page of Facility List Items.

        ## Sample Response
            {
                "count": 25,
                "next": "/api/facility-lists/16/items/?page=2&pageSize=20",
                "previous": null,
                "results": [
                    "id": 1,
                    "matches": [],
                    "country_name": "United States",
                    "processing_errors": null,
                    "matched_facility": null,
                    "row_index": 1,
                    "raw_data": "List item 1, List item address 1",
                    "status": "GEOCODED",
                    "processing_started_at": null,
                    "processing_completed_at": null,
                    "name": "List item 1",
                    "address": "List item address 1",
                    "country_code": "US",
                    "facility_list": 16
                ],
                ...
            }
        """

        special_case_q_statements = {
            FacilityListItem.NEW_FACILITY: Q(
                Q(status__in=('MATCHED', 'CONFIRMED_MATCH')) &
                Q(facility__created_from_id=F('id')) &
                ~Q(facilitymatch__is_active=False)),
            FacilityListItem.MATCHED: Q(
                Q(status='MATCHED') &
                ~Q(facility__created_from_id=F('id')) &
                ~Q(facilitymatch__is_active=False)),
            FacilityListItem.CONFIRMED_MATCH: Q(
                Q(status='CONFIRMED_MATCH') &
                ~Q(facility__created_from_id=F('id')) &
                ~Q(facilitymatch__is_active=False)),
            FacilityListItem.REMOVED: Q(
                Q(facilitymatch__is_active=False) |
                Q(status=FacilityListItem.ITEM_REMOVED)),
        }

        def make_q_from_status(status):
            if status in special_case_q_statements:
                return (special_case_q_statements[status])
            else:
                return Q(status=status)

        params = FacilityListItemsQueryParamsSerializer(
            data=request.query_params
        )
        if not params.is_valid():
            raise ValidationError(params.errors)

        search = request.query_params.get(
            FacilityListItemsQueryParams.SEARCH)
        status = request.query_params.getlist(
            FacilityListItemsQueryParams.STATUS)

        if search is not None:
            search = search.strip()

        try:
            if request.user.is_superuser:
                facility_lists = FacilityList.objects.all()
            else:
                facility_lists = FacilityList.objects.filter(
                    source__contributor=request.user.contributor)

            facility_list = facility_lists.get(pk=pk)
        except FacilityList.DoesNotExist as exc:
            raise NotFound() from exc

        queryset = (
            FacilityListItem
            .objects
            .filter(source=facility_list.source)
        )
        if search is not None and len(search) > 0:
            queryset = queryset.filter(
                Q(facility__name__icontains=search) |
                Q(facility__address__icontains=search) |
                Q(name__icontains=search) |
                Q(address__icontains=search))
        if status is not None and len(status) > 0:
            q_statements = [make_q_from_status(s) for s in status]
            queryset = queryset.filter(reduce(operator.or_, q_statements))

        queryset = queryset.order_by('row_index')

        page_queryset = self.paginate_queryset(queryset)
        if page_queryset is not None:
            serializer = FacilityListItemSerializer(page_queryset,
                                                    many=True)
            return self.get_paginated_response(serializer.data)

        serializer = FacilityListItemSerializer(queryset, many=True)
        return Response(serializer.data)

    # ------------------------------------------------------------------
    # OSDEV-3726: contributor-facing list-cleaning feedback
    # ------------------------------------------------------------------

    def _get_list_for_user(self, request, pk):
        if request.user.is_superuser:
            facility_lists = FacilityList.objects.all()
        else:
            facility_lists = FacilityList.objects.filter(
                source__contributor=request.user.contributor)
        try:
            return facility_lists.get(pk=pk)
        except FacilityList.DoesNotExist as exc:
            raise NotFound() from exc

    @action(detail=True, methods=['get'], url_path='cleaning')
    def cleaning(self, request, pk=None):
        """
        The latest list-cleaning run for the list, its summary and its
        per-row suggestions. internal_note issues are only returned to
        superusers. `run` is null when no run has been started.
        `tour_seen` says whether this user has closed the walkthrough
        before, so the review opens without it.

        The dialog opens before the upload's parse job has run, so
        `parse` says where that stands (`pending`, `done` or `failed`)
        and `parsing_errors` carries the list-level errors of a failed
        parse, the same ones the list page shows: a parse that fails
        never starts a run, so without them `run: null` would be
        indistinguishable from a parse still queued.
        """
        facility_list = self._get_list_for_user(request, pk)
        tour_seen = list_cleaning.tour_seen(request.user)
        run = facility_list.cleaning_runs.first()
        if run is None:
            data = {'run': None, 'summary': None, 'rows': []}
        else:
            run = list_cleaning.settle_run(run)
            data = serialize_run(
                run, include_internal=request.user.is_superuser)
        data['enabled'] = list_cleaning.feature_enabled()
        data['tour_seen'] = tour_seen
        data['parse'] = list_cleaning.parse_state(facility_list)
        data['parsing_errors'] = facility_list.parsing_errors or []
        return Response(data)

    @staticmethod
    def _block_while_review_open(facility_list):
        """
        v3: while the contributor's review window is open the list is
        not final, so moderation waits. A run still waiting on the
        pipeline is polled first, so one that failed out there does not
        hold the list; lapsed windows close here too.
        """
        run = list_cleaning.settle_run(facility_list.cleaning_runs.first())
        if run is not None and list_cleaning.window_open(run):
            raise ValidationError(
                'The contributor can still submit changes to this list '
                f'until {run.review_until.isoformat()}; moderation can '
                'start once the review window has closed.')

    @staticmethod
    def _require_switch():
        if not list_cleaning.feature_enabled():
            raise ValidationError(
                'List-cleaning feedback is switched off.')

    @action(detail=True, methods=['post'], url_path='cleaning/start',
            permission_classes=(IsSuperuser,))
    def cleaning_start(self, request, pk=None):
        """Start (or re-start) a run regardless of the feature switch."""
        facility_list = self._get_list_for_user(request, pk)
        # Under the list's lock, so two restarts at once cannot both
        # create a run, and the current run's, so a submission in
        # flight finishes first and the window check sees its closure.
        try:
            run = list_cleaning.restart_run(
                facility_list,
                runner_name=request.data.get('runner'),
                force=True)
        except list_cleaning.ReviewOpen as e:
            raise ValidationError(str(e))
        return Response(serialize_run(run, include_internal=True))

    @action(detail=True, methods=['post'], url_path='cleaning/decisions')
    def cleaning_decisions(self, request, pk=None):
        """
        Record accept / reject / edit decisions.

        ## Request Body
            {"decisions": [{"id": 12, "decision": "ACCEPTED"},
                           {"id": 13, "decision": "EDITED",
                            "value": "1200"},
                           {"id": 14, "decision": "REMOVED"}],
             "groups": [{"key": "CORRECTION:country_code:country",
                         "decision": "ACCEPTED"}]}
        """
        self._require_switch()
        facility_list = self._get_list_for_user(request, pk)
        run = facility_list.cleaning_runs.first()
        if run is None or run.status != ListCleaningRun.COMPLETE:
            raise ValidationError(NO_COMPLETED_RUN)
        if facility_list.status != FacilityList.PENDING:
            raise ValidationError(
                'Suggestions can only be acted on while the list is '
                'pending moderation.')
        decisions = request.data.get('decisions') or []
        groups = request.data.get('groups') or []
        if not isinstance(decisions, list) or not isinstance(groups, list):
            raise ValidationError('"decisions" and "groups" must be lists.')
        if not decisions and not groups:
            raise ValidationError(
                'Send "decisions" (per suggestion) or "groups" (per error '
                'type), or both.')
        updated = []
        try:
            # One transaction, so a bad group key does not leave the
            # row decisions before it saved.
            with transaction.atomic():
                if decisions:
                    updated += list_cleaning.record_decisions(
                        run, decisions, request.user)
                if groups:
                    updated += list_cleaning.record_group_decisions(
                        run, groups, request.user)
        except list_cleaning.DecisionError as e:
            raise ValidationError(str(e))
        # The summary and groups in full, but only the rows this request
        # changed: on a long list the whole row set is several MB.
        return Response(serialize_run(
            run, include_internal=request.user.is_superuser,
            only_rows={s.row_number for s in updated}))

    @action(detail=True, methods=['post'], url_path='cleaning/submit')
    def cleaning_submit(self, request, pk=None):
        """
        The contributor's one submission: apply every accepted change
        (or none, with {"as_uploaded": true}) and close the review
        window. After this nothing on the list changes.
        """
        self._require_switch()
        facility_list = self._get_list_for_user(request, pk)
        run = facility_list.cleaning_runs.first()
        if run is None or run.status != ListCleaningRun.COMPLETE:
            raise ValidationError(NO_COMPLETED_RUN)
        if facility_list.status != FacilityList.PENDING:
            raise ValidationError(
                'A list can only be submitted while it is pending '
                'moderation.')
        as_uploaded = request.data.get('as_uploaded', False)
        if not isinstance(as_uploaded, bool):
            raise ValidationError('as_uploaded must be true or false.')
        try:
            counts = list_cleaning.submit_run(
                run, request.user, as_uploaded=as_uploaded)
        except list_cleaning.DecisionError as e:
            raise ValidationError(str(e))
        data = serialize_run(
            run, include_internal=request.user.is_superuser)
        data['applied'] = counts
        return Response(data)

    @action(detail=True, methods=['post'], url_path='cleaning/events')
    def cleaning_events(self, request, pk=None):
        """
        Record what the contributor did with the review screen:
        {"kind": "opened" | "resumed" | "left" | "tour_dismissed",
         "meta": {...}}.
        Submitted and lapsed are recorded server-side. A tour_dismissed
        event is remembered per user: the walkthrough no longer opens
        by itself for them on later reviews.

        Whether the review was opened decides what a lapse applies, so
        only the contributor who uploaded the list can say so (a
        superuser can read the list but not speak for them), and only
        while the window is open; closing the walkthrough is about the
        user, not the window.
        """
        self._require_switch()
        facility_list = self._get_list_for_user(request, pk)
        source = getattr(facility_list, 'source', None)
        if source is None or source.contributor.admin_id != request.user.id:
            raise PermissionDenied(
                'Only the contributor who uploaded this list can record '
                'its review events.')
        run = list_cleaning.settle_run(facility_list.cleaning_runs.first())
        if run is None:
            raise ValidationError('There is no run for this list.')
        kind = request.data.get('kind')
        if kind not in ListCleaningEvent.CLIENT_KINDS:
            raise ValidationError(
                f'"kind" must be one of {ListCleaningEvent.CLIENT_KINDS}.')
        meta = request.data.get('meta') or {}
        if not isinstance(meta, dict):
            raise ValidationError('"meta" must be an object.')
        # The window is checked under the run's lock, so an event cannot
        # land on a run a sweep is closing at the same moment.
        try:
            list_cleaning.record_review_event(
                run, kind, user=request.user, meta=meta)
        except list_cleaning.DecisionError as e:
            raise ValidationError(str(e))
        return Response({'recorded': kind}, status=status.HTTP_201_CREATED)

    @action(detail=False, methods=['get'], url_path='cleaning-metrics',
            permission_classes=(IsSuperuser,))
    def cleaning_metrics(self, request):
        """Submit versus click away, across every closed run."""
        return Response(list_cleaning.metrics_summary())

    @action(detail=True, methods=['get'], url_path='cleaning/download',
            renderer_classes=[JSONRenderer, CSVRenderer])
    def cleaning_download(self, request, pk=None):
        """
        The list as it now stands, as CSV: original columns, current
        values, removed rows at the end tagged with the reason.
        `?shape=contribot` is the moderator report's input instead:
        current values only, every row where it was uploaded.
        """
        facility_list = self._get_list_for_user(request, pk)
        # settle first: a window that lapsed since the last read applies
        # the contributor's decisions before the file is built
        run = list_cleaning.settle_run(facility_list.cleaning_runs.first())
        if run is None or run.status != ListCleaningRun.COMPLETE:
            raise ValidationError(NO_COMPLETED_RUN)
        shape = request.query_params.get(
            'shape', list_cleaning.PAIRED_SHAPE)
        if shape not in list_cleaning.DOWNLOAD_SHAPES:
            raise ValidationError(
                'shape must be one of '
                + ', '.join(list_cleaning.DOWNLOAD_SHAPES))
        body = list_cleaning.build_fixed_csv(run, shape=shape)
        stem = os.path.splitext(facility_list.file_name or 'list')[0]
        suffix = '-fixed' if shape == list_cleaning.PAIRED_SHAPE \
            else '-cleaned'
        response = HttpResponse(body, content_type='text/csv')
        response['Content-Disposition'] = content_disposition_header(
            True, f'{stem}{suffix}.csv')
        return response

    @transaction.atomic
    @action(detail=True, methods=['post'],
            url_path='remove')
    def remove_item(self, request, pk=None):
        try:
            facility_list = FacilityList.objects.get(pk=pk)
            is_users_facility = request.user.has_contributor and \
                request.user.contributor == facility_list.source.contributor

            if not is_users_facility and not request.user.is_superuser:
                raise FacilityList.DoesNotExist

            # While the contributor's review window is open, rows are
            # removed through the review and its single submission, so
            # the list cannot change underneath it.
            review = list_cleaning.settle_run(
                facility_list.cleaning_runs.first())
            if review is not None and list_cleaning.window_open(review):
                raise ValidationError(
                    'This list is still being reviewed; remove rows from '
                    'the review screen and submit it there.')

            facility_list_item = (
                FacilityListItem
                .objects
                .filter(source=facility_list.source)
                .get(pk=request.data.get('list_item_id'))
            )
            matches_to_deactivate = (
                FacilityMatch
                .objects
                .filter(facility_list_item=facility_list_item)
            )
            if len(matches_to_deactivate) == 0:
                now = str(timezone.now())
                facility_list_item.processing_results.append({
                    'action': ProcessingAction.ITEM_REMOVED,
                    'started_at': now,
                    'error': False,
                    'finished_at': now,
                })
                facility_list_item.status = FacilityListItem.ITEM_REMOVED
                facility_list_item.save()
                # A removed row is final, so a request asking a moderator
                # to look at it can never be answered either way. Closed
                # here because this path takes a row out of the hold
                # without going through `pending.reconcile`, which is where
                # every other exit closes its request.
                withdraw_for([facility_list_item.pk])
                # Same reason the request is closed here: this is an exit
                # from the hold, so the list it leaves behind may now have
                # nothing waiting and be finished rather than in progress.
                settle_status(facility_list, facility_list.source)

            else:
                # Call `save` in a loop rather than use `update` to make sure
                # that django-simple-history can log the changes
                for item in matches_to_deactivate:
                    item.is_active = False
                    reason = create_dissociate_match_change_reason(
                        facility_list_item,
                        item.facility,
                    )

                    item._change_reason = reason
                    item.save()

            facility_list_item.refresh_from_db()

            response_data = FacilityListItemSerializer(facility_list_item).data

            response_data['list_statuses'] = (facility_list
                                              .source
                                              .facilitylistitem_set
                                              .values_list('status', flat=True)
                                              .distinct())

            return Response(response_data)
        except FacilityList.DoesNotExist as exc:
            raise NotFound() from exc
        except FacilityListItem.DoesNotExist as exc:
            raise NotFound() from exc
        except FacilityMatch.DoesNotExist as exc:
            raise NotFound() from exc
