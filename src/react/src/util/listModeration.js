import apiRequest from './apiRequest';

/*
 * Guided moderation and auto-approval of contributor lists: the URLs,
 * the requests and the pure helpers the pages share. Kept apart from
 * util.js and from the store on purpose: the feature sits beside the
 * existing list pages and nothing else reads its state.
 */

const BASE = '/api/list-moderation';

export const makeListModerationURL = listID => `${BASE}/${listID}/`;
export const makeListModerationTagRowsURL = listID =>
    `${BASE}/${listID}/tag-rows/`;
export const makeListModerationEmailPreviewURL = listID =>
    `${BASE}/${listID}/email-preview/`;
export const makeListModerationDecideURL = listID =>
    `${BASE}/${listID}/decide/`;
export const makeListModerationFeedbackEmailURL = listID =>
    `${BASE}/${listID}/feedback-email/`;
export const makeListModerationRecheckURL = listID =>
    `${BASE}/${listID}/recheck/`;
export const makeListModerationStatusURL = listID =>
    `${BASE}/${listID}/status/`;
export const makeListModerationPendingURL = listID =>
    `${BASE}/${listID}/pending/`;
export const makeListModerationPendingFixURL = listID =>
    `${BASE}/${listID}/pending-fix/`;
export const makeListModerationPendingAskURL = listID =>
    `${BASE}/${listID}/pending-ask/`;
export const makeListModerationPendingKeepURL = listID =>
    `${BASE}/${listID}/pending-keep/`;
export const makeListModerationConfigURL = () => `${BASE}/config/`;
export const makeListModerationTagsURL = () => `${BASE}/tags/`;
export const makeListModerationTemplatesURL = () => `${BASE}/templates/`;
export const makeListModerationQueueURL = () => `${BASE}/queue/`;
export const makeListModerationListsURL = () => `${BASE}/lists/`;
export const makeListModerationReportURL = () => `${BASE}/report/`;

export const makeGuidedModerationRoute = listID =>
    `/lists/${listID}/moderation`;
export const makePendingRowsRoute = listID => `/lists/${listID}/pending`;

const dataOf = ({ data }) => data;

export const fetchListModeration = listID =>
    apiRequest.get(makeListModerationURL(listID)).then(dataOf);
export const tagListRows = (
    listID,
    { itemIDs, tag, action, note = '', field = '' },
) =>
    apiRequest
        .post(makeListModerationTagRowsURL(listID), {
            item_ids: itemIDs,
            tag,
            action,
            note,
            field,
        })
        .then(dataOf);
export const startListRecheck = listID =>
    apiRequest
        .post(makeListModerationRecheckURL(listID), {})
        .then(({ data }) => data);

export const fetchFeedbackEmail = listID =>
    apiRequest
        .post(makeListModerationFeedbackEmailURL(listID), {})
        .then(dataOf);
export const sendFeedbackEmail = (listID, { subject, body }) =>
    apiRequest
        .post(makeListModerationFeedbackEmailURL(listID), {
            send: true,
            subject,
            body,
        })
        .then(dataOf);
export const fetchDecisionEmailPreview = (listID, decision, reason = '') =>
    apiRequest
        .post(makeListModerationEmailPreviewURL(listID), { decision, reason })
        .then(dataOf);
export const decideList = (listID, { decision, subject, body, reason }) =>
    apiRequest
        .post(makeListModerationDecideURL(listID), {
            decision,
            subject,
            body,
            reason,
        })
        .then(dataOf);
export const fetchListModerationStatus = listID =>
    apiRequest.get(makeListModerationStatusURL(listID)).then(dataOf);
export const fetchPendingRows = listID =>
    apiRequest.get(makeListModerationPendingURL(listID)).then(dataOf);
export const fixPendingRow = (listID, itemID, values) =>
    apiRequest
        .post(makeListModerationPendingFixURL(listID), {
            item_id: itemID,
            values,
        })
        .then(dataOf);
export const askModeratorAboutRow = (listID, itemID, note) =>
    apiRequest
        .post(makeListModerationPendingAskURL(listID), {
            item_id: itemID,
            note,
        })
        .then(dataOf);
