import React, { useCallback, useEffect, useState } from 'react';
import { arrayOf, func, object, string } from 'prop-types';
import { Link, useHistory } from 'react-router-dom';
import CircularProgress from '@material-ui/core/CircularProgress';

import ManageTagsDialog from './ManageTagsDialog';

import {
    LIST_STAGE,
    PENDING_STATE,
    QUEUE_SCOPE,
    errorText,
    fetchListModerationLists,
    fetchListModerationQueue,
    filterListsByStage,
    fetchListModerationReport,
    formatWhen,
    isSentToModerator,
    keepRowPending,
    listStage,
    listStageText,
    makeGuidedModerationRoute,
    pendingStage,
    sumLists,
    tagListRows,
    visibleTags,
} from '../../util/listModeration';
import { T, card, page, table } from './styles';
import {
    fieldStyles,
    Btn,
    Callout,
    Chip,
    ErrorCallout,
    Seg,
    Stat,
    TagChip,
} from './ui';

const styles = Object.freeze({
    root: Object.freeze({
        width: '100%',
        color: T.ink,
        fontSize: '17px',
        lineHeight: 1.45,
    }),
    topRow: Object.freeze({
        display: 'flex',
        flexWrap: 'wrap',
        alignItems: 'center',
        gap: '10px',
        marginBottom: '14px',
    }),
    surface: Object.freeze({ ...card.base, marginBottom: '24px' }),
    tiles: Object.freeze({
        display: 'flex',
        flexWrap: 'wrap',
        gap: '10px',
        marginBottom: '8px',
    }),
    link: Object.freeze({ color: T.purpleDeep, fontWeight: 900 }),
    stripe: Object.freeze({ borderLeft: `4px solid ${T.pending}` }),
    actions: Object.freeze({ display: 'flex', flexWrap: 'wrap', gap: '6px' }),
});

