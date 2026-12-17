import React, { useEffect, useState } from 'react';
import { withStyles } from '@material-ui/core/styles';
import { connect } from 'react-redux';
import { arrayOf, bool, func, number, object, shape, string } from 'prop-types';
import Button from '@material-ui/core/Button';
import CircularProgress from '@material-ui/core/CircularProgress';
import FormControlLabel from '@material-ui/core/FormControlLabel';
import MenuItem from '@material-ui/core/MenuItem';
import Paper from '@material-ui/core/Paper';
import Select from '@material-ui/core/Select';
import Switch from '@material-ui/core/Switch';
import Typography from '@material-ui/core/Typography';

import GuidedModerationSection from './GuidedModerationSection';
import GuidedModerationEmailDialog from './GuidedModerationEmailDialog';
import RowReviewQueue from './RowReviewQueue';
import KeepRowWaitingDialog from './KeepRowWaitingDialog';
import { makeDashboardGuidedModerationStyles } from '../../util/styles';
import {
    ASC,
    SORT_ROW,
    SORT_SECTION,
    combineSections,
    nextSort,
    numericSortColumns,
} from './guidedModerationSorting';
import {
    addGuidedModerationTag,
    abandonGuidedModeration,
    closeGuidedModerationEmail,
    decideGuidedModeration,
    editGuidedModerationEmail,
    fetchGuidedModeration,
    fetchGuidedModerationEmail,
    fetchRowReviewQueue,
    removeGuidedModerationTag,
    toggleGuidedModerationRow,
    openKeepRowWaiting,
    editKeepRowWaiting,
    closeKeepRowWaiting,
    keepRowWaiting,
} from '../../actions/guidedModeration';

const TO_REMOVE_DESCRIPTION =
    'These rows carry an error serious enough that they should not go on ' +
    'Open Supply Hub until it is fixed. Clearing every such error on a row ' +
    'moves it down to the rows to approve.';

const TO_APPROVE_DESCRIPTION =
    'Nothing on these rows holds them back. Adding a critical error to a ' +
    'row moves it up to the rows to remove.';

/*
 * A moderator presses Approve even when nothing is being removed: with lists
 * as OS Hub stores them, approving is the step that loads the rows, so a list
 * left undecided never reaches the site at all.
 */
/*
 * The checkbox is a multi-select for the tag picker beside it, and nothing
 * else reads it. Without saying so, a moderator reads it as "choose the
 * rows to approve" - the one thing it does not do, since which section a
 * row is in follows from its tags rather than from anything ticked here.
 */
const TAG_HELP =
    'Tick rows to tag them, choose an error tag, then add or remove it. A ' +
    'row carrying a critical error is a row to remove, so removing its last ' +
    'critical error moves it down to the rows to approve.';

const DECIDE_HELP =
    'When the two sections are right, approve or reject the list. You read ' +
    'and can edit the contributor email before anything happens. Approve ' +
    'even when there is nothing to remove - it is what loads the rows.';

/*
 * On a list still releasing, a row the contributor is waiting on. Anything
 * else has gone out and the server will not take a tag change to it.
 */
const WAITING_STATUS = 'ITEM_PENDING';

const allSelectableWaitingRows = (toRemove, toApprove) =>
    toRemove
        .concat(toApprove)
        .filter(row => row.status === WAITING_STATUS)
        .map(row => row.id);

const RELEASING_HELP =
    'This list was approved automatically. The rows below that are still ' +
    'waiting are being held for their contributor to fix - clearing the ' +
    'last critical error on one releases it onto Open Supply Hub. The rows ' +
    'that already went out cannot be changed here.';

/*
 * While a list is releasing, "to remove" and "to approve" no longer describe
 * what will happen to a row: nothing more is removed, and the clean rows have
 * already gone. The sections still hold the same rows for the same reason -
 * a critical error - so they are described by that instead.
 */
const RELEASING_TO_REMOVE_DESCRIPTION =
    'These rows carry a critical error. Any that are still waiting are held ' +
    'back from Open Supply Hub until it is cleared.';

/*
 * A row here with no critical error can still be waiting: a row whose
 * automated checks never finished is held too, and no tag change on this
 * page releases it. Saying it was "queued to go out" would be untrue, and
 * would send a moderator looking for a tag to clear that is not there.
 */
