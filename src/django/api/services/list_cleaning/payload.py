"""
What the list-cleaning payload says beyond the uploaded columns, shared by
the service that builds it and the local stub that reads it (OSDEV-3935).

The parser drops the later copy of an exact duplicate when the upload is
parsed, before any run starts, and keeps the first copy. The payload says
so per row under PLATFORM_KEY, `{"removed_reason": "duplicate",
"duplicate_of": 2}`, and the pipeline echoes the removal back as a record
whose `source` is PLATFORM_SOURCE. That way the review can show the
dropped copy, and the pipeline never picks it as the survivor of a pair
it finds itself (it prefers the fuller row; a pair decided both ways
removed both copies). Like `row`, the key is the payload's, not an
uploaded column's: it is set last, only a dict value counts, and a column
of the same name is not read.
"""

PLATFORM_KEY = 'platform'
PLATFORM_SOURCE = 'platform'
RESERVED_KEYS = frozenset({'row', PLATFORM_KEY})


def platform_removal(row):
    """
    {removed_reason, duplicate_of} when the platform removed this row
    before the run, else None. Anything but a dict with a reason is
    ignored, as the state machine's rules layer ignores it.
    """
    value = row.get(PLATFORM_KEY)
    if not isinstance(value, dict) or not value.get('removed_reason'):
        return None
    duplicate_of = value.get('duplicate_of')
    if isinstance(duplicate_of, bool) or not isinstance(duplicate_of, int):
        duplicate_of = None
    return {'removed_reason': str(value['removed_reason']),
            'duplicate_of': duplicate_of}
