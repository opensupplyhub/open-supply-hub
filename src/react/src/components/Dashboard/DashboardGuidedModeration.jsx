import React, { useEffect, useState } from 'react';
import { withStyles } from '@material-ui/core/styles';
import { connect } from 'react-redux';
import {
    arrayOf,
    bool,
    func,
    number,
    object,
    oneOfType,
    shape,
    string,
} from 'prop-types';
import Button from '@material-ui/core/Button';
import CircularProgress from '@material-ui/core/CircularProgress';
import FormControlLabel from '@material-ui/core/FormControlLabel';
import Paper from '@material-ui/core/Paper';
import Switch from '@material-ui/core/Switch';
import Typography from '@material-ui/core/Typography';

import EditRowTagsDialog from './EditRowTagsDialog';
import BulkRemoveBar from './BulkRemoveBar';
import RemoveRowsBar from './RemoveRowsBar';
import GuidedModerationSection from './GuidedModerationSection';
import PublishedRowsSection from './PublishedRowsSection';
import GuidedModerationEmailDialog from './GuidedModerationEmailDialog';
import RowReviewQueue from './RowReviewQueue';
import KeepRowWaitingDialog from './KeepRowWaitingDialog';
import {
    facilityListStatusChoicesEnum,
    isFacilityListAllowedThrough,
} from '../../util/constants';
import { makeDashboardGuidedModerationStyles } from '../../util/styles';
import {
    ASC,
    SORT_ROW,
    SORT_SECTION,
    combineSections,
    splitUnfinished,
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
    removeGuidedModerationRows,
    openKeepRowWaiting,
    editKeepRowWaiting,
    closeKeepRowWaiting,
    keepRowWaiting,
    requestRowRecheck,
    decideUnjudgedRow,
} from '../../actions/guidedModeration';

const TO_REMOVE_DESCRIPTION =
    'These rows carry an error serious enough that they should not go on ' +
    'Open Supply Hub until it is fixed. Clearing every such error on a row ' +
    'moves it down to the rows to approve.';

/*
 * Approving removes every row the server holds a critical error for,
 * whatever section this page draws it in - and the unfinished rows are now
 * drawn above rather than here. So this section no longer lists everything
 * that comes off, and a moderator reading its count would be counting
 * short. The missing ones are named here rather than left to be discovered
 * after the fact.
 */
const alsoRemovedNote = count =>
    count === 0
        ? ''
        : ` ${count} row(s) under "Checks did not finish" above also carry ` +
          'a critical error, so approving removes those too.';

/*
 * What a moderator is told about a run that has been asked for. The record
 * carries its own state, and all four mean different things to someone
 * waiting: nobody has picked it up, it is out with the checks, it came
 * back, or it kept failing and was given up on.
 */
const RECHECK_WORDING = Object.freeze({
    PENDING: 'Asked for. The checks have not picked it up yet.',
    DISPATCHED: 'With the automated checks now.',
    DONE: 'The checks came back. The rows below are as they left them.',
    FAILED:
        'Handing this to the checks kept failing, so it was given up on. ' +
        'Ask again, or decide these rows yourself.',
});

const RECHECK_HELP =
    'These rows have no verdict because a batch did not come back, not ' +
    'because anything was found on them. The checks can be run again over ' +
    'these rows alone - nothing else on the list is touched - and a row ' +
    'that comes back judged leaves this section.';

const RecheckPanel = ({ recheck, asking, askError, onAsk, classes }) => {
    /*
     * The button goes away while a run is out. Asking again would return
     * the same record - the server treats a second press as the same
     * request - but a button that looks like it does something and does
     * nothing is worse than no button.
     */
    const waiting = !!recheck && recheck.is_open;
    return (
        <div className={classes.recheck}>
            <Typography variant="body1" className={classes.prose}>
                {RECHECK_HELP}
            </Typography>
            {recheck && (
                <Typography variant="body1" className={classes.prose}>
                    {`${recheck.rows} row(s) asked about. `}
                    {RECHECK_WORDING[recheck.status] || recheck.status}
                    {recheck.last_error &&
                        ` The last attempt said: ${recheck.last_error}`}
                </Typography>
            )}
            {askError && (
                <Typography className={classes.error}>
                    {Array.isArray(askError)
                        ? askError.join(' ')
                        : String(askError)}
                </Typography>
            )}
            {!waiting && (
                <Button
                    variant="outlined"
                    color="primary"
                    disabled={asking}
                    onClick={onAsk}
                >
                    {asking ? 'Asking...' : 'Re-run the checks on these rows'}
                </Button>
            )}
        </div>
    );
};

