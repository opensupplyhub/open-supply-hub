'''
Write the contributor's feedback email from the error tags on their list.

Today a moderator writes this by hand, which is one of the two things that
take the most moderator time. Here it is assembled from the critical error
tags on the rows that were not approved, using each tag's own
contributor-facing wording from the catalog.

Three things it is careful about.

* **It only ever describes rows the contributor must act on.** Non-critical
  tags are suggestions - they never stopped a row going out - so putting them
  in the email would ask the contributor to fix something that was published
  anyway.

* **It groups by error, not by row.** A contributor with forty PO box
  addresses needs to read that sentence once with forty row numbers after it,
  not forty times.

* **It is a draft.** The moderator reads it, edits it and confirms; what they
  send is what gets stored. Some critical errors are judgment calls, and the
  wording in the catalog cannot know the particular list.
'''

from dataclasses import dataclass, field

from api.models import FacilityListItem

from .contract import row_number_for

# A row number list long enough to be unreadable is cut off, since the
# contributor has the list in front of them and the point is to show them
# which kind of row is meant.
MAX_ROWS_LISTED = 20


@dataclass
class ErrorGroup:
    '''One critical error, and every row that still carries it.'''

    code: str
    label: str
    feedback_text: str
    row_numbers: list = field(default_factory=list)

    @property
    def row_count(self):
        return len(self.row_numbers)


@dataclass
class FeedbackEmailDraft:
    subject: str
    body: str
    groups: list = field(default_factory=list)
    rows_not_approved: int = 0
    # Rows that failed processing before any check could judge them. They
    # carry no error tag, and they are not published either.
    failed_rows: int = 0
    # Codes found on unapproved rows that have no contributor wording. They
    # are deliberately left out of the email and named here instead, so a
    # catalog entry nobody wrote wording for is visible rather than silent.
    codes_without_wording: list = field(default_factory=list)


def _rows_phrase(group):
    numbers = group.row_numbers
    shown = ', '.join(str(number) for number in numbers[:MAX_ROWS_LISTED])
    if len(numbers) > MAX_ROWS_LISTED:
        return f'Rows {shown} and {len(numbers) - MAX_ROWS_LISTED} more'
    if len(numbers) == 1:
        return f'Row {shown}'
    return f'Rows {shown}'


def _collect(items, every_tag=False):
    '''
    Group the critical tags of the unapproved rows by error code.

    With `every_tag`, notes count too. That is the case for a list a
    moderator decides as a whole, where a row still carrying a note is
    removed like one carrying a critical error, and its contributor needs
    to be told which rows and why. A note has no wording of its own for a
    contributor, so its label is used.

    Rows are walked in list order and the groups come out in the order their
    first row appears, so the email reads in the order the contributor would
    scroll their own file.
    '''
    groups = {}
    order = []
    without_wording = set()
    unapproved = 0
    failed = 0
    # The same code can be raised against several columns of one row, and the
    # contributor only needs the row named once. A set per code rather than
    # scanning the row list each time, so a list where most rows carry the
    # same error does not turn this into a quadratic walk.
    seen = {}

    for item in sorted(items, key=lambda i: i.row_index):
        if item.status in FacilityListItem.ERROR_STATUSES:
            failed += 1
            continue

        critical = [
            applied for applied in item.error_tags.all()
            if every_tag or applied.error_tag.is_critical
        ]
        if not critical:
            continue
        unapproved += 1

        for applied in critical:
            entry = applied.error_tag
            wording = entry.feedback_text
            if not wording and not entry.is_critical:
                wording = (
                    f'{entry.label}. Our moderators could not accept '
                    f'this as it stands. Please check it and send the row '
                    f'again.'
                )
            if not wording:
                without_wording.add(entry.code)
                continue
            if entry.code not in groups:
                groups[entry.code] = ErrorGroup(
                    code=entry.code,
                    label=entry.label,
                    feedback_text=wording,
                )
                seen[entry.code] = set()
                order.append(entry.code)
            number = row_number_for(item.row_index)
            if number not in seen[entry.code]:
                seen[entry.code].add(number)
                groups[entry.code].row_numbers.append(number)

    return (
        [groups[code] for code in order],
        unapproved,
        sorted(without_wording),
        failed,
    )


