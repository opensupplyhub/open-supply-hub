'''
What the automation is actually doing, for the people answerable for it.

This is the v2 requirement that the automation be observable, and it is
not a dashboard of activity. It answers the three questions someone has to
be able to answer before letting checks publish data unsupervised, and
after:

1. **How much is being decided without a person?** Lists approved with no
   moderator, against lists that still needed one.
2. **Is it right?** Per error code, how often a moderator overruled the
   check, and how often a contributor challenged it and won.
3. **Is anyone stuck?** Rows held and for how long, requests waiting and
   for how long. A contributor waiting three weeks for an answer is a
   failure of this system even when every verdict in it was correct - and
   so is one waiting three weeks having never been told to ask, which is
   why the hold is measured whether or not a request was ever raised.

Everything here is read from append-only evidence - the override log, the
request log - rather than from current state, because current state is
rewritten. The tags on a row are replaced every time the checks re-run, so
counting tags tells you about the last run, not about what has happened.

**What this deliberately does not do is divide one of these numbers by
another and call it an accuracy rate.** Nothing records how many times a
code was applied over time, so the denominator a rate needs does not
exist: a code applied to 500 rows and deleted from 5 and a code applied to
6 rows and deleted from 5 would read identically if you only had the
deletions and the tags still standing. Rather than publish a number that
looks like accuracy and is not, the counts are reported as counts and the
gap is named in `caveats`, so that whoever reads this knows what they are
missing before they decide something with it.
'''

from dataclasses import dataclass, field

from django.db.models import Count, Min, Q
from django.utils import timezone

from api.models import (
    FacilityList,
    FacilityListItem,
    FacilityListItemErrorTag,
    ListErrorTag,
    ListModerationOverride,
    ListRowReviewRequest,
)

from .auto_approval import AUTO_APPROVAL_MARKER

# How far back the decision counts look. Long enough that a slow week does
# not read as a change in behaviour, short enough to notice one.
DEFAULT_WINDOW_DAYS = 30


@dataclass
class CodeRow:
    '''What has happened to one error code.'''
    code: str
    label: str
    is_critical: bool
    is_active: bool
    applied_now: int = 0
    moderator_deleted: int = 0
    moderator_added: int = 0
    challenged: int = 0
    challenge_upheld: int = 0
    challenge_refused: int = 0

    @property
    def touched_by_a_human(self):
        '''
        Whether anyone has acted on this code at all.

        A flag rather than a total: adding `moderator_deleted` to
        `challenge_upheld` would count one disagreement twice, because a
        moderator who deletes a tag in answer to a request writes an
        override *and* closes the request as upheld - the same human
        disagreeing about the same row once. The counts are reported
        separately for that reason, and this only decides whether the row
        is worth showing.
        '''
        return bool(
            self.moderator_deleted
            or self.moderator_added
            or self.challenged
        )


@dataclass
class AutomationReport:
    generated_at: object
    window_days: int
    decisions: dict
    waiting: dict
    codes: list
    caveats: list = field(default_factory=list)


def _since(window_days):
    return timezone.now() - timezone.timedelta(days=window_days)


def _decisions(since):
    '''
    How many lists went out with a person, and how many without one.

    Counted as a cohort of lists *uploaded* in the window, not of
    decisions taken in it. `FacilityList` stores no decision timestamp -
    only `created_at` and an `auto_now` `updated_at` that any later save
    bumps - so windowing on when the decision happened would mean reading
    a field that does not mean that. Upload time is stable and says
    something true: of the lists that arrived in this period, how many
    were decided by a person.

    An auto-approved list has no `status_change_by` *and* carries the
    reason `auto_approval` writes. The empty decider is not incidental -
    that module leaves it empty precisely so these can be told apart - but
    it is not sufficient on its own: the Django admin lets a staff member
    set a list's status with no hook to fill it in, and several fixture
    commands create approved lists the same way. Counting on emptiness
    alone would report a hand-edited list as one the automation decided,
    which while the switch is off would mean reporting automation that
    is not running at all.
    '''
    uploaded = FacilityList.objects.filter(created_at__gte=since)
    # Both decided states. Counting APPROVED alone would miss every list
    # automatic approval held a row back on - which is most of them, and
    # exactly the ones this report exists to count.
    approved = uploaded.filter(
        status__in=FacilityList.PUBLISHED_STATUSES
    )
    automatic = approved.filter(
        status_change_by__isnull=True,
        status_change_reason__startswith=AUTO_APPROVAL_MARKER,
    )
    return {
        'lists_uploaded': uploaded.count(),
        'approved_automatically': automatic.count(),
        'approved_by_a_moderator': approved.filter(
            status_change_by__isnull=False
        ).count(),
        # Approved, but neither by a moderator the system recorded nor by
        # the automation: set directly in the admin or by a fixture.
        # Named rather than folded into either, so neither number is
        # quietly inflated by it.
        'approved_by_neither': (
            approved.count()
            - automatic.count()
            - approved.filter(status_change_by__isnull=False).count()
        ),
        'rejected_by_a_moderator': uploaded.filter(
            status=FacilityList.REJECTED
        ).count(),
        'still_undecided': uploaded.filter(
            status=FacilityList.PENDING
        ).count(),
    }


