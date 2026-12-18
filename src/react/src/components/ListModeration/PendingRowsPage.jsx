import React, { useCallback, useEffect, useState } from 'react';
import { arrayOf, bool, func, object, shape, string } from 'prop-types';
import { connect } from 'react-redux';
import { Link } from 'react-router-dom';
import CircularProgress from '@material-ui/core/CircularProgress';

import AppOverflow from '../AppOverflow';
import FeatureFlag from '../FeatureFlag';
import RequireAuthNotice from '../RequireAuthNotice';
import RouteNotFound from '../RouteNotFound';

import {
    ENABLE_LIST_AUTO_APPROVAL,
    facilityListItemsRoute,
} from '../../util/constants';
import {
    PENDING_STATE,
    askModeratorAboutRow,
    columnLabel,
    errorText,
    fetchPendingRows,
    fixPendingRow,
    formatWhen,
    pendingStage,
    plural,
} from '../../util/listModeration';
import { T, card, page, table } from './styles';
import {
    BandRow,
    Btn,
    Callout,
    Chip,
    ErrorCallout,
    Field,
    Modal,
    Stat,
    TagChip,
} from './ui';

const TITLE = 'Pending rows';
const COLUMN_COUNT = 6;

const WIDE_FIELDS = ['name', 'address'];
const LONG_VALUE = 40;
const CHARS_PER_LINE = 80;
const MAX_FIELD_ROWS = 10;

const isWideField = (column, original) =>
    WIDE_FIELDS.includes(column) ||
    String(original[column] || '').length > LONG_VALUE;

const fieldRows = value =>
    Math.min(
        MAX_FIELD_ROWS,
        Math.max(
            2,
            String(value)
                .split('\n')
                .reduce(
                    (lines, line) =>
                        lines +
                        Math.max(1, Math.ceil(line.length / CHARS_PER_LINE)),
                    0,
                ),
        ),
    );

const styles = Object.freeze({
    headerCard: Object.freeze({ ...card.base, marginBottom: '16px' }),
    link: Object.freeze({ color: T.purpleDeep }),
    grid: Object.freeze({
        display: 'grid',
        gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))',
        gap: '0 16px',
    }),
    wide: Object.freeze({ gridColumn: '1 / -1' }),
    actions: Object.freeze({
        display: 'flex',
        flexWrap: 'wrap',
        gap: '6px',
    }),
    stripe: Object.freeze({ borderLeft: `4px solid ${T.pending}` }),
});

// Fixing one pending row: every submitted field, then the checks run
// again and a clean row goes onto OS Hub.
const FixRowDialog = ({
    listID,
    row,
    columns,
    onClose,
    onReleased,
    onSent,
    onUpdated,
}) => {
    const [values, setValues] = useState(() => ({ ...(row.values || {}) }));
    const [errors, setErrors] = useState([]);
    const [busy, setBusy] = useState(false);

    const save = () => {
        setBusy(true);
        setErrors([]);
        fixPendingRow(listID, row.id, values)
            .then(result => {
                setBusy(false);
                if (result.sent) {
                    onSent(result.row || row);
                    return;
                }
                if (result.released) {
                    onReleased(row);
                    return;
                }
                setErrors(
                    result.errors && result.errors.length
                        ? result.errors
                        : ['This row still has an error to fix.'],
                );
                if (result.row) onUpdated(result.row);
            })
            .catch(e => {
                setBusy(false);
                setErrors([errorText(e, 'The row could not be saved.')]);
            });
    };

    return (
        <Modal
            title={`Fix row ${row.row}`}
            locked={busy}
            onClose={onClose}
            footer={
                <>
                    <Btn onClick={onClose} disabled={busy}>
                        Back
                    </Btn>
                    <span style={card.spacer} />
                    <Btn kind="primary" onClick={save} disabled={busy}>
                        Save and send to a moderator
                    </Btn>
                </>
            }
        >
            {(row.tags || []).map(tag => (
                <Callout key={tag.code} tone="warning">
                    <TagChip tag={tag} plain />
                    {tag.email_text && (
                        <span style={table.cellNote}>{tag.email_text}</span>
                    )}
                </Callout>
            ))}
            {errors.length > 0 && (
                <ErrorCallout>
                    {errors.map(error => (
                        <div key={error}>{error}</div>
                    ))}
                </ErrorCallout>
            )}
            <div style={styles.grid}>
                {columns.map(column => {
                    const value = values[column] || '';
                    // Names, addresses and anything long get the full
                    // width and as many lines as the text needs, so the
                    // whole value can be read while it is edited.
                    const wide = isWideField(column, row.values || {});
                    return (
                        <div key={column} style={wide ? styles.wide : null}>
                            <Field
                                id={`pending-${row.id}-${column}`}
                                label={columnLabel(column)}
                                value={value}
                                rows={wide ? fieldRows(value) : 0}
                                disabled={busy}
                                onChange={changed =>
                                    setValues(current => ({
                                        ...current,
                                        [column]: changed,
                                    }))
                                }
                            />
                        </div>
                    );
                })}
            </div>
        </Modal>
    );
};

