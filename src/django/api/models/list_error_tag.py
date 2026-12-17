from django.db import models


class ListErrorTag(models.Model):
    '''
    The catalog of error types the automated checks and moderators can put on
    a row of an uploaded list. One row per error type, not per occurrence -
    see `FacilityListItemErrorTag` for a tag applied to a list item.

    `is_critical` is the definition of a "critical error": serious enough that
    the row must not go on OS Hub until it is fixed. A row carrying at least
    one applied critical tag is a flagged row, and flagged rows are what
    guided moderation puts in its "to remove" section. Non-critical tags are
    suggestions and never hold a row back.

    `is_critical` is deliberately a separate column from `severity` (the
    automated checks' own axis), and this catalog is data rather than code,
    because v1 requires the critical list to cover every error a moderator
    removes a row for today - that widening should be an UPDATE, not a
    deploy.
    '''

    class Severity(models.TextChoices):
        MUST_FIX = 'MUST_FIX', 'Must fix'
        INTERNAL_NOTE = 'INTERNAL_NOTE', 'Internal note'

    code = models.CharField(
        max_length=100,
        null=False,
        blank=False,
        unique=True,
        help_text=('Machine name of the error type, matching the code the '
                   'automated checks emit. The ingest key: do not rename.')
    )
    label = models.CharField(
        max_length=200,
        null=False,
        blank=False,
        help_text='Short name shown to moderators.'
    )
    description = models.TextField(
        null=False,
        blank=True,
        default='',
        help_text='Internal explanation. Never shown to contributors.'
    )
    severity = models.CharField(
        max_length=20,
        null=False,
        blank=False,
        choices=Severity.choices,
        default=Severity.INTERNAL_NOTE,
        help_text=('The severity the automated checks assign to this code. '
                   'Recorded for cross-checking; `is_critical` decides '
                   'whether a row is held back.')
    )
    is_critical = models.BooleanField(
        null=False,
        default=False,
        help_text=('True if a row carrying this tag must not go on OS Hub '
                   'until it is fixed.')
    )
    feedback_text = models.TextField(
        null=False,
        blank=True,
        default='',
        help_text=('Wording for this error in the contributor feedback '
                   'email. Blank for a tag that should never reach a '
                   'contributor; the email sender skips those.')
    )
    is_active = models.BooleanField(
        null=False,
        default=True,
        help_text=('False retires the tag: no longer offered or ingested, '
                   'while tags already applied keep resolving.')
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ('code',)
        indexes = [
            models.Index(
                fields=['is_critical', 'is_active'],
                name='api_let_critical_active_idx'
            ),
        ]

    def __str__(self):
        kind = 'critical' if self.is_critical else 'suggestion'
        return f'{self.code} ({kind})'