RecheckPanel.defaultProps = { recheck: null, askError: null };

RecheckPanel.propTypes = {
    recheck: shape({
        status: string.isRequired,
        is_open: bool.isRequired,
        rows: number.isRequired,
        last_error: string,
    }),
    asking: bool.isRequired,
    askError: arrayOf(string),
    onAsk: func.isRequired,
    classes: object.isRequired,
};

const TO_APPROVE_DESCRIPTION =
    'Nothing on these rows holds them back. Adding a critical error to a ' +
    'row moves it up to the rows to remove.';

/*
 * First on the page, because it is the only group the automated checks
 * cannot speak for, and it takes precedence over the other two: whatever
 * else is true of one of these rows was said by a pass that never ended.
 * A row here may well carry errors - the deterministic rules ran and
 * reported what they found, and it is the judgment pass that did not come
 * back - so what is listed is real, and what is missing is unknown.
 */
const UNFINISHED_DESCRIPTION =
    'The automated checks did not finish on these rows, so nothing has ' +
    'judged them all the way through. Any errors shown were found before ' +
    'the checks stopped, so they are real - but an empty list here is not ' +
    'a clean row. Read each one. A row here carrying a critical error is ' +
    'still removed when you approve the list; the rest are loaded along ' +
    'with the rows to approve, so tag any that should not go up.';

/*
 * A moderator presses Approve even when nothing is being removed: with lists
 * as OS Hub stores them, approving is the step that loads the rows, so a list
 * left undecided never reaches the site at all.
 */
/*
 * Which section a row is in follows from its errors, so changing a row's
 * errors is the only way to move it. Said here because a moderator looking
 * at two sections headed "to remove" and "to approve" has every reason to
 * expect a control that moves a row directly, and there is not one.
 */
const TAG_HELP =
    'Open a row to see and change the errors on it. A row carrying a ' +
    'critical error is a row to remove, so taking away its last critical ' +
    'error moves it down to the rows to approve.';

/*
 * The same instruction in the tense a releasing list is in. TAG_HELP sends
 * a moderator looking for "the rows to approve", a section that is headed
 * "Rows with no critical error" here - and clearing the last error does
 * not move a held row down a list, it puts it on Open Supply Hub.
 */
const RELEASING_TAG_HELP =
    'Open a row to see and change the errors on it. Clearing the last ' +
    'critical error on a held row releases it onto Open Supply Hub. A row ' +
    'held because its checks never finished is not released by this.';

/*
 * Shorter than DECIDE_HELP: by the time a moderator reaches the end of
 * the rows they have read the explanation at the top, and a second full
 * copy of it would be the page repeating itself again.
 *
 * It counts no sections, because the page draws three whenever a row's
 * checks did not finish - and that is the section it most wants read.
 */
const FOOTER_PROMPT = 'Finished reading the rows? Decide the list.';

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

/*
 * Short on purpose. The figures above already count what went out and
 * what is held, and the instruction for acting on a row sits with the
 * rows; this says the one thing neither of those can - how the list came
 * to be in this state without a moderator.
 */
const RELEASING_HELP =
    'This list was approved automatically. The rows below are held for ' +
    'their contributor to fix.';

/*
 * While a list is releasing, "to remove" and "to approve" no longer describe
 * what will happen to a row: nothing more is removed, and the clean rows have
 * already gone. The sections still hold the same rows for the same reason -
 * a critical error - so they are described by that instead. The same goes
 * for an unfinished row carrying one: it is being held, not taken off.
 */
