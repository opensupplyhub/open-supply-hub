import {
    ASC,
    DESC,
    SECTION_TO_APPROVE,
    SECTION_TO_REMOVE,
    SECTION_UNFINISHED,
    SORT_ERRORS,
    SORT_ROW,
    SORT_SECTION,
    columnSortKey,
    combineSections,
    splitUnfinished,
    fileRowNumber,
    nextSort,
    numericSortColumns,
    sortRows,
} from '../../components/Dashboard/guidedModerationSorting';

const tag = code => ({ code, label: code, is_critical: true, field: '' });

const row = (
    id,
    {
        rowIndex,
        name,
        address,
        tags = [],
        section,
        automated_check_incomplete: incomplete = false,
    } = {},
) => ({
    id,
    row_index: rowIndex === undefined ? id : rowIndex,
    columns: {
        name: name === undefined ? `Facility ${id}` : name,
        address: address === undefined ? `${id} Test Street` : address,
    },
    tags,
    section,
    automated_check_incomplete: incomplete,
});

const ids = rows => rows.map(r => r.id);

describe('fileRowNumber', () => {
    it('numbers rows as the uploaded file does', () => {
        // row_index 0 is the first data row, which is row 2 of the file once
        // the header is counted.
        expect(fileRowNumber(row(1, { rowIndex: 0 }))).toBe(2);
        expect(fileRowNumber(row(1, { rowIndex: 7 }))).toBe(9);
    });
});

describe('sortRows', () => {
    it('does not reorder the array it is given', () => {
        const rows = [row(3), row(1), row(2)];

        sortRows(rows, SORT_ROW, ASC);

        expect(ids(rows)).toEqual([3, 1, 2]);
    });

    it('sorts by file row number in both directions', () => {
        const rows = [row(3), row(1), row(2)];

        expect(ids(sortRows(rows, SORT_ROW, ASC))).toEqual([1, 2, 3]);
        expect(ids(sortRows(rows, SORT_ROW, DESC))).toEqual([3, 2, 1]);
    });

    it('sorts by a submitted column, ignoring case', () => {
        const rows = [
            row(1, { name: 'zephyr mills' }),
            row(2, { name: 'Apex Textiles' }),
            row(3, { name: 'Mid Garments' }),
        ];

        expect(ids(sortRows(rows, columnSortKey('name'), ASC))).toEqual([2, 3, 1]);
    });

    it('keeps rows with an empty cell rather than dropping them', () => {
        // A moderator sorting by address is usually hunting the rows that
        // have no address, so those must sort, not vanish.
        const rows = [
            row(1, { address: 'Dhaka' }),
            row(2, { address: '' }),
            row(3, { address: 'Chittagong' }),
        ];

        const sorted = sortRows(rows, columnSortKey('address'), ASC);

        expect(ids(sorted)).toEqual([2, 3, 1]);
    });

    it('treats a column a row does not carry as empty', () => {
        const rows = [row(1, { name: 'Apex' }), { ...row(2), columns: {} }];

        expect(ids(sortRows(rows, columnSortKey('name'), ASC))).toEqual([2, 1]);
    });

    it('sorts by how many errors a row carries', () => {
        const rows = [
            row(1, { tags: [tag('pii')] }),
            row(2, { tags: [] }),
            row(3, { tags: [tag('pii'), tag('too_long')] }),
        ];

        expect(ids(sortRows(rows, SORT_ERRORS, ASC))).toEqual([2, 1, 3]);
        expect(ids(sortRows(rows, SORT_ERRORS, DESC))).toEqual([3, 1, 2]);
    });

    it('groups rows with the same error count by their first code', () => {
        const rows = [
            row(1, { tags: [tag('pii')] }),
            row(2, { tags: [tag('empty_row')] }),
            row(3, { tags: [tag('pii')] }),
        ];

        expect(ids(sortRows(rows, SORT_ERRORS, ASC))).toEqual([2, 1, 3]);
    });

    it('sorts by section in the order the page reads them', () => {
        // Unfinished first: it is the only group the checks cannot speak
        // for. Then what needs acting on, then the rest.
        const rows = [
            row(1, { section: SECTION_TO_APPROVE }),
            row(2, { section: SECTION_TO_REMOVE }),
            row(3, { section: SECTION_UNFINISHED }),
        ];

        expect(ids(sortRows(rows, SORT_SECTION, ASC))).toEqual([3, 2, 1]);
    });

    it('breaks every tie on the file row number', () => {
        // Two rows equal on the chosen column must always come out in the
        // same order: a table that reshuffles equal rows when it re-renders
        // is one a moderator cannot trust to still show what they ticked.
        const rows = [
            row(3, { name: 'Same' }),
            row(1, { name: 'Same' }),
            row(2, { name: 'Same' }),
        ];

        const byName = these => sortRows(these, columnSortKey('name'), ASC);

        expect(ids(byName(rows))).toEqual([1, 2, 3]);
        expect(ids(byName(byName(rows)))).toEqual([1, 2, 3]);
    });

    it('compares a numeric column as numbers, not as text', () => {
        // The backend hands worker counts over as strings, and as text 1000
        // sorts before 9 - burying the outliers a moderator sorts to find.
        const rows = [
            row(1, { name: '1000' }),
            row(2, { name: '9' }),
            row(3, { name: '25' }),
        ];

        expect(ids(sortRows(rows, columnSortKey('name'), ASC))).toEqual([
            2, 3, 1,
        ]);
    });

    it('sorts a whole column as text once one cell is not a number', () => {
        // Deciding per pair would contradict itself here - "12" before
        // "about 9" as text, but 9 before 12 as numbers - and leave the
        // order up to the browser.
        const rows = [
            row(1, { name: '12' }),
            row(2, { name: 'about 9' }),
            row(3, { name: '9' }),
        ];

        expect(ids(sortRows(rows, columnSortKey('name'), ASC))).toEqual([
            1, 3, 2,
        ]);
    });

    it('still sorts a numeric column numerically when a cell is blank', () => {
        const rows = [
            row(1, { name: '1000' }),
            row(2, { name: '' }),
            row(3, { name: '9' }),
        ];

        expect(ids(sortRows(rows, columnSortKey('name'), ASC))).toEqual([
            2, 3, 1,
        ]);
    });

    it('does not let a submitted column collide with the page own keys', () => {
        // A contributor may well submit a column called "row" or "section".
        // Sorting by it must sort by its cells, not by the page's own column
        // of the same name.
        const rows = [
            { ...row(1, { rowIndex: 5 }), columns: { row: 'b' } },
            { ...row(2, { rowIndex: 1 }), columns: { row: 'a' } },
        ];

        expect(ids(sortRows(rows, columnSortKey('row'), ASC))).toEqual([2, 1]);
        expect(ids(sortRows(rows, SORT_ROW, ASC))).toEqual([2, 1]);
        expect(columnSortKey('row')).not.toBe(SORT_ROW);
    });
});

