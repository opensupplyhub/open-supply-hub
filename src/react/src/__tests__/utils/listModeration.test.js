import {
    tagsForColumn,
    LIST_STAGE,
    filterListsByStage,
    isSentToModerator,
    listStage,
    listStageText,
    sumLists,
    REMOVED_TAG,
    buildEntries,
    clearableCriticalTags,
    currentGroup,
    keyColumns,
    windowAt,
    entryOffsets,
    rowHeight,
    ROW_HEIGHT,
    pendingStage,
    visibleTags,
    PENDING_STATE,
    SECTION,
    SORT_ROW,
    SORT_TAGS,
    columnLabel,
    compareValues,
    countSections,
    errorText,
    mergeRows,
    nextSort,
    noteTag,
    pendingStateText,
    pickableTags,
    plural,
    rowHasTag,
    selectionState,
    sortRows,
    splitSections,
    toggleSelection,
    windowRange,
    duplicateGroups,
    filterByTag,
    sortByDuplicateGroup,
    tagCounts,
} from '../../util/listModeration';

const row = (id, section, values = {}, extra = {}) => ({
    id,
    row: id + 1,
    section,
    values,
    tags: [],
    notes: [],
    locked: false,
    ...extra,
});

describe('windowRange', () => {
    test('draws only the rows in view plus the overscan', () => {
        expect(
            windowRange({
                scrollTop: 0,
                viewportHeight: 440,
                rowCount: 10000,
                rowHeight: 44,
                overscan: 5,
            }),
        ).toEqual({ start: 0, end: 16 });
        expect(
            windowRange({
                scrollTop: 44 * 1000,
                viewportHeight: 440,
                rowCount: 10000,
                rowHeight: 44,
                overscan: 5,
            }),
        ).toEqual({ start: 995, end: 1016 });
    });

    test('never runs past the end of the list or below zero', () => {
        expect(
            windowRange({
                scrollTop: 44 * 9995,
                viewportHeight: 440,
                rowCount: 10000,
                rowHeight: 44,
                overscan: 5,
            }),
        ).toEqual({ start: 9990, end: 10000 });
        expect(
            windowRange({ scrollTop: -50, viewportHeight: 0, rowCount: 3 }),
        ).toEqual({ start: 0, end: 3 });
        expect(
            windowRange({ scrollTop: 0, viewportHeight: 400, rowCount: 0 }),
        ).toEqual({ start: 0, end: 0 });
    });
});

describe('sorting', () => {
    const rows = [
        row(1, SECTION.APPROVE, { name: 'beta 10', workers: '' }),
        row(2, SECTION.REMOVE, { name: 'Alpha', workers: '200' }),
        row(3, SECTION.APPROVE, { name: 'beta 9', workers: '35' }),
    ];

    test('compares as text with numbers in order and blanks last', () => {
        expect(compareValues('beta 9', 'beta 10')).toBeLessThan(0);
        expect(compareValues('', 'a')).toBeGreaterThan(0);
        expect(compareValues('a', null)).toBeLessThan(0);
        expect(compareValues('', undefined)).toBe(0);
    });

    test('sorts by a column either way and keeps blanks at the bottom', () => {
        expect(
            sortRows(rows, { key: 'name', direction: 'asc' }).map(r => r.id),
        ).toEqual([2, 3, 1]);
        expect(
            sortRows(rows, { key: 'name', direction: 'desc' }).map(r => r.id),
        ).toEqual([1, 3, 2]);
        expect(
            sortRows(rows, { key: 'workers', direction: 'asc' }).map(r => r.id),
        ).toEqual([3, 2, 1]);
        expect(
            sortRows(rows, { key: 'workers', direction: 'desc' }).map(
                r => r.id,
            ),
        ).toEqual([2, 3, 1]);
    });

    test('sorts by row number and by tags without changing the input', () => {
        const tagged = [
            row(1, SECTION.REMOVE, {}, { tags: [{ code: 'pii', label: 'PII' }] }),
            row(2, SECTION.REMOVE, {}, { tags: [{ code: 'a', label: 'Address' }] }),
            row(3, SECTION.APPROVE),
        ];
        expect(sortRows(tagged, { key: SORT_TAGS }).map(r => r.id)).toEqual([
            2,
            1,
            3,
        ]);
        expect(
            sortRows(tagged, { key: SORT_ROW, direction: 'desc' }).map(
                r => r.id,
            ),
        ).toEqual([3, 2, 1]);
        expect(tagged.map(r => r.id)).toEqual([1, 2, 3]);
    });

    test('a second click on the same column reverses it', () => {
        const first = nextSort({ key: SORT_ROW, direction: 'asc' }, 'name');
        expect(first).toEqual({ key: 'name', direction: 'asc' });
        expect(nextSort(first, 'name')).toEqual({
            key: 'name',
            direction: 'desc',
        });
    });
});