const Queue = ({ rows, emptyText, onChanged, onError }) => {
    const [busy, setBusy] = useState(null);
    const act = (row, request) => {
        setBusy(row.id);
        onError('');
        request()
            .then(() => {
                setBusy(null);
                onChanged();
            })
            .catch(e => {
                setBusy(null);
                onError(errorText(e, 'The row could not be updated.'));
            });
    };
    // Deleting every critical tag the moderator may delete is what
    // puts the row on OS Hub, so "Delete the tag" does them in turn.
    const deleteTags = row =>
        visibleTags(row)
            .filter(tag => tag.is_critical && !tag.locked)
            .reduce(
                (chain, tag) =>
                    chain.then(() =>
                        tagListRows(row.list_id, {
                            itemIDs: [row.id],
                            tag: tag.code,
                            action: 'remove',
                        }),
                    ),
                Promise.resolve(),
            );
    return (
        <div style={styles.surface}>
            <div style={table.scroll}>
                <table style={table.table}>
                    <thead>
                        <tr>
                            <th style={table.th}>Row</th>
                            <th style={table.th}>Name</th>
                            <th style={table.th}>Address</th>
                            <th style={table.th}>Country</th>
                            <th style={table.th}>Why it is waiting</th>
                            <th style={table.th}>Your call</th>
                        </tr>
                    </thead>
                    <tbody>
                        {!rows.length && (
                            <tr>
                                <td
                                    colSpan={6}
                                    style={{ ...table.td, ...table.empty }}
                                >
                                    {emptyText}
                                </td>
                            </tr>
                        )}
                        {rows.map(row => {
                            const values = row.values || {};
                            const kept =
                                pendingStage(row.pending) ===
                                PENDING_STATE.REVIEWED;
                            const sent = isSentToModerator(row);
                            return (
                                <tr key={row.id}>
                                    <td
                                        style={{
                                            ...table.td,
                                            ...table.rowNumber,
                                            ...styles.stripe,
                                        }}
                                    >
                                        {row.row}
                                    </td>
                                    <td style={{ ...table.td, ...table.name }}>
                                        {values.name}
                                        <span style={table.cellNote}>
                                            <Link
                                                style={styles.link}
                                                to={makeGuidedModerationRoute(
                                                    row.list_id,
                                                )}
                                            >
                                                {row.list_name || row.list_id}
                                            </Link>
                                            {row.contributor_name
                                                ? ` · ${row.contributor_name}`
                                                : ''}
                                        </span>
                                    </td>
                                    <td
                                        style={{
                                            ...table.td,
                                            ...table.address,
                                        }}
                                    >
                                        {values.address}
                                    </td>
                                    <td style={table.td}>{values.country}</td>
                                    <td
                                        style={{
                                            ...table.td,
                                            minWidth: '250px',
                                        }}
                                    >
                                        {visibleTags(row).map(tag => (
                                            <span
                                                key={tag.id || tag.code}
                                                style={{ marginRight: '5px' }}
                                            >
                                                <TagChip tag={tag} />
                                            </span>
                                        ))}
                                        <span style={table.cellNote}>
                                            {sent
                                                ? `Contributor says this row is correct as submitted${
                                                      row.pending.asked_at
                                                          ? ` (sent ${formatWhen(
                                                                row.pending
                                                                    .asked_at,
                                                            )})`
                                                          : ''
                                                  }${
                                                      row.pending.ask_note
                                                          ? `: “${row.pending.ask_note}”`
                                                          : '.'
                                                  }`
                                                : 'Waiting for the contributor to fix it. Not sent to a moderator.'}
                                        </span>
                                    </td>
                                    <td
                                        style={{
                                            ...table.td,
                                            minWidth: '230px',
                                        }}
                                    >
                                        {kept ? (
                                            <Chip tone="critical">
                                                moderator kept the tag
                                            </Chip>
                                        ) : (
                                            <>
                                                <div style={styles.actions}>
                                                    <Btn
                                                        kind="primary"
                                                        small
                                                        disabled={
                                                            busy === row.id
                                                        }
                                                        aria-label={`Delete the tag on row ${row.row}`}
                                                        onClick={() =>
                                                            act(row, () =>
                                                                deleteTags(row),
                                                            )
                                                        }
                                                    >
                                                        Delete the tag
                                                    </Btn>
                                                    {sent && (
                                                        <Btn
                                                            kind="danger"
                                                            small
                                                            disabled={
                                                                busy === row.id
                                                            }
                                                            aria-label={`Keep the tag on row ${row.row}`}
                                                            onClick={() =>
                                                                act(row, () =>
                                                                    keepRowPending(
                                                                        row.list_id,
                                                                        row.id,
                                                                    ),
                                                                )
                                                            }
                                                        >
                                                            Keep it
                                                        </Btn>
                                                    )}
                                                </div>
                                                <span style={table.cellNote}>
                                                    Deleting approves the row
                                                    straight away.
                                                </span>
                                            </>
                                        )}
                                    </td>
                                </tr>
                            );
                        })}
                    </tbody>
                </table>
            </div>
        </div>
    );
};

Queue.propTypes = {
    rows: arrayOf(object).isRequired,
    emptyText: string.isRequired,
    onChanged: func.isRequired,
    onError: func.isRequired,
};

const MODE_TEXT = Object.freeze({
    guided: 'Moderator',
    auto: 'Automatic',
});

const numeric = Object.freeze({ ...table.td, ...table.numeric });
const numericHead = Object.freeze({ ...table.th, textAlign: 'right' });

