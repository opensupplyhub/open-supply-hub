'''
Approving a list without a moderator.

The v2 change: once the automated checks have finished, the rows with no
critical error are loaded straight away and the flagged ones wait for their
contributor. No moderator sees the list unless someone asks for one.

This is the same approval v1 performs, with two differences, both of which
matter more than they look:

The flagged rows are made *pending*, not removed. In v1 a moderator looked
at each one and took it out; nobody has looked here, so taking a row out
would be a judgement that was never made. A pending row is still the
contributor's to fix.

Nothing happens at all unless the whole list has been checked. A list
carrying a row the checks never judged, or one no hand-off has arrived for,
is left for a moderator: the answer to "we do not know" is a person, not a
default.

The switch `enable_list_auto_approval` decides whether this runs. Off,
nothing about v1 changes.

**This sends the contributor nothing, and that is a gap, not a design.** A
held row is only the contributor's to fix if they are told it is being held
and why, so v2 is not finishable without it. It is left out here because the
spec leaves open which emails a contributor gets and when - v1's email is
written for a moderator to read and edit before it goes, and there is no
moderator on this path to do either. Whoever closes that decision writes the
sender; until then a held row is visible on the list and nowhere else.
'''

from dataclasses import dataclass

from django.db import transaction
from waffle import switch_is_active

from api.models import FacilityList, FacilityListItem

from .list_state import still_releasing
from .locking import lock_list
from .moderation import moderation_queryset
from .pending import reconcile, release_fixed_rows

SWITCH = 'enable_list_auto_approval'

# Written into `status_change_reason` on every list approved here, and
# read back by the report to count them. An empty `status_change_by` alone
# does not identify an automatic approval - the Django admin lets a staff
# member set a list's status with no hook that fills it in, and several
# fixture commands create approved lists the same way - so the report
# would otherwise count a hand-edited list as one the automation decided.
AUTO_APPROVAL_MARKER = 'Approved automatically'


class AutoApprovalError(Exception):
    '''This list cannot be approved without a moderator.'''


@dataclass
class AutoApprovalReport:
    '''What approving this list without a moderator did.'''
    approved_rows: int
    pending_rows: int
    pending_item_ids: list


def is_enabled():
    return switch_is_active(SWITCH)


def _check_approvable(facility_list, items, checked_rows):
    if facility_list.status != FacilityList.PENDING:
        raise AutoApprovalError(
            f'This list is already {facility_list.status.lower()}.'
        )

    # `automated_check_incomplete` is false by default, so on a list no
    # hand-off ever arrived for every row reads as checked and clean. The
    # count of rows the run actually judged is the only thing here that
    # distinguishes "passed" from "never looked at", and publishing a list
    # nothing examined is the failure this whole module exists to avoid.
    if checked_rows < len(items):
        raise AutoApprovalError(
            f'The automated checks covered {checked_rows} of this list\'s '
            f'{len(items)} row(s), so it needs a moderator rather than an '
            f'automatic approval.'
        )

    unchecked = [
        item.row_index for item in items
        if item.automated_check_incomplete
    ]
    if unchecked:
        raise AutoApprovalError(
            f'{len(unchecked)} row(s) of this list have no verdict from the '
            f'automated checks, so it needs a moderator rather than an '
            f'automatic approval.'
        )


@transaction.atomic
def auto_approve(facility_list, source, checked_rows, submit=None):
    '''
    Approve `facility_list` with no moderator.

    Rows carrying a critical error become pending; the rest are left in
    `PARSED` for geocoding and matching to pick up, which is what `submit`
    hands the list to.

    `checked_rows` is how many rows the run that just finished judged, and
    must cover the whole list. The caller has it from the ingest; asking for
    it here rather than inferring it means this cannot approve a list the
    checks never ran on.

    `submit` runs on commit, not here: a worker that started while the
    pending rows were still uncommitted would geocode rows that are not
    meant to go out.

    Returns an `AutoApprovalReport`. Raises `AutoApprovalError` when the
    list needs a moderator after all.
    '''
    lock_list(source)
    # Re-read under the lock: the caller fetched this row before the lock
    # existed, so two runs finishing at once would both have seen PENDING
    # and the list would be approved twice.
    facility_list.refresh_from_db()

    items = list(moderation_queryset(source))
    _check_approvable(facility_list, items, checked_rows)

    report = reconcile(items)

    # IN_PROGRESS while anything is still held, APPROVED only when the
    # whole list got through. Approving a list whose every row was held -
    # which is exactly what a badly prepared upload produces - told a
    # moderator it was finished when not one of its rows had gone out.
    facility_list.status = (
        FacilityList.IN_PROGRESS
        if report.made_pending
        else FacilityList.APPROVED
    )
    # Deliberately no `status_change_by`: nobody changed it. Leaving it
    # empty is what tells a report which lists went out without a person,
    # which is the number v2 has to be able to answer for.
    facility_list.status_change_reason = (
        f'{AUTO_APPROVAL_MARKER}: {len(report.made_pending)} row(s) are '
        f'waiting for the contributor.'
    )
    # The list this one replaces stops being the live one, the same as a
    # moderator's approval does - otherwise both lists' matches show at once.
    if facility_list.replaces_id:
        replaced_source = facility_list.replaces.source
        replaced_source.is_active = False
        replaced_source.save()
    facility_list.save()

    if submit is not None:
        transaction.on_commit(lambda: submit(facility_list))

    approved = sum(
        1 for item in items
        if item.status == FacilityListItem.PARSED
    )
    return AutoApprovalReport(
        approved_rows=approved,
        pending_rows=len(report.made_pending),
        pending_item_ids=report.made_pending,
    )


@dataclass
class HandoffOutcome:
    '''What automatic approval did with a list a hand-off just covered.'''
    ran: bool
    reason: str = ''
    approved_rows: int = 0
    pending_rows: int = 0
    rows_released: int = 0


def decide_after_handoff(facility_list, source, checked_rows, submit=None):
    '''
    Do what a finished hand-off asks of automatic approval.

    There are three answers, and which one applies is not the caller's to
    work out. The switch may be off. The list may already be approved, in
    which case this run was the contributor's fixes and the thing to do is
    release the rows they repaired, not approve anything. Otherwise the list
    is a candidate, and `auto_approve` decides whether it qualifies.

    Reported rather than raised: the tags are applied either way, and a list
    that cannot be approved automatically is not a failed hand-off - it is a
    list that needs a person, which is a normal outcome and the one a
    moderator's queue is for.

    This lives here rather than in the endpoint because the endpoint is not
    the only caller. `check_list_locally` stands in for the pipeline on a
    developer's machine, and when it skipped this step a locally checked
    list sat in the moderator's queue with its clean rows unpublished - the
    one thing a v2 list is not supposed to do. Anything that finishes a
    hand-off has to come through here.
    '''
    if not is_enabled():
        return HandoffOutcome(
            ran=False, reason='Automatic approval is turned off.'
        )

    facility_list.refresh_from_db()
    if still_releasing(facility_list, source):
        released = release_fixed_rows(facility_list, source, submit=submit)
        return HandoffOutcome(
            ran=False,
            reason='This list was already approved.',
            rows_released=released,
        )

    try:
        result = auto_approve(facility_list, source, checked_rows,
                              submit=submit)
    except AutoApprovalError as exc:
        return HandoffOutcome(ran=False, reason=str(exc))

    return HandoffOutcome(
        ran=True,
        approved_rows=result.approved_rows,
        pending_rows=result.pending_rows,
    )