const RELEASING_UNFINISHED_DESCRIPTION =
    'The automated checks did not finish on these rows, so nothing has ' +
    'judged them all the way through. Any errors shown were found before ' +
    'the checks stopped, so they are real - but an empty list here is not ' +
    'a clean row. A row here carrying a critical error is being held back ' +
    'from Open Supply Hub until it is cleared; the rest have gone out.';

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
 * A third state, and the one the page used to have no words for. A decided
 * list with nothing left waiting is finished: its rows have been removed or
 * loaded already, and no tag change on this page would do anything.
 *
 * It was drawn with the undecided copy, so a list whose own banner said it
 * had been approved and its contributor emailed sat above two sections
 * headed "Rows to remove" and "Rows to approve", telling a moderator what
 * would happen when they decided - which they already had. Every sentence
 * below is the same fact in the tense it actually happened in.
 */
/*
 * Whether this list has been decided at all, by this page or before it was
 * opened. Exported because it is a rule rather than a rendering detail:
 * reading only APPROVED and REJECTED left an auto-approved list looking
 * undecided, so the page offered Approve and Reject on a list that had
 * already published most of itself and emailed its contributor.
 */
export const isDecided = (decision, list) =>
    decision !== null ||
    isFacilityListAllowedThrough(list.status) ||
    list.status === facilityListStatusChoicesEnum.REJECTED;

export const wasApproved = (decision, list) =>
    decision === null
        ? isFacilityListAllowedThrough(list.status)
        : isFacilityListAllowedThrough(decision.list.status);

const FINISHED_HELP_APPROVED =
    'This list is closed. The rows below are a record of what happened to ' +
    'them, not work still to do: the errors on them can no longer be ' +
    'changed, and there is nothing left to approve.';

const FINISHED_HELP_REJECTED =
    'This list is closed. None of the rows below were loaded, and the ' +
    'errors on them can no longer be changed.';

const FINISHED_UNFINISHED_DESCRIPTION =
    'The automated checks never finished on these rows, so nothing judged ' +
    'them all the way through. They were decided with the rest of the list ' +
    'anyway: the ones carrying a critical error were removed, and the ' +
    'others were loaded without a full verdict behind them.';

const FINISHED_REMOVED_DESCRIPTION =
    'These rows carried a critical error, so they were taken off when the ' +
    'list was approved. They are not on Open Supply Hub.';

const FINISHED_LOADED_DESCRIPTION =
    'These rows carried no critical error, so they were loaded onto Open ' +
    'Supply Hub when the list was approved.';

const REJECTED_UNFINISHED_DESCRIPTION =
    'The automated checks never finished on these rows. The list was ' +
    'rejected, so none of them were loaded either way.';

const REJECTED_WITH_ERROR_DESCRIPTION =
    'These rows carried a critical error. The list was rejected, so no row ' +
    'on it was loaded.';

const REJECTED_WITHOUT_ERROR_DESCRIPTION =
    'Nothing on these rows held them back, but the list was rejected, so ' +
    'they were not loaded.';

/*
 * The three states a list can be in on this page, and the three sections
 * it can draw. The copy is a table rather than a chain of ternaries
 * because every cell of it is a sentence someone has to read and get
 * right, and a nested ternary hides which cell is which.
 */
export const OPEN = 'open';
export const RELEASING = 'releasing';
export const FINISHED_APPROVED = 'finished_approved';
export const FINISHED_REJECTED = 'finished_rejected';

export const UNFINISHED_SECTION = 'unfinished';
export const REMOVE_SECTION = 'remove';
export const APPROVE_SECTION = 'approve';