const RELEASING_TO_APPROVE_DESCRIPTION =
    'No critical error holds these rows back. They are waiting because ' +
    'their automated checks did not finish, which clearing a tag here will ' +
    'not resolve.';

/*
 * A releasing list sends only the rows it is still holding. The rest went
 * to Open Supply Hub when it was approved and nothing here can act on
 * them, so the page said as much by greying their checkboxes - and a long
 * list could not be opened at all, which is what left a held row on a
 * 2,001-row list with nothing able to release it. The summary still
 * counts the whole list, so this says which part is on screen.
 */
const RELEASING_SUMMARY =
    'The rest of the list is already on Open Supply Hub. Only the rows ' +
    'still being held are shown here, because they are the only ones this ' +
    'page can still change.';

const decidedMessage = (decision, list) => {
    /*
     * The list was decided before this page was opened, so there is no
     * outcome from this session to report - only the state it is now in.
     */
    if (decision === null) {
        return list.status === 'APPROVED'
            ? 'This list has already been approved. Its rows have been ' +
                  'loaded and its contributor has been emailed.'
            : 'This list has already been rejected. No rows were loaded ' +
                  'and its contributor has been emailed.';
    }
    const sent = decision.feedback_email.will_send
        ? `The email was sent to ${decision.feedback_email.recipient}.`
        : 'No contributor email address was on file, so no email was sent.';
    return decision.list.status === 'APPROVED'
        ? `Approved. ${decision.removed_item_ids.length} row(s) were removed ` +
              `and the rest are being loaded. ${sent}`
        : `Rejected. No rows were loaded. ${sent}`;
};

const COMBINED_DESCRIPTION =
    'Every submitted row, in one list. The Section column says which side a ' +
    'row is on, and sorting by it brings the rows to remove to the top.';

/*
 * Same table, but a releasing list only holds the rows still waiting, so
 * calling them "every submitted row" would be wrong about the list.
 */
const RELEASING_COMBINED_DESCRIPTION =
    'Every row still being held, in one list. The Section column says ' +
    'whether a critical error is what is holding a row. The rest of the ' +
    'list is already on Open Supply Hub.';