export const keepRowPending = (listID, itemID) =>
    apiRequest
        .post(makeListModerationPendingKeepURL(listID), { item_id: itemID })
        .then(dataOf);
export const fetchListModerationConfig = () =>
    apiRequest.get(makeListModerationConfigURL()).then(dataOf);
export const saveListErrorTag = tag =>
    apiRequest.post(makeListModerationTagsURL(), tag).then(dataOf);
export const saveListEmailTemplate = template =>
    apiRequest.post(makeListModerationTemplatesURL(), template).then(dataOf);
export const QUEUE_SCOPE = Object.freeze({ SENT: 'sent', PENDING: 'pending' });
export const fetchListModerationQueue = (scope = QUEUE_SCOPE.SENT) =>
    apiRequest
        .get(makeListModerationQueueURL(), { params: { scope } })
        .then(dataOf);
export const fetchListModerationLists = (search = '') =>
    apiRequest
        .get(makeListModerationListsURL(), { params: { search } })
        .then(dataOf);
export const fetchListModerationReport = () =>
    apiRequest.get(makeListModerationReportURL()).then(dataOf);

// ---- pure helpers ------------------------------------------------------

export const SECTION = Object.freeze({
    UNREAD: 'unread',
    REMOVE: 'remove',
    REVIEW: 'review',
    APPROVE: 'approve',
    REMOVED: 'removed',
});

export const VIEW = Object.freeze({
    SPLIT: 'split',
    COMBINED: 'combined',
});

export const SORT_ROW = '__row';
export const SORT_TAGS = '__tags';
export const SORT_SECTION = '__section';

export const ROW_HEIGHT = 44;
export const OVERSCAN = 8;

/*
 * Which rows of a fixed-row-height list are worth drawing: the ones in
 * view plus a few either side, so a fast scroll does not show blanks.
 */
export const windowRange = ({
    scrollTop,
    viewportHeight,
    rowCount,
    rowHeight = ROW_HEIGHT,
    overscan = OVERSCAN,
}) => {
    if (!rowCount || rowHeight <= 0) {
        return { start: 0, end: 0 };
    }
    const first = Math.floor(Math.max(0, scrollTop) / rowHeight);
    const visible = Math.ceil(Math.max(0, viewportHeight) / rowHeight) + 1;
    const start = Math.min(rowCount, Math.max(0, first - overscan));
    const end = Math.min(rowCount, first + visible + overscan);
    return { start, end: Math.max(start, end) };
};

const text = value =>
    value === null || value === undefined ? '' : String(value);

const collator =
    typeof Intl !== 'undefined' && Intl.Collator
        ? new Intl.Collator(undefined, { numeric: true, sensitivity: 'base' })
        : null;

// Blank cells sort last whichever way the column is sorted, so the
// values worth reading stay at the top.
export const compareValues = (a, b) => {
    const left = text(a).trim();
    const right = text(b).trim();
    if (!left && !right) return 0;
    if (!left) return 1;
    if (!right) return -1;
    return collator ? collator.compare(left, right) : left.localeCompare(right);
};

export const tagSortKey = row =>
    (row.tags || [])
        .map(tag => tag.label || tag.code)
        .sort()
        .join(', ');

const sortValue = (row, key) => {
    if (key === SORT_ROW) return row.row;
    if (key === SORT_TAGS) return tagSortKey(row);
    if (key === SORT_SECTION) return row.section;
    return (row.values || {})[key];
};

export const sortRows = (rows, { key = SORT_ROW, direction = 'asc' } = {}) => {
    const sign = direction === 'desc' ? -1 : 1;
    return rows
        .map((row, index) => ({ row, index }))
        .sort((a, b) => {
            const left = sortValue(a.row, key);
            const right = sortValue(b.row, key);
            const blankLeft = !text(left).trim();
            const blankRight = !text(right).trim();
            let order;
            if (blankLeft || blankRight) {
                order = compareValues(left, right);
            } else {
                order = sign * compareValues(left, right);
            }
            if (order !== 0) return order;
            // Ties keep spreadsheet order, then arrival order.
            return a.row.row - b.row.row || a.index - b.index;
        })
        .map(({ row }) => row);
};

