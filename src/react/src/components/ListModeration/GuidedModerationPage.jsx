import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { createPortal } from 'react-dom';
import { bool, shape, string } from 'prop-types';
import { connect } from 'react-redux';
import { Link } from 'react-router-dom';
import CircularProgress from '@material-ui/core/CircularProgress';

import AppOverflow from '../AppOverflow';
import FeatureFlag from '../FeatureFlag';
import RequireAuthNotice from '../RequireAuthNotice';
import RouteNotFound from '../RouteNotFound';
import DecisionDialog from './DecisionDialog';
import FeedbackEmailDialog from './FeedbackEmailDialog';
import ManageTagsDialog from './ManageTagsDialog';
import ModerationTable from './ModerationTable';
import { OverrideLogDialog, TagPickerDialog } from './ModerationDialogs';

import {
    ENABLE_GUIDED_MODERATION,
    dashboardListModerationRoute,
    facilityListItemsRoute,
} from '../../util/constants';
import {
    DUPLICATE_TAG,
    REMOVED_TAG,
    tagsForColumn,
    REVIEWED_TAG,
    SECTION,
    SORT_ROW,
    VIEW,
    clearableCriticalTags,
    countSections,
    duplicateGroups,
    duplicateNote,
    filterByTag,
    sortByDuplicateGroup,
    tagCounts,
    errorText,
    fetchListModeration,
    startListRecheck,
    formatWhen,
    isHeld,
    isRemoved,
    isSentToModerator,
    keyColumns,
    mergeRows,
    nextSort,
    pickableTags,
    plural,
    rowHasTag,
    sortRows,
    splitSections,
    tagListRows,
    toggleSelection,
    visibleTags,
} from '../../util/listModeration';
import { checkWhetherUserHasDashboardAccess } from '../../util/util';
import { T, card, page } from './styles';
import { Btn, Callout, ErrorCallout, Seg, Stat } from './ui';

const TITLE = 'Guided moderation';
const RECHECK_POLL_MS = 8000;
const STATE = Object.freeze({
    READY: 'ready',
    REVIEW_OPEN: 'review_open',
    DECIDED: 'decided',
});
const COLUMNS = Object.freeze({ KEY: 'key', ALL: 'all' });

const styles = Object.freeze({
    select: Object.freeze({
        fontFamily: 'inherit',
        fontSize: '15px',
        fontWeight: 700,
        padding: '4px 8px',
        border: `1px solid ${T.lineStrong}`,
        borderRadius: '6px',
        background: '#fff',
        color: T.ink,
        maxWidth: '230px',
    }),
    selectionBar: Object.freeze({
        // Fixed and rendered on the body: the page's own containers
        // clip overflow and set a transform, either of which stops a
        // bar inside them from reaching the bottom of the screen.
        position: 'fixed',
        left: 0,
        right: 0,
        bottom: 0,
        zIndex: 1200,
        display: 'flex',
        flexWrap: 'wrap',
        alignItems: 'center',
        gap: '10px',
        padding: '11px 18px',
        background: T.ink,
        color: '#fff',
        boxShadow: '0 -6px 22px -12px rgba(0,0,0,.55)',
    }),
    selectionCount: Object.freeze({ fontWeight: 900 }),
    link: Object.freeze({ color: T.purpleDeep }),
    headerCard: Object.freeze({ ...card.base, marginBottom: '16px' }),
});

const tableHeight = () => {
    const viewport =
        typeof window !== 'undefined' && window.innerHeight
            ? window.innerHeight
            : 900;
    return Math.max(360, Math.min(760, Math.round(viewport * 0.66)));
};

const decidedText = data => {
    const who = data.decided_by ? ` by ${data.decided_by}` : '';
    const when = data.decided_at ? ` ${formatWhen(data.decided_at)}` : '';
    if (data.mode === 'auto') {
        return `This list was approved automatically${when}. Rows with a critical error tag are pending; the rest are on OS Hub.`;
    }
    const verb = data.decision === 'rejected' ? 'rejected' : 'approved';
    return `This list was ${verb}${who}${when}. Nothing more can be changed here.`;
};

const statusText = (data, counts) => {
    if (data.state === STATE.REVIEW_OPEN) return 'Contributor still reviewing';
    if (data.state === STATE.READY) return 'Submitted, awaiting moderation';
    if (data.mode === 'auto') {
        return counts.pending
            ? `Partly live, ${plural(counts.pending, 'row')} pending`
            : 'All rows live';
    }
    return data.decision === 'rejected' ? 'Rejected' : 'Approved';
};