describe('sections and selection', () => {
    const rows = [
        row(1, SECTION.REMOVE),
        row(2, SECTION.APPROVE),
        row(3, SECTION.REMOVE, {}, { locked: true }),
        row(4, SECTION.APPROVE, {}, { pending: { state: 'asked' } }),
    ];

    test('splits and counts the two sections', () => {
        const sections = splitSections(rows);
        expect(sections[SECTION.REMOVE].map(r => r.id)).toEqual([1, 3]);
        expect(sections[SECTION.APPROVE].map(r => r.id)).toEqual([2, 4]);
        expect(countSections(rows)).toEqual({
            total: 4,
            unread: 0,
            remove: 2,
            review: 0,
            approve: 2,
            load: 2,
            removed: 0,
            pending: 1,
        });
        // A row with a note is for review, an unreadable row stands
        // apart, and the key columns grow to show what a tag is about.
        const more = [
            { id: 5, section: 'review', notes: [{ code: 'x', field: 'sector' }] },
            { id: 6, section: 'unread', locked: true },
        ];
        const split = splitSections(more);
        expect(split[SECTION.REVIEW].map(r => r.id)).toEqual([5]);
        expect(split[SECTION.UNREAD].map(r => r.id)).toEqual([6]);
        expect(countSections(more).load).toBe(1);
        expect(keyColumns(['name', 'sector', 'workers'], more)).toEqual([
            'name',
            'sector',
        ]);
        // Rows grow with their tags; the window follows the real heights.
        const tall = { id: 7, tags: [{ code: 'a' }, { code: 'b' }, { code: 'c' }] };
        expect(rowHeight({ id: 8 })).toBe(ROW_HEIGHT);
        expect(rowHeight(tall)).toBeGreaterThan(ROW_HEIGHT);
        const { offsets, total } = entryOffsets([
            { type: 'row', row: tall },
            { type: 'row', row: { id: 8 } },
        ]);
        expect(offsets).toEqual([0, rowHeight(tall)]);
        expect(total).toBe(rowHeight(tall) + ROW_HEIGHT);
        expect(
            windowAt({ offsets, scrollTop: rowHeight(tall) + 1, viewportHeight: 10 })
                .first,
        ).toBe(1);
    });

    test('a row taken out by hand leaves its section and is counted apart', () => {
        const withRemoved = [...rows, { ...row(5, SECTION.REMOVE), removed: true }];
        const sections = splitSections(withRemoved);
        expect(sections[SECTION.REMOVE].map(r => r.id)).toEqual([1, 3]);
        expect(sections[SECTION.REMOVED].map(r => r.id)).toEqual([5]);
        expect(countSections(withRemoved)).toMatchObject({
            total: 5,
            remove: 2,
            removed: 1,
        });
    });

    test('the table is one run of lines with a band ahead of later sections', () => {
        const sections = splitSections(rows);
        const groups = [
            { key: 'remove', title: 'To remove', rows: [], emptyText: 'None' },
            { key: 'approve', title: 'To approve', rows: sections[SECTION.APPROVE] },
        ];
        const entries = buildEntries(groups);
        expect(entries.map(e => e.type)).toEqual(['empty', 'band', 'row', 'row']);
        expect(currentGroup(groups, entries, 0).key).toBe('remove');
        expect(currentGroup(groups, entries, 1).key).toBe('approve');
        expect(currentGroup(groups, entries, 3).key).toBe('approve');
    });

    test('merges the rows the server sent back and leaves the rest', () => {
        const moved = { ...rows[1], section: SECTION.REMOVE };
        const merged = mergeRows(rows, [moved]);
        expect(merged[1]).toBe(moved);
        expect(merged[0]).toBe(rows[0]);
        expect(mergeRows(rows, [])).toBe(rows);
    });

    test('select-all skips locked rows', () => {
        const removeRows = splitSections(rows)[SECTION.REMOVE];
        let selected = new Set();
        expect(selectionState(removeRows, selected)).toEqual({
            ids: [1],
            all: false,
            some: false,
        });
        selected = toggleSelection(selected, [1, 2], true);
        expect(selectionState(removeRows, selected).all).toBe(true);
        expect(selectionState(rows, selected).some).toBe(true);
        selected = toggleSelection(selected, [1], false);
        expect([...selected]).toEqual([2]);
    });
});