const Report = ({ report }) => {
    const totals = report.totals || {};
    const lists = report.lists || [];
    const tags = report.tags || [];
    return (
        <>
            <div style={styles.tiles}>
                <Stat
                    label="Lists decided by a moderator"
                    value={totals.lists_guided}
                />
                <Stat
                    label="Lists approved automatically"
                    value={totals.lists_auto}
                />
                <Stat
                    tone="live"
                    label="Rows on OS Hub"
                    value={totals.rows_live}
                />
                <Stat
                    tone="pending"
                    label="Rows pending"
                    value={totals.rows_pending}
                />
                <Stat
                    label="Rows sent to a moderator"
                    value={totals.rows_asked}
                />
                <Stat label="Moderator overrides" value={totals.overrides} />
            </div>

            <h3 style={page.sectionTitle}>Lists</h3>
            <div style={styles.surface}>
                <div style={table.scroll}>
                    <table style={table.table}>
                        <thead>
                            <tr>
                                <th style={table.th}>List</th>
                                <th style={table.th}>Contributor</th>
                                <th style={table.th}>Decided by</th>
                                <th style={table.th}>Decision</th>
                                <th style={table.th}>When</th>
                                <th style={numericHead}>Approved</th>
                                <th style={numericHead}>Removed</th>
                                <th style={numericHead}>Pending</th>
                                <th style={numericHead}>Sent</th>
                                <th style={numericHead}>Overrides</th>
                            </tr>
                        </thead>
                        <tbody>
                            {!lists.length && (
                                <tr>
                                    <td
                                        colSpan={10}
                                        style={{ ...table.td, ...table.empty }}
                                    >
                                        No list has been through guided
                                        moderation or automatic approval yet.
                                    </td>
                                </tr>
                            )}
                            {lists.map(list => (
                                <tr key={list.id}>
                                    <td style={table.td}>
                                        <Link
                                            style={styles.link}
                                            to={makeGuidedModerationRoute(
                                                list.id,
                                            )}
                                        >
                                            {list.name || list.id}
                                        </Link>
                                    </td>
                                    <td style={table.td}>
                                        {list.contributor_name}
                                    </td>
                                    <td style={table.td}>
                                        {MODE_TEXT[list.mode] || list.mode}
                                    </td>
                                    <td style={table.td}>{list.decision}</td>
                                    <td style={table.td}>
                                        {formatWhen(list.decided_at)}
                                    </td>
                                    <td style={numeric}>
                                        {list.rows_approved}
                                    </td>
                                    <td style={numeric}>{list.rows_removed}</td>
                                    <td style={numeric}>{list.rows_pending}</td>
                                    <td style={numeric}>{list.rows_asked}</td>
                                    <td style={numeric}>{list.overrides}</td>
                                </tr>
                            ))}
                        </tbody>
                    </table>
                </div>
            </div>

            <h3 style={page.sectionTitle}>
                Error tags: how often moderators overrule the checks
            </h3>
            <div style={styles.surface}>
                <div style={table.scroll}>
                    <table style={table.table}>
                        <thead>
                            <tr>
                                <th style={table.th}>Tag</th>
                                <th style={numericHead}>Added by the checks</th>
                                <th style={numericHead}>
                                    Deleted by a moderator
                                </th>
                                <th style={numericHead}>
                                    Added by a moderator
                                </th>
                            </tr>
                        </thead>
                        <tbody>
                            {!tags.length && (
                                <tr>
                                    <td
                                        colSpan={4}
                                        style={{ ...table.td, ...table.empty }}
                                    >
                                        No tags have been recorded yet.
                                    </td>
                                </tr>
                            )}
                            {tags.map(tag => (
                                <tr key={tag.code}>
                                    <td style={table.td}>
                                        <b>{tag.code}</b>
                                        <span style={table.cellNote}>
                                            {tag.label}
                                        </span>
                                    </td>
                                    <td style={numeric}>{tag.auto_flagged}</td>
                                    <td style={numeric}>
                                        {tag.deleted_by_moderator}
                                    </td>
                                    <td style={numeric}>
                                        {tag.added_by_moderator}
                                    </td>
                                </tr>
                            ))}
                        </tbody>
                    </table>
                </div>
            </div>
        </>
    );
};

Report.propTypes = {
    report: object.isRequired, // eslint-disable-line react/forbid-prop-types
};

const STAGE_TONE = Object.freeze({
    [LIST_STAGE.AWAITING]: 'pending',
    [LIST_STAGE.REVIEWING]: 'suggestion',
    [LIST_STAGE.APPROVED]: 'clean',
    [LIST_STAGE.REJECTED]: 'critical',
});

const STAGE_OPTIONS = Object.freeze([
    { value: '', label: 'All' },
    { value: LIST_STAGE.AWAITING, label: 'Awaiting moderation' },
    { value: LIST_STAGE.REVIEWING, label: 'Contributor still reviewing' },
    { value: LIST_STAGE.APPROVED, label: 'Approved' },
    { value: LIST_STAGE.REJECTED, label: 'Rejected' },
]);

const SEARCH_DELAY = 300;