const SECTION_COPY = Object.freeze({
    [UNFINISHED_SECTION]: {
        [OPEN]: ['Checks did not finish', UNFINISHED_DESCRIPTION],
        [RELEASING]: [
            'Checks did not finish',
            RELEASING_UNFINISHED_DESCRIPTION,
        ],
        [FINISHED_APPROVED]: [
            'Checks did not finish',
            FINISHED_UNFINISHED_DESCRIPTION,
        ],
        [FINISHED_REJECTED]: [
            'Checks did not finish',
            REJECTED_UNFINISHED_DESCRIPTION,
        ],
    },
    [REMOVE_SECTION]: {
        [OPEN]: ['Rows to remove', TO_REMOVE_DESCRIPTION],
        [RELEASING]: [
            'Rows with a critical error',
            RELEASING_TO_REMOVE_DESCRIPTION,
        ],
        [FINISHED_APPROVED]: ['Rows removed', FINISHED_REMOVED_DESCRIPTION],
        [FINISHED_REJECTED]: [
            'Rows with a critical error',
            REJECTED_WITH_ERROR_DESCRIPTION,
        ],
    },
    [APPROVE_SECTION]: {
        [OPEN]: ['Rows to approve', TO_APPROVE_DESCRIPTION],
        [RELEASING]: [
            'Rows with no critical error',
            RELEASING_TO_APPROVE_DESCRIPTION,
        ],
        [FINISHED_APPROVED]: [
            'Rows loaded onto Open Supply Hub',
            FINISHED_LOADED_DESCRIPTION,
        ],
        [FINISHED_REJECTED]: [
            'Rows with no critical error',
            REJECTED_WITHOUT_ERROR_DESCRIPTION,
        ],
    },
});

/*
 * An empty section is worth drawing while a moderator is still deciding:
 * "Rows to approve (0)" tells them nothing will be loaded, which is a
 * fact about the decision in front of them.
 *
 * On a releasing list the two sections are the reasons a row is held, and
 * a reason that applies to nothing is not a fact about anything - just a
 * heading and a "No rows." between the figures and the rows that matter.
 * A releasing list always holds at least one row, so this cannot empty
 * the page.
 */
export const showSection = (mode, rows) =>
    mode !== RELEASING || rows.length > 0;

export const sectionCopy = (section, mode) => {
    const [title, description] = SECTION_COPY[section][mode];
    return { title, description };
};

export const pageMode = (finished, approvedOutcome, stillReleasing) => {
    if (finished) {
        return approvedOutcome ? FINISHED_APPROVED : FINISHED_REJECTED;
    }
    return stillReleasing ? RELEASING : OPEN;
};

/*
 * The same words as the section heading it points at, so a moderator
 * reading the figure knows which section to scroll to.
 */
export const UNFINISHED_LABEL = 'Checks did not finish';

/*
 * The figures a moderator came to the page for, in the tense the list is
 * in. One per state, because what is worth counting changes with it: an
 * open list is counted by what a decision would do, a releasing one by
 * what is out and what is held, a closed one by what happened.
 *
 * `published` is the whole-list count of rows that went out. The sections
 * on a releasing page hold only the waiting rows, so counting what is on
 * screen would report a fraction of the list as though it were all of it.
 */
export const summaryFigures = ({
    mode,
    counts,
    published,
    toRemove,
    toApprove,
    unfinished,
}) => {
    /*
     * Left out when nothing was unjudged, rather than shown as a zero.
     * "Checks did not finish" is a warning, and a page that carries it on
     * every list teaches a moderator to stop reading it - which is the one
     * thing it cannot afford, because an unjudged row is the case where
     * nobody has looked at all.
     */
    const withUnfinished = figures =>
        unfinished > 0
            ? [...figures, { value: unfinished, label: UNFINISHED_LABEL }]
            : figures;

    if (mode === RELEASING) {
        return withUnfinished([
            {
                value: published ? published.total : 0,
                label: 'On Open Supply Hub',
            },
            {
                value: counts.waiting || 0,
                label: 'Waiting for the contributor',
            },
        ]);
    }
    if (mode === FINISHED_APPROVED) {
        return withUnfinished([
            { value: toApprove, label: 'Loaded onto Open Supply Hub' },
            { value: toRemove, label: 'Removed' },
        ]);
    }
    if (mode === FINISHED_REJECTED) {
        return withUnfinished([
            { value: counts.total || 0, label: 'Not loaded' },
            { value: toRemove, label: 'Carried a critical error' },
        ]);
    }
    return withUnfinished([
        { value: toRemove, label: 'To remove' },
        { value: toApprove, label: 'To approve' },
    ]);
};

const finishedHelp = approvedOutcome =>
    approvedOutcome ? FINISHED_HELP_APPROVED : FINISHED_HELP_REJECTED;