describe('tags and wording', () => {
    const tags = [
        { code: 'pii', label: 'PII', is_active: true, locked: false },
        { code: 'old', label: 'Old', is_active: false, locked: false },
        { code: 'dup', label: 'Duplicate', is_active: true, locked: true },
    ];

    test('only active, unlocked tags can be placed by hand', () => {
        expect(pickableTags(tags).map(t => t.code)).toEqual(['pii']);
        expect(noteTag({ code: 'pii' }, tags).label).toBe('PII');
        expect(noteTag({ code: 'old' }, tags)).toBeNull();
        expect(noteTag({ code: 'nope' }, tags)).toBeNull();
    });

    test('the removed-by-hand tag is never offered or shown', () => {
        expect(
            pickableTags([
                ...tags,
                { code: REMOVED_TAG, is_active: true, locked: false },
            ]).map(t => t.code),
        ).toEqual(['pii']);
        expect(
            visibleTags({ tags: [{ code: REMOVED_TAG }, { code: 'pii' }] }),
        ).toEqual([{ code: 'pii' }]);
    });

    test('key columns, and the critical tags that can be cleared', () => {
        expect(keyColumns(['country', 'sector', 'name', 'address'])).toEqual([
            'country',
            'name',
            'address',
        ]);
        expect(keyColumns(['sector'])).toEqual(['sector']);
        expect(
            clearableCriticalTags([
                { id: 1, tags: [{ code: 'a', is_critical: true }] },
                {
                    id: 2,
                    tags: [
                        { code: 'a', is_critical: true },
                        { code: 'b', is_critical: false },
                        { code: 'c', is_critical: true, locked: true },
                    ],
                },
            ]),
        ).toEqual([{ code: 'a', itemIDs: [1, 2] }]);
    });

    test('rowHasTag, plural and columnLabel', () => {
        expect(rowHasTag({ tags: [{ code: 'pii' }] }, 'pii')).toBe(true);
        expect(rowHasTag({ tags: [] }, 'pii')).toBe(false);
        expect(plural(1, 'row')).toBe('1 row');
        expect(plural(2, 'row')).toBe('2 rows');
        expect(plural(2, 'row is', 'rows are')).toBe('2 rows are');
        expect(columnLabel('sector_product_type')).toBe('Sector product type');
    });

    test('pending states read plainly', () => {
        expect(pendingStateText(null)).toBe('');
        expect(pendingStateText({ state: PENDING_STATE.PENDING })).toBe(
            'Pending',
        );
        expect(pendingStateText({ state: PENDING_STATE.ASKED })).toBe(
            'Sent to a moderator',
        );
        expect(pendingStateText({ state: PENDING_STATE.REVIEWED })).toMatch(
            /still pending/,
        );
        expect(
            pendingStage({ state: 'pending', asked_at: '2026-12-17T10:00:00Z' }),
        ).toBe(PENDING_STATE.ASKED);
        expect(
            pendingStage({ state: 'pending', review_outcome: 'kept' }),
        ).toBe(PENDING_STATE.REVIEWED);
    });

    test('errorText reads the shapes the API answers with', () => {
        expect(errorText({ response: { data: { detail: 'No.' } } })).toBe('No.');
        expect(errorText({ response: { data: ['One.', 'Two.'] } })).toBe(
            'One. Two.',
        );
        expect(
            errorText({ response: { data: '<!DOCTYPE html><html></html>' } }, 'x'),
        ).toBe('x');
        expect(errorText(new Error('boom'), 'fallback')).toBe('fallback');
    });
});