export const nextSort = (current, key) => {
    if (current.key !== key) return { key, direction: 'asc' };
    return { key, direction: current.direction === 'asc' ? 'desc' : 'asc' };
};

// Taking a row out by hand is recorded as this tag, so it is logged
// and undone the same way as any other override. It is never shown as
// a chip or offered in the tag picker.
export const REMOVED_TAG = 'removed_by_moderator';
// Put on a row when a moderator approves it out of "to review".
export const REVIEWED_TAG = 'reviewed_by_moderator';
const HIDDEN_TAGS = [REMOVED_TAG, REVIEWED_TAG];

export const isRemoved = row => !!row.removed;

export const visibleTags = row =>
    (row.tags || []).filter(tag => !HIDDEN_TAGS.includes(tag.code));

export const splitSections = rows => {
    const kept = rows.filter(row => !isRemoved(row));
    return {
        [SECTION.UNREAD]: kept.filter(row => row.section === SECTION.UNREAD),
        [SECTION.REMOVE]: kept.filter(row => row.section === SECTION.REMOVE),
        [SECTION.REVIEW]: kept.filter(row => row.section === SECTION.REVIEW),
        [SECTION.APPROVE]: kept.filter(
            row =>
                ![SECTION.UNREAD, SECTION.REMOVE, SECTION.REVIEW].includes(
                    row.section,
                ),
        ),
        [SECTION.REMOVED]: rows.filter(isRemoved),
    };
};

export const countSections = rows => {
    const sections = splitSections(rows);
    return {
        total: rows.length,
        unread: sections[SECTION.UNREAD].length,
        remove: sections[SECTION.REMOVE].length,
        review: sections[SECTION.REVIEW].length,
        approve: sections[SECTION.APPROVE].length,
        load:
            sections[SECTION.REVIEW].length + sections[SECTION.APPROVE].length,
        removed: sections[SECTION.REMOVED].length,
        pending: rows.filter(row => !!row.pending).length,
    };
};

// The columns a moderator needs to judge a row; the rest arrive with
// "All submitted columns".
export const KEY_COLUMNS = Object.freeze(['name', 'address', 'country']);

// The columns a row's tags and notes are about.
export const flaggedFields = row =>
    [...(row.tags || []), ...(row.notes || [])]
        .map(entry => entry.field)
        .filter(field => field && field !== 'row');

// Name, address and country, plus every column some tag or note on the
// list points at, in the order the contributor submitted them.
export const keyColumns = (columns, rows = []) => {
    const flagged = new Set();
    rows.forEach(row => flaggedFields(row).forEach(f => flagged.add(f)));
    const key = columns.filter(
        column => KEY_COLUMNS.includes(column) || flagged.has(column),
    );
    return key.length ? key : columns;
};

/*
 * Rows are as tall as their tags need: every tag and every note has a
 * line of its own, so nothing is cut off or scrolled sideways. The
 * height is worked out from the row, not measured, which is what lets
 * a long list still draw only the lines in view.
 */
export const TAG_LINE_HEIGHT = 30;
export const DEFAULT_TAGS_WIDTH = 380;

// Everything a row's tags cell says, in order: each tag, whether the
// row is pending, and each note, with the explanation that goes under it.
export const rowReasons = row => [
    ...visibleTags(row).map(tag => ({
        kind: 'tag',
        key: `tag-${tag.id || tag.code}`,
        field: tag.field || '',
        tag,
        text: (tag.locked && row.locked_reason) || tag.note || tag.label || '',
    })),
    // The section already says a row is pending. The chip is only for
    // what the section does not say: sent to a moderator, kept by one,
    // or released.
    ...(row.pending &&
    !(
        row.pending.state === 'pending' &&
        !row.pending.asked_at &&
        !row.pending.reviewed_at &&
        !row.pending.review_outcome
    )
        ? [
              {
                  kind: 'pending',
                  key: 'pending',
                  field: '',
                  text:
                      row.pending.state === 'pending' && row.pending.asked_at
                          ? row.pending.ask_note || ''
                          : '',
              },
          ]
        : []),
    // What the contributor edited by hand, in the cell they edited.
    ...(row.edits || []).map(edit => ({
        kind: 'edit',
        key: `edit-${edit.field}`,
        field: edit.field,
        edit,
        text: edit.old || '',
    })),
    ...(row.notes || [])
        .filter(note => !(row.tags || []).some(tag => tag.code === note.code))
        .map(note => ({
            kind: 'note',
            key: `note-${note.code}-${note.field || ''}`,
            field: note.field || '',
            note,
            text: note.note || note.label || note.code,
        })),
];

