import uuid
from django.db import models
from django.db.models import JSONField

from api.constants import (
    MatchResponsibility,
    OriginSource
)


class FacilityList(models.Model):
    """
    Metadata for an uploaded list of facilities.
    """
    uuid = models.UUIDField(
        null=False,
        default=uuid.uuid4,
        unique=True,
        editable=False,
        help_text='Unique identifier for the facility list.'
    )
    name = models.CharField(
        max_length=200,
        null=False,
        blank=False,
        help_text='The name of list. Defaults to name of the uploaded file.')
    description = models.TextField(
        null=True,
        blank=True,
        help_text='The description of list.')
    file_name = models.CharField(
        max_length=200,
        null=False,
        blank=False,
        editable=False,
        help_text='The full name of the uploaded file.')
    header = models.TextField(
        null=False,
        blank=False,
        editable=False,
        help_text='The header row of the uploaded CSV.')
    replaces = models.OneToOneField(
        'self',
        null=True,
        blank=True,
        unique=True,
        on_delete=models.PROTECT,
        related_name='replaced_by',
        help_text=('If not null this list is an updated version of the '
                   'list specified by this field.'))
    match_responsibility = models.CharField(
        choices=MatchResponsibility.CHOICES,
        default=MatchResponsibility.MODERATOR,
        max_length=12,
        help_text="Who is responsible for moderating this list's data"
    )
    file = models.FileField(
        null=True,
        blank=True,
        help_text='The uploaded file.'
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    APPROVED = 'APPROVED'
    PENDING = 'PENDING'
    REJECTED = 'REJECTED'

    # Decided, and not finished: some rows are on Open Supply Hub or will
    # be, and others are still held for their contributor to fix.
    #
    # It exists because APPROVED was answering two questions at once - "was
    # this list allowed through?" and "is there anything left to do with
    # it?" - and a list automatic approval had taken could be approved with
    # every one of its rows held back, which read to a moderator as a
    # finished list. A list is only APPROVED here once nothing is waiting.
    IN_PROGRESS = 'IN_PROGRESS'

    MATCHED = 'MATCHED'
    REPLACED = 'REPLACED'

    STATUS_CHOICES = (
        (PENDING, PENDING),
        (IN_PROGRESS, IN_PROGRESS),
        (APPROVED, APPROVED),
        (REJECTED, REJECTED),
    )

    # The statuses that mean "this list was allowed through". Everywhere
    # outside the moderator's own queue, an in-progress list counts as an
    # approved one: its released rows really are on Open Supply Hub, and a
    # contributor or an API caller asking for their approved lists means to
    # be shown it. The queue is the one place the difference is the point.
    PUBLISHED_STATUSES = (APPROVED, IN_PROGRESS)
    status = models.CharField(
        max_length=200,
        null=False,
        blank=False,
        choices=STATUS_CHOICES,
        default=PENDING,
        help_text='The current workflow progress of the list.')
    status_change_reason = models.TextField(
        null=False,
        blank=True,
        default='',
        verbose_name='status change reason',
        help_text='The reason entered when changing the status of this list.')
    status_change_by = models.ForeignKey(
        'User',
        null=True,
        on_delete=models.PROTECT,
        verbose_name='status changed by',
        help_text='The user who changed the status of this facility list',
        related_name='approver_of_list')
    parsing_errors = JSONField(
        default=list,
        null=True,
        blank=True,
        help_text=('List-level and internal errors logged during background '
                   'parsing of the list.')
    )
    origin_source = models.CharField(
        choices=OriginSource.CHOICES,
        blank=True,
        null=True,
        max_length=200,
        help_text="The environment value where instance running"
    )

    def __str__(self):
        from ..source import Source
        try:
            if self.source.contributor is None:
                return f'{self.name} ({self.id})'

            return f'{self.source.contributor.name} - {self.name} ({self.id})'
        except Source.DoesNotExist:
            return f'{self.name} [NO SOURCE] ({self.id})'
