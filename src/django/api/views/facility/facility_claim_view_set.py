import json
import re
import logging
from datetime import datetime
from api.models.transactions.index_facilities_new import index_facilities_new

from api.helpers.helpers import validate_workers_count
from api.isic_taxonomy.isic_lookup import entries_from_filter_values
from rest_framework.decorators import action
from rest_framework.exceptions import (
    NotFound,
    PermissionDenied,
    ValidationError
)
from rest_framework.response import Response
from rest_framework.viewsets import ModelViewSet
from django.contrib.gis.geos import GEOSGeometry
from django.core.exceptions import FieldDoesNotExist
from django.db import models, transaction
from django.db.models import Prefetch
from django.http import HttpResponseRedirect
from django.utils import timezone
from waffle import switch_is_active

from api.constants import (
    FacilityClaimReviewNoteTypes,
    FacilityClaimStatuses,
    FacilityClaimWaitingOn,
)
from ...exceptions import BadRequestException
from ...extended_fields import create_extendedfields_for_claim
from ...services.claim_contribution_service import (
    CLAIM_NAME_ADDRESS_EDIT_SWITCH,
    record_claim_contribution,
)
from ...services.claim_live_check_service import (
    get_live_check_state,
    give_up_live_check,
    is_claim_live_check_active,
    record_live_check_review,
    request_review,
    start_live_check,
    unavailable_state,
)
from ...services.claim_quality_check_service import (
    SOURCE_CLAIMED_DETAILS,
    record_claim_quality_outcome,
)
from ...services.claim_quality_warnings import validate_dismissed_warnings
from ...services.facility_claim_review_note_service import (
    create_review_note,
)
from ...services.facility_claim_status_service import (
    mark_waiting_on_claimant,
    record_ai_approval,
    record_ai_review,
    resolve_denial_type,
)
from ...mail import (
    describe_pending_claim_changes,
    send_approved_claim_notice_to_list_contributors,
    send_claim_facility_approval_email,
    send_claim_facility_denial_email,
    send_claim_facility_revocation_email,
    send_claim_update_notice_to_list_contributors,
    send_claim_updated_by_claimant_notice,
    send_message_to_claimant_email,
)
from ...helpers.attachment_download import generate_attachment_download_url
from ...helpers.claim_attachments import (
    create_claim_attachment,
    delete_claim_attachment,
    validate_attachment_files,
)
from ...models.contributor.contributor import Contributor
from ...models.extended_field import ExtendedField
from ...models.facility.facility_claim import FacilityClaim
from ...models.facility.facility_claim_review_note import (
    FacilityClaimReviewNote
)
from ...models.facility.facility_claim_attachments import (
    FacilityClaimAttachments
)
from ...models.facility.facility import Facility
from ...permissions import (
    IsRegisteredAndConfirmed,
    IsSuperuser
)
from ...serializers import (
    ApprovedFacilityClaimSerializer,
    FacilityClaimDashboardSerializer,
    FacilityClaimDetailsSerializer,
    FacilityClaimListQueryParamsSerializer
)
from ...serializers.facility.edit_pending_claim_serializer import (
    EditPendingClaimSerializer,
    PendingClaimSerializer,
)
from ...serializers.facility.facility_create_claim_serializer import (
    validate_claimed_name_or_address,
)
from ..make_report import _report_facility_claim_email_error_to_rollbar

log = logging.getLogger(__name__)


# Field groups the claimed-details PUT applies in bulk. get_claimed_details
# iterates these same tuples when copying request values onto the claim, so
# a field added to any group is tracked for no-op detection automatically.
CLAIM_PROFILE_ARRAY_FIELDS = (
    'facility_affiliations',
    'facility_certifications',
    'facility_product_types',
    'facility_production_types',
    'sector',
)

CLAIM_PROFILE_DATE_FIELDS = (
    'opening_date',
)

# ISIC values, sent as "level:code" lists and stored as full entries. Edits
# publish like the other claim fields (OSDEV-2974).
CLAIM_PROFILE_ISIC_FIELDS = {'isic_4': '4', 'isic_5': '5'}

CLAIM_PROFILE_EMISSION_FIELDS = (
    'estimated_annual_throughput',
    'energy_coal',
    'energy_natural_gas',
    'energy_diesel',
    'energy_kerosene',
    'energy_biomass',
    'energy_charcoal',
    'energy_animal_waste',
    'energy_electricity',
    'energy_other',
)

CLAIM_PROFILE_SIMPLE_FIELDS = (
    'facility_description',
    'facility_name_english',
    'facility_name_native_language',
    'facility_address',
    'facility_phone_number',
    'facility_phone_number_publicly_visible',
    'facility_website',
    'facility_website_publicly_visible',
    'facility_minimum_order_quantity',
    'facility_average_lead_time',
    'point_of_contact_person_name',
    'point_of_contact_email',
    'point_of_contact_publicly_visible',
    'office_official_name',
    'office_address',
    'office_country_code',
    'office_phone_number',
    'office_info_publicly_visible',
)

