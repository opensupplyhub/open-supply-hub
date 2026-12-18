'''
A contributor correcting a held row on OS Hub, rather than in their own file.

A held row is waiting for its contributor, and until now the only thing they
could do about it here was ask a person. Correcting it meant editing their
spreadsheet and waiting for a run of the checks nobody on their side can
start.

So the row can be edited where it is. What an edit does not do is release
the row. The check that flagged it is not run again on the new value, so
nothing has confirmed the problem is gone, and a row that went up on the
strength of an unchecked edit would be exactly what holding it was for.
Instead the edit is saved and a moderator is asked to look, with what
changed written out for them: they delete the tag, which releases the row,
or leave it where it is and say why.

No tag is touched here. Only a moderator, or a run of the checks, clears
one.

One thing is checked straight away, because it costs nothing: the built-in
rules, which need no model, are run on the row before and after the edit.
If they still find a problem the contributor is told now, and no moderator
is asked to look at a row that is plainly not fixed yet. If they find
nothing, the moderator is told which of the row's problems the rules no
longer find. The rules are only part of the checks, so finding nothing is
not the same as the row being right - which is why a person still looks.
'''

from django.db import transaction
from django.utils import timezone

from api.models import FacilityListItem, ListErrorTag
from api.services.list_cleaning import service as list_cleaning
from api.services.list_cleaning.stub import run_rules

from .contract import row_number_for
from .locking import lock_list
from .review_requests import ReviewRequestError, raise_request

# Written into the row's own processing results, alongside the hold and the
# release, so the history of the row reads in one place.
ROW_FIXED = 'item_fixed_by_contributor'

MAX_VALUE_LENGTH = 2000


class ContributorFixError(Exception):
    '''The row cannot be changed as asked.'''


def editable_columns(item):
    '''The columns of this row as the contributor uploaded them.'''
    return dict(item.raw_json or {})


def _changes(item, values):
    raw = editable_columns(item)
    changes = []
    for field, value in values.items():
        if field not in raw:
            raise ContributorFixError(
                f'This row has no column called "{field}".'
            )
        if value is not None and not isinstance(value, str):
            raise ContributorFixError(
                f'The value for "{field}" must be text.'
            )
        new = (value or '').strip()
        if len(new) > MAX_VALUE_LENGTH:
            raise ContributorFixError(
                f'The value for "{field}" is longer than '
                f'{MAX_VALUE_LENGTH} characters.'
            )
        old = str(raw.get(field) or '')
        if new != old:
            changes.append((field, old, new))
    return changes


def rule_findings(item):
    '''
    The codes the built-in rules find on this row as it stands.

    The row is checked by itself, so a rule that needs the rest of the
    list - a name repeated on other rows - cannot fire here.
    '''
    row = {
        key: '' if value is None else str(value)
        for key, value in editable_columns(item).items()
    }
    row['row'] = row_number_for(item.row_index)
    found = set()
    for record in run_rules({'rows': [row]}).get('records') or []:
        for issue in record.get('issues') or []:
            if issue.get('code'):
                found.add(issue['code'])
    return found


def _labels(codes):
    known = dict(
        ListErrorTag.objects
        .filter(code__in=codes)
        .values_list('code', 'label')
    )
    return [known.get(code, code) for code in sorted(codes)]


def _message(changes, no_longer_found):
    lines = ['Fixed by the contributor.']
    lines += [
        f'{field}: "{old}" changed to "{new}".'
        for field, old, new in changes
    ]
    if no_longer_found:
        lines.append(
            'The built-in checks no longer find: '
            f'{", ".join(no_longer_found)}.'
        )
    lines.append('The full checks have not been run again.')
    return '\n'.join(lines)


@transaction.atomic
def fix_held_row(source, item_id, values, user):
    '''
    Save the contributor's edit to a held row and ask a moderator to look.

    Returns `(item, review_request, changes, still_found)`. The row stays
    held. When the built-in rules still find a problem, the edit is saved
    but no moderator is asked: `review_request` is None and `still_found`
    names what is left, for the contributor to fix.
    '''
    if not isinstance(values, dict) or not values:
        raise ContributorFixError('Nothing was changed on this row.')

    lock_list(source)
    item = (
        FacilityListItem.objects
        .select_for_update()
        .filter(source=source, pk=item_id)
        .first()
    )
    if item is None:
        raise ContributorFixError('That row is not on this list.')
    if item.status != FacilityListItem.ITEM_PENDING:
        raise ContributorFixError(
            'This row is not waiting, so it cannot be changed here.'
        )

    changes = _changes(item, values)
    if not changes:
        raise ContributorFixError('Nothing was changed on this row.')

    before = rule_findings(item)
    for field, _, new in changes:
        list_cleaning._write_field(item, field, new)
    after = rule_findings(item)
    now = str(timezone.now())
    item.processing_results.append({
        'action': ROW_FIXED,
        'started_at': now,
        'finished_at': now,
        'error': False,
        'user_id': user.pk,
        'changes': [
            {'field': field, 'old': old, 'new': new}
            for field, old, new in changes
        ],
    })
    item.save()
    # Country, sector and the extended fields follow from the row's
    # columns, so they are derived again from the corrected ones.
    list_cleaning._rederive_items([item], source.contributor)

    if after:
        return item, None, changes, _labels(after)

    try:
        review_request, _ = raise_request(
            item, user, _message(changes, _labels(before - after))
        )
    except ReviewRequestError as exc:
        raise ContributorFixError(str(exc)) from exc
    return item, review_request, changes, []