def _rejected_body(facility_list, groups, total_rows):
    '''
    The email for a rejected list.

    Nothing was published, so this cannot talk about how many rows went out.
    It names the errors found so the contributor knows what to fix, but every
    row is coming back whether or not it carried one.
    '''
    lines = [
        f'Thank you for submitting "{facility_list.name}" to Open Supply '
        f'Hub.',
        '',
        f'This list was not published. None of its {total_rows} rows are on '
        f'Open Supply Hub.',
        '',
    ]
    if groups:
        lines += ['These are the errors found in it:', '']
        for group in groups:
            lines.append(f'{group.label}')
            lines.append(f'{_rows_phrase(group)}.')
            lines.append(group.feedback_text)
            lines.append('')
    lines += [
        'Please correct your file and upload the list again.',
        '',
        'If you think this is wrong, reply to this email and a member of '
        'the Open Supply Hub team will take another look.',
        '',
        'Thank you,',
        'The Open Supply Hub team',
    ]
    return '\n'.join(lines)


def _body(facility_list, groups, rows_not_approved, total_rows, failed_rows):
    # A row that failed processing never reaches OS Hub whatever the
    # moderator decides, and it carries no error tag to say so, so counting
    # it as accepted would tell the contributor their data is live when it
    # is not. It is counted apart and named, not folded into either figure.
    #
    # "accepted and being published now", never "were published": approval
    # queues the geocode and match jobs, and this email goes out as soon as
    # that transaction commits. The rows are not on the site yet and may be
    # minutes away from it, so promising they are there is a promise the
    # moderator cannot keep by pressing Approve.
    approved = total_rows - rows_not_approved - failed_rows
    lines = [
        f'Thank you for submitting "{facility_list.name}" to Open Supply '
        f'Hub.',
        '',
    ]

    if rows_not_approved == 0 and failed_rows == 0:
        lines += [
            f'All {total_rows} rows were accepted and are being '
            f'published now. There is nothing you need to do.',
            '',
        ]
    elif rows_not_approved == 0:
        lines += [
            f'{approved} of {total_rows} rows were accepted and are '
            f'being published now.',
            '',
        ]
    elif not groups:
        # Rows were held back, but no catalog entry carried wording for why.
        # Promising reasons and then listing none would be worse than saying
        # plainly that the reasons are not here; `codes_without_wording`
        # tells the moderator which entries need wording written.
        lines += [
            f'{approved} of {total_rows} rows were accepted and are '
            f'being published now. The remaining '
            f'{rows_not_approved} could not be accepted yet.',
            '',
            'A member of the Open Supply Hub team will be in touch about '
            'what needs to change.',
            '',
        ]
    else:
        lines += [
            f'{approved} of {total_rows} rows were accepted and are '
            f'being published now. The remaining '
            f'{rows_not_approved} could not be accepted yet, for the '
            f'reasons below.',
            '',
            'To publish them, please correct them in your own file and '
            'upload the list again.',
            '',
        ]
        for group in groups:
            lines.append(f'{group.label}')
            lines.append(f'{_rows_phrase(group)}.')
            lines.append(group.feedback_text)
            lines.append('')

    if failed_rows:
        lines += [
            f'{failed_rows} row(s) could not be processed at all - Open '
            f'Supply Hub could not read them well enough to judge them. '
            f'They were not accepted either.',
            '',
        ]

    lines += [
        'If you think any of these is wrong, reply to this email and a '
        'member of the Open Supply Hub team will take another look.',
        '',
        'Thank you,',
        'The Open Supply Hub team',
    ]
    return '\n'.join(lines)


def build_draft(facility_list, items, approved=True):
    '''
    The email as the sender would write it, for the moderator to check.

    `items` is every row of the list, with `error_tags__error_tag` loaded;
    which rows were not approved follows from their tags, exactly as the two
    guided moderation sections do, so the email can never describe a different
    split from the one the moderator was looking at.

    `approved` says which button the moderator is about to press. A rejected
    list publishes nothing, so its email cannot count published rows - saying
    "97 of 100 rows were published" about a list that was rejected would tell
    a contributor their data is live when none of it is.
    '''
    items = list(items)
    groups, rows_not_approved, without_wording, failed = _collect(
        items, every_tag=True
    )

    if approved:
        body = _body(
            facility_list, groups, rows_not_approved, len(items), failed
        )
    else:
        body = _rejected_body(facility_list, groups, len(items))
        # Nothing went out, so every row is one the contributor must deal
        # with - not only the ones that carried a tag.
        rows_not_approved = len(items)

    return FeedbackEmailDraft(
        subject=f'Your Open Supply Hub list: {facility_list.name}',
        body=body,
        groups=groups,
        rows_not_approved=rows_not_approved,
        codes_without_wording=without_wording,
        failed_rows=failed,
    )