// One chip per line. What a tag says is shown when its chip is clicked,
// so it takes no room in the row.
export const reasonHeight = () => TAG_LINE_HEIGHT;

// A tag or note about one column sits in that column's cell; one about
// the whole row, or about a column that is not on screen, sits under Tags.
export const splitReasons = (reasons, columns = []) => {
    const cells = {};
    const rest = [];
    reasons.forEach(reason => {
        if (reason.field && columns.includes(reason.field)) {
            if (!cells[reason.field]) cells[reason.field] = [];
            cells[reason.field].push(reason);
        } else {
            rest.push(reason);
        }
    });
    return { cells, rest };
};

const stackHeight = (reasons, width) =>
    reasons.reduce((sum, r) => sum + reasonHeight(r, width), 0);

// How the table is laid out: column widths the moderator dragged, and
// whether long values wrap onto more lines instead of being cut short.
export const VALUE_LINE = 22;
const VALUE_CHAR_WIDTH = 7.6;
const CELL_CHROME = 52;

export const widthOf = (column, layout = {}) =>
    // eslint-disable-next-line no-use-before-define
    (layout.widths && layout.widths[column]) || columnWidth(column);

export const valueLines = (value, width) => {
    const room = Math.max(40, width - CELL_CHROME);
    const perLine = Math.max(4, Math.floor(room / VALUE_CHAR_WIDTH));
    return Math.max(1, Math.ceil(String(value || '').length / perLine));
};

export const rowHeight = (
    row,
    width = DEFAULT_TAGS_WIDTH,
    columns = [],
    layout = {},
) => {
    const { cells, rest } = splitReasons(rowReasons(row), columns);
    const inCells = columns.map(column => {
        const lines = layout.wrap
            ? valueLines((row.values || {})[column], widthOf(column, layout))
            : 1;
        const stack = cells[column]
            ? stackHeight(cells[column], widthOf(column, layout)) + 8
            : 0;
        return ROW_HEIGHT + (lines - 1) * VALUE_LINE + stack;
    });
    const underTags = rest.length ? stackHeight(rest, width) + 14 : 0;
    return Math.max(ROW_HEIGHT, underTags, ...inCells);
};

// Where each line starts, and how tall the whole run is.
export const entryOffsets = (
    entries,
    width = DEFAULT_TAGS_WIDTH,
    columns = [],
    layout = {},
) => {
    const offsets = new Array(entries.length);
    const heights = new Array(entries.length);
    let total = 0;
    entries.forEach((entry, index) => {
        offsets[index] = total;
        heights[index] =
            entry.type === 'row'
                ? rowHeight(entry.row, width, columns, layout)
                : ROW_HEIGHT;
        total += heights[index];
    });
    return { offsets, heights, total };
};

// ---- filtering by tag ---------------------------------------------------

// The tags in use on these rows, most used first, for the filter.
export const tagCounts = rows => {
    const byCode = {};
    rows.forEach(row =>
        // eslint-disable-next-line no-use-before-define
        visibleTags(row).forEach(tag => {
            if (!byCode[tag.code]) {
                byCode[tag.code] = {
                    code: tag.code,
                    label: tag.label,
                    count: 0,
                };
            }
            byCode[tag.code].count += 1;
        }),
    );
    return Object.values(byCode).sort(
        (a, b) => b.count - a.count || a.code.localeCompare(b.code),
    );
};