# A held row is only somebody's backlog while the list it is on can still
# release it. `list_state` deliberately leaves a rejected or deactivated
# list holding its rows - publishing them is what the rejection was for -
# so those rows are held forever by design and no code path will ever
# release them. Counted with the live backlog they would ratchet it upward
# with every rejected list until the number no longer meant anything.
def _reachable(queryset, prefix=''):
    return queryset.exclude(
        **{f'{prefix}source__facility_list__status': FacilityList.REJECTED}
    ).filter(**{f'{prefix}source__is_active': True})


def _stranded(queryset, prefix=''):
    return queryset.filter(
        Q(**{f'{prefix}source__facility_list__status': FacilityList.REJECTED})
        | Q(**{f'{prefix}source__is_active': False})
    )


def _days_since(moment, now):
    return (now - moment).days if moment is not None else None


def _waiting():
    '''
    Who is waiting, and how long they have been waiting.

    Current state on purpose, unlike everything else here: a backlog is a
    fact about now, and a row released last week is not someone's problem
    today.

    Two numbers for how long, because they answer different questions.
    `longest_request_wait_days` is how long someone has been waiting for an
    *answer*, and is null when nobody has asked. `longest_hold_days` is how
    long a row has been held at all, which is the question this section
    exists to catch: nothing emails a contributor when their row is held
    yet, so the common case is a row waiting for weeks with no request
    against it, and reporting only the request wait would print "nobody has
    been waiting" in exactly that case. It is measured from the list's
    upload, because the hold itself is written into `processing_results`
    rather than a queryable column - an upper bound on the hold, named as
    one in the caveats rather than passed off as the hold itself.
    '''
    now = timezone.now()
    held = FacilityListItem.objects.filter(
        status=FacilityListItem.ITEM_PENDING
    )
    live = _reachable(held)
    stranded = _stranded(held)
    open_requests = _reachable(
        ListRowReviewRequest.objects.filter(
            outcome='',
            facility_list_item__status=FacilityListItem.ITEM_PENDING,
        ),
        prefix='facility_list_item__',
    )
    oldest_request = open_requests.aggregate(at=Min('created_at'))['at']
    oldest_hold = live.aggregate(
        at=Min('source__facility_list__created_at')
    )['at']
    return {
        'rows_held': live.count(),
        'lists_with_rows_held': live.values('source_id').distinct().count(),
        'longest_hold_days': _days_since(oldest_hold, now),
        'requests_waiting': open_requests.count(),
        'longest_request_wait_days': _days_since(oldest_request, now),
        # Held rows nothing can release, reported apart so they are visible
        # without inflating the backlog. A non-zero figure here is not a
        # queue to work through; it is rows that will sit like this until
        # the question of what a rejection does to them is answered.
        'rows_held_on_closed_lists': stranded.count(),
        'lists_closed_holding_rows': (
            stranded.values('source_id').distinct().count()
        ),
    }


def _code_rows(since):
    '''
    Per code: what the checks did with it and what humans did about it.

    Overrides and requests are counted from their own append-only logs,
    which survive the tags being rewritten. `applied_now` is current state
    and is labelled as such: it is useful for seeing which codes are in
    play, and useless as a historical denominator.
    '''
    rows = {}
    for entry in ListErrorTag.objects.all().order_by('code'):
        rows[entry.code] = CodeRow(
            code=entry.code,
            label=entry.label,
            is_critical=entry.is_critical,
            is_active=entry.is_active,
        )

    # Bounded by the window like everything else here. Unbounded this
    # groups every tag ever applied to any list, which is the one query a
    # caller could not limit - `window_days` is the only knob they have,
    # and a full scan it does not reach is paid for on every request.
    applied = (
        FacilityListItemErrorTag.objects
        .filter(
            facility_list_item__source__facility_list__created_at__gte=(
                since
            )
        )
        .values('error_tag__code')
        .annotate(total=Count('id'))
    )
    for row in applied:
        code = row['error_tag__code']
        if code in rows:
            rows[code].applied_now = row['total']

    overrides = (
        ListModerationOverride.objects
        .filter(created_at__gte=since)
        .values('error_tag_code')
        .annotate(
            deleted=Count(
                'id',
                filter=Q(action=ListModerationOverride.Action.DELETED),
            ),
            added=Count(
                'id',
                filter=Q(action=ListModerationOverride.Action.ADDED),
            ),
        )
    )
    for row in overrides:
        # Read from the denormalised code, not the FK: a catalog entry can
        # be retired or purged, and the log is the thing that has to
        # survive that.
        code = row['error_tag_code']
        if code not in rows:
            rows[code] = CodeRow(
                code=code,
                label='(no longer in the catalog)',
                is_critical=False,
                is_active=False,
            )
        rows[code].moderator_deleted = row['deleted']
        rows[code].moderator_added = row['added']

    _add_challenges(rows, since)
    return [rows[code] for code in sorted(rows)]


