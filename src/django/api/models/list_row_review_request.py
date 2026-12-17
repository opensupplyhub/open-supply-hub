from django.db import models
from django.db.models import JSONField


class ListRowReviewRequest(models.Model):
    '''
    A contributor asking a person to look at a row the checks are holding.

    This is step 5 of v2, and the escape hatch the rest of v2 needs to be
    safe. Automatic approval means an error tag now decides on its own that
    a row does not go on OS Hub, with nobody in the loop; without a way to
    say "this is wrong, look at it", a contributor whose address genuinely
    is not a PO box has no recourse but to keep editing a row that was
    always correct.

    A request does not change whether the row is held. Asking is not an
    appeal that suspends the verdict: the row stays off OS Hub until the
    tag holding it is gone, and the only thing the request changes is that
    a person is now expected to decide. Making the row live while a human
    looked at it would publish exactly the data the checks flagged, which
    is what the hold is for.

    The row is the subject, not the tag. A contributor disagrees with "this
    row is being kept off the site", and may not know or care which of two
    tags is doing it. A moderator answering a request is answering for the
    whole row.

    Resolution is recorded, never inferred later. Who decided, when, and
    which way is the only evidence that the human path works at all - how
    often contributors are right, and how long they wait, are the two
    numbers that say whether automation is holding back good data.
    '''

    class Outcome(models.TextChoices):
        RELEASED = 'RELEASED', 'Moderator cleared the row'
        KEPT = 'KEPT', 'Moderator left the row waiting'
        FIXED = 'FIXED', 'Contributor fixed the row first'
        WITHDRAWN = 'WITHDRAWN', 'Row was removed before anyone answered'

    facility_list_item = models.ForeignKey(
        'FacilityListItem',
        null=False,
        on_delete=models.CASCADE,
        related_name='review_requests',
        help_text='The held row the contributor is asking about.'
    )
    message = models.TextField(
        null=False,
        blank=False,
        help_text=('What the contributor says about the row. Required: a '
                   'request with no explanation gives the moderator nothing '
                   'the error tag did not already tell them.')
    )
    # Snapshotted at raise time, for the same reason the override log
    # denormalises its code: by the time anyone counts these, the tags are
    # gone. A request answered by releasing the row is answered *because*
    # the critical tags were deleted, so reading the row's tags afterwards
    # to find out what was disputed finds nothing - which would make a
    # successful challenge the one outcome impossible to count.
    disputed_codes = JSONField(
        default=list,
        null=False,
        blank=True,
        help_text=('The critical error codes on the row when the '
                   'contributor asked, as they stood at that moment.')
    )
    # SET_NULL so closing a contributor account does not delete the record
    # of a request that may already have changed what is on OS Hub.
    created_by = models.ForeignKey(
        'User',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='list_row_review_requests',
        help_text='The contributor who asked.'
    )
    created_at = models.DateTimeField(auto_now_add=True)

    outcome = models.CharField(
        max_length=20,
        null=False,
        blank=True,
        default='',
        choices=Outcome.choices,
        help_text=('How the request was answered, or empty while it is '
                   'still open.')
    )
    response = models.TextField(
        null=False,
        blank=True,
        default='',
        help_text=('What the moderator said back. Empty for a request the '
                   'contributor closed themselves by fixing the row.')
    )
    # SET_NULL so deleting a staff account does not delete the decision.
    resolved_by = models.ForeignKey(
        'User',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='list_row_review_responses',
        help_text='The moderator who answered, if a person did.'
    )
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ('created_at', 'id')
        indexes = [
            models.Index(
                fields=['facility_list_item'],
                name='api_lrrr_item_idx'
            ),
            # The moderator's queue is "every request nobody has answered",
            # which is this index read in created order - oldest first, so
            # the longest wait is at the top.
            models.Index(
                fields=['outcome', 'created_at'],
                name='api_lrrr_open_idx'
            ),
        ]
        constraints = [
            # One open request per row. Without this, a contributor who
            # clicks twice, or who asks again while waiting, puts the same
            # row in the queue more than once and a moderator answers it
            # more than once. Enforced in the database rather than only in
            # the view, because two requests arriving together would both
            # pass a check that only read.
            models.UniqueConstraint(
                fields=['facility_list_item'],
                condition=models.Q(outcome=''),
                name='api_lrrr_one_open_per_item',
            ),
        ]

    @property
    def is_open(self):
        return self.outcome == ''

    def __str__(self):
        state = self.outcome or 'OPEN'
        return f'{state} review request on item {self.facility_list_item_id}'