const DashboardGuidedModeration = ({
    classes,
    listID,
    fetching,
    error,
    applying,
    applyError,
    list,
    columns,
    counts,
    toRemove,
    toApprove,
    catalog,
    selected,
    email,
    deciding,
    decideError,
    decision,
    reviewQueue,
    fetchList,
    fetchQueue,
    clearList,
    toggleRow,
    addTag,
    removeTag,
    openEmail,
    editEmail,
    closeEmail,
    decide,
    openAnswer,
    editAnswer,
    closeAnswer,
    sendAnswer,
}) => {
    const [code, setCode] = useState('');
    const [combined, setCombined] = useState(false);
    /*
     * One sort for the page, not one per table: in the split view a moderator
     * reading down "to remove" and then "to approve" is comparing the same
     * thing, so the two tables must be in the same order.
     */
    const [sort, setSort] = useState({ sortBy: SORT_ROW, order: ASC });

    const onSort = clicked =>
        setSort(current => nextSort(current.sortBy, current.order, clicked));

    /*
     * Leaving the combined view drops the Section column, so a sort on it
     * would leave the page sorted by a column with no header to click and no
     * way back. Fall back to the row order the page opens on.
     */
    const onToggleCombined = next => {
        setCombined(next);
        if (!next) {
            setSort(current =>
                current.sortBy === SORT_SECTION
                    ? { sortBy: SORT_ROW, order: ASC }
                    : current,
            );
        }
    };

    /*
     * `mapDispatchToProps` here takes only `dispatch`, so connect builds it
     * once and these two are stable across renders - listing them does not
     * turn this into a refetch on every render.
     */
    useEffect(() => {
        fetchList(listID);
        fetchQueue(listID);
        return clearList;
    }, [listID, fetchList, fetchQueue, clearList]);

    if (fetching && !list) {
        return <CircularProgress />;
    }

    if (error) {
        return (
            <Typography className={classes.error}>
                {Array.isArray(error) ? error.join(' ') : String(error)}
            </Typography>
        );
    }

    if (!list) {
        return null;
    }

    /*
     * Decided from the list's own status as well as from this page's state,
     * so returning to a list someone already approved does not offer the
     * buttons again - the server refuses a second decision, but only after
     * the moderator has read and edited an email that could never be sent.
     */
    const decided =
        decision !== null ||
        list.status === 'APPROVED' ||
        list.status === 'REJECTED';

    /*
     * A v2 list is approved and still working: its clean rows went out and
     * its flagged rows are being held for the contributor. Decided, so the
     * Approve and Reject buttons stay away - but not finished, because
     * those held rows are exactly what a moderator may still act on, and
     * clearing a row's last critical error is what releases it.
     *
     * Read from the server rather than inferred from the status, which
     * cannot tell a v2 list still holding rows from a v1 list whose rows
     * have all gone.
     */
    const stillReleasing = Boolean(list.still_releasing);

    /*
     * Which rows the server would still accept a tag change to, which is
     * what the page offers a checkbox on - offering one the server refuses
     * is offering an action that always fails.
     *
     *   undecided     every row; the list is still being moderated
     *   releasing     the held rows only; the rest are on OS Hub
     *   decided       none; the list is closed
     *
     * `null` means every row, so that the ordinary case passes no list.
     */
    let selectableRowIds = null;
    if (stillReleasing) {
        selectableRowIds = allSelectableWaitingRows(toRemove, toApprove);
    } else if (decided) {
        selectableRowIds = [];
    }

    const canApply =
        selected.length > 0 &&
        code !== '' &&
        !applying &&
        (!decided || stillReleasing);
    /*
     * Both sections decide together which columns are numbers, so the same
     * header cannot sort as numbers in one table and as text in the other.
     */
    const allRows = combineSections(toRemove, toApprove);
    const numericColumns = numericSortColumns(allRows, columns);

    return (
        <div>
            <Typography variant="headline">{list.name}</Typography>
            <Typography variant="body1" className={classes.summary}>
                {`${counts.total} rows from ${
                    list.contributor || 'an unknown contributor'
                }. ${counts.to_remove} to remove, ${
                    counts.to_approve
                } to approve.`}
                {stillReleasing &&
                    ` ${counts.waiting || 0} row(s) are still waiting for
                      their contributor. ${RELEASING_SUMMARY}`}
                {counts.incomplete_checks > 0 &&
                    ` ${counts.incomplete_checks} row(s) were not fully
                      checked.`}
            </Typography>

            <Paper className={classes.decision}>
                {stillReleasing ? (
                    <Typography>{RELEASING_HELP}</Typography>
                ) : null}
                {decided && !stillReleasing ? (
                    <Typography>{decidedMessage(decision, list)}</Typography>
                ) : null}
                {!decided && (
                    <React.Fragment>
                        <Typography>{DECIDE_HELP}</Typography>
                        <div className={classes.spacer} />
                        {/*
                         * Not while a tag action is in flight: the draft is
                         * built from the tags as they stand, and asking for
                         * it before the tag commits would show the moderator
                         * an email describing a different split from the one
                         * the decision then acts on.
                         */}
                        <Button
                            variant="outlined"
                            disabled={applying}
                            onClick={() => openEmail(listID, 'reject')}
                        >
                            Reject list
                        </Button>
                        <Button
                            variant="contained"
                            color="primary"
                            disabled={applying}
                            onClick={() => openEmail(listID, 'approve')}
                        >
                            Approve list
                        </Button>
                    </React.Fragment>
                )}
            </Paper>

            <Paper className={classes.controls}>
                <Typography className={classes.tagHelp}>{TAG_HELP}</Typography>
                <Typography>
                    {selected.length === 0
                        ? 'No rows selected'
                        : `${selected.length} row(s) selected`}
                </Typography>
                <Select
                    value={code}
                    onChange={event => setCode(event.target.value)}
                    displayEmpty
                    className={classes.select}
                    inputProps={{ 'aria-label': 'Error tag' }}
                    /*
                     * `inputProps` labels the hidden input the form submits.
                     * The element a person (or a screen reader) actually
                     * reaches is the display div, so it needs the label too.
                     */
                    SelectDisplayProps={{
                        'aria-label': 'Error tag',
                        role: 'button',
                    }}
                >
                    <MenuItem value="">
                        <em>Choose an error tag</em>
                    </MenuItem>
                    {catalog.map(tag => (
                        <MenuItem key={tag.code} value={tag.code}>
                            {tag.is_critical
                                ? `${tag.label} (critical)`
                                : tag.label}
                        </MenuItem>
                    ))}
                </Select>
                <Button
                    variant="contained"
                    color="primary"
                    disabled={!canApply}
                    onClick={() => addTag(listID, selected, code)}
                >
                    Add tag
                </Button>
                <Button
                    variant="outlined"
                    disabled={!canApply}
                    onClick={() => removeTag(listID, selected, code)}
                >
                    Remove tag
                </Button>
                <div className={classes.spacer} />
                <FormControlLabel
                    control={
                        <Switch
                            checked={combined}
                            onChange={event =>
                                onToggleCombined(event.target.checked)
                            }
                            inputProps={{ 'aria-label': 'Show as one list' }}
                        />
                    }
                    label="Show as one list"
                />
                {applying && <CircularProgress size={24} />}
            </Paper>

            {applyError && (
                <Typography className={classes.error}>
                    {Array.isArray(applyError)
                        ? applyError.join(' ')
                        : String(applyError)}
                </Typography>
            )}

            {/*
             * Above the sections on purpose. A row somebody has asked about
             * is the one piece of work on this page with a person waiting at
             * the other end of it, and it is answered by acting on the
             * sections below - so it has to be read first.
             */}
            <RowReviewQueue
                requests={reviewQueue.requests}
                count={reviewQueue.count}
                answered={reviewQueue.answered}
                error={reviewQueue.error}
                onAnswer={openAnswer}
            />

            <KeepRowWaitingDialog
                request={reviewQueue.answering}
                response={reviewQueue.response}
                saving={reviewQueue.saving}
                error={reviewQueue.saveError}
                onEdit={editAnswer}
                onClose={closeAnswer}
                onConfirm={(itemID, requestRowID, response) =>
                    sendAnswer(listID, itemID, requestRowID, response)
                }
            />

            <GuidedModerationEmailDialog
                email={email}
                deciding={deciding}
                decideError={decideError}
                onEdit={(field, value) => editEmail({ field, value })}
                onClose={closeEmail}
                onConfirm={(whichDecision, subject, body, revision) =>
                    decide(listID, whichDecision, subject, body, revision)
                }
            />

            {combined ? (
                <GuidedModerationSection
                    title="All rows"
                    description={
                        stillReleasing
                            ? RELEASING_COMBINED_DESCRIPTION
                            : COMBINED_DESCRIPTION
                    }
                    rows={allRows}
                    columns={columns}
                    selected={selected}
                    selectableRowIds={selectableRowIds}
                    onToggleRow={toggleRow}
                    sortBy={sort.sortBy}
                    order={sort.order}
                    onSort={onSort}
                    numericColumns={numericColumns}
                    showSection
                />
            ) : (
                <React.Fragment>
                    <GuidedModerationSection
                        title={
                            stillReleasing
                                ? 'Rows with a critical error'
                                : 'Rows to remove'
                        }
                        description={
                            stillReleasing
                                ? RELEASING_TO_REMOVE_DESCRIPTION
                                : TO_REMOVE_DESCRIPTION
                        }
                        rows={toRemove}
                        columns={columns}
                        selected={selected}
                        selectableRowIds={selectableRowIds}
                        onToggleRow={toggleRow}
                        sortBy={sort.sortBy}
                        order={sort.order}
                        onSort={onSort}
                        numericColumns={numericColumns}
                    />
                    <GuidedModerationSection
                        title={
                            stillReleasing
                                ? 'Rows with no critical error'
                                : 'Rows to approve'
                        }
                        description={
                            stillReleasing
                                ? RELEASING_TO_APPROVE_DESCRIPTION
                                : TO_APPROVE_DESCRIPTION
                        }
                        rows={toApprove}
                        columns={columns}
                        selected={selected}
                        selectableRowIds={selectableRowIds}
                        onToggleRow={toggleRow}
                        sortBy={sort.sortBy}
                        order={sort.order}
                        onSort={onSort}
                        numericColumns={numericColumns}
                    />
                </React.Fragment>
            )}
        </div>
    );
};

