import logging
import json

from django.conf import settings
from django.db import transaction
from django.db.models.signals import post_delete, post_save, pre_delete
from django.dispatch import receiver
from opensearchpy.exceptions import \
    ConnectionError, NotFoundError, AuthorizationException

from api.models.facility.facility import Facility
from api.models.facility.facility_list_item import FacilityListItem
from api.models.extended_field import ExtendedField
from api.models.facility.facility_claim import FacilityClaim
from api.models.facility.facility_claim_attachments import (
    FacilityClaimAttachments
)
from api.models.facility.facility_activity_report import FacilityActivityReport
from api.models.facility.facility_location import FacilityLocation
from api.models.facility.facility_alias import FacilityAlias
from api.models.moderation_event import ModerationEvent
from api.models.facility.list_cleaning_run import ListCleaningRun
from api.models.contributor.contributor import Contributor
from api.services.opensearch.opensearch import OpenSearchServiceConnection
from oar.rollbar import report_error_to_rollbar
from api.views.v1.index_names import OpenSearchIndexNames


log = logging.getLogger(__name__)


def signal_error_notifier(error_log_message, response):
    log.error(error_log_message)
    report_error_to_rollbar(
        message=error_log_message,
        extra_data={
            'response_result': json.dumps(response),
        }
    )


@receiver(post_delete, sender=Facility)
def location_post_delete_handler_for_opensearch(instance, **kwargs):
    """
    Remove the facility's production-locations document.

    Candidates (OSDEV-3243) are kept out of that index, so for them the
    document is normally missing. The delete is still attempted so that
    a document left behind by any future confirmed-to-candidate
    transition can never be orphaned; a 404 is then the expected outcome
    and is not an inconsistency. Candidate deletes happen inside the
    retirement transaction (OSDEV-3246), so an OpenSearch outage is
    logged and swallowed for them instead of rolling the retirement
    back; for confirmed facilities it still propagates.
    """
    opensearch = OpenSearchServiceConnection()
    try:
        response = opensearch.client.delete(
            index=OpenSearchIndexNames.PRODUCTION_LOCATIONS_INDEX,
            id=instance.id,
        )
    except NotFoundError:
        if instance.is_candidate:
            log.debug(
                '[Location Deletion] Candidate %s had no OpenSearch '
                'document, as expected.',
                instance.id,
            )
            return
        # opensearch-py raises on a 404 rather than returning
        # result='not_found'; same inconsistency as reported below.
        signal_error_notifier(
            '[Location Deletion] Facility not found in OpenSearch, '
            'indicating data inconsistency.',
            {'result': 'not_found', 'id': instance.id},
        )
        return
    except ConnectionError:
        if instance.is_candidate:
            log.error(
                '[Location Deletion] Lost connection to OpenSearch while '
                'deleting candidate %s; continuing, the document is not '
                'expected to exist.',
                instance.id,
            )
            return
        log.error(
            '[Location Deletion] Lost connection to OpenSearch cluster.'
        )
        raise

    if response and response.get('result') == 'not_found':
        if instance.is_candidate:
            return
        error_log_message = (
            "[Location Deletion] Facility not found "
            "in OpenSearch, indicating "
            "data inconsistency."
        )
        signal_error_notifier(error_log_message, response)


@receiver(post_save, sender=ListCleaningRun)
def list_cleaning_run_closed_handler(instance, update_fields=None, **kwargs):
    """
    When a contributor's review closes (they submitted, or the window
    lapsed), carry the findings still standing into guided moderation once
    the surrounding transaction has committed. A no-op unless the
    `enable_guided_moderation` switch is on, and it never raises into the
    submission that triggered it.
    """
    if not update_fields or 'closed_at' not in update_fields:
        return
    if instance.closed_at is None:
        return
    from api.list_automation import feature, review_handoff
    if not feature.is_enabled():
        return
    run_id = instance.pk
    transaction.on_commit(lambda: review_handoff.on_review_closed(run_id))


@receiver(post_save, sender=ModerationEvent)
def moderation_event_update_handler_for_opensearch(
    instance,
    created,
    **kwargs
):
    if created:
        return

    opensearch = OpenSearchServiceConnection()
    try:
        response = opensearch.client.update(
            index=OpenSearchIndexNames.MODERATION_EVENTS_INDEX,
            id=str(instance.uuid),
            body={
                "doc": {
                    "uuid": str(instance.uuid),
                    "status": str(instance.status),
                    "os_id": instance.os_id
                }
            },
        )
    except ConnectionError:
        log.error(
            "[Moderation Event Updating] "
            "Lost connection to OpenSearch cluster."
        )
        raise
    except NotFoundError:
        log.error(
            "[Moderation Event Updating] "
            "ModerationEvent not found in OpenSearch."
        )
        return
    except AuthorizationException:
        log.error(
            "[Moderation Event Updating] "
            "Authorization error when accessing OpenSearch."
        )
        return

    if response and response.get('result') == 'not_found':
        error_log_message = (
            "[Moderation Event Updating] "
            "ModerationEvent not found in OpenSearch, "
            "indicating data inconsistency."
        )
        signal_error_notifier(error_log_message, response)


def set_origin_source_on_create(instance, created, **kwargs):
    if created and instance.origin_source is None:
        instance.origin_source = settings.INSTANCE_SOURCE
        instance.save(update_fields=['origin_source'])


for model in [
    FacilityListItem,
    ExtendedField,
    FacilityClaim,
    FacilityAlias,
    FacilityActivityReport,
    FacilityLocation
]:
    post_save.connect(set_origin_source_on_create, sender=model)


@receiver(
    post_delete,
    sender=FacilityClaimAttachments,
    dispatch_uid='claim_attachment_file_cleanup',
)
def claim_attachment_post_delete_file_cleanup(instance, **kwargs):
    """
    Remove the stored file when an attachment row is deleted. Django
    emulates FK cascades in Python, so this also runs for every
    attachment removed by deleting its claim (e.g. facility deletion).
    save=False because the row is already gone.
    """
    if instance.claim_attachment:
        try:
            instance.claim_attachment.delete(save=False)
        except Exception:
            # The row is already gone, so the in-memory instance is the
            # last thing that knows which S3 object this was. Log the
            # storage key: without it, recovering an orphaned object
            # would mean diffing the whole bucket against the table.
            storage_key = instance.claim_attachment.name
            log.exception(
                'Failed to delete stored file for claim attachment %s '
                '(claim %s, storage key %s)',
                instance.pk,
                instance.claim_id,
                storage_key,
            )
            report_error_to_rollbar(
                message='Failed to delete stored claim attachment file',
                extra_data={
                    'attachment_id': instance.pk,
                    'claim_id': instance.claim_id,
                    'storage_key': storage_key,
                    'file_name': instance.file_name,
                },
            )


@receiver(
    pre_delete,
    sender=Contributor,
    dispatch_uid='close_deleted_contributor_claim_campaigns',
)
def close_deleted_contributor_claim_campaigns(instance, **kwargs):
    """
    A deleted contributor's claim campaigns are kept, with no owner
    (ClaimCampaign.contributor is SET_NULL), so their claims stay
    attributed. Close them first so they stop collecting new claims.
    Runs for every way a contributor is deleted: the
    delete_user_and_contributor command, Django admin, or a cascade.
    """
    # Imported here: the service imports api.models, which this module's
    # import is part of loading.
    from api.services.claim_campaign_service import (
        close_contributor_campaigns,
    )
    close_contributor_campaigns(instance)