describe('numericSortColumns', () => {
    it('names the columns that hold only numbers', () => {
        const rows = [
            row(1, { name: 'Apex', address: '12' }),
            row(2, { name: 'Zephyr', address: '9' }),
        ];

        const numeric = numericSortColumns(rows, ['name', 'address']);

        expect(numeric.has(columnSortKey('address'))).toBe(true);
        expect(numeric.has(columnSortKey('name'))).toBe(false);
    });

    it('lets both sections agree on one rule for a column', () => {
        // Deciding inside each section would sort the same header as
        // numbers in one table and as text in the other.
        const toRemove = [
            row(1, { name: '12' }),
            row(2, { name: '9' }),
        ];
        const toApprove = [row(3, { name: 'about 9' })];
        const numeric = numericSortColumns(
            combineSections(toRemove, toApprove),
            ['name'],
        );

        expect(numeric.has(columnSortKey('name'))).toBe(false);
        // Left to itself the "to remove" table would have sorted numerically.
        expect(ids(sortRows(toRemove, columnSortKey('name'), ASC))).toEqual([
            2, 1,
        ]);
        expect(
            ids(sortRows(toRemove, columnSortKey('name'), ASC, numeric)),
        ).toEqual([1, 2]);
    });
});

describe('splitUnfinished', () => {
    it('draws the unjudged rows out of both sections', () => {
        const { unfinished, remaining, approved } = splitUnfinished(
            [row(1), row(2, { automated_check_incomplete: true })],
            [row(3), row(4, { automated_check_incomplete: true })],
        );

        // The critical one first: it is the one approving still removes.
        expect(ids(unfinished)).toEqual([2, 4]);
        expect(ids(remaining)).toEqual([1]);
        expect(ids(approved)).toEqual([3]);
    });

    it('counts the unjudged rows that approving still removes', () => {
        const { removedOnApprove } = splitUnfinished(
            [row(1), row(2, { automated_check_incomplete: true })],
            [row(3, { automated_check_incomplete: true })],
        );

        expect(removedOnApprove).toEqual(1);
    });

    it('leaves nothing unfinished when every row was judged', () => {
        const { unfinished, remaining, approved, removedOnApprove } =
            splitUnfinished([row(1)], [row(2), row(3)]);

        expect(unfinished).toEqual([]);
        expect(ids(remaining)).toEqual([1]);
        expect(ids(approved)).toEqual([2, 3]);
        expect(removedOnApprove).toEqual(0);
    });
});

describe('combineSections', () => {
    it('marks which section each row came from', () => {
        const combined = combineSections([row(1)], [row(2)]);

        expect(combined.map(r => r.section)).toEqual([
            SECTION_TO_REMOVE,
            SECTION_TO_APPROVE,
        ]);
    });

    it('marks an unjudged row as its own section, ahead of the rest', () => {
        const combined = combineSections(
            [row(1)],
            [row(2), row(3, { automated_check_incomplete: true })],
        );

        expect(combined.map(r => [r.id, r.section])).toEqual([
            [3, SECTION_UNFINISHED],
            [1, SECTION_TO_REMOVE],
            [2, SECTION_TO_APPROVE],
        ]);
    });

    it('draws an unjudged row out of "to remove" as well', () => {
        /*
         * Whatever else is true of the row was said by a pass that never
         * ended, so that is what the page leads with. What approving does
         * to it is said on the row itself.
         */
        const combined = combineSections(
            [row(1, { automated_check_incomplete: true })],
            [],
        );

        expect(combined.map(r => r.section)).toEqual([SECTION_UNFINISHED]);
    });

    it('does not change the rows it was given', () => {
        const toRemove = [row(1)];

        combineSections(toRemove, []);

        expect(toRemove[0].section).toBeUndefined();
    });
});

describe('nextSort', () => {
    it('starts a newly chosen column ascending', () => {
        expect(nextSort(SORT_ROW, DESC, 'name')).toEqual({
            sortBy: 'name',
            order: ASC,
        });
    });

    it('reverses the column already sorted on', () => {
        expect(nextSort('name', ASC, 'name')).toEqual({
            sortBy: 'name',
            order: DESC,
        });
        expect(nextSort('name', DESC, 'name')).toEqual({
            sortBy: 'name',
            order: ASC,
        });
    });
});