// The headings of the sections, which change once the list is decided.
const sectionWording = data => {
    if (data.state === STATE.DECIDED && data.mode === 'auto') {
        return {
            tones: { remove: 'pending', review: 'pending', approve: 'live' },
            remove: {
                title: 'Pending',
                hint:
                    'Not on OS Hub, and not removed. A row goes onto OS Hub when you approve it.',
                emptyText: 'Nothing is pending. The whole list is on OS Hub.',
            },
            approve: {
                title: 'Live on OS Hub',
                hint: 'Approved with no moderator.',
            },
        };
    }
    if (data.state === STATE.DECIDED && data.decision !== 'rejected') {
        return {
            tones: { remove: 'remove', approve: 'approve' },
            remove: {
                title: 'Removed',
                hint: 'Not loaded to OS Hub.',
                emptyText: 'No rows were removed.',
            },
            approve: { title: 'Approved', hint: 'Loaded to OS Hub.' },
        };
    }
    return {
        tones: { remove: 'remove', review: 'review', approve: 'approve' },
        remove: {
            title: 'To remove',
            hint:
                'A critical error. Left off OS Hub unless you approve the row.',
            emptyText: 'No critical errors.',
        },
        review: {
            title: 'To review',
            hint:
                'ListBot left a note. Approve or remove each row: the list cannot be approved while any are left here.',
            emptyText: 'No notes to read.',
        },
        approve: {
            title: 'To approve',
            hint: 'No errors and no notes.',
        },
    };
};

/*
 * Guided moderation (v1 of list automation): a submitted list opens
 * already split into the rows the automated checks would remove and the
 * rows they would approve. The moderator overrules by adding or
 * deleting critical error tags, or by taking a row out by hand, then
 * approves or rejects once, after reading the email built from those
 * tags.
 */
