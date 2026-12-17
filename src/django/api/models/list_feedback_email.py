from django.conf import settings
from django.db import models


class ListFeedbackEmail(models.Model):
    '''
    The feedback email a moderator sent about a submitted list.

    Append-only, one row per decision, for the same reason the override log
    is: what was sent to a contributor is a fact about the past, and a later
    decision on the same list does not change it.

    Both the generated draft and what the moderator actually sent are kept.
    The difference between them is the same kind of evidence an override is -
    it says where the wording the catalog carries did not fit the list in
    front of the moderator, and so which wording needs work before v2 sends
    these without anyone reading them.
    '''

    class Decision(models.TextChoices):
        APPROVED = 'APPROVED', 'Approved'
        REJECTED = 'REJECTED', 'Rejected'

    facility_list = models.ForeignKey(
        'FacilityList',
        null=False,
        on_delete=models.CASCADE,
        related_name='feedback_emails',
        help_text='The submitted list this email is about.'
    )
    decision = models.CharField(
        max_length=8,
        null=False,
        choices=Decision.choices,
        help_text='Whether the list was approved or rejected.'
    )
    subject = models.TextField(
        null=False,
        blank=False,
        help_text='Subject line as sent.'
    )
    body = models.TextField(
        null=False,
        blank=False,
        help_text='Body as sent, after any edit the moderator made.'
    )
    generated_subject = models.TextField(
        null=False,
        blank=True,
        default='',
        help_text='Subject the sender generated, before any edit.'
    )
    generated_body = models.TextField(
        null=False,
        blank=True,
        default='',
        help_text='Body the sender generated, before any edit.'
    )
    rows_not_approved = models.PositiveIntegerField(
        null=False,
        default=0,
        help_text='How many rows the email asked the contributor to fix.'
    )
    recipient = models.EmailField(
        null=False,
        blank=True,
        default='',
        help_text='Address the email was sent to, as it was at the time.'
    )
    sent_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text=('When the email was handed to the mail backend. Null '
                   'means it was recorded but not sent.')
    )
    sent_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='+',
        help_text='The moderator who confirmed it.'
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('created_at', 'id')
        indexes = [
            models.Index(
                fields=['facility_list', 'created_at'],
                name='api_lfe_list_created_idx',
            ),
        ]

    @property
    def was_edited(self):
        '''
        Whether the moderator changed the generated wording.

        `None` when the generated wording was not recorded: a row written
        without it cannot answer the question, and reporting True there would
        inflate the very signal this model exists to produce.
        '''
        if not self.generated_subject and not self.generated_body:
            return None
        return (
            self.subject != self.generated_subject
            or self.body != self.generated_body
        )

    def __str__(self):
        return (
            f'{self.decision} email for list {self.facility_list_id} '
            f'({self.rows_not_approved} rows to fix)'
        )
