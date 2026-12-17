'''
The shape OS Hub accepts from the list-cleaning pipeline's hand-off.

Kept apart from the ingest itself so the two things that can silently drift -
how rows are numbered, and how severities are spelled - are stated once, in
one place, with a name.
'''

from api.models import ListErrorTag

# The only `contract_version` this code understands. A payload carrying
# anything else is refused rather than read on a guess: the producer is
# deployed separately, so a newer pipeline can reach an older OS Hub.
SUPPORTED_CONTRACT_VERSION = 1

# The pipeline numbers rows as a spreadsheet does - the header is row 1, so
# the first data row is row 2. `FacilityListItem.row_index` is a 0-based index
# over the parsed data rows, assigned by `enumerate(rows)` in
# `ProcessingFacilityList`, so the header is not counted at all.
#
#     pipeline row 2  <->  row_index 0   (first data row)
#     pipeline row 3  <->  row_index 1
#
# Getting this wrong does not fail: it silently puts every tag on the wrong
# row, shifting a whole list by one or two. It is a named constant with its
# own tests for that reason.
ROW_NUMBER_OFFSET = 2

# The pipeline spells severities in lower case (`envelope.SEVERITIES`); the
# catalog stores them upper case as a Django TextChoices.
#
# Nothing stores a translated value: an applied tag has no severity of its
# own, and reads it from its catalog entry. This table exists so the ingest
# can *compare* the two - a payload severity that does not translate, or that
# translates to something the catalog disagrees with, means the pipeline and
# the catalog have drifted apart. The catalog wins (it is what `is_critical`
# hangs off), and the disagreement is reported rather than raised.
SEVERITY_FROM_PIPELINE = {
    'must_fix': ListErrorTag.Severity.MUST_FIX,
    'internal_note': ListErrorTag.Severity.INTERNAL_NOTE,
}


def row_index_for(row_number: int) -> int:
    '''The `FacilityListItem.row_index` a pipeline row number refers to.'''
    return row_number - ROW_NUMBER_OFFSET


def row_number_for(row_index: int) -> int:
    '''The pipeline row number a `FacilityListItem.row_index` refers to.'''
    return row_index + ROW_NUMBER_OFFSET
