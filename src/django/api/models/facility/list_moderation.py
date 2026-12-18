"""
Guided moderation and auto-approval of contributor lists.

Everything here sits beside the existing list flow rather than inside
it: `FacilityList`, `FacilityListItem` and the list-cleaning models are
not changed. A row that must stay off OS Hub is given the existing
ITEM_REMOVED status (which processing already skips), and what that
means for it (removed by a moderator, or pending until it is fixed) is
recorded here.

ListErrorTag       -> the standard list of error tags staff can edit:
                      which are critical, which ones the automated
                      checks put on rows by themselves, and the wording
                      each one contributes to the feedback email.
ListItemTag        -> one tag on one row, with who added it (the
                      automated checks or a named moderator), when, and
                      who deleted it and when. Never deleted, so every
                      override is on record.
ListModeration     -> the decision on a list: who (or auto-approval),
                      when, and the email that was sent.
ListPendingRow     -> phase 2: a flagged row of an auto-approved list
                      that is neither on OS Hub nor removed.
ListRecheck        -> a moderator's second run of the automated checks
                      over a list after the contributor's changes, kept
                      apart from the contributor's own review run.
ListEmailTemplate  -> the subject, opening and closing of each email;
                      the middle is built from the tags.
"""
from django.db import models


class ListErrorTag(models.Model):
    code = models.SlugField(
        max_length=100,
        unique=True,
        help_text='Stable identifier. Matches the automated checks\' '
                  'issue code when the tag is one they can raise.')
    label = models.CharField(
        max_length=200,
        help_text='Short name shown to moderators on the tag.')
    is_critical = models.BooleanField(
        default=True,
        help_text='A row with a critical tag is not loaded to OS Hub '
                  'until the tag is fixed or deleted. Tags that are not '
                  'critical are suggestions only.')
    auto_flag = models.BooleanField(
        default=False,
        help_text='Not used at present: every finding of the automated '
                  'checks is put on its row as a tag.')
    locked = models.BooleanField(
        default=False,
        help_text='For rows OS Hub could not read or keep (unreadable '
                  'rows, exact duplicates). Moderators cannot delete '
                  'a locked tag.')
    email_text = models.TextField(
        blank=True,
        default='',
        help_text='What the feedback email says about rows with this '
                  'tag: what is wrong and how to fix it. The affected '
                  'rows are listed underneath automatically.')
    field = models.CharField(
        max_length=200,
        blank=True,
        default='',
        help_text='The column this tag is about, such as name or '
                  'address. Blank for a tag about the whole row.')
    is_active = models.BooleanField(
        default=True,
        help_text='Inactive tags stay on rows that have them but can '
                  'no longer be added.')
    sort_order = models.IntegerField(default=100)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['sort_order', 'label']
        verbose_name = 'list error tag'

    def __str__(self):
        return f'{self.label} ({self.code})'


class ListItemTag(models.Model):
    LISTBOT = 'listbot'
    SYSTEM = 'system'
    MODERATOR = 'moderator'
    SOURCE_CHOICES = (
        (LISTBOT, 'Automated checks'),
        (SYSTEM, 'OS Hub (row could not be read or kept)'),
        (MODERATOR, 'Moderator'),
    )

    facility_list_item = models.ForeignKey(
        'FacilityListItem',
        on_delete=models.CASCADE,
        related_name='moderation_tags')
    tag = models.ForeignKey(
        ListErrorTag,
        on_delete=models.PROTECT,
        related_name='row_tags')
    source = models.CharField(max_length=20, choices=SOURCE_CHOICES)
    suggestion = models.ForeignKey(
        'ListCleaningSuggestion',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='+',
        help_text='The automated finding this tag came from, if any.')
    note = models.TextField(blank=True, default='')
    field = models.CharField(
        max_length=200,
        blank=True,
        default='',
        help_text='The column of the row this tag is about. Empty when '
                  'it is about the row as a whole.')
    added_by = models.ForeignKey(
        'User',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='+',
        help_text='Null when the automated checks added the tag.')
    added_at = models.DateTimeField(auto_now_add=True)
    removed_by = models.ForeignKey(
        'User',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='+',
        help_text='Null with removed_at set when the tag was cleared '
                  'because the contributor fixed the row.')
    removed_at = models.DateTimeField(null=True, blank=True)
    removed_reason = models.CharField(max_length=40, blank=True, default='')

    class Meta:
        ordering = ['id']
        indexes = [
            models.Index(fields=['facility_list_item', 'removed_at'],
                         name='api_lit_item_active_idx'),
        ]

    @property
    def is_active(self):
        return self.removed_at is None

    def __str__(self):
        return f'{self.tag.code} on item {self.facility_list_item_id}'


class ListModeration(models.Model):
    GUIDED = 'guided'
    AUTO = 'auto'
    MODE_CHOICES = ((GUIDED, 'Guided moderation'), (AUTO, 'Auto-approval'))

    APPROVED = 'approved'
    REJECTED = 'rejected'
    DECISION_CHOICES = ((APPROVED, APPROVED), (REJECTED, REJECTED))

    facility_list = models.OneToOneField(
        'FacilityList',
        on_delete=models.CASCADE,
        related_name='moderation')
    mode = models.CharField(
        max_length=20, choices=MODE_CHOICES, blank=True, default='')
    decision = models.CharField(
        max_length=20, choices=DECISION_CHOICES, blank=True, default='')
    decided_by = models.ForeignKey(
        'User',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='+',
        help_text='Null for an auto-approved list.')
    decided_at = models.DateTimeField(null=True, blank=True)
    rows_approved = models.IntegerField(default=0)
    rows_removed = models.IntegerField(default=0)
    rows_pending = models.IntegerField(
        default=0, help_text='Rows held as pending at the decision.')
    email_subject = models.CharField(max_length=300, blank=True, default='')
    email_body = models.TextField(
        blank=True, default='',
        help_text='The email as sent, after any edits by the moderator.')
    email_to = models.CharField(max_length=320, blank=True, default='')
    email_sent_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return (f'{self.mode or "undecided"} {self.decision} for list '
                f'{self.facility_list_id}')