FixRowDialog.propTypes = {
    listID: string.isRequired,
    row: object.isRequired, // eslint-disable-line react/forbid-prop-types
    columns: arrayOf(string).isRequired,
    onClose: func.isRequired,
    onReleased: func.isRequired,
    onSent: func.isRequired,
    onUpdated: func.isRequired,
};

const AskDialog = ({ listID, row, onClose, onUpdated }) => {
    const [note, setNote] = useState('');
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState('');

    const ask = () => {
        setBusy(true);
        setError('');
        askModeratorAboutRow(listID, row.id, note)
            .then(result => {
                setBusy(false);
                onUpdated(result.row || null);
            })
            .catch(e => {
                setBusy(false);
                setError(
                    errorText(e, 'The row could not be sent to a moderator.'),
                );
            });
    };

    return (
        <Modal
            title={`Ask a moderator about row ${row.row}`}
            narrow
            locked={busy}
            onClose={onClose}
            footer={
                <>
                    <Btn onClick={onClose} disabled={busy}>
                        Back
                    </Btn>
                    <span style={card.spacer} />
                    <Btn kind="primary" onClick={ask} disabled={busy}>
                        Send to a moderator
                    </Btn>
                </>
            }
        >
            <p style={{ margin: 0, color: T.ink2 }}>
                Use this if you think the row is correct as submitted. A
                moderator deletes the tag, which puts the row on OS Hub, or
                keeps it.
            </p>
            {error && <ErrorCallout>{error}</ErrorCallout>}
            <Field
                id={`pending-${row.id}-note`}
                label="Note for the moderator (optional)"
                value={note}
                rows={3}
                disabled={busy}
                onChange={setNote}
            />
        </Modal>
    );
};

AskDialog.propTypes = {
    listID: string.isRequired,
    row: object.isRequired, // eslint-disable-line react/forbid-prop-types
    onClose: func.isRequired,
    onUpdated: func.isRequired,
};

// A row the contributor can no longer act on here: what it is and why
// it is not on OS Hub.
const ClosedRow = ({ row, outcome }) => {
    const values = row.values || {};
    return (
        <tr data-testid={`closed-row-${row.id}`}>
            <td style={{ ...table.td, ...table.rowNumber }}>{row.row}</td>
            <td style={{ ...table.td, ...table.name }}>{values.name}</td>
            <td style={{ ...table.td, ...table.address }}>{values.address}</td>
            <td style={table.td}>{values.country}</td>
            <td style={{ ...table.td, minWidth: '250px' }}>
                {(row.tags || []).map(tag => (
                    <div key={tag.code} style={{ marginBottom: '4px' }}>
                        <TagChip tag={tag} plain />
                        {tag.email_text && (
                            <span style={table.cellNote}>{tag.email_text}</span>
                        )}
                    </div>
                ))}
            </td>
            <td style={{ ...table.td, minWidth: '230px' }}>
                <span style={table.cellNote}>{outcome}</span>
            </td>
        </tr>
    );
};