describe('the staff list of lists', () => {
    const lists = [
        { id: 1, status: 'PENDING', review_open: false, pending: 0, sent: 0 },
        { id: 2, status: 'PENDING', review_open: true, pending: 0, sent: 0 },
        { id: 3, status: 'APPROVED', mode: 'auto', pending: 4, sent: 1 },
        { id: 4, status: 'APPROVED', mode: 'guided', pending: 0, sent: 0 },
        { id: 5, status: 'REJECTED', mode: 'guided', pending: 0, sent: 0 },
    ];

    test('says where each list stands', () => {
        expect(lists.map(listStage)).toEqual([
            LIST_STAGE.AWAITING,
            LIST_STAGE.REVIEWING,
            LIST_STAGE.APPROVED,
            LIST_STAGE.APPROVED,
            LIST_STAGE.REJECTED,
        ]);
        expect(lists.map(listStageText)).toEqual([
            'Awaiting moderation',
            'Contributor reviewing',
            'Approved automatically',
            'Approved by a moderator',
            'Rejected',
        ]);
    });

    test('filters by stage and sums the tiles', () => {
        expect(
            filterListsByStage(lists, LIST_STAGE.APPROVED).map(l => l.id),
        ).toEqual([3, 4]);
        expect(filterListsByStage(lists, '')).toBe(lists);
        expect(sumLists(lists)).toEqual({ awaiting: 1, pending: 4, sent: 1 });
    });

    test('a row counts as sent until a moderator answers', () => {
        expect(isSentToModerator({ pending: { asked_at: 'x' } })).toBe(true);
        expect(
            isSentToModerator({ pending: { asked_at: 'x', reviewed_at: 'y' } }),
        ).toBe(false);
        expect(isSentToModerator({ pending: { asked_at: null } })).toBe(false);
        expect(isSentToModerator({ pending: null })).toBe(false);
    });
});

describe('filtering, duplicates and wrapping', () => {
    const make = (id, name, address, tags = []) => ({
        id,
        row: id + 1,
        values: { name, address },
        tags,
        notes: [],
        section: SECTION.APPROVE,
    });
    const rows = [
        make(1, 'ABC Garments', '12 Mill Road, Dhaka', [
            { id: 1, code: 'repeated_names', label: 'Repeated names' },
        ]),
        make(2, 'Other Mill', '5 Canal St'),
        make(3, 'abc garments', '12 Mill Road,  Dhaka.'),
        make(4, 'Third Mill', '9 Hill Rd', [
            {
                id: 2,
                code: 'dupe_remove',
                label: 'Duplicate',
                note: 'Duplicate of row 3',
            },
            { id: 3, code: 'repeated_names', label: 'Repeated names' },
        ]),
    ];

    test('lists the tags in use and filters by one', () => {
        expect(tagCounts(rows).map(t => [t.code, t.count])).toEqual([
            ['repeated_names', 2],
            ['dupe_remove', 1],
        ]);
        expect(filterByTag(rows, 'dupe_remove').map(r => r.id)).toEqual([4]);
        expect(filterByTag(rows, '')).toHaveLength(4);
    });

    test('groups rows that match or were paired by a moderator', () => {
        const groups = duplicateGroups(rows);
        // Same name and address, ignoring case and punctuation.
        expect(groups[1]).toBe(groups[3]);
        // Paired by hand: row 5 (id 4) is tagged a copy of row 3 (id 2).
        expect(groups[4]).toBe(groups[2]);
        expect(groups[1]).not.toBe(groups[2]);
        expect(sortByDuplicateGroup(rows, groups).map(r => r.id)).toEqual([
            1,
            3,
            2,
            4,
        ]);
    });

    test('a wrapped row is taller when its value is long', () => {
        const long = make(9, 'A'.repeat(200), 'x');
        const cut = rowHeight(long, 200, ['name', 'address']);
        const wrapped = rowHeight(long, 200, ['name', 'address'], {
            wrap: true,
        });
        expect(wrapped).toBeGreaterThan(cut);
        const wide = rowHeight(long, 200, ['name', 'address'], {
            wrap: true,
            widths: { name: 900 },
        });
        expect(wide).toBeLessThan(wrapped);
    });
});

describe('tags offered from a cell', () => {
    const tags = [
        { code: 'spelling_name', field: 'name' },
        { code: 'address_too_few', field: 'address' },
        { code: 'too_long', field: '' },
    ];

    it('lists the tags for that column, then whole-row tags', () => {
        expect(tagsForColumn(tags, 'address').map(t => t.code)).toEqual([
            'address_too_few',
            'too_long',
        ]);
    });

    it('lists every tag when no column is given', () => {
        expect(tagsForColumn(tags, '')).toHaveLength(3);
    });
});