export const GuidedModeration = ({ listID }) => {
    const [data, setData] = useState(null);
    const [loading, setLoading] = useState(true);
    const [loadError, setLoadError] = useState('');
    const [actionError, setActionError] = useState('');
    const [busy, setBusy] = useState(false);
    const [view, setView] = useState(VIEW.SPLIT);
    const [shown, setShown] = useState(COLUMNS.KEY);
    const [sort, setSort] = useState({ key: SORT_ROW, direction: 'asc' });
    const [selected, setSelected] = useState(() => new Set());
    const [picker, setPicker] = useState(null);
    const [decision, setDecision] = useState(null);
    const [managing, setManaging] = useState(false);
    const [showLog, setShowLog] = useState(false);
    const [askRecheck, setAskRecheck] = useState(false);
    const [wrap, setWrap] = useState(false);
    const [tagFilter, setTagFilter] = useState('');
    const [dupView, setDupView] = useState(false);
    const [feedback, setFeedback] = useState(false);
    const [height] = useState(tableHeight);

    const load = useCallback(() => {
        setLoading(true);
        setLoadError('');
        return fetchListModeration(listID)
            .then(result => {
                setData(result);
                setLoading(false);
            })
            .catch(e => {
                setLoadError(errorText(e, 'The list could not be loaded.'));
                setLoading(false);
            });
    }, [listID]);

    useEffect(() => {
        load();
    }, [load]);

    // A re-check runs in the background on the real pipeline: look
    // again every few seconds until its result is in.
    const rechecking = !!(
        data &&
        data.recheck &&
        data.recheck.status === 'running'
    );
    useEffect(() => {
        if (!rechecking) return undefined;
        const timer = setInterval(() => {
            fetchListModeration(listID)
                .then(setData)
                .catch(() => {});
        }, RECHECK_POLL_MS);
        return () => clearInterval(timer);
    }, [rechecking, listID]);

    const runRecheck = useCallback(() => {
        setAskRecheck(false);
        setBusy(true);
        setActionError('');
        return startListRecheck(listID)
            .then(result => {
                setData(result);
                setBusy(false);
            })
            .catch(e => {
                setActionError(
                    errorText(e, 'The checks could not be run again.'),
                );
                setBusy(false);
            });
    }, [listID]);

    const rows = useMemo(() => (data ? data.rows || [] : []), [data]);
    const dupes = useMemo(() => duplicateGroups(rows), [rows]);
    const tagOptions = useMemo(() => tagCounts(rows), [rows]);
    // What the table shows: every row, or only those with one tag, or
    // only rows that look like duplicates, kept next to each other.
    const sorted = useMemo(() => {
        const some = filterByTag(rows, tagFilter);
        return dupView
            ? sortByDuplicateGroup(some, dupes)
            : sortRows(some, sort);
    }, [rows, sort, tagFilter, dupView, dupes]);
    const sections = useMemo(() => splitSections(sorted), [sorted]);
    const counts = useMemo(
        () => ({
            ...countSections(rows),
            ...(data && data.counts ? data.counts : {}),
        }),
        [data, rows],
    );
    const catalog = useMemo(() => (data ? data.tags || [] : []), [data]);
    const tagChoices = useMemo(() => pickableTags(catalog), [catalog]);
    const allColumns = useMemo(() => (data ? data.columns || [] : []), [data]);
    const columns = useMemo(
        () =>
            shown === COLUMNS.ALL ? allColumns : keyColumns(allColumns, rows),
        [shown, allColumns, rows],
    );
    const wording = useMemo(() => (data ? sectionWording(data) : null), [data]);

    const groups = useMemo(() => {
        if (!wording) return [];
        const gone = sections[SECTION.REMOVED];
        // Duplicates are shown as one list, so each group stays together
        // whatever section its rows are in.
        const kept =
            view === VIEW.SPLIT && !dupView
                ? [
                      {
                          key: SECTION.REMOVE,
                          tone: wording.tones.remove,
                          ...wording.remove,
                          // On a decided list, rows with a note are
                          // held with the rest of the pending rows.
                          rows: wording.review
                              ? sections[SECTION.REMOVE]
                              : [
                                    ...sections[SECTION.REMOVE],
                                    ...sections[SECTION.REVIEW].filter(isHeld),
                                ],
                      },
                      // A list that is already decided has nothing left
                      // to review: those rows went on with the rest.
                      ...(wording.review
                          ? [
                                {
                                    key: SECTION.REVIEW,
                                    tone: wording.tones.review,
                                    ...wording.review,
                                    rows: sections[SECTION.REVIEW],
                                },
                            ]
                          : []),
                      {
                          key: SECTION.APPROVE,
                          tone: wording.tones.approve,
                          ...wording.approve,
                          // A row with a note that went live before
                          // notes held rows back is live, not pending.
                          rows: wording.review
                              ? sections[SECTION.APPROVE]
                              : [
                                    ...sections[SECTION.REVIEW].filter(
                                        row => !isHeld(row),
                                    ),
                                    ...sections[SECTION.APPROVE],
                                ],
                      },
                  ]
                : [
                      {
                          key: 'all',
                          tone: 'plain',
                          title: '',
                          emptyText: dupView
                              ? 'No rows on this list look like duplicates.'
                              : 'This list has no rows.',
                          rows: sorted.filter(
                              row =>
                                  dupView ||
                                  (!isRemoved(row) &&
                                      row.section !== SECTION.UNREAD),
                          ),
                      },
                  ];
        // The duplicates view is one list holding every row in a group.
        if (dupView) return kept;
        const unread = sections[SECTION.UNREAD];
        if (unread.length) {
            kept.push({
                key: SECTION.UNREAD,
                tone: 'unread',
                title: 'Could not be read or not loaded',
                hint:
                    'Rows OS Hub could not read, and exact copies of an earlier row (the first copy is kept). They cannot be loaded or changed here.',
                rows: unread,
            });
        }
        if (!gone.length) return kept;
        return [
            ...kept,
            {
                key: SECTION.REMOVED,
                tone: 'gone',
                title: 'Removed by a moderator',
                hint:
                    'Taken out of the list by hand. Put one back if you change your mind.',
                rows: gone,
            },
        ];
    }, [wording, sections, sorted, view, dupView]);

    const applyResult = useCallback(
        result =>
            setData(current => {
                const merged = mergeRows(current.rows, result.rows);
                return {
                    ...current,
                    rows: merged,
                    counts: result.counts || countSections(merged),
                    log: result.log || current.log,
                };
            }),
        [],
    );

    // One request per change, in order: the server answers each with
    // the rows it touched.
    const changeTags = useCallback(
        changes => {
            const todo = changes.filter(
                change => change.itemIDs.length && change.tag,
            );
            if (!todo.length) return Promise.resolve();
            setBusy(true);
            setActionError('');
            return todo
                .reduce(
                    (chain, { itemIDs, tag, action, field, note }) =>
                        chain
                            .then(() =>
                                tagListRows(listID, {
                                    itemIDs,
                                    tag,
                                    action,
                                    field,
                                    note,
                                }),
                            )
                            .then(applyResult),
                    Promise.resolve(),
                )
                .then(() => setBusy(false))
                .catch(e => {
                    setActionError(
                        errorText(e, 'The tags could not be changed.'),
                    );
                    setBusy(false);
                });
        },
        [listID, applyResult],
    );

    const onToggleRow = useCallback(
        id =>
            setSelected(current =>
                toggleSelection(current, [id], !current.has(id)),
            ),
        [],
    );
    const onToggleAll = useCallback(
        (ids, on) => setSelected(current => toggleSelection(current, ids, on)),
        [],
    );
    const onSort = useCallback(
        key => setSort(current => nextSort(current, key)),
        [],
    );
    const onRemoveTag = useCallback(
        (row, tag) =>
            changeTags([
                { itemIDs: [row.id], tag: tag.code, action: 'remove' },
            ]),
        [changeTags],
    );
    const onAddNoteTag = useCallback(
        (row, note) =>
            changeTags([
                {
                    itemIDs: [row.id],
                    tag: note.code,
                    action: 'add',
                    field: note.field || '',
                },
            ]),
        [changeTags],
    );
    // With a column, the tag is pinned to that cell of the row.
    const onAddTag = useCallback(
        (row, field = '') => setPicker({ row, field }),
        [],
    );
    const onRemoveRow = useCallback(
        row =>
            changeTags([
                { itemIDs: [row.id], tag: REMOVED_TAG, action: 'add' },
            ]),
        [changeTags],
    );
    // Approving a row means deleting the critical tags that hold it
    // back; the row then moves to "To approve" (or, on a list already
    // approved automatically, goes onto OS Hub).
    // Approving a row: delete what holds it back, and if ListBot left
    // notes on it, record that a moderator has read them.
    const approveChanges = useCallback(
        list => [
            ...(list.some(isRemoved)
                ? [
                      {
                          itemIDs: list.filter(isRemoved).map(row => row.id),
                          tag: REMOVED_TAG,
                          action: 'remove',
                      },
                  ]
                : []),
            ...clearableCriticalTags(list).map(({ code, itemIDs }) => ({
                itemIDs,
                tag: code,
                action: 'remove',
            })),
            {
                itemIDs: list
                    .filter(
                        row =>
                            // Putting a hand-removed row back only
                            // undoes the removal.
                            !isRemoved(row) &&
                            !row.reviewed &&
                            ((row.notes || []).length > 0 ||
                                visibleTags(row).some(tag => !tag.is_critical)),
                    )
                    .map(row => row.id),
                tag: REVIEWED_TAG,
                action: 'add',
            },
        ],
        [],
    );
    const onApproveRow = useCallback(row => changeTags(approveChanges([row])), [
        changeTags,
        approveChanges,
    ]);
    const onPutBack = useCallback(
        row =>
            changeTags([
                { itemIDs: [row.id], tag: REMOVED_TAG, action: 'remove' },
            ]),
        [changeTags],
    );

    if (loading && !data) {
        return (
            <div style={page.container}>
                <h2 style={card.title}>{TITLE}</h2>
                <CircularProgress />
            </div>
        );
    }
    if (loadError && !data) {
        return (
            <div style={page.container}>
                <h2 style={{ ...card.title, marginBottom: '14px' }}>{TITLE}</h2>
                <ErrorCallout
                    action={
                        <Btn small onClick={load}>
                            Try again
                        </Btn>
                    }
                >
                    {loadError}
                </ErrorCallout>
            </div>
        );
    }

    const { list } = data;
    const canDecide = data.state === STATE.READY;
    const autoDecided = data.state === STATE.DECIDED && data.mode === 'auto';
    // An automatically approved list stays open to a moderator:
    // deleting a pending row's critical tags releases it, and tagging
    // a live row pulls it back to pending.
    const pendingOnly = autoDecided;
    const readOnly = !canDecide && !pendingOnly;
    const disabled = readOnly || busy;
    const selectedRows = rows.filter(
        row => selected.has(row.id) && !row.locked && !isRemoved(row),
    );
    const selectedIDs = selectedRows.map(row => row.id);
    const listRoute = facilityListItemsRoute.replace(':listID', list.id);
    const log = data.log || [];
    const sent = rows.filter(isSentToModerator).length;
    const takenOut =
        (counts.remove || 0) + (counts.removed || 0) + (counts.unread || 0);
    const recheck = data.recheck || {};
    const canRecheck =
        (canDecide || pendingOnly) &&
        recheck.status !== 'running' &&
        (recheck.left || 0) > 0;
    const untagged = sections[SECTION.REMOVED].filter(
        row => !visibleTags(row).some(tag => tag.is_critical),
    ).length;

    const afterSelection = work => work.then(() => setSelected(new Set()));
    const pickerTags = picker
        ? tagsForColumn(tagChoices, picker.field).map(tag => ({
              ...tag,
              applied: !!picker.row && rowHasTag(picker.row, tag.code),
          }))
        : [];

    return (
        <div style={page.container}>
            <p style={page.crumb}>
                <Link to={dashboardListModerationRoute} style={styles.link}>
                    Back to all lists
                </Link>
                {` / ${TITLE}`}
            </p>

            <div style={styles.headerCard}>
                <div style={card.headMain}>
                    <div>
                        <h1 style={card.title}>{list.name || list.id}</h1>
                        <div style={card.meta}>
                            {list.contributor_name && (
                                <span>
                                    Contributor{' '}
                                    <b style={card.metaValue}>
                                        {list.contributor_name}
                                    </b>
                                </span>
                            )}
                            <span>
                                List ID <b style={card.metaValue}>{list.id}</b>
                            </span>
                            {list.created_at && (
                                <span>
                                    Uploaded{' '}
                                    <b style={card.metaValue}>
                                        {formatWhen(list.created_at)}
                                    </b>
                                </span>
                            )}
                            <span>
                                Status{' '}
                                <b style={card.metaValue}>
                                    {statusText(data, counts)}
                                </b>
                            </span>
                        </div>
                    </div>
                    <div style={card.stats}>
                        {autoDecided ? (
                            <>
                                <Stat
                                    tone="live"
                                    label="Live now"
                                    value={counts.load}
                                />
                                <Stat
                                    tone="pending"
                                    label="Pending"
                                    value={counts.pending}
                                />
                            </>
                        ) : (
                            <>
                                <Stat
                                    tone="remove"
                                    label={wording.remove.title}
                                    value={counts.remove}
                                />
                                {wording.review && (
                                    <Stat
                                        tone="review"
                                        label={wording.review.title}
                                        value={counts.review || 0}
                                    />
                                )}
                                <Stat
                                    tone="approve"
                                    label={wording.approve.title}
                                    value={counts.approve}
                                />
                                {counts.unread > 0 && (
                                    <Stat
                                        tone="unread"
                                        label="Not loaded"
                                        value={counts.unread}
                                    />
                                )}
                                <Stat
                                    tone="gone"
                                    label="Removed"
                                    value={counts.removed}
                                />
                            </>
                        )}
                        {sent > 0 && (
                            <Stat
                                tone="pending"
                                label="Sent to a moderator"
                                value={sent}
                            />
                        )}
                        <Stat label="Rows" value={counts.total} />
                    </div>
                </div>
                <div style={card.toolbar}>
                    <span style={card.toolbarLabel}>View</span>
                    <Seg
                        label="Section layout"
                        value={view}
                        onChange={setView}
                        options={[
                            { value: VIEW.SPLIT, label: 'In sections' },
                            { value: VIEW.COMBINED, label: 'One list' },
                        ]}
                    />
                    <span style={{ ...card.toolbarLabel, marginLeft: '8px' }}>
                        Show
                    </span>
                    <Seg
                        label="Which columns"
                        value={shown}
                        onChange={setShown}
                        options={[
                            { value: COLUMNS.KEY, label: 'Key columns' },
                            {
                                value: COLUMNS.ALL,
                                label: 'All submitted columns',
                            },
                        ]}
                    />
                    <span style={{ ...card.toolbarLabel, marginLeft: '8px' }}>
                        Long cells
                    </span>
                    <Seg
                        label="Long cells"
                        value={wrap ? 'wrap' : 'cut'}
                        onChange={value => setWrap(value === 'wrap')}
                        options={[
                            { value: 'cut', label: 'Cut short' },
                            { value: 'wrap', label: 'Wrap' },
                        ]}
                    />
                    <label
                        htmlFor="list-moderation-tag-filter"
                        style={{ ...card.toolbarLabel, marginLeft: '8px' }}
                    >
                        Tag
                    </label>
                    <select
                        id="list-moderation-tag-filter"
                        value={tagFilter}
                        onChange={event => setTagFilter(event.target.value)}
                        style={styles.select}
                    >
                        <option value="">All rows</option>
                        {tagOptions.map(option => (
                            <option key={option.code} value={option.code}>
                                {option.code} ({option.count})
                            </option>
                        ))}
                    </select>
                    <Btn
                        small
                        kind={dupView ? 'primary' : undefined}
                        aria-pressed={dupView}
                        title="Show only rows that look like duplicates, each group together"
                        onClick={() => setDupView(on => !on)}
                    >
                        Duplicates ({new Set(Object.values(dupes)).size})
                    </Btn>
                    <span style={card.spacer} />
                    <Btn
                        small
                        disabled={busy}
                        onClick={() => setFeedback(true)}
                    >
                        Generate feedback email
                    </Btn>
                    {canRecheck && (
                        <Btn
                            kind="ghost"
                            small
                            disabled={busy}
                            onClick={() => setAskRecheck(true)}
                        >
                            Run ListBot again
                        </Btn>
                    )}
                    <Btn kind="ghost" small onClick={() => setShowLog(true)}>
                        Override log ({log.length})
                    </Btn>
                    <Btn kind="ghost" small onClick={() => setManaging(true)}>
                        Manage tags and email wording
                    </Btn>
                    <Btn kind="ghost" small to={listRoute}>
                        Open list page
                    </Btn>
                </div>
            </div>

            {list.replaces && (
                <Callout>
                    This list replaces an older one from the same contributor:{' '}
                    <Link
                        style={styles.link}
                        to={facilityListItemsRoute.replace(
                            ':listID',
                            list.replaces.id,
                        )}
                    >
                        {list.replaces.name || list.replaces.id}
                    </Link>
                    . Approving it takes the older list off OS Hub.
                </Callout>
            )}
            {data.state === STATE.REVIEW_OPEN && (
                <Callout tone="warning">
                    The contributor is still reviewing this list and can submit
                    changes until {formatWhen(data.review_until)}. Tags, Approve
                    and Reject are unavailable until then.
                </Callout>
            )}
            {data.state === STATE.DECIDED && (
                <Callout>{decidedText(data)}</Callout>
            )}
            {askRecheck && (
                <Callout tone="warning">
                    <b>Run ListBot again over this list?</b> It checks the{' '}
                    {plural(rows.length - takenOut, 'row')} still in the list,
                    as they are now, after the contributor’s changes. Nothing is
                    deleted: each ListBot tag is marked “still there” or “not
                    found again”, and anything new is tagged. This is a second
                    full run, so it costs about the same as the first.{' '}
                    {plural(recheck.left || 0, 'run')} left for this list.
                    <div
                        style={{
                            marginTop: '10px',
                            display: 'flex',
                            gap: '8px',
                        }}
                    >
                        <Btn small kind="primary" onClick={runRecheck}>
                            Run it
                        </Btn>
                        <Btn small onClick={() => setAskRecheck(false)}>
                            Cancel
                        </Btn>
                    </div>
                </Callout>
            )}
            {recheck.status === 'running' && (
                <Callout tone="warning">
                    ListBot is checking {plural(recheck.rows_checked, 'row')}{' '}
                    again. This page updates by itself when it finishes.
                </Callout>
            )}
            {recheck.status === 'failed' && (
                <ErrorCallout>
                    The last re-check did not finish: {recheck.error}
                </ErrorCallout>
            )}
            {recheck.status === 'complete' && (
                <Callout tone="success">
                    <b>ListBot checked this list again</b> (
                    {plural(recheck.rows_checked, 'row')},{' '}
                    {formatWhen(recheck.completed_at)}):{' '}
                    <b>{recheck.summary.remain || 0}</b> of its errors are still
                    there, <b>{recheck.summary.cleared || 0}</b> were not found
                    again, and <b>{recheck.summary.new || 0}</b> are new.
                    {recheck.rules_only &&
                        ' On this machine the re-check uses the built-in rules only.'}
                </Callout>
            )}
            {(data.feedback_emails || []).length > 0 && (
                <Callout icon="✉" tone="good">
                    Feedback email sent to <b>{data.feedback_emails[0].to}</b>{' '}
                    {formatWhen(data.feedback_emails[0].sent_at)}
                    {data.feedback_emails[0].sent_by &&
                        ` by ${data.feedback_emails[0].sent_by}`}
                    {data.feedback_emails.length > 1 &&
                        ` (${data.feedback_emails.length} sent in all)`}
                    .
                </Callout>
            )}
            {actionError && <ErrorCallout>{actionError}</ErrorCallout>}

            {canDecide && (
                <div style={{ ...card.base, ...card.actionBar }}>
                    <Btn
                        kind="primary"
                        disabled={disabled || (counts.review || 0) > 0}
                        title={
                            (counts.review || 0) > 0
                                ? 'Approve or remove every row in “To review” first'
                                : undefined
                        }
                        onClick={() => setDecision('approve')}
                    >
                        Approve list
                    </Btn>
                    <Btn
                        kind="danger"
                        disabled={disabled}
                        onClick={() => setDecision('reject')}
                    >
                        Reject list
                    </Btn>
                    <span style={card.note}>
                        {(counts.review || 0) > 0 && (
                            <b style={{ color: T.purpleDeep }}>
                                {plural(counts.review, 'row')} still to review:
                                the list cannot be approved until each is
                                approved or removed.{' '}
                            </b>
                        )}
                        To change one row, use <b>Approve</b> or <b>Remove</b>{' '}
                        at the end of its line; tick rows to change several at
                        once. Approve loads {plural(counts.load || 0, 'row')} to
                        OS Hub and takes out {takenOut}.
                        {untagged > 0 &&
                            ` ${plural(
                                untagged,
                                'row was',
                                'rows were',
                            )} removed by hand with no error tag, so the email can only say a moderator removed ${
                                untagged === 1 ? 'it' : 'them'
                            }. Put a row back and tag it if the contributor needs a reason.`}{' '}
                        You will see the email before anything is sent.
                    </span>
                </div>
            )}

            <div style={card.base}>
                <ModerationTable
                    groups={groups}
                    columns={columns}
                    catalog={catalog}
                    selected={selected}
                    sort={sort}
                    height={height}
                    disabled={disabled}
                    pendingOnly={pendingOnly}
                    canRemoveRows={canDecide || autoDecided}
                    tones={wording.tones}
                    label={list.name || TITLE}
                    wrap={wrap}
                    dupes={dupes}
                    onSort={onSort}
                    onToggleRow={onToggleRow}
                    onToggleAll={onToggleAll}
                    onRemoveTag={onRemoveTag}
                    onAddNoteTag={onAddNoteTag}
                    onAddTag={onAddTag}
                    onRemoveRow={onRemoveRow}
                    onApproveRow={onApproveRow}
                    onPutBack={onPutBack}
                />
                {selectedIDs.length > 0 &&
                    !readOnly &&
                    createPortal(
                        <div style={styles.selectionBar}>
                            <span style={styles.selectionCount}>
                                {plural(selectedIDs.length, 'row')} ticked
                            </span>
                            <Btn
                                kind="onDark"
                                small
                                disabled={busy}
                                onClick={() => setPicker({ row: null })}
                            >
                                Add a tag to all of them
                            </Btn>
                            <Btn
                                kind="onDark"
                                small
                                disabled={busy}
                                onClick={() =>
                                    afterSelection(
                                        changeTags(
                                            approveChanges(selectedRows),
                                        ),
                                    )
                                }
                            >
                                Approve the rows
                            </Btn>
                            {selectedRows.length > 1 && (
                                <Btn
                                    kind="onDark"
                                    small
                                    disabled={busy}
                                    title="Keeps the first ticked row and tags the others as duplicates of it"
                                    onClick={() => {
                                        const ordered = [...selectedRows].sort(
                                            (a, b) => a.row - b.row,
                                        );
                                        const [keep, ...copies] = ordered;
                                        afterSelection(
                                            changeTags([
                                                {
                                                    itemIDs: copies
                                                        .filter(
                                                            row =>
                                                                !rowHasTag(
                                                                    row,
                                                                    DUPLICATE_TAG,
                                                                ),
                                                        )
                                                        .map(row => row.id),
                                                    tag: DUPLICATE_TAG,
                                                    action: 'add',
                                                    field: 'name',
                                                    note: duplicateNote(
                                                        keep.row,
                                                    ),
                                                },
                                            ]),
                                        );
                                    }}
                                >
                                    Pair as duplicates (keep row{' '}
                                    {Math.min(
                                        ...selectedRows.map(row => row.row),
                                    )}
                                    )
                                </Btn>
                            )}
                            {canDecide && (
                                <Btn
                                    kind="onDark"
                                    small
                                    disabled={busy}
                                    onClick={() =>
                                        afterSelection(
                                            changeTags([
                                                {
                                                    itemIDs: selectedIDs,
                                                    tag: REMOVED_TAG,
                                                    action: 'add',
                                                },
                                            ]),
                                        )
                                    }
                                >
                                    Remove the rows
                                </Btn>
                            )}
                            <span style={card.spacer} />
                            <Btn
                                kind="onDark"
                                small
                                onClick={() => setSelected(new Set())}
                            >
                                Untick
                            </Btn>
                        </div>,
                        document.body,
                    )}
            </div>

            {picker && (
                <TagPickerDialog
                    title={
                        picker.row
                            ? `Add a tag to row ${picker.row.row}${
                                  picker.field
                                      ? `, ${picker.field.replace(/_/g, ' ')}`
                                      : ''
                              }`
                            : `Add a tag to ${plural(
                                  selectedIDs.length,
                                  'row',
                              )}`
                    }
                    tags={pickerTags}
                    onClose={() => setPicker(null)}
                    onPick={code => {
                        const { row, field } = picker;
                        setPicker(null);
                        const work = changeTags([
                            {
                                itemIDs: row ? [row.id] : selectedIDs,
                                tag: code,
                                action: 'add',
                                field: field || '',
                            },
                        ]);
                        if (!row) afterSelection(work);
                    }}
                />
            )}
            {showLog && (
                <OverrideLogDialog
                    log={log}
                    onClose={() => setShowLog(false)}
                />
            )}
            {feedback && (
                <FeedbackEmailDialog
                    listID={listID}
                    onClose={() => setFeedback(false)}
                    onSent={result => {
                        setFeedback(false);
                        setData(result);
                    }}
                />
            )}
            {decision && (
                <DecisionDialog
                    listID={listID}
                    decision={decision}
                    counts={counts}
                    onClose={() => setDecision(null)}
                    onDecided={result => {
                        setDecision(null);
                        setSelected(new Set());
                        setData(result);
                    }}
                />
            )}
            {managing && (
                <ManageTagsDialog
                    onClose={changed => {
                        setManaging(false);
                        if (changed) load();
                    }}
                />
            )}
        </div>
    );
};