DashboardGuidedModeration.defaultProps = {
    error: null,
    applyError: null,
    decideError: null,
    list: null,
    decision: null,
};

DashboardGuidedModeration.propTypes = {
    classes: object.isRequired,
    listID: string.isRequired,
    fetching: bool.isRequired,
    // logErrorAndDispatchFailure dispatches a list of messages, not an object.
    error: arrayOf(string),
    applying: bool.isRequired,
    applyError: arrayOf(string),
    list: shape({
        name: string,
        contributor: string,
        status: string,
        still_releasing: bool,
    }),
    columns: arrayOf(string).isRequired,
    counts: shape({}).isRequired,
    toRemove: arrayOf(shape({ id: number })).isRequired,
    toApprove: arrayOf(shape({ id: number })).isRequired,
    catalog: arrayOf(shape({ code: string })).isRequired,
    selected: arrayOf(number).isRequired,
    email: shape({ open: bool.isRequired }).isRequired,
    deciding: bool.isRequired,
    decideError: arrayOf(string),
    decision: shape({
        list: shape({ status: string }),
        removed_item_ids: arrayOf(number),
        feedback_email: shape({ will_send: bool, recipient: string }),
    }),
    fetchList: func.isRequired,
    clearList: func.isRequired,
    toggleRow: func.isRequired,
    addTag: func.isRequired,
    removeTag: func.isRequired,
    openEmail: func.isRequired,
    editEmail: func.isRequired,
    closeEmail: func.isRequired,
    decide: func.isRequired,
    reviewQueue: shape({
        requests: arrayOf(shape({ id: number })).isRequired,
        count: number.isRequired,
        saving: bool.isRequired,
        response: string.isRequired,
    }).isRequired,
    fetchQueue: func.isRequired,
    openAnswer: func.isRequired,
    editAnswer: func.isRequired,
    closeAnswer: func.isRequired,
    sendAnswer: func.isRequired,
};