/*
 * Which instruction belongs over the sections, in the tense the list is
 * actually in. All three states, not the two this had: a releasing list
 * was given the undecided wording and told a moderator to move rows
 * between sections it no longer has.
 */
export const tagHelp = (mode, approvedOutcome) => {
    if (mode === RELEASING) {
        return RELEASING_TAG_HELP;
    }
    if (mode === OPEN) {
        return TAG_HELP;
    }
    return finishedHelp(approvedOutcome);
};

const decidedMessage = (decision, list) => {
    /*
     * The list was decided before this page was opened, so there is no
     * outcome from this session to report - only the state it is now in.
     */
    if (decision === null) {
        return isFacilityListAllowedThrough(list.status)
            ? 'This list has already been approved. Its rows have been ' +
                  'loaded and its contributor has been emailed.'
            : 'This list has already been rejected. No rows were loaded ' +
                  'and its contributor has been emailed.';
    }
    const sent = decision.feedback_email.will_send
        ? `The email was sent to ${decision.feedback_email.recipient}.`
        : 'No contributor email address was on file, so no email was sent.';
    return isFacilityListAllowedThrough(decision.list.status)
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
    recheck,
    asking,
    askError,
    rowDeciding,
    rowDecideError,
    decideRow,
    published,
    email,
    deciding,
    decideError,
    decision,
    reviewQueue,
    fetchList,
    fetchQueue,
    clearList,
    addTag,
    removeRows,
    removeTag,
    openEmail,
    editEmail,
    closeEmail,
    decide,
    openAnswer,
    editAnswer,
    closeAnswer,
    sendAnswer,
    askForRecheck,
}) => {
    /*
     * The row the dialog is open on, held as an id rather than the row
     * itself: every tag change replaces the section arrays, and a captured
     * row object would go on showing the tags it had before the change.
     */
    const [editingRowId, setEditingRowId] = useState(null);
    const [combined, setCombined] = useState(false);
    /*
     * Checked rows in the approve section, for the bulk remove. Kept here
     * rather than in the section because what a selection is for is a
     * page-level fact, and because it has to survive the re-render that
     * applying the tag causes.
     */
    const [checkedIds, setCheckedIds] = useState(new Set());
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
        /*
         * The route renders this component without a key, so moving from
         * one list to another keeps it mounted and the selection would
         * survive the change.
         */
        setCheckedIds(new Set());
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
    const decided = isDecided(decision, list);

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
     * Decided and holding nothing: the work is over. The page has three
     * states, not two, and this is the one it used to draw with the
     * undecided copy - telling a moderator what would happen when they
     * approved a list that had already been approved.
     */
    const finished = decided && !stillReleasing;
    const approvedOutcome = finished && wasApproved(decision, list);
    const mode = pageMode(finished, approvedOutcome, stillReleasing);

    /*
     * Only worth saying when the page is showing a fraction of the list:
     * otherwise the figures above already count every row there is.
     */
    const wholeListNote =
        counts.shown < counts.total && counts.incomplete_checks > 0
            ? `${counts.incomplete_checks} row(s) in the whole list were ` +
              'not fully checked.'
            : '';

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

    /*
     * Whether the server would take a tag change to this row. Asked per row
     * rather than per list: while a list is releasing, the held rows still
     * accept a change and the rows already on OS Hub do not, so a dialog
     * that went by the list would offer a change the server then refuses.
     */
    const rowIsEditable = candidate =>
        (!decided || stillReleasing) &&
        (selectableRowIds === null || selectableRowIds.includes(candidate.id));
    /*
     * Both sections decide together which columns are numbers, so the same
     * header cannot sort as numbers in one table and as text in the other.
     */
    /*
     * Only offered while a moderator is still deciding. On a releasing or
     * a closed list the rows in this section have already had their
     * outcome, and the server would refuse the tag.
     */
    const canBulkRemove = mode === OPEN;

    /*
     * Both copies of the decision are built from this one, because two
     * hand-written pairs of buttons are two things to keep in step and
     * the disabled rule is the part that must not drift: asking for the
     * email while a tag is in flight would show a draft describing a
     * different split from the one the decision then acts on.
     */
    const decisionButtons = (
        <React.Fragment>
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
    );

    const allRows = combineSections(toRemove, toApprove);
    /*
     * Split in the page, not by the server: the server's two sections are
     * derived from the critical errors on a row, and whether the checks
     * finished is a different question about the same row.
     */
    const {
        unfinished,
        remaining,
        approved,
        removedOnApprove,
    } = splitUnfinished(toRemove, toApprove);

    /*
     * The stored set is only ever read through this one, against the rows
     * that are in the section now. A checked row can leave it without
     * going through a checkbox - opening it and adding a critical error
     * moves it to the rows to remove - and a stored id that outlived its
     * row would otherwise still be sent, putting a second, different
     * reason on a row that already has one and changing the sentence its
     * contributor is sent.
     *
     * It also means nothing has to be cleared when the tag lands. The
     * rows leave the section on success and the selection empties with
     * them; on a refusal they stay, and so does the selection, so a
     * moderator can try again rather than tick fifty boxes a second time.
     */
    const approvedIds = new Set(approved.map(row => row.id));
    const liveChecked = new Set(
        Array.from(checkedIds).filter(id => approvedIds.has(id)),
    );

    const bulkRemove = code => {
        const ids = Array.from(liveChecked);
        if (ids.length === 0 || !code) {
            return;
        }
        addTag(listID, ids, code);
    };

    /*
     * Removal on a list that has already been decided.
     *
     * Tagging is what "remove" means while a list is open: it moves a row
     * between the two sections and the moderator's Approve does the rest.
     * Once the list is decided there is no Approve left to press, so a tag
     * would move a row and remove nothing. From here the page calls the
     * list's own remove endpoint instead, which takes a held row out of
     * the list and takes a published row back off Open Supply Hub.
     *
     * Each section gets its own bar, counting only its own rows. One bar
     * at the foot of the page would be a long way from the rows a
     * moderator is reading, and its count would cover rows in sections
     * they had already scrolled past.
     */
    const canRemoveLive = mode === RELEASING;

    const removeBarFor = sectionRows => {
        if (!canRemoveLive || sectionRows.length === 0) {
            return null;
        }
        const ids = sectionRows
            .filter(row => checkedIds.has(row.id))
            .map(row => row.id);
        return (
            <RemoveRowsBar
                checkedCount={ids.length}
                busy={applying}
                onRemove={() => removeRows(listID, ids)}
            />
        );
    };

    /*
     * What each section is handed to read the selection from.
     *
     * While tagging, the approve section gets the narrowed set: a stale
     * id there would put a second reason on a row that already has one.
     * While removing, every section gets the whole set and scopes by its
     * own rows - handing one a set with the others' rows filtered out
     * would make it wipe them the moment anything in it was ticked.
     */
    const releasingChecked = canRemoveLive ? checkedIds : null;
    const approveChecked = canBulkRemove ? liveChecked : releasingChecked;

    const onCheck = ids => setCheckedIds(new Set(ids));

    /*
     * Looked up every render rather than stored: a tag change replaces
     * these arrays, and the dialog has to show what the server now says is
     * on the row. A row that is no longer there closes the dialog instead
     * of leaving it open on something that does not exist.
     */
    const editingRow =
        allRows.find(candidate => candidate.id === editingRowId) || null;
    const numericColumns = numericSortColumns(allRows, columns);

    return (
        <div>
            <Typography variant="headline">{list.name}</Typography>
            {/*
             * Who sent it and how big it is - context rather than a
             * figure, and true in every state the list can be in.
             */}
            <Typography variant="body1" className={classes.provenance}>
                {`${counts.total} rows from ${
                    list.contributor || 'an unknown contributor'
                }`}
            </Typography>
            {/*
             * The page's own numbers, not the server's: the server counts
             * a row by its critical errors alone, and the page draws the
             * unfinished ones out of both of its sections. A summary
             * saying "2 to remove" over a section headed "Rows to remove
             * (1)" is a summary of a different page.
             */}
            <div className={classes.figures}>
                {summaryFigures({
                    mode,
                    counts,
                    published,
                    toRemove: remaining.length,
                    toApprove: approved.length,
                    unfinished: unfinished.length,
                }).map(figure => (
                    <div className={classes.figure} key={figure.label}>
                        <Typography className={classes.figureValue}>
                            {figure.value}
                        </Typography>
                        <Typography className={classes.figureLabel}>
                            {figure.label}
                        </Typography>
                    </div>
                ))}
            </div>
            {/*
             * A releasing list sends only its held rows, so the rows on
             * the page are not the whole list and the whole-list figure is
             * worth saying on its own.
             *
             * Rendered only when there is something to say: the figures
             * above carry their own bottom margin, and an empty paragraph
             * is a gap a reader has to account for.
             */}
            {wholeListNote && (
                <Typography variant="body1" className={classes.summary}>
                    {wholeListNote}
                </Typography>
            )}

            <Paper className={classes.decision}>
                {stillReleasing ? (
                    <Typography className={classes.prose}>
                        {RELEASING_HELP}
                    </Typography>
                ) : null}
                {decided && !stillReleasing ? (
                    <Typography className={classes.prose}>
                        {decidedMessage(decision, list)}
                    </Typography>
                ) : null}
                {!decided && (
                    <React.Fragment>
                        <Typography className={classes.prose}>
                            {DECIDE_HELP}
                        </Typography>
                        <div className={classes.spacer} />
                        {decisionButtons}
                    </React.Fragment>
                )}
            </Paper>

            <EditRowTagsDialog
                row={editingRow}
                columns={columns}
                catalog={catalog}
                editable={!!editingRow && rowIsEditable(editingRow)}
                applying={applying}
                applyError={applyError}
                onAdd={addedCode => addTag(listID, [editingRow.id], addedCode)}
                onRemove={removedCode =>
                    removeTag(listID, [editingRow.id], removedCode)
                }
                onDecide={rowDecision =>
                    decideRow(listID, editingRow.id, rowDecision)
                }
                deciding={rowDeciding}
                decideError={rowDecideError}
                onClose={() => setEditingRowId(null)}
            />

            <Paper className={classes.controls}>
                <Typography className={classes.tagHelp}>
                    {tagHelp(mode, approvedOutcome)}
                </Typography>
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

            {/*
             * Only with the dialog closed, which is the one case the dialog
             * cannot report: a change can be sent and the row closed before
             * the server answers. Rendered in both places, a refusal
             * appeared twice over.
             */}
            {applyError && !editingRow && (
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
                    selectableRowIds={selectableRowIds}
                    onEditRow={setEditingRowId}
                    sortBy={sort.sortBy}
                    order={sort.order}
                    onSort={onSort}
                    numericColumns={numericColumns}
                    showSection
                />
            ) : (
                <React.Fragment>
                    {unfinished.length > 0 && (
                        <RecheckPanel
                            recheck={recheck}
                            asking={asking}
                            askError={askError}
                            onAsk={() => askForRecheck(listID)}
                            classes={classes}
                        />
                    )}
                    {unfinished.length > 0 && (
                        <GuidedModerationSection
                            title="Checks did not finish"
                            description={
                                sectionCopy(UNFINISHED_SECTION, mode)
                                    .description
                            }
                            rows={unfinished}
                            columns={columns}
                            selectableRowIds={selectableRowIds}
                            checked={releasingChecked}
                            onCheck={onCheck}
                            actions={removeBarFor(unfinished)}
                            onEditRow={setEditingRowId}
                            sortBy={sort.sortBy}
                            order={sort.order}
                            onSort={onSort}
                            numericColumns={numericColumns}
                        />
                    )}
                    {showSection(mode, remaining) && (
                        <GuidedModerationSection
                            title={sectionCopy(REMOVE_SECTION, mode).title}
                            description={
                                sectionCopy(REMOVE_SECTION, mode).description
                            }
                            note={
                                mode === OPEN
                                    ? alsoRemovedNote(removedOnApprove)
                                    : ''
                            }
                            rows={remaining}
                            columns={columns}
                            selectableRowIds={selectableRowIds}
                            checked={releasingChecked}
                            onCheck={onCheck}
                            actions={removeBarFor(remaining)}
                            onEditRow={setEditingRowId}
                            sortBy={sort.sortBy}
                            order={sort.order}
                            onSort={onSort}
                            numericColumns={numericColumns}
                        />
                    )}
                    {showSection(mode, approved) && (
                        <GuidedModerationSection
                            title={sectionCopy(APPROVE_SECTION, mode).title}
                            description={
                                sectionCopy(APPROVE_SECTION, mode).description
                            }
                            rows={approved}
                            columns={columns}
                            selectableRowIds={selectableRowIds}
                            checked={approveChecked}
                            onCheck={onCheck}
                            actions={
                                canBulkRemove && approved.length > 0 ? (
                                    <BulkRemoveBar
                                        catalog={catalog}
                                        checkedCount={liveChecked.size}
                                        busy={applying}
                                        onRemove={bulkRemove}
                                    />
                                ) : (
                                    removeBarFor(approved)
                                )
                            }
                            onEditRow={setEditingRowId}
                            sortBy={sort.sortBy}
                            order={sort.order}
                            onSort={onSort}
                            numericColumns={numericColumns}
                        />
                    )}
                    {/*
                     * Last, and only on a part-published list. These rows
                     * are a record of what went out, not work to do, so
                     * they sit below everything a moderator can act on.
                     */}
                    <PublishedRowsSection
                        /*
                         * Keyed by the list, so moving to another one
                         * starts the section closed and drops anything
                         * half-decided in it. Its open flag and the row
                         * its confirmation is about are component state,
                         * and the route renders this page without a key
                         * of its own: without this, confirming a removal
                         * begun on one list would send that list's row id
                         * to the next one.
                         */
                        key={listID}
                        published={published}
                        columns={columns}
                        busy={applying}
                        onRemoveRow={
                            canRemoveLive
                                ? row => removeRows(listID, [row.id])
                                : null
                        }
                    />
                </React.Fragment>
            )}

            {/*
             * The same decision again, where the rows end - in both
             * views, because the combined one is the longest scroll on
             * the page. The copy at the top is what a moderator arrives
             * at, but it scrolls away behind the rows, and on a list long
             * enough to need the scrolling box there was nothing to act
             * on in sight by the time they had read them - which read as
             * there being no way to remove a row at all.
             */}
            {!decided && (
                <Paper className={classes.decisionFooter}>
                    <Typography className={classes.prose}>
                        {FOOTER_PROMPT}
                    </Typography>
                    <div className={classes.spacer} />
                    {decisionButtons}
                </Paper>
            )}
        </div>
    );
};