# The claimant's asserted name and address (OSDEV-3405). Also in
# CLAIM_PROFILE_SIMPLE_FIELDS, but validated and normalized with the rules
# of claim submission before the bulk copy: a changed value is recorded as
# a contribution, which ContriCleaner would otherwise reject after the fact.
CLAIM_NAME_ADDRESS_FIELDS = (
    'facility_name_english',
    'facility_address',
)

# The production location field each claim field replaces when asserted.
CLAIM_NAME_ADDRESS_FACILITY_FIELDS = {
    'facility_name_english': 'name',
    'facility_address': 'address',
}

CLAIM_NAME_ADDRESS_MAX_LENGTH = FacilityClaim._meta.get_field(
    'facility_name_english'
).max_length

# Fields get_claimed_details assigns individually rather than through the
# group loops above. A new individually-assigned field must be added here
# by hand, or edits touching only that field would be dropped as "no-op".
CLAIM_PROFILE_INDIVIDUAL_FIELDS = (
    'parent_company_id',
    'parent_company_name',
    'facility_workers_count',
    'facility_female_workers_percentage',
    'facility_type',
    'other_facility_type',
    'facility_location',
)

# Every claim field the claimed-details PUT can modify. Used to detect
# no-op saves: an unconditional save bumps updated_at even when nothing
# changed, which pollutes the claimed section's "last updated" date and
# makes claim-data recency untrustworthy across channels.
CLAIM_PROFILE_TRACKED_FIELDS = (
    CLAIM_PROFILE_INDIVIDUAL_FIELDS
    + CLAIM_PROFILE_ARRAY_FIELDS
    + tuple(CLAIM_PROFILE_ISIC_FIELDS)
    + CLAIM_PROFILE_DATE_FIELDS
    + CLAIM_PROFILE_EMISSION_FIELDS
    + CLAIM_PROFILE_SIMPLE_FIELDS
)


def validate_claimed_name_address(data, claim):
    """Validate and normalize the name and address of a claimed-details
    PUT with the rules the claim form applies at submission: stripped, at
    most the column length, and never only punctuation or whitespace.
    Returns {field_name: value_or_None}. Raises ValidationError, keyed by
    field, for a rejected value.

    While the enable_claim_name_address_edit switch is on both values are
    required: the form shows them pre-filled with the values the location
    currently lists, so a blank can only be a deliberate deletion, and a
    claim with no name or address would fall back to those values anyway.
    Echoing the location's current value back for a claim that does not
    assert its own keeps the claim's NULL: nothing new is being asserted,
    so nothing should be recorded, and the claimed section's "last
    updated" date should not move. With the switch off blank is stored as
    NULL, as before the fields were editable.
    """
    required = switch_is_active(CLAIM_NAME_ADDRESS_EDIT_SWITCH)
    normalized = {}
    for field_name in CLAIM_NAME_ADDRESS_FIELDS:
        value = data.get(field_name)
        if value is not None and not isinstance(value, str):
            raise ValidationError({field_name: ['Not a valid string.']})
        if value is not None and len(value) > CLAIM_NAME_ADDRESS_MAX_LENGTH:
            raise ValidationError({field_name: [
                'Ensure this field has no more than '
                f'{CLAIM_NAME_ADDRESS_MAX_LENGTH} characters.'
            ]})
        try:
            value = validate_claimed_name_or_address(field_name, value)
        except ValidationError as exc:
            raise ValidationError({field_name: exc.detail}) from exc
        if value is None and required:
            raise ValidationError({field_name: ['This field is required.']})
        if (
            value is not None
            and getattr(claim, field_name) is None
            and value == getattr(
                claim.facility,
                CLAIM_NAME_ADDRESS_FACILITY_FIELDS[field_name],
            )
        ):
            value = None
        normalized[field_name] = value
    return normalized


def get_tracked_claim_value(claim, field_name):
    """Return the claim field value normalized through the model field's
    to_python, so raw request values (e.g. the string "False" from a form
    submit) compare equal to their saved database representation.

    Text fields additionally treat NULL and the empty string as the same
    value. They are distinct in the database but identical everywhere a
    user can see them, and the claim form submits '' for every field left
    blank — so without this, the first save of a claim holding NULLs
    counts as a change and bumps updated_at without altering anything
    visible. Most approved claims carry such NULLs, so nearly every
    claimant would have seen one unexplained "last updated" bump.

    Deliberately keyed on field type rather than name: the visibility
    booleans in CLAIM_PROFILE_SIMPLE_FIELDS keep NULL and False distinct,
    since those genuinely differ (unanswered vs. answered "no").
    """
    value = getattr(claim, field_name)
    try:
        model_field = claim._meta.get_field(field_name)
    except FieldDoesNotExist:
        # Attname-only entries such as parent_company_id.
        return value
    try:
        value = model_field.to_python(value)
    except Exception:
        return value
    if isinstance(model_field, (models.CharField, models.TextField)):
        return '' if value is None else value
    return value


