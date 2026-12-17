from django.db import models


class ListModerationOverride(models.Model):
    '''
    An append-only record of every time a moderator disagreed with the
    automated checks on a row of an uploaded list.

    This is the evidence the phase-2 auto-approval decision rests on: per
    error code, how often moderators let the automated verdict stand and how
    often they overruled it. That only works if the log is complete and never
    rewritten, so nothing updates or deletes rows here - a correction is a new
    row with the opposite action.

    `error_tag_code` and `was_critical` are denormalised on purpose. The
    catalog entry can be retired or re-classified, and `field`/`note` of the
    applied tag are gone once the tag is deleted, so both are copied in at
    write time. Analysis reads the copies; the FK is for joining to current
    catalog metadata when it happens to still be accurate.
    '''

    class Action(models.TextChoices):
        ADDED = 'ADDED', 'Tag added by moderator'
        DELETED = 'DELETED', 'Tag deleted by moderator'

    facility_list_item = models.ForeignKey(
        'FacilityListItem',
        null=False,
        on_delete=models.CASCADE,
        related_name='moderation_overrides',
        help_text='The list row whose tags the moderator changed.'
    )
    # SET_NULL, and nullable, so purging a catalog entry cannot destroy audit
    # rows. Read `error_tag_code` for the code as it was at the time.
    error_tag = models.ForeignKey(
        'ListErrorTag',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='overrides',
        help_text='The catalog entry the moderator added or deleted.'
    )
    error_tag_code = models.CharField(
        max_length=100,
        null=False,
        blank=False,
        help_text='The error code as it stood when the override was made.'
    )
    was_critical = models.BooleanField(
        null=False,
        help_text=('Whether the tag counted as a critical error at the time. '
                   'An override of a then-critical tag is not comparable to '
                   'one of a then-suggestion.')
    )
    action = models.CharField(
        max_length=20,
        null=False,
        blank=False,
        choices=Action.choices,
        help_text=('ADDED: the moderator held back a row the checks cleared. '
                   'DELETED: they cleared a row the checks flagged.')
    )
    field = models.CharField(
        max_length=100,
        null=False,
        blank=True,
        default='',
        help_text=('The template column the tag was about, or empty for a '
                   'row-level tag.')
    )
    # SET_NULL so deleting a staff account does not delete the evidence.
    moderator = models.ForeignKey(
        'User',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='list_moderation_overrides',
        help_text='The moderator who made the override.'
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('created_at', 'id')
        indexes = [
            models.Index(
                fields=['facility_list_item'],
                name='api_lmo_item_idx'
            ),
            models.Index(
                fields=['error_tag_code', 'action'],
                name='api_lmo_code_action_idx'
            ),
        ]

    def __str__(self):
        return f'{self.action} {self.error_tag_code} on item ' \
               f'{self.facility_list_item_id}'