def _add_challenges(rows, since):
    '''
    Fold in what contributors asked about, by the codes recorded on the
    request itself.

    The snapshot rather than the row's current tags, and the distinction
    is the difference between this number existing and not. A request is
    answered RELEASED because the row left the hold, and a row leaves the
    hold once its last critical tag is gone - so a successful challenge is
    precisely the case where reading the row's tags afterwards finds
    nothing to attribute it to. Deriving the codes live would make the one
    outcome worth measuring, the contributor who was right, the one
    outcome that always counts zero.

    A request is about a row rather than a tag - a contributor disagrees
    with the row being held, and may not know which of two tags is doing
    it - so it counts against every critical code the row carried. That
    overcounts a row held by two codes, and saying so is better than
    silently picking one of them to blame.
    '''
    requests = ListRowReviewRequest.objects.filter(created_at__gte=since)
    for request in requests:
        for code in request.disputed_codes:
            if code not in rows:
                # Purging a catalog entry is supported, and the override
                # log already survives it by keeping its own copy of the
                # code. The snapshot on a request is the same kind of
                # evidence, so it gets the same treatment: dropping it
                # would quietly lose the challenges against a purged code
                # while keeping the moderator deletions of it, and
                # challenges are the half of this that is hardest to
                # reconstruct from anything else.
                rows[code] = CodeRow(
                    code=code,
                    label='(no longer in the catalog)',
                    is_critical=False,
                    is_active=False,
                )
            rows[code].challenged += 1
            if request.outcome == ListRowReviewRequest.Outcome.RELEASED:
                rows[code].challenge_upheld += 1
            elif request.outcome == ListRowReviewRequest.Outcome.KEPT:
                rows[code].challenge_refused += 1


def _caveats():
    '''
    What this report cannot tell you, stated plainly.

    A number whose limits travel with it is useful; the same number
    without them is how a decision gets made on evidence that does not
    support it.
    '''
    return [
        'Nothing records how often a code was applied over time, so there '
        'is no denominator for an accuracy rate. `applied_now` counts the '
        'tags standing right now on lists uploaded in this window, which '
        'the next run of the checks rewrites, and dividing deletions by '
        'it would not be an error rate.',
        'A contributor\'s request is about a row, so it is counted against '
        'every critical code on that row. A row held by two codes counts '
        'once for each.',
        'A request answered RELEASED means the row was released while the '
        'request was open. That is normally a moderator agreeing, but a '
        'moderator clearing an unrelated tag on the same row would read '
        'the same way. A moderator who deletes a tag in answer to a '
        'request appears in both `moderator_deleted` and '
        '`challenge_upheld`: one disagreement, recorded by two '
        'mechanisms, so the two must not be added together.',
        'Lists decided before this feature shipped have no override or '
        'request history, so a long window mixes periods that are not '
        'comparable.',
        'A request raised before the disputed codes were recorded carries '
        'none, so it counts in `requests_waiting` but against no code.',
        '`longest_hold_days` is measured from when the list was uploaded, '
        'not from when the row was held: the hold is written into the '
        'row\'s processing results rather than a column that can be '
        'queried. It is an upper bound on how long a row has been held, '
        'and on a list whose checks arrived late it overstates it.',
        '`rows_held` counts only rows on lists that can still release '
        'them. A rejected or deactivated list keeps its held rows, and '
        'nothing releases them, so they are reported separately as '
        '`rows_held_on_closed_lists` rather than as a backlog anyone can '
        'work through. How such rows should be resolved is an open '
        'question, not an oversight in this report.',
        'The decision counts are a cohort of lists uploaded in the window, '
        'not of decisions taken in it. A list is not timestamped when it '
        'is decided, so a list uploaded just before the window and decided '
        'inside it is not counted, and one uploaded inside it and still '
        'undecided is counted as undecided rather than left out.',
    ]


def build_report(window_days=DEFAULT_WINDOW_DAYS):
    '''The report. Read-only: nothing here writes.'''
    if window_days < 1:
        raise ValueError('window_days must be at least 1')
    since = _since(window_days)
    return AutomationReport(
        generated_at=timezone.now(),
        window_days=window_days,
        decisions=_decisions(since),
        waiting=_waiting(),
        codes=_code_rows(since),
        caveats=_caveats(),
    )


def as_dict(report):
    return {
        'generated_at': report.generated_at,
        'window_days': report.window_days,
        'decisions': report.decisions,
        'waiting': report.waiting,
        'codes': [
            {
                'code': row.code,
                'label': row.label,
                'is_critical': row.is_critical,
                'is_active': row.is_active,
                'applied_now': row.applied_now,
                'moderator_deleted': row.moderator_deleted,
                'moderator_added': row.moderator_added,
                'challenged': row.challenged,
                'challenge_upheld': row.challenge_upheld,
                'challenge_refused': row.challenge_refused,
            }
            for row in report.codes
        ],
        'caveats': report.caveats,
    }