class FacilityClaimViewSet(ModelViewSet):
    """
    Viewset for admin operations on FacilityClaims.
    """
    queryset = FacilityClaim.objects.select_related(
        'facility',
        'contributor',
        'contributor__admin',
        'status_change_by',
        'campaign',
    ).all()
    serializer_class = FacilityClaimDashboardSerializer
    permission_classes = [IsSuperuser]
    swagger_schema = None
    throttle_classes = []

    def create(self, request):
        pass

    def delete(self, request):
        pass

    def list(self, request):
        params = FacilityClaimListQueryParamsSerializer(
            data=self.request.query_params
        )
        if not params.is_valid():
            raise ValidationError(params.errors)

        statuses = params.validated_data.get('statuses')
        countries = params.validated_data.get('countries')
        campaigns = params.validated_data.get('campaigns')

        queryset = FacilityClaim.objects.select_related(
            'facility',
            'contributor',
            'contributor__admin',
            'status_change_by',
            'campaign',
        ).prefetch_related(
            # select_related('author'): notes_meta reports is_automated
            # from note.author.email — without this it is an N+1 per note.
            Prefetch(
                'facilityclaimreviewnote_set',
                queryset=FacilityClaimReviewNote.objects.select_related(
                    'author'
                ),
            )
        ).all().order_by('-id')
        if statuses:
            queryset = queryset.filter(status__in=statuses)
        if countries:
            queryset = queryset.filter(facility__country_code__in=countries)
        if campaigns:
            queryset = queryset.filter(campaign__code__in=campaigns)

        response_data = FacilityClaimDashboardSerializer(
            queryset, many=True
        ).data

        return Response(response_data)

    def retrieve(self, request, pk=None):
        if not switch_is_active('claim_a_facility'):
            raise NotFound()

        try:
            claim = FacilityClaim.objects.get(pk=pk)
            response_data = FacilityClaimDetailsSerializer(claim).data

            return Response(response_data)
        except FacilityClaim.DoesNotExist as exc:
            raise NotFound() from exc

    @staticmethod
    def _get_claim_for_update(pk):
        """
        The claim, with its row locked until the request's transaction
        ends. The endpoints that decide a claim (approve, deny, revoke)
        or record the automation account's review read the claim and
        write it back later; without the lock two of them overlapping
        can write from a copy the other has already changed
        (OSDEV-3795). message_claimant takes it late, for its one write,
        so the lock is never held while an email is sent. Must be called
        inside a transaction.
        """
        return FacilityClaim.objects.select_for_update().get(pk=pk)

    @transaction.atomic
    @action(detail=True,
            methods=['post'],
            url_path='message-claimant')
    def message_claimant(self, request, pk=None):
        if not request.user.is_superuser:
            raise PermissionDenied()

        try:
            claim = FacilityClaim.objects.get(pk=pk)
            message = request.data.get('message', '')

            if not message:
                raise BadRequestException('Message is required.')

            # Creates the CLAIMANT_MESSAGE review note and sends the
            # email as one unit (see mail.py) — @transaction.atomic
            # rolls the note back if the send fails.
            asked_at = timezone.now()
            send_message_to_claimant_email(request, claim, message)
            # The row is locked only now, after the email has gone, so a
            # slow mail service never holds the lock that the claimant's
            # own edits and the other moderator actions wait on. Reading
            # the claim again under the lock is what stops a message
            # that overlaps an approval from marking a decided claim as
            # waiting on the claimant.
            claim = self._get_claim_for_update(pk)
            mark_waiting_on_claimant(claim, asked_at=asked_at)

            response_data = FacilityClaimDetailsSerializer(claim).data
            return Response(response_data)
        except FacilityClaim.DoesNotExist as exc:
            raise NotFound() from exc

    @transaction.atomic
    @action(detail=True,
            methods=['post'],
            url_path='approve')
    def approve_claim(self, request, pk=None):
        if not switch_is_active('claim_a_facility'):
            raise NotFound()

        if not request.user.is_superuser:
            raise PermissionDenied()

        try:
            claim = self._get_claim_for_update(pk)

            if claim.status != FacilityClaimStatuses.PENDING:
                raise BadRequestException(
                    'Only PENDING claims can be approved.',
                )

            approved_claims_for_facility_count = (
                FacilityClaim
                .objects
                .filter(status=FacilityClaimStatuses.APPROVED)
                .filter(facility=claim.facility)
                .count()
            )
            if approved_claims_for_facility_count > 0:
                raise BadRequestException(
                    'A facility may have at most one approved facility claim'
                )

            claim.status_change_reason = request.data.get('reason', '')
            claim.status_change_by = request.user
            claim.status_change_date = timezone.now()
            claim.status = FacilityClaimStatuses.APPROVED
            record_ai_approval(claim, request.user)
            claim.save()
            Facility.update_facility_updated_at_field(claim.facility_id)

            note = (
                f'Status was updated to {FacilityClaimStatuses.APPROVED} '
                f'for reason: {claim.status_change_reason}'
            )

            create_review_note(claim, request.user, note)

            create_extendedfields_for_claim(claim)

            # Record the claimed name and address as a contribution so the
            # location's submission history shows them, and move the pin
            # to the claimed address where that is safe. Runs inside this
            # transaction, before any email goes out: if it fails the
            # approval rolls back rather than going live with its history
            # missing.
            record_claim_contribution(claim, request.user)

            send_claim_facility_approval_email(request, claim)

            try:
                send_approved_claim_notice_to_list_contributors(request,
                                                                claim)
            except Exception:
                _report_facility_claim_email_error_to_rollbar(claim)

            response_data = FacilityClaimDetailsSerializer(claim).data
            return Response(response_data)
        except FacilityClaim.DoesNotExist as exc:
            raise NotFound() from exc

    @transaction.atomic
    @action(detail=True,
            methods=['post'],
            url_path='deny')
    def deny_claim(self, request, pk=None):
        if not switch_is_active('claim_a_facility'):
            raise NotFound()

        if not request.user.is_superuser:
            raise PermissionDenied()

        try:
            claim = self._get_claim_for_update(pk)

            if claim.status != FacilityClaimStatuses.PENDING:
                raise BadRequestException(
                    'Only PENDING claims can be denied.',
                )

            denial_type = resolve_denial_type(
                request.user, request.data.get('denial_type')
            )

            claim.status_change_reason = request.data.get('reason', '')
            claim.status_change_by = request.user
            claim.status_change_date = timezone.now()
            claim.status = FacilityClaimStatuses.DENIED
            claim.denial_type = denial_type
            claim.save()
            Facility.update_facility_updated_at_field(claim.facility_id)

            note = (
                f'Status was updated to {FacilityClaimStatuses.DENIED} '
                f'for reason: {claim.status_change_reason}'
            )

            create_review_note(claim, request.user, note)

            send_claim_facility_denial_email(request, claim)

            response_data = FacilityClaimDetailsSerializer(claim).data
            return Response(response_data)
        except FacilityClaim.DoesNotExist as exc:
            raise NotFound() from exc

    @transaction.atomic
    @action(detail=True,
            methods=['post'],
            url_path='revoke')
    def revoke_claim(self, request, pk=None):
        if not switch_is_active('claim_a_facility'):
            raise NotFound()

        if not request.user.is_superuser:
            raise PermissionDenied()

        try:
            claim = self._get_claim_for_update(pk)

            if claim.status != FacilityClaimStatuses.APPROVED:
                raise BadRequestException(
                    'Only APPROVED claims can be revoked.',
                )

            claim.status_change_reason = request.data.get('reason', '')
            claim.status_change_by = request.user
            claim.status_change_date = timezone.now()
            claim.status = FacilityClaimStatuses.REVOKED
            claim.save()
            Facility.update_facility_updated_at_field(claim.facility_id)

            note = (
                f'Status was updated to {FacilityClaimStatuses.REVOKED} '
                f'for reason: {claim.status_change_reason}'
            )

            create_review_note(claim, request.user, note)

            send_claim_facility_revocation_email(request, claim)

            ExtendedField.objects.filter(facility_claim=claim).delete()
            index_facilities_new([claim.facility_id])

            response_data = FacilityClaimDetailsSerializer(claim).data
            return Response(response_data)
        except FacilityClaim.DoesNotExist as exc:
            raise NotFound() from exc

    @transaction.atomic
    @action(detail=True,
            methods=['post'],
            url_path='note')
    def add_note(self, request, pk=None):
        if not switch_is_active('claim_a_facility'):
            raise NotFound()

        if not request.user.is_superuser:
            raise PermissionDenied()

        try:
            claim = self._get_claim_for_update(pk)

            note = request.data.get('note')
            create_review_note(
                claim,
                request.user,
                note,
                FacilityClaimReviewNoteTypes.INTERNAL,
            )
            record_ai_review(claim, request.user, note)
            record_live_check_review(request, claim, request.user, note)

            response_data = FacilityClaimDetailsSerializer(claim).data
            return Response(response_data)
        except FacilityClaim.DoesNotExist as exc:
            raise NotFound() from exc

    @transaction.atomic
    @action(detail=True,
            methods=['GET', 'PUT'],
            url_path='claimed',
            permission_classes=(IsRegisteredAndConfirmed,))
    def get_claimed_details(self, request, pk=None):
        if not switch_is_active('claim_a_facility'):
            raise NotFound()

        try:
            claim = (
                FacilityClaim
                .objects
                .filter(contributor=request.user.contributor)
                .filter(status=FacilityClaimStatuses.APPROVED)
                .get(pk=pk)
            )
            if request.user.contributor != claim.contributor:
                raise NotFound()

            if request.method == 'GET':
                response_data = ApprovedFacilityClaimSerializer(claim).data
                return Response(response_data)

            snapshot = {
                field: get_tracked_claim_value(claim, field)
                for field in CLAIM_PROFILE_TRACKED_FIELDS
            }

            claimed_name_address = validate_claimed_name_address(
                request.data, claim
            )
            # Validated up front, before any write, so a malformed list
            # rejects the whole save rather than a partially applied one.
            try:
                dismissed_warnings = validate_dismissed_warnings(
                    request.data.get('dismissed_warnings')
                )
            except ValidationError as exc:
                raise ValidationError(
                    {'dismissed_warnings': exc.detail}
                ) from exc

            # Also read before any write: an unknown contributor id is a
            # field error and must leave the claim as it was.
            parent_company, parent_company_name = (
                self.__read_parent_company(
                    request.data.get('facility_parent_company')
                )
            )

            female_workers_percentage = (
                self.__read_female_workers_percentage(
                    request.data.get('facility_female_workers_percentage')
                )
            )

            prev_location = claim.facility_location
            location_data = request.data.get('facility_location') or ''
            if location_data != '':
                claim.facility_location = GEOSGeometry(
                    json.dumps(location_data))
            if claimed_name_address['facility_address'] is None:
                claim.facility_location = None

            claim.parent_company = parent_company
            claim.parent_company_name = parent_company_name

            try:
                workers_count = request.data.get('facility_workers_count')

                if len(workers_count) == 0:
                    workers_count = None
                elif not validate_workers_count(workers_count):
                    workers_count = None

            except (ValueError, TypeError):
                workers_count = None

            claim.facility_workers_count = workers_count

            claim.facility_female_workers_percentage = (
                female_workers_percentage
            )

            facility_type = request.data.get('facility_type')

            claim.facility_type = facility_type

            if facility_type == FacilityClaim.OTHER:
                other_facility_type = request.data.get('other_facility_type')
            else:
                other_facility_type = None
            claim.other_facility_type = other_facility_type

            for field_name in CLAIM_PROFILE_ARRAY_FIELDS:
                data = request.data.get(field_name)
                if data:
                    setattr(claim, field_name, data)
                else:
                    setattr(claim, field_name, None)

            for field_name, revision in CLAIM_PROFILE_ISIC_FIELDS.items():
                if field_name not in request.data:
                    continue
                entries = entries_from_filter_values(
                    request.data.get(field_name), revision,
                )
                if entries is None:
                    raise ValidationError({
                        field_name: (
                            f'Each value must be an ISIC Rev. {revision} '
                            'code, e.g. class:1410.'
                        ),
                    })
                setattr(claim, field_name, entries or None)

            for date_field in CLAIM_PROFILE_DATE_FIELDS:
                value = request.data.get(date_field)

                if not value:
                    setattr(claim, date_field, None)
                    continue

                try:
                    setattr(
                        claim,
                        date_field,
                        datetime.fromisoformat(value).date(),
                    )
                except (ValueError, TypeError):
                    setattr(claim, date_field, None)

            for field_name in CLAIM_PROFILE_EMISSION_FIELDS:
                value = request.data.get(field_name, None)

                if not value:
                    setattr(claim, field_name, None)
                    continue

                try:
                    setattr(claim, field_name, int(value))
                except (ValueError, TypeError):
                    setattr(claim, field_name, None)

            for field_name in CLAIM_PROFILE_SIMPLE_FIELDS:
                setattr(claim, field_name, request.data.get(field_name))

            for field_name, value in claimed_name_address.items():
                setattr(claim, field_name, value)

            # A changed address is geocoded by record_claim_contribution,
            # which moves the pin under the same guards as claim approval
            # (nothing while enable_claim_address_pin_move is off, no move
            # on an approximate result, a review note when the pin stays).
            # The service geocodes only when the claim holds no pin, so
            # the pin left by an earlier geocode is dropped first. The
            # claimed-details form always echoes the pin it was given, so
            # only a point that differs from the stored one counts as a
            # pin the claimant placed, and that one is kept as is. The
            # service is told whether the address changed at all, so a
            # name-only edit never geocodes, even when the claim's address
            # holds no pin from an earlier blocked geocode.
            address_changed = (
                snapshot['facility_address']
                != get_tracked_claim_value(claim, 'facility_address')
            )
            claimant_placed_pin = (
                claim.facility_location is not None
                and claim.facility_location != prev_location
            )
            regeocode_address = (
                address_changed
                and claim.facility_address is not None
                and not claimant_placed_pin
                and switch_is_active(CLAIM_NAME_ADDRESS_EDIT_SWITCH)
            )
            if regeocode_address:
                claim.facility_location = None

            # Skip the save (and its side effects: updated_at bump, claim
            # reindex trigger, extended-field rebuild, notification email)
            # when no tracked value actually changed.
            has_changes = any(
                snapshot[field] != get_tracked_claim_value(claim, field)
                for field in CLAIM_PROFILE_TRACKED_FIELDS
            )
            if not has_changes:
                response_data = ApprovedFacilityClaimSerializer(claim).data
                return Response(response_data)

            claim.save()
            Facility.update_facility_updated_at_field(claim.facility_id)

            # Read the diff now: the contribution recording below may save
            # the claim again (to store a geocoded pin), and the notice
            # email would otherwise report only that later save.
            changes = claim.get_changes()

            create_extendedfields_for_claim(claim)

            # Conditionally update the facility location if it was changed on
            # the approved claim. If the location was removed from the claim we
            # revert the location.
            if claim.facility_location is not None:
                if prev_location != claim.facility_location:
                    claim.facility.location = claim.facility_location
                    claim.facility._change_reason = \
                        'Location updated on FacilityClaim ({})'.format(
                            claim.id)
                    claim.facility.save()
            elif regeocode_address:
                # The pin follows the new address, or stays, as the
                # contribution recording decides.
                pass
            else:
                if prev_location is not None:
                    claim.facility.location = \
                        claim.facility.created_from.geocoded_point
                    claim.facility._change_reason = (
                        'Reverted location to created_from after clearing '
                        'claim location'
                    )
                    claim.facility.save()

            # No explicit reindex needed here: the DB trigger
            # facility_claim_post_update_insert_indexing_trigger fires on the
            # claim UPDATE and refreshes the claim-derived FacilityIndex
            # columns (including claim_info) via
            # perform_facility_claim_indexing. See OSDEV-2679.

            # A changed name or address is a new contribution from the
            # claimant: record it so the submission history keeps every
            # value they have asserted, not just the latest.
            name_or_address_changed = any(
                snapshot[field] != get_tracked_claim_value(claim, field)
                for field in CLAIM_NAME_ADDRESS_FIELDS
            )
            if name_or_address_changed:
                record_claim_contribution(
                    claim, request.user, geocode=address_changed
                )
                # Logs what was saved for the quality check (OSDEV-3489)
                # and leaves the moderators a note of any warnings the
                # claimant continued past. Only a changed value was
                # checked, so only a changed value has an outcome.
                record_claim_quality_outcome(
                    claim,
                    request.user,
                    dismissed_warnings,
                    SOURCE_CLAIMED_DETAILS,
                )

            try:
                send_claim_update_notice_to_list_contributors(
                    request, claim, changes
                )
            except Exception:
                _report_facility_claim_email_error_to_rollbar(claim)

            response_data = ApprovedFacilityClaimSerializer(claim).data
            return Response(response_data)
        except FacilityClaim.DoesNotExist as exc:
            raise NotFound() from exc
        except Contributor.DoesNotExist as exc:
            raise NotFound('No contributor found for that user') from exc

    @staticmethod
    def __read_female_workers_percentage(value):
        """
        The percentage of female workers as a whole number from 0 to
        100, or None when the field is empty. Anything else is a field
        error: it used to be saved as it was (112) or cleared without a
        word (45.5).
        """
        if value is None or value == '':
            return None
        percentage = None
        if isinstance(value, bool):
            pass
        elif isinstance(value, int):
            percentage = value
        elif isinstance(value, float) and value.is_integer():
            percentage = int(value)
        elif isinstance(value, str) and re.fullmatch(
            r'[0-9]{1,3}', value.strip()
        ):
            # Plain digits only, the rule the dashboard form applies: no
            # sign, no other script's digits, and short enough that
            # int() cannot be handed thousands of digits.
            percentage = int(value.strip())
        if percentage is None or not 0 <= percentage <= 100:
            raise ValidationError({
                'facility_female_workers_percentage': [
                    'Enter a whole number from 0 to 100.'
                ]
            })
        return percentage

    @staticmethod
    def __read_parent_company(data):
        """
        The parent company sent with a claimed-details save, as
        (contributor, name).

        The form sends {id, name}. An integer id names a contributor. A
        value the claimant typed has no contributor: its id is missing,
        null (a new value) or the name itself (a typed value that was
        saved before and is sent back as it was read), and it is kept
        as the name alone. An integer id that matches no contributor is
        a field error, so the save answers 400 and not 404.
        """
        if not isinstance(data, dict):
            return None, None

        contributor_id = data.get('id')
        if (isinstance(contributor_id, int)
                and not isinstance(contributor_id, bool)):
            try:
                contributor = Contributor.objects.get(pk=contributor_id)
            except Contributor.DoesNotExist as exc:
                raise ValidationError({
                    'facility_parent_company': [
                        'No contributor was found for that parent company.'
                    ]
                }) from exc
            return contributor, contributor.name

        name = data.get('name')
        name = name.strip() if isinstance(name, str) else ''
        max_length = FacilityClaim._meta.get_field(
            'parent_company_name'
        ).max_length
        if len(name) > max_length:
            raise ValidationError({
                'facility_parent_company': [
                    'The parent company must be {} characters or '
                    'fewer.'.format(max_length)
                ]
            })
        return None, name or None

    @staticmethod
    def __stamp_claimant_update(claim):
        """
        Record that the claimant changed something on this claim.
        claimant_updated_at is deliberately separate from updated_at,
        which moderator actions also bump — the claims queue sorts on
        this field to surface claims edited since review started.
        """
        claim.claimant_updated_at = timezone.now()
        # The claimant acted, so the next move is OS Hub's (OSDEV-3795).
        claim.waiting_on = FacilityClaimWaitingOn.OS_HUB
        claim.save(update_fields=[
            'claimant_updated_at',
            'waiting_on',
            'updated_at',
        ])

    @staticmethod
    def __notify_claims_team_of_update(request, claim, changes):
        """
        AC #5: the Claims team is notified on every claimant save. Sent
        best-effort — a mail failure must not roll back the edit — and
        deferred with transaction.on_commit, so a save that ends up
        rolled back sends nothing, and the claim row lock is not held
        open across the SMTP round-trip.
        """
        def send():
            try:
                send_claim_updated_by_claimant_notice(
                    request, claim, changes
                )
            except Exception:
                _report_facility_claim_email_error_to_rollbar(claim)

        transaction.on_commit(send)

    def __get_owned_pending_claim(self, request, pk, for_update=False):
        """
        Fetch a claim the requesting user may edit: they are its
        contributor and it is still PENDING. Anything else — including
        a claim that exists but belongs to someone else or has been
        decided — is a 404, so the endpoint does not leak which claim
        ids exist.

        for_update=True takes a row lock on the claim (requires the
        caller to be inside a transaction): the mutating endpoints
        count-then-insert attachments and read-modify-write claim
        fields, and atomic alone does not serialize those against a
        concurrent request — two simultaneous uploads could both read
        the same attachment count and land over the cap. Contention is
        only ever the owning claimant racing themselves, so the lock is
        cheap; it is skipped for plain reads.
        """
        try:
            queryset = FacilityClaim.objects.all()
            if for_update:
                queryset = queryset.select_for_update()
            return queryset.get(
                pk=pk,
                contributor=request.user.contributor,
                status=FacilityClaimStatuses.PENDING,
            )
        except (FacilityClaim.DoesNotExist, Contributor.DoesNotExist) as exc:
            raise NotFound() from exc

    @action(detail=True,
            methods=['GET', 'POST'],
            url_path='live-check',
            permission_classes=(IsRegisteredAndConfirmed,))
    def live_check(self, request, pk=None):
        """
        The live check of the requesting claimant's own claim
        (OSDEV-3804). POST asks the claims automation pipeline to
        review the claim now and returns at once; GET reports where
        that check stands. A POST with `timed_out` set starts nothing:
        it records that the page has stopped waiting. All return
        {status, fixes, checks_left} and nothing a moderator or the
        pipeline wrote.

        Only the claim's own contributor may call it; anyone else gets
        a 404, as does everyone while the claim_live_check switch is
        off. Unlike the pending claim endpoints it also answers for a
        decided claim, so a claimant whose claim was just approved can
        read that.

        The check must never cost a claimant their submission, which
        is already saved by the time this is called. Any failure in
        here is logged and answered as UNAVAILABLE rather than a 500.
        """
        if not switch_is_active('claim_a_facility'):
            raise NotFound()
        if not is_claim_live_check_active():
            raise NotFound()

        starting = request.method == 'POST'
        try:
            to_request = None
            with transaction.atomic():
                claims = FacilityClaim.objects.filter(
                    pk=pk, contributor__admin=request.user
                )
                if starting:
                    claims = claims.select_for_update(of=('self',))
                claim = claims.first()
                if claim is None:
                    raise NotFound()
                if not starting:
                    state = get_live_check_state(request, claim)
                elif request.data.get('timed_out'):
                    state = give_up_live_check(request, claim)
                else:
                    state, to_request = start_live_check(request, claim)
            # Outside the transaction: the claim's row lock is released
            # and the new check is committed before anything is sent.
            if to_request is not None:
                state = request_review(claim, to_request)
        except NotFound:
            raise
        except Exception:
            log.exception('Live claim check failed for claim %s.', pk)
            state = unavailable_state()

        return Response(state)

    @transaction.atomic
    @action(detail=True,
            methods=['GET', 'PATCH'],
            url_path='pending',
            permission_classes=(IsRegisteredAndConfirmed,))
    def pending(self, request, pk=None):
        """
        Claimant-facing view (GET) and edit (PATCH) of their own
        PENDING claim. OSDEV-3370. PATCH accepts any subset of the
        claim form's fields; validation is shared with claim creation
        via EditPendingClaimSerializer. Attachments are managed through
        the attachments sub-resource, not here.
        """
        if not switch_is_active('claim_a_facility'):
            raise NotFound()

        claim = self.__get_owned_pending_claim(
            request, pk, for_update=request.method == 'PATCH'
        )

        if request.method == 'GET':
            return Response(PendingClaimSerializer(claim).data)

        serializer = EditPendingClaimSerializer(
            data=request.data,
            partial=True,
        )
        serializer.is_valid(raise_exception=True)

        changed_fields = serializer.apply_to_claim(claim)
        if changed_fields:
            claim.claimant_updated_at = timezone.now()
            # The claimant acted, so the next move is OS Hub's
            # (OSDEV-3795).
            claim.waiting_on = FacilityClaimWaitingOn.OS_HUB
            # simple-history records this save with history_user set to
            # the claimant via HistoryRequestMiddleware, which is what
            # lets moderators see exactly what the claimant changed.
            claim.save()
            self.__notify_claims_team_of_update(
                request,
                claim,
                describe_pending_claim_changes(claim, changed_fields),
            )

        return Response(PendingClaimSerializer(claim).data)

    @transaction.atomic
    @action(detail=True,
            methods=['POST'],
            url_path='attachments',
            permission_classes=(IsRegisteredAndConfirmed,))
    def add_attachments(self, request, pk=None):
        """
        Add attachment files to the requesting claimant's own PENDING
        claim. The MAX_ATTACHMENT_AMOUNT cap applies to the claim's
        lifetime total (submission plus edits), not per request.
        """
        if not switch_is_active('claim_a_facility'):
            raise NotFound()

        files = request.FILES.getlist('files')
        if not files:
            raise BadRequestException('No files submitted.')

        claim = self.__get_owned_pending_claim(request, pk, for_update=True)

        existing_count = FacilityClaimAttachments.objects.filter(
            claim=claim
        ).count()
        validate_attachment_files(files, existing_count=existing_count)

        created = [create_claim_attachment(file, claim) for file in files]

        self.__stamp_claimant_update(claim)
        self.__notify_claims_team_of_update(
            request,
            claim,
            ['Added document: {}'.format(attachment.file_name)
             for attachment in created],
        )

        return Response(PendingClaimSerializer(claim).data)

    @transaction.atomic
    @action(detail=True,
            methods=['DELETE'],
            url_path=r'attachments/(?P<attachment_pk>[0-9]+)',
            permission_classes=(IsRegisteredAndConfirmed,))
    def delete_attachment(self, request, pk=None, attachment_pk=None):
        """
        Remove one attachment from the requesting claimant's own
        PENDING claim. Deletes the database row and the stored file
        together (file cleanup runs in the post_delete signal).
        """
        if not switch_is_active('claim_a_facility'):
            raise NotFound()

        claim = self.__get_owned_pending_claim(request, pk, for_update=True)

        try:
            attachment = FacilityClaimAttachments.objects.get(
                pk=attachment_pk,
                claim=claim,
            )
        except FacilityClaimAttachments.DoesNotExist as exc:
            raise NotFound() from exc

        deleted_file_name = attachment.file_name
        delete_claim_attachment(attachment)

        self.__stamp_claimant_update(claim)
        self.__notify_claims_team_of_update(
            request,
            claim,
            ['Removed document: {}'.format(deleted_file_name)],
        )

        return Response(PendingClaimSerializer(claim).data)

    @action(detail=True,
            methods=['GET'],
            url_path=r'attachments/(?P<attachment_pk>[0-9]+)/download',
            permission_classes=(IsRegisteredAndConfirmed,))
    def download_attachment(self, request, pk=None, attachment_pk=None):
        """
        Authorization-checked attachment download: the claim's own
        contributor or a superuser (moderator), nobody else. Responds
        with a 302 redirect to a presigned URL that is valid for 60
        seconds and scoped to this single object, minted by the
        dedicated signing role. Raw storage URLs are not exposed
        anywhere else in the API.
        """
        if not switch_is_active('claim_a_facility'):
            raise NotFound()

        try:
            attachment = FacilityClaimAttachments.objects.select_related(
                'claim'
            ).get(pk=attachment_pk, claim_id=pk)
        except FacilityClaimAttachments.DoesNotExist as exc:
            raise NotFound() from exc

        is_moderator = request.user.is_superuser
        if not is_moderator:
            try:
                is_owner = (
                    attachment.claim.contributor
                    == request.user.contributor
                )
            except Contributor.DoesNotExist as exc:
                raise NotFound() from exc
            if not is_owner:
                # 404, not 403: no existence leak.
                raise NotFound()

        if not attachment.claim_attachment:
            raise NotFound()

        url = generate_attachment_download_url(attachment)
        return HttpResponseRedirect(url)