export const filterByTag = (rows, code) =>
    code
        ? // eslint-disable-next-line no-use-before-define
          rows.filter(row => visibleTags(row).some(tag => tag.code === code))
        : rows;

// ---- duplicates ---------------------------------------------------------

export const DUPLICATE_TAG = 'dupe_remove';
const DUPLICATE_TAGS = ['dupe_remove', 'dupe_upload', 'possible_duplicate'];
const squash = value =>
    String(value || '')
        .toLowerCase()
        .replace(/[^a-z0-9]+/g, '');
// "Ltd", "Limited" and the like say nothing about which location it is.
const COMPANY_WORDS = /\b(ltd|limited|co|company|pvt|private|inc|llc|plc)\b/g;
const squashName = value =>
    squash(
        String(value || '')
            .toLowerCase()
            .replace(/[.,]/g, ' ')
            .replace(COMPANY_WORDS, ' '),
    );

export const duplicateNote = keptRow => `Duplicate of row ${keptRow}`;

/*
 * Which rows belong together as duplicates: rows with the same name and
 * address (ignoring case, spacing, punctuation and words like "Ltd"),
 * and rows a duplicate
 * tag says are copies of another row. Returns {row id: group number};
 * rows that are in no group are left out. Groups are numbered in row
 * order.
 */
export const duplicateGroups = rows => {
    const parent = {};
    const find = id => {
        while (parent[id] !== id) {
            parent[id] = parent[parent[id]];
            // eslint-disable-next-line no-param-reassign
            id = parent[id];
        }
        return id;
    };
    const join = (a, b) => {
        parent[find(a)] = find(b);
    };
    const byRowNumber = {};
    const byKey = {};
    rows.forEach(row => {
        parent[row.id] = row.id;
        byRowNumber[row.row] = row.id;
    });
    rows.forEach(row => {
        const values = row.values || {};
        const name = squashName(values.name);
        const address = squash(values.address);
        if (name && address) {
            const key = `${name}|${address}`;
            if (byKey[key] !== undefined) join(row.id, byKey[key]);
            else byKey[key] = row.id;
        }
        (row.tags || [])
            .filter(tag => DUPLICATE_TAGS.includes(tag.code))
            .forEach(tag => {
                const match = /row (\d+)/i.exec(tag.note || '');
                const other = match && byRowNumber[Number(match[1])];
                if (other !== undefined && other !== null) join(row.id, other);
            });
    });
    const sizes = {};
    rows.forEach(row => {
        const root = find(row.id);
        sizes[root] = (sizes[root] || 0) + 1;
    });
    const numbers = {};
    const groups = {};
    let next = 1;
    [...rows]
        .sort((a, b) => a.row - b.row)
        .forEach(row => {
            const root = find(row.id);
            if (sizes[root] < 2) return;
            if (!numbers[root]) {
                numbers[root] = next;
                next += 1;
            }
            groups[row.id] = numbers[root];
        });
    return groups;
};

// Duplicates next to each other: by group, then by row.
export const sortByDuplicateGroup = (rows, groups) =>
    rows
        .filter(row => groups[row.id])
        .sort((a, b) => groups[a.id] - groups[b.id] || a.row - b.row);

// The index of the line that covers a scroll position.
export const entryAt = (offsets, position) => {
    let low = 0;
    let high = offsets.length - 1;
    while (low < high) {
        const middle = Math.ceil((low + high) / 2);
        if (offsets[middle] <= position) low = middle;
        else high = middle - 1;
    }
    return Math.max(0, low);
};

export const windowAt = ({
    offsets,
    scrollTop,
    viewportHeight,
    overscan = OVERSCAN,
}) => {
    if (!offsets.length) return { start: 0, end: 0, first: 0 };
    const first = entryAt(offsets, Math.max(0, scrollTop));
    const last = entryAt(offsets, Math.max(0, scrollTop) + viewportHeight);
    return {
        first,
        start: Math.max(0, first - overscan),
        end: Math.min(offsets.length, last + 1 + overscan),
    };
};