// Every list, newest first: the way in to any one of them.
const Lists = ({ onError }) => {
    const history = useHistory();
    const [search, setSearch] = useState('');
    const [stage, setStage] = useState('');
    const [data, setData] = useState(null);

    useEffect(() => {
        let live = true;
        const timer = setTimeout(
            () =>
                fetchListModerationLists(search.trim())
                    .then(result => {
                        if (live) setData(result);
                    })
                    .catch(e => {
                        if (live) {
                            onError(
                                errorText(e, 'The lists could not be loaded.'),
                            );
                        }
                    }),
            search ? SEARCH_DELAY : 0,
        );
        return () => {
            live = false;
            clearTimeout(timer);
        };
    }, [search, onError]);

    if (!data) return <CircularProgress />;

    const all = data.lists || [];
    const lists = filterListsByStage(all, stage);
    const sums = sumLists(all);

    return (
        <>
            <div style={styles.tiles}>
                <Stat
                    tone="pending"
                    label="Awaiting moderation"
                    value={sums.awaiting}
                />
                <Stat label="Rows pending" value={sums.pending} />
                <Stat
                    tone={sums.sent ? 'remove' : 'plain'}
                    label="Rows sent to a moderator"
                    value={sums.sent}
                />
            </div>
            <div style={styles.topRow}>
                <input
                    type="search"
                    aria-label="Search lists"
                    placeholder="Search by list name, contributor or list ID"
                    value={search}
                    style={{ ...fieldStyles.input, maxWidth: '380px' }}
                    onChange={e => setSearch(e.target.value)}
                />
                <Seg
                    label="List status"
                    value={stage}
                    onChange={setStage}
                    options={STAGE_OPTIONS}
                />
            </div>
            <div style={styles.surface}>
                <div style={table.scroll}>
                    <table style={table.table}>
                        <thead>
                            <tr>
                                <th style={table.th}>List</th>
                                <th style={table.th}>Contributor</th>
                                <th style={table.th}>Uploaded</th>
                                <th style={table.th}>Status</th>
                                <th style={numericHead}>Rows</th>
                                <th style={numericHead}>Flagged</th>
                                <th style={numericHead}>Pending</th>
                                <th style={numericHead}>Sent to a moderator</th>
                            </tr>
                        </thead>
                        <tbody>
                            {!lists.length && (
                                <tr>
                                    <td
                                        colSpan={8}
                                        style={{ ...table.td, ...table.empty }}
                                    >
                                        No lists match.
                                    </td>
                                </tr>
                            )}
                            {lists.map(list => {
                                const route = makeGuidedModerationRoute(
                                    list.id,
                                );
                                return (
                                    <tr
                                        key={list.id}
                                        data-testid={`list-${list.id}`}
                                        style={{ cursor: 'pointer' }}
                                        onClick={() => history.push(route)}
                                    >
                                        <td
                                            style={{
                                                ...table.td,
                                                ...table.name,
                                            }}
                                        >
                                            <Link
                                                style={styles.link}
                                                to={route}
                                                onClick={e =>
                                                    e.stopPropagation()
                                                }
                                            >
                                                {list.name || list.id}
                                            </Link>
                                            <span style={table.cellNote}>
                                                List ID {list.id}
                                            </span>
                                        </td>
                                        <td style={table.td}>
                                            {list.contributor_name}
                                        </td>
                                        <td style={table.td}>
                                            {formatWhen(list.created_at)}
                                        </td>
                                        <td style={table.td}>
                                            <Chip
                                                tone={
                                                    STAGE_TONE[
                                                        listStage(list)
                                                    ] || 'suggestion'
                                                }
                                            >
                                                {listStageText(list)}
                                            </Chip>
                                        </td>
                                        <td style={numeric}>{list.rows}</td>
                                        <td style={numeric}>{list.tagged}</td>
                                        <td style={numeric}>{list.pending}</td>
                                        <td
                                            style={{
                                                ...numeric,
                                                ...(list.sent > 0
                                                    ? {
                                                          background:
                                                              T.pendingBg,
                                                          color: T.pending,
                                                          fontWeight: 900,
                                                      }
                                                    : {}),
                                            }}
                                        >
                                            {list.sent}
                                        </td>
                                    </tr>
                                );
                            })}
                        </tbody>
                    </table>
                </div>
            </div>
            {data.total > data.limit && (
                <p style={card.note}>
                    Showing the newest {data.limit} of {data.total}. Search to
                    find an older list.
                </p>
            )}
        </>
    );
};

