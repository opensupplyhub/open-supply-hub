import { uploadedFileRowIndexOffset } from '../../util/constants';

export const SORT_ROW = 'row';
export const SORT_ERRORS = 'errors';
export const SORT_SECTION = 'section';

export const SECTION_TO_REMOVE = 'to_remove';
export const SECTION_TO_APPROVE = 'to_approve';
/*
 * Not a section the server knows about: it splits a list in two, by the
 * critical errors on each row. This is the page drawing the rows whose
 * checks did not finish out of both of them, because "the checks did not
 * finish" is the first thing true of such a row - what the server found on
 * it, or did not find, is a statement from a pass that never ended.
 */
export const SECTION_UNFINISHED = 'unfinished';

export const checksDidNotFinish = row => !!row.automated_check_incomplete;

export const hasCriticalError = row => row.tags.some(tag => tag.is_critical);

/*
 * Draw every unfinished row out of the server's two sections. The order
 * they come back in is the order the arrays were read, not an order the
 * page keeps: the section sorts its own rows, by file row number unless a
 * moderator picks another column.
 *
 * `removedOnApprove` is how many of them still come off when the list is
 * approved. The page says the number out loud under "rows to remove",
 * because that section no longer holds every row that comes off and a
 * moderator counting it would otherwise be counting short.
 */
export const splitUnfinished = (toRemove, toApprove) => {
    const unfinishedCritical = toRemove.filter(checksDidNotFinish);
    return {
        unfinished: [
            ...unfinishedCritical,
            ...toApprove.filter(checksDidNotFinish),
        ],
        remaining: toRemove.filter(row => !checksDidNotFinish(row)),
        approved: toApprove.filter(row => !checksDidNotFinish(row)),
        removedOnApprove: unfinishedCritical.length,
    };
};

export const ASC = 'asc';
export const DESC = 'desc';

export const fileRowNumber = row => row.row_index + uploadedFileRowIndexOffset;

/*
 * A submitted column's sort key is namespaced, because the columns are the
 * contributor's own: a list with a column literally called "row", "errors" or
 * "section" would otherwise collide with this page's own three keys, and
 * clicking that column's header would sort by something else entirely with no
 * way to reach the column itself. Column names arrive lower-cased from the
 * server, so an exact collision is all it takes.
 */
const COLUMN_PREFIX = 'col:';

export const columnSortKey = column => `${COLUMN_PREFIX}${column}`;

export const isColumnSort = sortBy => sortBy.startsWith(COLUMN_PREFIX);

const columnOf = sortBy => sortBy.slice(COLUMN_PREFIX.length);

/*
 * What a column sorts on. Rows sort by their file row number, errors by how
 * many a row carries and then by the first error's code so rows with the same
 * count group by the same problem, and a submitted column by its own cell.
 *
 * A missing cell sorts as an empty string rather than being dropped: a
 * moderator sorting by address is usually looking for the rows that have no
 * address, so those must not disappear to the end of a list they stopped
 * scrolling.
 */
const sortValue = (row, sortBy) => {
    if (sortBy === SORT_ROW) {
        return fileRowNumber(row);
    }
    if (sortBy === SORT_SECTION) {
        /*
         * The order the sections are read in: what nothing finished judging
         * first, because it is the only group where the page cannot say
         * what is true, then what a moderator must act on, then the rest.
         */
        if (row.section === SECTION_UNFINISHED) {
            return 0;
        }
        return row.section === SECTION_TO_REMOVE ? 1 : 2;
    }
    if (sortBy === SORT_ERRORS) {
        return row.tags.length;
    }
    return String(row.columns[columnOf(sortBy)] ?? '');
};

const secondaryValue = (row, sortBy) => {
    if (sortBy === SORT_ERRORS) {
        const codes = row.tags.map(tag => tag.code).sort();
        return codes.length > 0 ? codes[0] : '';
    }
    return null;
};