ClosedRow.propTypes = {
    row: object.isRequired, // eslint-disable-line react/forbid-prop-types
    outcome: string.isRequired,
};

const PendingRow = ({ row, onFix, onAsk }) => {
    const values = row.values || {};
    const stage = pendingStage(row.pending);
    return (
        <tr data-testid={`pending-row-${row.id}`}>
            <td style={{ ...table.td, ...table.rowNumber, ...styles.stripe }}>
                {row.row}
            </td>
            <td style={{ ...table.td, ...table.name }}>{values.name}</td>
            <td style={{ ...table.td, ...table.address }}>{values.address}</td>
            <td style={table.td}>{values.country}</td>
            <td style={{ ...table.td, minWidth: '250px' }}>
                {(row.tags || []).map(tag => (
                    <div key={tag.code} style={{ marginBottom: '4px' }}>
                        <TagChip tag={tag} plain />
                        {tag.email_text && (
                            <span style={table.cellNote}>{tag.email_text}</span>
                        )}
                    </div>
                ))}
            </td>
            <td style={{ ...table.td, minWidth: '230px' }}>
                {stage === PENDING_STATE.ASKED && (
                    <>
                        <Chip>with a moderator</Chip>
                        <span style={table.cellNote}>
                            Sent
                            {row.pending.asked_at
                                ? ` ${formatWhen(row.pending.asked_at)}`
                                : ''}
                            . You can still fix the row yourself.
                        </span>
                    </>
                )}
                {stage === PENDING_STATE.REVIEWED && (
                    <>
                        <Chip tone="critical">moderator kept the tag</Chip>
                        <span style={table.cellNote}>
                            Still pending. Fix the row to have it added to OS
                            Hub.
                        </span>
                    </>
                )}
                <div
                    style={{
                        ...styles.actions,
                        marginTop: stage === PENDING_STATE.PENDING ? 0 : '6px',
                    }}
                >
                    <Btn
                        kind="primary"
                        small
                        aria-label={`Fix row ${row.row}`}
                        onClick={() => onFix(row)}
                    >
                        Fix this row
                    </Btn>
                    {stage === PENDING_STATE.PENDING && (
                        <Btn
                            small
                            aria-label={`Ask a moderator about row ${row.row}`}
                            onClick={() => onAsk(row)}
                        >
                            Ask a moderator
                        </Btn>
                    )}
                </div>
            </td>
        </tr>
    );
};

PendingRow.propTypes = {
    row: object.isRequired, // eslint-disable-line react/forbid-prop-types
    onFix: func.isRequired,
    onAsk: func.isRequired,
};

/*
 * v2 of list automation, the contributor's side: the rows of an
 * automatically approved list that carry a critical error tag and are
 * not on OS Hub. Each can be fixed here, which sends it to a moderator
 * to confirm, or sent to a moderator as it is.
 */