// The critical tags a moderator may delete from these rows, each with
// the rows that carry it: one request per tag clears them all.
export const clearableCriticalTags = rows => {
    const byCode = new Map();
    rows.forEach(row =>
        visibleTags(row).forEach(tag => {
            if (!tag.is_critical || tag.locked) return;
            if (!byCode.has(tag.code)) byCode.set(tag.code, []);
            byCode.get(tag.code).push(row.id);
        }),
    );
    return Array.from(byCode, ([code, itemIDs]) => ({ code, itemIDs }));
};

/*
 * The table as one flat run of equal-height lines: each section's
 * rows, a line of text for an empty section, and a band line ahead of
 * every section after the first (the first section's band is the one
 * pinned under the column headings).
 */
export const buildEntries = groups => {
    const entries = [];
    groups.forEach((group, index) => {
        if (index > 0 && group.title) {
            entries.push({ type: 'band', key: `band-${group.key}`, group });
        }
        if (!group.rows.length && group.emptyText) {
            entries.push({
                type: 'empty',
                key: `empty-${group.key}`,
                text: group.emptyText,
            });
        }
        group.rows.forEach(row =>
            entries.push({ type: 'row', key: `row-${row.id}`, row, group }),
        );
    });
    return entries;
};

// Which section's band is pinned: the last one scrolled past.
export const currentGroup = (groups, entries, firstVisible) => {
    let current = groups.length ? groups[0] : null;
    for (let i = 0; i < entries.length && i <= firstVisible; i += 1) {
        if (entries[i].type === 'band') current = entries[i].group;
    }
    return current;
};

// The server answers a tag change with the rows it touched; everything
// else on the page stays as it was.
export const mergeRows = (rows, updated) => {
    if (!updated || !updated.length) return rows;
    const byID = new Map(updated.map(row => [row.id, row]));
    return rows.map(row => (byID.has(row.id) ? byID.get(row.id) : row));
};

export const selectableRows = rows => rows.filter(row => !row.locked);

export const toggleSelection = (selected, ids, on) => {
    const next = new Set(selected);
    ids.forEach(id => (on ? next.add(id) : next.delete(id)));
    return next;
};

export const selectionState = (rows, selected) => {
    const ids = selectableRows(rows).map(row => row.id);
    const ticked = ids.filter(id => selected.has(id)).length;
    return {
        ids,
        all: ids.length > 0 && ticked === ids.length,
        some: ticked > 0 && ticked < ids.length,
    };
};

export const activeTags = tags => (tags || []).filter(tag => tag.is_active);

// Tags a moderator can put on a row by hand. Locked ones (unreadable
// row, exact duplicate) describe what the upload did and are the
// system's to place.
export const pickableTags = tags =>
    activeTags(tags).filter(
        tag => !tag.locked && !HIDDEN_TAGS.includes(tag.code),
    );

export const noteTag = (note, tags) =>
    pickableTags(tags).find(tag => tag.code === note.code) || null;

export const rowHasTag = (row, code) =>
    (row.tags || []).some(tag => tag.code === code);

// The tags offered from a cell: the ones for that column, then the ones
// that apply to the whole row. With no column, every tag.
export const tagsForColumn = (tags, field) => {
    if (!field) return tags;
    return [
        ...tags.filter(tag => tag.field === field),
        ...tags.filter(tag => !tag.field),
    ];
};

export const plural = (count, one, many = `${one}s`) =>
    `${count} ${count === 1 ? one : many}`;

export const columnLabel = column =>
    text(column)
        .replace(/_/g, ' ')
        .replace(/^./, c => c.toUpperCase());

export const columnWidth = column => {
    if (column === 'address') return 320;
    if (column === 'name') return 260;
    if (column === 'country') return 130;
    if (column === 'lat' || column === 'lng') return 110;
    return 200;
};

export const formatWhen = iso => {
    if (!iso) return '';
    const date = new Date(iso);
    if (Number.isNaN(date.getTime())) return '';
    return date.toLocaleString(undefined, {
        hour: 'numeric',
        minute: '2-digit',
        day: 'numeric',
        month: 'short',
        year: 'numeric',
    });
};