DashboardGuidedModeration.defaultProps = {
    rowDecideError: null,
    published: null,
    error: null,
    applyError: null,
    decideError: null,
    list: null,
    decision: null,
    recheck: null,
    askError: null,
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
    recheck: shape({
        status: string.isRequired,
        is_open: bool.isRequired,
        rows: number.isRequired,
        last_error: string,
    }),
    asking: bool.isRequired,
    askError: arrayOf(string),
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
    addTag: func.isRequired,
    removeRows: func.isRequired,
    removeTag: func.isRequired,
    openEmail: func.isRequired,
    editEmail: func.isRequired,
    closeEmail: func.isRequired,
    decide: func.isRequired,
    askForRecheck: func.isRequired,
    rowDeciding: bool.isRequired,
    rowDecideError: oneOfType([string, arrayOf(string)]),

    decideRow: func.isRequired,
    published: object,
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
            published,
            catalog,
            recheck,
            asking,
            askError,
            rowDeciding,
            rowDecideError,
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
        published,
        catalog,
        recheck,
        asking,
        askError,
        rowDeciding,
        rowDecideError,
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
        askForRecheck: listID => dispatch(requestRowRecheck(listID)),
        decideRow: (listID, itemID, decision) =>
            dispatch(decideUnjudgedRow(listID, itemID, decision)),
        clearList: () => dispatch(abandonGuidedModeration()),
        removeRows: (listID, itemIDs) =>
            dispatch(removeGuidedModerationRows(listID, itemIDs)),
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