GuidedModeration.propTypes = {
    listID: string.isRequired,
};

const GuidedModerationPage = ({
    match: {
        params: { listID },
    },
    fetchingSession,
    userHasSignedIn,
    userIsModerator,
}) => {
    if (fetchingSession) {
        return (
            <div style={page.container}>
                <CircularProgress />
            </div>
        );
    }
    if (!userHasSignedIn) {
        return (
            <RequireAuthNotice
                title={TITLE}
                text="Sign in to moderate contributor lists"
            />
        );
    }
    if (!userIsModerator) {
        return <RouteNotFound />;
    }
    return (
        <AppOverflow>
            <FeatureFlag
                flag={ENABLE_GUIDED_MODERATION}
                alternative={<RouteNotFound />}
            >
                <GuidedModeration listID={listID} />
            </FeatureFlag>
        </AppOverflow>
    );
};

GuidedModerationPage.propTypes = {
    match: shape({ params: shape({ listID: string.isRequired }).isRequired })
        .isRequired,
    fetchingSession: bool.isRequired,
    userHasSignedIn: bool.isRequired,
    userIsModerator: bool.isRequired,
};

const mapStateToProps = ({
    auth: {
        user: { user },
        session: { fetching },
    },
}) => ({
    fetchingSession: fetching,
    userHasSignedIn: !user.isAnon,
    userIsModerator: checkWhetherUserHasDashboardAccess(user),
});

export default connect(mapStateToProps)(GuidedModerationPage);