function mapStateToProps(
    {
        guidedModeration: {
            fetching,
            error,
            applying,
            applyError,
            list,
            columns,
            counts,
            toRemove,
            toApprove,
            catalog,
            selected,
            email,
            deciding,
            decideError,
            decision,
            reviewQueue,
        },
    },
    {
        match: {
            params: { listID },
        },
    },
) {
    return {
        listID,
        fetching,
        error,
        applying,
        applyError,
        list,
        columns,
        counts,
        toRemove,
        toApprove,
        catalog,
        selected,
        email,
        deciding,
        decideError,
        decision,
        reviewQueue,
    };
}

function mapDispatchToProps(dispatch) {
    return {
        fetchList: listID => dispatch(fetchGuidedModeration(listID)),
        clearList: () => dispatch(abandonGuidedModeration()),
        toggleRow: itemID => dispatch(toggleGuidedModerationRow(itemID)),
        addTag: (listID, itemIDs, code) =>
            dispatch(addGuidedModerationTag(listID, itemIDs, code)),
        removeTag: (listID, itemIDs, code) =>
            dispatch(removeGuidedModerationTag(listID, itemIDs, code)),
        openEmail: (listID, decision) =>
            dispatch(fetchGuidedModerationEmail(listID, decision)),
        editEmail: edit => dispatch(editGuidedModerationEmail(edit)),
        closeEmail: () => dispatch(closeGuidedModerationEmail()),
        decide: (listID, decision, subject, body, revision) =>
            dispatch(
                decideGuidedModeration(
                    listID,
                    decision,
                    subject,
                    body,
                    revision,
                ),
            ),
        fetchQueue: listID => dispatch(fetchRowReviewQueue(listID)),
        openAnswer: reviewRequest =>
            dispatch(openKeepRowWaiting(reviewRequest)),
        editAnswer: value => dispatch(editKeepRowWaiting(value)),
        closeAnswer: () => dispatch(closeKeepRowWaiting()),
        sendAnswer: (listID, itemID, requestRowID, response) =>
            dispatch(keepRowWaiting(listID, itemID, requestRowID, response)),
    };
}

export default connect(
    mapStateToProps,
    mapDispatchToProps,
)(withStyles(makeDashboardGuidedModerationStyles)(DashboardGuidedModeration));