Lists.propTypes = { onError: func.isRequired };

const VIEWS = Object.freeze({ LISTS: 'lists', ROWS: 'rows', REPORT: 'report' });

/*
 * The staff side of list automation: every list (the way in to guided
 * moderation), the pending rows of all lists pulled together, and the
 * monitoring report (what was decided by whom, what is pending, and
 * how often moderators overrule each tag).
 */
const DashboardListModeration = () => {
    const [view, setView] = useState(VIEWS.LISTS);
    const [scope, setScope] = useState(QUEUE_SCOPE.SENT);
    const [queue, setQueue] = useState(null);
    const [sentTotal, setSentTotal] = useState(null);
    const [report, setReport] = useState(null);
    const [error, setError] = useState('');
    const [managing, setManaging] = useState(false);

    const loadQueue = useCallback(
        () =>
            fetchListModerationQueue(scope)
                .then(data => {
                    const rows = data.rows || [];
                    setQueue(rows);
                    setSentTotal(rows.filter(isSentToModerator).length);
                })
                .catch(e =>
                    setError(errorText(e, 'The rows could not be loaded.')),
                ),
        [scope],
    );
    const loadReport = useCallback(
        () =>
            fetchListModerationReport()
                .then(setReport)
                .catch(e =>
                    setError(errorText(e, 'The report could not be loaded.')),
                ),
        [],
    );

    useEffect(() => {
        setQueue(null);
        loadQueue();
    }, [loadQueue]);
    useEffect(() => {
        loadReport();
    }, [loadReport]);

    const rowsLabel = sentTotal
        ? `Rows across lists (${sentTotal})`
        : 'Rows across lists';

    let content = <CircularProgress />;
    if (view === VIEWS.LISTS) {
        content = <Lists onError={setError} />;
    } else if (view === VIEWS.ROWS) {
        content = (
            <>
                <div style={styles.topRow}>
                    <Seg
                        label="Which rows"
                        value={scope}
                        onChange={setScope}
                        options={[
                            {
                                value: QUEUE_SCOPE.SENT,
                                label: 'Sent to a moderator',
                            },
                            {
                                value: QUEUE_SCOPE.PENDING,
                                label: 'All pending rows',
                            },
                        ]}
                    />
                </div>
                {scope === QUEUE_SCOPE.SENT ? (
                    <Callout tone="warning" icon="⚑">
                        <b>These are the rows a contributor sent you.</b> Delete
                        the tag to approve the row, or keep it and the row stays
                        pending.
                    </Callout>
                ) : (
                    <Callout icon="⚑">
                        <b>Every pending row, from every list.</b> Rows sent to
                        a moderator come first. The rest are waiting for their
                        contributor; you can still delete the tag.
                    </Callout>
                )}
                {queue ? (
                    <Queue
                        rows={queue}
                        emptyText={
                            scope === QUEUE_SCOPE.SENT
                                ? 'Your queue is empty: rows only arrive when a contributor disagrees with a flag.'
                                : 'No rows are pending on any list.'
                        }
                        onError={setError}
                        onChanged={() => {
                            loadQueue();
                            loadReport();
                        }}
                    />
                ) : (
                    <CircularProgress />
                )}
            </>
        );
    } else if (report) {
        content = <Report report={report} />;
    }

    return (
        <div style={styles.root}>
            <div style={styles.topRow}>
                <Seg
                    label="List moderation views"
                    value={view}
                    onChange={setView}
                    options={[
                        { value: VIEWS.LISTS, label: 'Lists' },
                        { value: VIEWS.ROWS, label: rowsLabel },
                        { value: VIEWS.REPORT, label: 'Monitoring report' },
                    ]}
                />
                <span style={card.spacer} />
                <Btn kind="ghost" small onClick={() => setManaging(true)}>
                    Manage tags and email wording
                </Btn>
            </div>
            {error && <ErrorCallout>{error}</ErrorCallout>}
            {content}
            {managing && (
                <ManageTagsDialog onClose={() => setManaging(false)} />
            )}
        </div>
    );
};

export default DashboardListModeration;
