from django.db import models


class FacilityListItemErrorTag(models.Model):
    '''
    One error tag currently applied to one row of an uploaded list.

    Current state only: when a moderator deletes a tag the row is removed
    here. Every such change is also written to `ListModerationOverride`, which
    is append-only, so the audit trail does not depend on this table keeping
    tombstones.

    A list item is flagged when it carries at least one tag whose catalog
    entry has `is_critical=True`. Guided moderation reads exactly that to
    decide which section a row starts in.
    '''

    class Source(models.TextChoices):
        AUTOMATED = 'AUTOMATED', 'Automated checks'
        MODERATOR = 'MODERATOR', 'Moderator'

    facility_list_item = models.ForeignKey(
        'FacilityListItem',
        null=False,
        on_delete=models.CASCADE,
        related_name='error_tags',
        help_text='The list row this tag is applied to.'
    )
    # PROTECT: deleting a catalog entry rows still carry would silently
    # un-flag those rows. Retire it with `is_active=False` instead.
    error_tag = models.ForeignKey(
        'ListErrorTag',
        null=False,
        on_delete=models.PROTECT,
        related_name='applied_tags',
        help_text='The catalog entry describing this error.'
    )
    # Empty string rather than NULL so the uniqueness constraint below
    # actually collapses duplicates - in Postgres two NULLs are never equal,
    # so a nullable column would let duplicate row-level tags through.
    field = models.CharField(
        max_length=100,
        null=False,
        blank=True,
        default='',
        help_text=('The template column the error is about, or empty for a '
                   'row-level error.')
    )
    note = models.TextField(
        null=False,
        blank=True,
        default='',
        help_text='Free text explaining this particular occurrence.'
    )
    source = models.CharField(
        max_length=20,
        null=False,
        blank=False,
        choices=Source.choices,
        default=Source.AUTOMATED,
        help_text='Whether the automated checks or a moderator applied it.'
    )
    created_by = models.ForeignKey(
        'User',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='created_list_error_tags',
        help_text=('The moderator who added the tag. NULL when the automated '
                   'checks did.')
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['facility_list_item', 'error_tag', 'field'],
                name='api_flieg_unique_tag_per_item_field'
            ),
        ]
        indexes = [
            models.Index(
                fields=['facility_list_item', 'error_tag'],
                name='api_flieg_item_tag_idx'
            ),
        ]

    def __str__(self):
        target = self.field or 'row'
        return f'{self.error_tag.code} on {target} of item ' \
               f'{self.facility_list_item_id}'