export const PENDING_STATE = Object.freeze({
    PENDING: 'pending',
    ASKED: 'asked',
    REVIEWED: 'reviewed',
});

// A row its contributor sent to a moderator who has not answered yet.
// A row counts as sent only while it is still pending: one the
// contributor sent and then fixed themselves is no longer waiting.
export const isSentToModerator = row =>
    !!(
        row.pending &&
        !row.pending.released_at &&
        row.pending.asked_at &&
        !row.pending.reviewed_at
    );

// The staff list of lists: where each list stands, in a moderator's
// words, and the filters built on it.
export const LIST_STAGE = Object.freeze({
    AWAITING: 'awaiting',
    REVIEWING: 'reviewing',
    APPROVED: 'approved',
    REJECTED: 'rejected',
});

export const listStage = list => {
    if (list.status === 'REJECTED') return LIST_STAGE.REJECTED;
    if (list.status === 'APPROVED') return LIST_STAGE.APPROVED;
    if (list.review_open) return LIST_STAGE.REVIEWING;
    if (list.status === 'PENDING') return LIST_STAGE.AWAITING;
    return '';
};

export const listStageText = list => {
    const stage = listStage(list);
    if (stage === LIST_STAGE.REJECTED) return 'Rejected';
    if (stage === LIST_STAGE.APPROVED) {
        return list.mode === 'auto'
            ? 'Approved automatically'
            : 'Approved by a moderator';
    }
    if (stage === LIST_STAGE.REVIEWING) return 'Contributor reviewing';
    if (stage === LIST_STAGE.AWAITING) return 'Awaiting moderation';
    return list.status || '';
};

export const filterListsByStage = (lists, stage) =>
    stage ? lists.filter(list => listStage(list) === stage) : lists;

export const sumLists = lists => ({
    awaiting: filterListsByStage(lists, LIST_STAGE.AWAITING).length,
    pending: lists.reduce((sum, list) => sum + (list.pending || 0), 0),
    sent: lists.reduce((sum, list) => sum + (list.sent || 0), 0),
});

// Where a pending row stands, whichever way the server said it: by
// name, or by when it was sent and when a moderator answered.
export const pendingStage = pending => {
    if (!pending) return PENDING_STATE.PENDING;
    if (pending.state === PENDING_STATE.REVIEWED) return PENDING_STATE.REVIEWED;
    if (pending.state === PENDING_STATE.ASKED) return PENDING_STATE.ASKED;
    if (pending.reviewed_at || pending.review_outcome) {
        return PENDING_STATE.REVIEWED;
    }
    if (pending.asked_at) return PENDING_STATE.ASKED;
    return PENDING_STATE.PENDING;
};

// Held off OS Hub right now. A row that was pending and has since been
// released keeps its record, but it is live.
export const isHeld = row => !!(row.pending && row.pending.state === 'pending');

export const pendingStateText = pending => {
    if (!pending) return '';
    if (pending.state === 'released') {
        return pending.released_how === 'contributor_fix'
            ? 'Was pending: fixed by the contributor'
            : 'Was pending: approved by a moderator';
    }
    const stage = pendingStage(pending);
    if (stage === PENDING_STATE.ASKED) {
        return `Sent to a moderator${
            pending.asked_at ? ` ${formatWhen(pending.asked_at)}` : ''
        }`;
    }
    if (stage === PENDING_STATE.REVIEWED) {
        return 'Moderator kept the tag, still pending';
    }
    return 'Pending';
};

const flatten = value => {
    if (!value) return [];
    if (typeof value === 'string') return [value];
    if (Array.isArray(value)) {
        return value.reduce((all, item) => all.concat(flatten(item)), []);
    }
    if (typeof value === 'object') {
        return Object.keys(value).reduce(
            (all, key) => all.concat(flatten(value[key])),
            [],
        );
    }
    return [String(value)];
};

export const errorText = (error, fallback = 'Something went wrong.') => {
    const data = error && error.response && error.response.data;
    const messages = flatten(data).filter(
        message => message && !/^<!doctype|^<html/i.test(message),
    );
    if (messages.length) return messages.join(' ');
    return fallback;
};