export const PendingRows = ({ listID }) => {
    const [data, setData] = useState(null);
    const [error, setError] = useState('');
    const [released, setReleased] = useState([]);
    const [sentRows, setSentRows] = useState([]);
    const [fixing, setFixing] = useState(null);
    const [asking, setAsking] = useState(null);

    const load = useCallback(() => {
        setError('');
        return fetchPendingRows(listID)
            .then(setData)
            .catch(e =>
                setError(errorText(e, 'The pending rows could not be loaded.')),
            );
    }, [listID]);

    useEffect(() => {
        load();
    }, [load]);

    const listRoute = facilityListItemsRoute.replace(':listID', listID);

    if (error) {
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
                    {error}
                </ErrorCallout>
            </div>
        );
    }
    if (!data) {
        return (
            <div style={page.container}>
                <h2 style={card.title}>{TITLE}</h2>
                <CircularProgress />
            </div>
        );
    }

    const rows = data.rows || [];
    const removedRows = data.removed || [];
    const notLoaded = data.not_loaded || [];
    const leftOff = removedRows.length + notLoaded.length;
    const counts = data.counts || {};
    const pending = rows.length;
    const hasLive = counts.live !== undefined && counts.live !== null;
    const live = hasLive ? counts.live + released.length : null;
    const total = counts.total || null;

    const updateRow = updated => {
        if (!updated) {
            load();
            return;
        }
        setData(current => ({
            ...current,
            rows: current.rows.map(item =>
                item.id === updated.id ? { ...item, ...updated } : item,
            ),
        }));
    };

    return (
        <div style={page.container}>
            <p style={page.crumb}>
                <Link to={listRoute} style={styles.link}>
                    {data.list.name || data.list.id}
                </Link>
                {` / ${TITLE}`}
            </p>

            <div style={styles.headerCard}>
                <div style={card.headMain}>
                    <div>
                        <h1 style={card.title}>
                            {data.list.name || data.list.id}
                        </h1>
                        <div style={card.meta}>
                            <span>
                                List ID{' '}
                                <b style={card.metaValue}>{data.list.id}</b>
                            </span>
                            <span>
                                Status{' '}
                                <b style={card.metaValue}>
                                    {pending
                                        ? `Partly live, ${plural(
                                              pending,
                                              'row',
                                          )} pending`
                                        : 'All rows live'}
                                </b>
                            </span>
                        </div>
                    </div>
                    <div style={card.stats}>
                        {hasLive && (
                            <Stat tone="live" label="Live now" value={live} />
                        )}
                        <Stat tone="pending" label="Pending" value={pending} />
                        {total !== null && <Stat label="Rows" value={total} />}
                    </div>
                </div>
            </div>

            <Callout tone="success" icon="✓">
                {pending ? (
                    <>
                        <b>
                            {hasLive
                                ? `${plural(
                                      live,
                                      'of your rows is',
                                      'of your rows are',
                                  )} on OS Hub already.`
                                : 'The rest of your list is on OS Hub already.'}
                        </b>{' '}
                        They had no critical error, so nobody had to review
                        them. The {plural(pending, 'row')} below{' '}
                        {pending === 1 ? 'is' : 'are'} waiting on a fix. Fix one
                        and a moderator checks it before it goes live. If you
                        think a flag is wrong, send the row to a moderator as it
                        is.
                    </>
                ) : (
                    <b>
                        {leftOff
                            ? `Nothing is pending. ${plural(
                                  leftOff,
                                  'row was',
                                  'rows were',
                              )} left off OS Hub; see why below.`
                            : 'Nothing is pending. Your whole list is on OS Hub.'}
                    </b>
                )}
            </Callout>
            {released.map(row => (
                <Callout key={row.id} tone="success" icon="✓">
                    Row {row.row} is being added to OS Hub.
                </Callout>
            ))}
            {sentRows.map(row => (
                <Callout key={row.id} tone="success" icon="✓">
                    Your fix to row {row.row} is saved and has been sent to a
                    moderator. It goes onto OS Hub once they confirm it.
                </Callout>
            ))}

            <div style={card.base}>
                <div style={table.scroll}>
                    <table style={table.table}>
                        <thead>
                            <tr>
                                <th style={table.th}>Row</th>
                                <th style={table.th}>Name</th>
                                <th style={table.th}>Address</th>
                                <th style={table.th}>Country</th>
                                <th style={table.th}>Why it is waiting</th>
                                <th style={table.th}>What you can do</th>
                            </tr>
                        </thead>
                        <tbody>
                            <BandRow
                                colSpan={COLUMN_COUNT}
                                tone="pending"
                                title="Pending"
                                count={pending}
                                hint="Not on OS Hub, and not removed. Nothing here expires while you work on it."
                            />
                            {!pending && (
                                <tr>
                                    <td
                                        colSpan={COLUMN_COUNT}
                                        style={{
                                            ...table.td,
                                            ...table.empty,
                                            color: T.approve,
                                            fontWeight: 900,
                                        }}
                                    >
                                        {leftOff
                                            ? 'Nothing is pending.'
                                            : 'Nothing is pending. Your whole list is on OS Hub.'}
                                    </td>
                                </tr>
                            )}
                            {rows.map(row => (
                                <PendingRow
                                    key={row.id}
                                    row={row}
                                    onFix={setFixing}
                                    onAsk={setAsking}
                                />
                            ))}
                            {removedRows.length > 0 && (
                                <BandRow
                                    colSpan={COLUMN_COUNT}
                                    tone="remove"
                                    title="Removed by a moderator"
                                    count={removedRows.length}
                                    hint="A moderator reviewed these rows and left them off OS Hub. To add them, correct them and upload them in a new list."
                                />
                            )}
                            {removedRows.map(row => (
                                <ClosedRow
                                    key={row.id}
                                    row={row}
                                    outcome="Removed by a moderator. Not on OS Hub."
                                />
                            ))}
                            {notLoaded.length > 0 && (
                                <BandRow
                                    colSpan={COLUMN_COUNT}
                                    tone="unread"
                                    title="Not loaded"
                                    count={notLoaded.length}
                                    hint="Rows OS Hub could not read, and exact copies of an earlier row. They cannot be fixed here."
                                />
                            )}
                            {notLoaded.map(row => (
                                <ClosedRow
                                    key={row.id}
                                    row={row}
                                    outcome="Not loaded. Correct it in your file and upload it in a new list."
                                />
                            ))}
                            <BandRow
                                colSpan={COLUMN_COUNT}
                                tone="live"
                                title="Live on OS Hub"
                                count={hasLive ? live : ''}
                                hint="These rows are on OS Hub."
                            />
                            <tr>
                                <td
                                    colSpan={COLUMN_COUNT}
                                    style={{
                                        ...table.td,
                                        ...table.empty,
                                        borderLeft: `4px solid ${T.live}`,
                                    }}
                                >
                                    Your published rows are on{' '}
                                    <Link to={listRoute} style={styles.link}>
                                        the list page
                                    </Link>
                                    .
                                </td>
                            </tr>
                        </tbody>
                    </table>
                </div>
            </div>

            {fixing && (
                <FixRowDialog
                    listID={listID}
                    row={fixing}
                    columns={data.columns || []}
                    onClose={() => setFixing(null)}
                    onUpdated={updated => {
                        updateRow(updated);
                        setFixing(current =>
                            current && updated && current.id === updated.id
                                ? { ...current, ...updated }
                                : current,
                        );
                    }}
                    onSent={updated => {
                        setFixing(null);
                        updateRow(updated);
                        setSentRows(current => [
                            ...current.filter(item => item.id !== updated.id),
                            updated,
                        ]);
                    }}
                    onReleased={done => {
                        setFixing(null);
                        setReleased(current => [...current, done]);
                        setData(current => ({
                            ...current,
                            rows: current.rows.filter(
                                item => item.id !== done.id,
                            ),
                        }));
                    }}
                />
            )}
            {asking && (
                <AskDialog
                    listID={listID}
                    row={asking}
                    onClose={() => setAsking(null)}
                    onUpdated={updated => {
                        setAsking(null);
                        updateRow(updated);
                    }}
                />
            )}
        </div>
    );
};

PendingRows.propTypes = {
    listID: string.isRequired,
};

const PendingRowsPage = ({
    match: {
        params: { listID },
    },
    fetchingSession,
    userHasSignedIn,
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
                text="Sign in to view your Open Supply Hub lists"
            />
        );
    }
    return (
        <AppOverflow>
            <FeatureFlag
                flag={ENABLE_LIST_AUTO_APPROVAL}
                alternative={<RouteNotFound />}
            >
                <PendingRows listID={listID} />
            </FeatureFlag>
        </AppOverflow>
    );
};

PendingRowsPage.propTypes = {
    match: shape({ params: shape({ listID: string.isRequired }).isRequired })
        .isRequired,
    fetchingSession: bool.isRequired,
    userHasSignedIn: bool.isRequired,
};

const mapStateToProps = ({
    auth: {
        user: { user },
        session: { fetching },
    },
}) => ({
    fetchingSession: fetching,
    userHasSignedIn: !user.isAnon,
});

export default connect(mapStateToProps)(PendingRowsPage);