class ListPendingRow(models.Model):
    PENDING = 'pending'
    RELEASED = 'released'
    REMOVED = 'removed'
    STATE_CHOICES = (
        (PENDING, 'Pending: not on OS Hub, not removed'),
        (RELEASED, 'Released to OS Hub'),
        (REMOVED, 'Removed'),
    )

    CONTRIBUTOR_FIX = 'contributor_fix'
    MODERATOR = 'moderator'
    RELEASED_HOW_CHOICES = (
        (CONTRIBUTOR_FIX, 'The contributor fixed the row'),
        (MODERATOR, 'A moderator deleted its critical tags'),
    )

    KEPT = 'kept'
    OUTCOME_CHOICES = ((RELEASED, RELEASED), (KEPT, KEPT))

    facility_list_item = models.OneToOneField(
        'FacilityListItem',
        on_delete=models.CASCADE,
        related_name='pending_row')
    state = models.CharField(
        max_length=20, choices=STATE_CHOICES, default=PENDING)
    created_at = models.DateTimeField(auto_now_add=True)

    # "Speak to human": the contributor sends the row to a moderator.
    asked_at = models.DateTimeField(null=True, blank=True)
    asked_by = models.ForeignKey(
        'User', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='+')
    ask_note = models.TextField(blank=True, default='')
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(
        'User', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='+')
    review_outcome = models.CharField(
        max_length=20, choices=OUTCOME_CHOICES, blank=True, default='')

    released_at = models.DateTimeField(null=True, blank=True)
    released_how = models.CharField(
        max_length=20, choices=RELEASED_HOW_CHOICES, blank=True, default='')
    released_by = models.ForeignKey(
        'User', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='+')

    class Meta:
        ordering = ['facility_list_item_id']

    def __str__(self):
        return f'{self.state} row (item {self.facility_list_item_id})'


class ListRecheck(models.Model):
    """
    A second run of the automated checks, asked for by a moderator.
    It has its own record so the contributor's review run, and
    everything that reads it, is left exactly as it was.
    """
    RUNNING = 'running'
    COMPLETE = 'complete'
    FAILED = 'failed'
    STATUS_CHOICES = (
        (RUNNING, 'Running'),
        (COMPLETE, 'Complete'),
        (FAILED, 'Failed'),
    )

    facility_list = models.ForeignKey(
        'FacilityList',
        on_delete=models.CASCADE,
        related_name='moderation_rechecks')
    status = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default=RUNNING)
    runner = models.CharField(max_length=20, blank=True, default='')
    execution_arn = models.CharField(
        max_length=512, blank=True, default='')
    requested_by = models.ForeignKey(
        'User',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    error = models.TextField(blank=True, default='')
    rows_checked = models.IntegerField(default=0)
    # [{item_id, row, code, severity, field, note}]: what the checks
    # found on each row this time.
    findings = models.JSONField(default=list, blank=True)
    # {remain, cleared, new}: how that compares with the tags the
    # checks had put on the rows before.
    summary = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'Re-check of list {self.facility_list_id}: {self.status}'


class ListEmailTemplate(models.Model):
    APPROVE = 'approve'
    REJECT = 'reject'
    AUTO = 'auto'
    FEEDBACK = 'feedback'
    KEY_CHOICES = (
        (APPROVE, 'Moderator approved the list (rows removed listed)'),
        (REJECT, 'Moderator rejected the list'),
        (AUTO, 'List auto-approved (pending rows listed)'),
        (FEEDBACK, 'Feedback email sent by a moderator'),
    )

    key = models.CharField(max_length=20, choices=KEY_CHOICES, unique=True)
    subject = models.CharField(
        max_length=300,
        help_text='Placeholders: {list_name}.')
    intro = models.TextField(
        help_text='Opening of the email, before the errors. '
                  'Placeholders: {list_name}, {contributor_name}, '
                  '{rows_loaded}, {rows_not_loaded} (also '
                  '{rows_removed} or {rows_pending}), {list_url}, '
                  '{reason}.')
    closing = models.TextField(
        blank=True, default='',
        help_text='End of the email, after the errors. Same '
                  'placeholders.')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['key']

    def __str__(self):
        return self.get_key_display()


class ListFeedbackEmail(models.Model):
    """
    A feedback email a moderator sent to the contributor of a list from
    the moderation page, kept as it was sent. Sending one does not
    approve or reject the list.
    """
    facility_list = models.ForeignKey(
        'FacilityList',
        on_delete=models.CASCADE,
        related_name='moderation_feedback_emails')
    subject = models.CharField(max_length=300)
    body = models.TextField()
    to = models.CharField(max_length=320)
    sent_by = models.ForeignKey(
        'User',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='+')
    sent_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-sent_at']

    def __str__(self):
        return f'Feedback email for list {self.facility_list_id}'
