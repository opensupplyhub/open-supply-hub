import uuid

from django.db import models
from django.db.models import JSONField


class ListRowRecheck(models.Model):
    '''
    A request to run the automated checks again over named rows of a list.

    This exists because a row whose checks did not finish has no verdict and
    no way to get one. The deterministic rules report as they go; the
    judgment pass runs in batches, and a batch that times out or errors
    leaves its rows marked `automated_check_incomplete`. Nothing in OS Hub
    could ask for those rows to be looked at again, so the only ways out
    were a moderator judging them unaided or the whole list being re-run -
    which costs the whole list and, on a list a moderator has started
    working, is refused.

    **The rows are snapshotted, not recomputed.** `row_indexes` is what was
    asked for at the moment it was asked. Between the request and the result
    a moderator can tag a row, a contributor can fix one, and the set of
    rows carrying `automated_check_incomplete` can therefore be different by
    the time the result lands. Applying that result to whatever is unfinished
    *then* would write verdicts onto rows the run never looked at. So the
    result is applied to this list of rows and no others, and a payload that
    does not cover exactly them is refused.

    **The record is the retry.** A dispatch that fails leaves the record
    where it is with `attempts` incremented and the reason in `last_error`,
    so asking again is picking the same record up rather than starting a
    second run over the same rows. Nothing about a run lives only in the
    memory of the process that started it.

    **One open recheck per list.** Enforced in the database, because two
    requests arriving together would both pass a check that only read, and
    two runs over the same rows would race to write the same tags.
    '''

    class Status(models.TextChoices):
        PENDING = 'PENDING', 'Recorded, not yet handed to the checks'
        DISPATCHED = 'DISPATCHED', 'The checks have it'
        DONE = 'DONE', 'The result was applied'
        FAILED = 'FAILED', 'Gave up after repeated failures'

    # The states in which this recheck still owns its rows. A second request
    # while one of these is open is the same request, not a new one.
    OPEN_STATUSES = (Status.PENDING, Status.DISPATCHED)

    source = models.ForeignKey(
        'Source',
        null=False,
        on_delete=models.CASCADE,
        related_name='row_rechecks',
        help_text='The list whose rows are to be checked again.'
    )
    # What the result is matched against. The pipeline quotes it back, so a
    # result cannot be applied to a request it was not produced for - a
    # stale or replayed delivery lands on a record that is already DONE and
    # is refused, rather than rewriting rows a second time.
    token = models.UUIDField(
        default=uuid.uuid4,
        editable=False,
        unique=True,
        help_text='What a result quotes to say which request it answers.'
    )
    row_indexes = JSONField(
        default=list,
        null=False,
        blank=False,
        help_text=('The `row_index` of every row this run covers, as they '
                   'stood when it was asked for.')
    )
    # SET_NULL so closing a staff account does not delete the record of a
    # run that has already rewritten tags.
    requested_by = models.ForeignKey(
        'User',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='list_row_rechecks',
        help_text='The moderator who asked.'
    )
    created_at = models.DateTimeField(auto_now_add=True)

    status = models.CharField(
        max_length=20,
        null=False,
        blank=False,
        default=Status.PENDING,
        choices=Status.choices,
    )
    attempts = models.PositiveIntegerField(
        default=0,
        help_text='How many times handing this to the checks has been tried.'
    )
    last_error = models.TextField(
        null=False,
        blank=True,
        default='',
        help_text=('Why the last attempt failed, or empty. Kept after a '
                   'later attempt succeeds: it is the only record that the '
                   'run was not clean.')
    )
    dispatched_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ('-created_at', '-id')
        indexes = [
            # The queue a dispatcher reads: everything still waiting,
            # oldest first.
            models.Index(
                fields=['status', 'created_at'],
                name='api_lrrc_queue_idx',
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=['source'],
                condition=models.Q(status__in=('PENDING', 'DISPATCHED')),
                name='api_lrrc_one_open_per_source',
            ),
        ]

    @property
    def is_open(self):
        return self.status in self.OPEN_STATUSES

    @property
    def row_count(self):
        return len(self.row_indexes or [])

    def __str__(self):
        return (
            f'{self.status} recheck of {self.row_count} row(s) on source '
            f'{self.source_id}'
        )
