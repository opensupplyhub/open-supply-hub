import uuid
from countries.lib.countries import COUNTRY_CHOICES

from django.contrib.gis.db import models as gis_models
from django.contrib.postgres import fields as postgres
from django.db import models
from api.constants import OriginSource


class FacilityListItem(models.Model):
    """
    Data, metadata, and workflow status and results for a single line from a
    facility list file.
    """
    UPLOADED = 'UPLOADED'
    PARSED = 'PARSED'
    DUPLICATE = 'DUPLICATE'
    GEOCODED = 'GEOCODED'
    GEOCODED_NO_RESULTS = 'GEOCODED_NO_RESULTS'
    MATCHED = 'MATCHED'
    POTENTIAL_MATCH = 'POTENTIAL_MATCH'
    CONFIRMED_MATCH = 'CONFIRMED_MATCH'
    ERROR = 'ERROR'
    ERROR_PARSING = 'ERROR_PARSING'
    ERROR_GEOCODING = 'ERROR_GEOCODING'
    ERROR_MATCHING = 'ERROR_MATCHING'
    DELETED = 'DELETED'
    ITEM_REMOVED = 'ITEM_REMOVED'

    # A row the automated checks flagged on a list that was approved without
    # a moderator. It is not on OS Hub and it has not been removed: it is
    # waiting for its contributor to fix it. Deliberately not `ITEM_REMOVED`,
    # which is final and says a moderator took the row out, and deliberately
    # not `PARSED`, which is what geocoding picks rows up by - a pending row
    # must not be loaded while the error that flagged it is still there.
    ITEM_PENDING = 'ITEM_PENDING'

    # NEW_FACILITY is a meta status. If the `status` of a `FacilityListItem` is
    # `MATCHED` or `CONFIRMED_MATCH` and the `facility` was `created_from` the
    # `FacilityListItem` then the item represents a new facility.
    NEW_FACILITY = 'NEW_FACILITY'

    # REMOVED is also a meta status. A `FacilityListItem` has been removed if
    # any of its `FacilityMatch`es have `is_active` set to False.
    REMOVED = 'REMOVED'

    # These status choices must be kept in sync with the client's
    # If a new status is added, add supporting styles src/react/src/App.css
    # `facilityListItemStatusChoicesEnum`.
    STATUS_CHOICES = (
        (UPLOADED, UPLOADED),
        (PARSED, PARSED),
        (DUPLICATE, DUPLICATE),
        (GEOCODED, GEOCODED),
        (GEOCODED_NO_RESULTS, GEOCODED_NO_RESULTS),
        (MATCHED, MATCHED),
        (POTENTIAL_MATCH, POTENTIAL_MATCH),
        (CONFIRMED_MATCH, CONFIRMED_MATCH),
        (ERROR, ERROR),
        (ERROR_PARSING, ERROR_PARSING),
        (ERROR_GEOCODING, ERROR_GEOCODING),
        (ERROR_MATCHING, ERROR_MATCHING),
        (DELETED, DELETED),
        (ITEM_REMOVED, ITEM_REMOVED),
        (ITEM_PENDING, ITEM_PENDING)
    )

    ERROR_STATUSES = [ERROR, ERROR_PARSING, ERROR_GEOCODING, ERROR_MATCHING,
                      DUPLICATE]
    COMPLETE_STATUSES = [MATCHED, CONFIRMED_MATCH]

    class Meta:
        indexes = [
            models.Index(fields=['source', 'row_index'],
                         name='api_fli_facility_list_row_idx'),
            models.Index(fields=['country_code', 'clean_name',
                                 'clean_address'],
                         name='api_fli_match_fields_idx')
        ]

    uuid = models.UUIDField(
        null=False,
        default=uuid.uuid4,
        unique=True,
        editable=False,
        help_text='Unique identifier for the facility list item.'
    )
    source = models.ForeignKey(
        'Source',
        null=False,
        on_delete=models.PROTECT,
        help_text='The source from which this item was created.'
    )
    row_index = models.IntegerField(
        null=False,
        editable=False,
        help_text='Index of this line in the CSV file.')
    raw_data = models.TextField(
        null=False,
        blank=False,
        help_text='The full, unparsed CSV line as it appeared in the file.')
    raw_header = models.TextField(
        null=False,
        blank=False,
        default='',
        help_text='The full, unparsed CSV header as it appeared in the file.')
    raw_json = models.JSONField(
        null=False,
        blank=False,
        help_text='Key-value pairs of the parsed CSV row and header.',
        default=dict)
    status = models.CharField(
        max_length=200,
        null=False,
        blank=False,
        choices=STATUS_CHOICES,
        default=UPLOADED,
        help_text='The current workflow progress of the line item.')
    processing_started_at = models.DateTimeField(
        null=True,
        help_text=('When background processing of this item started. '
                   'Items awaiting processing will have a null value.'))
    processing_completed_at = models.DateTimeField(
        null=True,
        help_text=('When background processing of this item finished. '
                   'Items awaiting or in process will have a null value.'))
    processing_results = models.JSONField(
        default=list,
        help_text=('Diagnostic details logged by background processing '
                   'including details returned from the geocoder.'))
    name = models.CharField(
        max_length=300,
        null=False,
        blank=False,
        help_text='The name of the facility taken from the raw data.')
    address = models.CharField(
        max_length=300,
        null=False,
        blank=False,
        help_text='The address of the facility taken from the raw data.')
    country_code = models.CharField(
        max_length=2,
        null=False,
        blank=False,
        choices=COUNTRY_CHOICES,
        help_text=('The ISO 3166-1 alpha-2 country code of the facility taken '
                   'directly from the raw data or looked up based on a full '
                   'country name provided in the raw data.'))
    sector = postgres.ArrayField(
        models.CharField(max_length=50, null=False, blank=False),
        help_text='The sector(s) for goods made at the facility',
    )
    geocoded_point = gis_models.PointField(
        null=True,
        help_text=('The geocoded location the facility address field taken '
                   'from the raw data.'))
    geocoded_address = models.CharField(
        max_length=1000,
        null=True,
        blank=True,
        help_text='The geocoded address of the facility.')
    facility = models.ForeignKey(
        'Facility',
        null=True,
        on_delete=models.PROTECT,
        help_text=('The facility created from this list item or the '
                   'previously existing facility to which this list '
                   'item was matched.'))
    moderation_event = models.OneToOneField(
        'ModerationEvent',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        help_text=(
            'The moderation event whose approval flow created this list item, '
            'when applicable (e.g. production location moderation pipeline). '
            'At most one list item per moderation event.'
        ),
    )
    clean_name = models.CharField(
        max_length=2000,
        null=False,
        blank=False,
        default='',
        help_text='The cleaned name of the facility.')
    clean_address = models.CharField(
        max_length=2000,
        null=False,
        blank=False,
        default='',
        help_text='The cleaned address of the facility.')
    origin_source = models.CharField(
        choices=OriginSource.CHOICES,
        blank=True,
        null=True,
        max_length=200,
        help_text="The environment value where instance running"
    )

    # --- External-source provenance (OSDEV-3070) ---
    # The external information source this row came from. Per-row: one source
    # per data-center row. Distinct from Source.source_type (LIST/SINGLE).
    source_name = models.CharField(
        max_length=500,
        null=True,
        blank=True,
        help_text=('Name of the external information source this row came '
                   'from (e.g. "US EPA FRS", an operator website).')
    )
    source_link = models.URLField(
        max_length=2000,
        null=True,
        blank=True,
        help_text='Link to the external source for this row.'
    )
    information_source_type = models.CharField(
        max_length=200,
        null=True,
        blank=True,
        help_text=('Type of the external information source (e.g. air quality '
                   'permit, press release, company website). Renamed from the '
                   'schema field "source_type" to avoid colliding with '
                   'Source.source_type.')
    )
    date_of_source = models.CharField(
        max_length=10,
        null=True,
        blank=True,
        help_text=('Date stated by the external source, at whatever '
                   'precision is available, as an ISO 8601 reduced-precision '
                   'string: YYYY, YYYY-MM, or YYYY-MM-DD.')
    )

    # --- Data-collection provenance (OSDEV-3071) ---
    # added_on_date -> use `created_at`; added_by / added_by_type -> the
    # Source's `contributor` (approximate; contrib_type differs from the
    # schema enum).
    notes = models.TextField(
        null=True,
        blank=True,
        help_text='Notes on judgment calls made during data collection.'
    )
    data_collection_methodology = models.TextField(
        null=True,
        blank=True,
        help_text=('How the data was collected (e.g. copied from a website, '
                   'scraped, downloaded directly from source).')
    )
    ai_usage_notes = models.TextField(
        null=True,
        blank=True,
        help_text=('Details of any AI usage during collection: model and '
                   'version, tasks performed, and extent of human review.')
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    # Set when this row's batch never came back from the judgment pass, so
    # only the deterministic rules layer looked at it. Deliberately separate
    # from the error tags: it is not a fault in the contributor's data, it is
    # the absence of a verdict, so it must not read as an error a contributor
    # is asked to fix. Guided moderation surfaces it, and v2 must refuse to
    # auto-approve a row carrying it.
    automated_check_incomplete = models.BooleanField(
        null=False,
        default=False,
        help_text=('True if the automated checks did not fully run on this '
                   'row, so its verdict is incomplete.')
    )

    # Guided moderation splits a submitted list into exactly these two
    # sections. They are derived from the row's current critical error tags,
    # never stored, so adding or deleting a tag moves the row with no second
    # field to keep in step.
    SECTION_TO_REMOVE = 'TO_REMOVE'
    SECTION_TO_APPROVE = 'TO_APPROVE'

    @property
    def critical_error_tags(self):
        '''
        The row's currently applied tags that count as critical errors.

        Reads `self.error_tags.all()` rather than filtering in the database so
        that a caller which has already prefetched the tags (guided moderation
        renders a whole list at once) does not issue a query per row. The
        trade-off is that an un-prefetched caller loads every tag on the row
        to find the critical ones, which is bounded by the number of distinct
        error codes and so is small.
        '''
        return [
            tag for tag in self.error_tags.all()
            if tag.error_tag.is_critical
        ]

    @property
    def is_flagged(self):
        '''
        True when the row still carries at least one critical error, i.e. it
        must not go on OS Hub as it stands.
        '''
        return len(self.critical_error_tags) > 0

    @property
    def moderation_section(self):
        return (
            self.SECTION_TO_REMOVE if self.is_flagged
            else self.SECTION_TO_APPROVE
        )

    @property
    def has_active_complete_match(self):
        from .facility_match import FacilityMatch
        return self.facilitymatch_set.filter(
            is_active=True,
            status__in=[
                FacilityMatch.AUTOMATIC,
                FacilityMatch.CONFIRMED,
                FacilityMatch.MERGED
            ]
        ).count() > 0

    def __str__(self):
        return 'FacilityListItem {id} - {status}'.format(**self.__dict__)