/*
 * Numbers in a submitted column are text by the time they reach here, and
 * comparing them as text puts 1000 before 9 - which buries the outliers a
 * moderator sorting by worker count is looking for.
 *
 * Whether a column is numeric is decided once for the whole sort, not per
 * pair: a column holding both `12` and `about 9` has no consistent answer
 * pair by pair ("12" before "about 9" as text, but 9 before 12 as numbers),
 * and a comparator that contradicts itself leaves the order up to the
 * browser's sort. One column, one rule.
 */
const numericValue = value => {
    const trimmed = value.trim();
    if (trimmed === '') {
        return null;
    }
    const parsed = Number(trimmed);
    return Number.isFinite(parsed) ? parsed : null;
};

const isNumericColumn = values =>
    values.some(value => numericValue(value) !== null) &&
    values.every(value => value.trim() === '' || numericValue(value) !== null);

const compare = (a, b) => {
    if (a === b) {
        return 0;
    }
    return a < b ? -1 : 1;
};

/*
 * Empty cells sort before every number, the same place they take when the
 * column is text.
 */
const compareNumeric = (a, b) =>
    compare(numericValue(a) ?? -Infinity, numericValue(b) ?? -Infinity);

const compareText = (a, b) => compare(a.toLowerCase(), b.toLowerCase());

/*
 * Which columns sort as numbers, decided across every row on the page rather
 * than inside one section. The split view renders two tables from the same
 * column headers, and deciding separately would sort the same column as
 * numbers in one and as text in the other.
 */
export const numericSortColumns = (rows, columns) =>
    new Set(
        columns
            .map(columnSortKey)
            .filter(key =>
                isNumericColumn(rows.map(row => sortValue(row, key))),
            ),
    );

/*
 * Sort a copy, never the array handed in: these rows come from the Redux
 * store, and sorting in place would mutate it.
 *
 * The file row number is the final tie-break on every sort, so two rows that
 * are equal on the chosen column always come out in the same order - a table
 * that reshuffles equal rows when it re-renders is one a moderator cannot
 * trust to still be showing what they ticked.
 *
 * `numericColumns` comes from `numericSortColumns` over every row on the
 * page. Without it the rows handed in decide on their own, which is right for
 * a single table and wrong for one section of two.
 */
export const sortRows = (rows, sortBy, order, numericColumns = null) => {
    const direction = order === DESC ? -1 : 1;
    let comparePrimary = compare;
    if (isColumnSort(sortBy)) {
        const numeric =
            numericColumns === null
                ? isNumericColumn(rows.map(row => sortValue(row, sortBy)))
                : numericColumns.has(sortBy);
        comparePrimary = numeric ? compareNumeric : compareText;
    }

    return [...rows].sort((a, b) => {
        const primary = comparePrimary(
            sortValue(a, sortBy),
            sortValue(b, sortBy),
        );
        if (primary !== 0) {
            return primary * direction;
        }
        const secondA = secondaryValue(a, sortBy);
        if (secondA !== null) {
            const secondary = compare(secondA, secondaryValue(b, sortBy));
            if (secondary !== 0) {
                return secondary * direction;
            }
        }
        return compare(fileRowNumber(a), fileRowNumber(b));
    });
};

/*
 * The two sections as one list, each row carrying which section it is in so
 * the combined table can say so and sort on it.
 */
export const combineSections = (toRemove, toApprove) => {
    const { unfinished, remaining, approved } = splitUnfinished(
        toRemove,
        toApprove,
    );
    return [
        ...unfinished.map(row => ({ ...row, section: SECTION_UNFINISHED })),
        ...remaining.map(row => ({ ...row, section: SECTION_TO_REMOVE })),
        ...approved.map(row => ({ ...row, section: SECTION_TO_APPROVE })),
    ];
};

/*
 * Clicking the column already sorted on reverses it; clicking another starts
 * that one ascending.
 */
export const nextSort = (current, order, clicked) => {
    if (current !== clicked) {
        return { sortBy: clicked, order: ASC };
    }
    return { sortBy: clicked, order: order === ASC ? DESC : ASC };
};
