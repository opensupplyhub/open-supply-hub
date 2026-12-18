import React, { useEffect, useState } from 'react';
import { withStyles } from '@material-ui/core/styles';
import { connect } from 'react-redux';
import { arrayOf, bool, func, number, object, shape, string } from 'prop-types';
import Button from '@material-ui/core/Button';
import CircularProgress from '@material-ui/core/CircularProgress';
import Paper from '@material-ui/core/Paper';
import Typography from '@material-ui/core/Typography';

import AppGrid from './AppGrid';
import RequireAuthNotice from './RequireAuthNotice';
import AskAboutRowDialog from './AskAboutRowDialog';
import FixHeldRowDialog from './FixHeldRowDialog';
import { makeHeldRowsStyles } from '../util/styles';
import {
    fetchHeldRows,
    abandonHeldRows,
    openRowReviewRequest,
    editRowReviewRequest,
    replaceHeldRow,
    closeRowReviewRequest,
    askAboutRow,
} from '../actions/heldRows';

const TITLE = 'Rows waiting on you';

/*
 * What a held row is, in the contributor's terms rather than ours. The
 * distinction that matters to them is that the row has not been deleted and
 * is still theirs to fix - which is the whole difference this feature makes
 * to them, and not something they would infer from a list of errors.
 *
 * It does not say that fixing a row releases it by itself, because today
 * nothing a contributor can do from here runs the checks again: a held row
 * is released either by a moderator deleting the error or by the next run
 * of the automated checks over this list, and only an operator starts one.
 * Promising a fix goes up "on its own" would leave a contributor watching
 * a row that nothing they can reach is going to move.
 */
const REMOVED_INTRO =
    'A moderator reviewed these rows and did not accept them, so they are ' +
    'not on Open Supply Hub. To add one, fix what the reason describes and ' +
    'send the row in a new list.';

const INTRO =
    'These rows from your list are not on Open Supply Hub yet. They have ' +
    'not been deleted. Fix a row here and it is sent to a moderator, who ' +
    'checks your change before the row goes up - the list does not have ' +
    'to be approved again. If you think a row is already right, ask a ' +
    'person to look at it. The rest of your list is already live.';

const FIXED_AND_SENT =
    'Your changes to this row are saved and a moderator has been asked to ' +
    'check them. It stays where it is until they answer.';

const NOTHING_WAITING =
    'Nothing from this list is waiting. Every row has either gone up on ' +
    'Open Supply Hub or was removed.';

const NEEDS_A_PERSON =
    'A person needs to look at this row. There is nothing listed here for ' +
    'you to change.';

const CHECKS_DID_NOT_FINISH =
    'The automated checks did not finish for this row, so it is waiting ' +
    'rather than going up unchecked. This is not something you did.';

const ASKED_ALREADY =
    'You have asked for a person to look at this row. It stays where it is ' +
    'until they answer - asking does not put it up.';

/*
 * A moderator who answered by leaving the row where it is had to write a
 * reason, and that reason was written for the contributor to read. It is the
 * one thing on this page that came from a person rather than from a check.
 */
const answerFor = reviewRequest => {
    if (reviewRequest === null || !reviewRequest.outcome) {
        return null;
    }
    if (reviewRequest.outcome === 'KEPT') {
        return (
            reviewRequest.response ||
            'A moderator looked at this row and it stays as it is.'
        );
    }
    return null;
};

const HeldRowBase = ({ classes, row, onAsk, onFix, justFixed }) => {
    const request = row.review_request || null;
    const answer = answerFor(request);
    const waitingOnAPerson = request !== null && !request.outcome;

    return (
        <Paper className={classes.row}>
            <Typography variant="title" className={classes.rowHeading}>
                {`Row ${row.row_number}: ${row.name || '(no name)'}`}
            </Typography>
            <Typography variant="body1">{row.address}</Typography>

            {row.errors.map(error => (
                <Typography
                    key={`${error.code}-${error.field || ''}`}
                    variant="body1"
                    className={classes.fix}
                >
                    {error.field && (
                        <span
                            className={classes.field}
                        >{`${error.field}: `}</span>
                    )}
                    {error.what_to_do}
                </Typography>
            ))}

            {row.checks_did_not_finish && (
                <Typography variant="body1" className={classes.note}>
                    {CHECKS_DID_NOT_FINISH}
                </Typography>
            )}

            {/*
             * A row can be held for a reason this page cannot spell out -
             * an error whose wording nobody wrote. Saying so is the point:
             * a row held with nothing stated to fix is exactly the dead end
             * that asking for a person exists to get out of.
             */}
            {row.needs_a_moderator && !row.checks_did_not_finish && (
                <Typography variant="body1" className={classes.note}>
                    {NEEDS_A_PERSON}
                </Typography>
            )}

            {answer && (
                <Typography variant="body1" className={classes.answer}>
                    {answer}
                </Typography>
            )}

            <div className={classes.actions}>
                {waitingOnAPerson ? (
                    <Typography variant="body1" className={classes.note}>
                        {justFixed ? FIXED_AND_SENT : ASKED_ALREADY}
                    </Typography>
                ) : (
                    <>
                        {onFix && row.columns && (
                            <Button
                                variant="contained"
                                color="primary"
                                className={classes.fixButton}
                                onClick={() => onFix(row)}
                            >
                                Fix this row
                            </Button>
                        )}
                        <Button variant="outlined" onClick={() => onAsk(row)}>
                            {answer
                                ? 'Ask again about this row'
                                : 'Ask a person to look at this'}
                        </Button>
                    </>
                )}
            </div>
        </Paper>
    );
};

HeldRowBase.propTypes = {
    classes: object.isRequired,
    row: shape({
        id: number.isRequired,
        row_number: number,
        errors: arrayOf(shape({ what_to_do: string })).isRequired,
    }).isRequired,
    onAsk: func.isRequired,
    onFix: func,
    justFixed: bool,
};

HeldRowBase.defaultProps = {
    onFix: null,
    justFixed: false,
};

export const HeldRow = withStyles(makeHeldRowsStyles)(HeldRowBase);

const HeldRows = ({
    classes,
    listID,
    fetching,
    error,
    list,
    rows,
    removedRows,
    asking,
    message,
    sending,
    sendError,
    userHasSignedIn,
    fetchRows,
    clearRows,
    openAsk,
    editAsk,
    closeAsk,
    sendAsk,
    rowFixed,
}) => {
    const [fixing, setFixing] = useState(null);
    const [fixedIDs, setFixedIDs] = useState([]);

    /*
     * Gated on being signed in, not just guarded below it. These endpoints
     * are contributor-only, so fetching first and rendering the sign-in
     * notice afterwards would fire a request that is certain to be refused
     * and log the refusal as an error on every signed-out visit.
     */
    useEffect(() => {
        if (!userHasSignedIn) {
            return undefined;
        }
        fetchRows(listID);
        return clearRows;
    }, [listID, userHasSignedIn, fetchRows, clearRows]);

    if (!userHasSignedIn) {
        return (
            <RequireAuthNotice
                title={TITLE}
                text="Sign in to see the rows waiting on your list"
            />
        );
    }

    if (fetching && list === null) {
        return (
            <AppGrid title={TITLE}>
                <CircularProgress />
            </AppGrid>
        );
    }

    if (error) {
        return (
            <AppGrid title={TITLE}>
                <Typography className={classes.error}>
                    {Array.isArray(error) ? error.join(' ') : String(error)}
                </Typography>
            </AppGrid>
        );
    }

    return (
        <AppGrid title={list ? `${TITLE}: ${list.name}` : TITLE}>
            <Typography variant="body1" className={classes.intro}>
                {rows.length === 0 ? NOTHING_WAITING : INTRO}
            </Typography>

            {rows.map(row => (
                <HeldRow
                    key={row.id}
                    row={row}
                    onAsk={openAsk}
                    onFix={setFixing}
                    justFixed={fixedIDs.includes(row.id)}
                />
            ))}

            {removedRows.length > 0 && (
                <div className={classes.removedSection}>
                    <Typography variant="h2" className={classes.removedTitle}>
                        Removed by a moderator ({removedRows.length})
                    </Typography>
                    <Typography className={classes.intro}>
                        {REMOVED_INTRO}
                    </Typography>
                    {removedRows.map(row => (
                        <Paper key={row.id} className={classes.row}>
                            <Typography className={classes.rowHeading}>
                                Row {row.row_number}: {row.name}
                            </Typography>
                            <Typography>{row.address}</Typography>
                            <Typography className={classes.removedReason}>
                                {row.reason}
                            </Typography>
                        </Paper>
                    ))}
                </div>
            )}

            {fixing !== null && (
                <FixHeldRowDialog
                    listID={listID}
                    row={fixing}
                    onClose={() => setFixing(null)}
                    onSaved={rowFixed}
                    onFixed={fixed => {
                        rowFixed(fixed);
                        setFixedIDs([...fixedIDs, fixed.id]);
                        setFixing(null);
                    }}
                />
            )}

            <AskAboutRowDialog
                row={asking}
                message={message}
                sending={sending}
                error={sendError}
                onEdit={editAsk}
                onClose={closeAsk}
                onConfirm={(itemID, text) => sendAsk(listID, itemID, text)}
            />
        </AppGrid>
    );
};

HeldRows.defaultProps = {
    error: null,
    removedRows: [],
    sendError: null,
    list: null,
    asking: null,
};

HeldRows.propTypes = {
    classes: object.isRequired,
    listID: string.isRequired,
    fetching: bool.isRequired,
    error: arrayOf(string),
    list: shape({ name: string }),
    rows: arrayOf(shape({ id: number })).isRequired,
    removedRows: arrayOf(shape({ id: number, reason: string })),
    asking: shape({ id: number }),
    message: string.isRequired,
    sending: bool.isRequired,
    sendError: arrayOf(string),
    userHasSignedIn: bool.isRequired,
    fetchRows: func.isRequired,
    clearRows: func.isRequired,
    openAsk: func.isRequired,
    editAsk: func.isRequired,
    closeAsk: func.isRequired,
    sendAsk: func.isRequired,
    rowFixed: func.isRequired,
};

function mapStateToProps(
    {
        heldRows: {
            fetching,
            error,
            list,
            rows,
            removedRows,
            asking,
            message,
            sending,
            sendError,
        },
        auth: {
            user: { user },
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
        list,
        rows,
        removedRows,
        asking,
        message,
        sending,
        sendError,
        userHasSignedIn: !user.isAnon,
    };
}

function mapDispatchToProps(dispatch) {
    return {
        fetchRows: listID => dispatch(fetchHeldRows(listID)),
        clearRows: () => dispatch(abandonHeldRows()),
        openAsk: row => dispatch(openRowReviewRequest(row)),
        editAsk: value => dispatch(editRowReviewRequest(value)),
        closeAsk: () => dispatch(closeRowReviewRequest()),
        sendAsk: (listID, itemID, message) =>
            dispatch(askAboutRow(listID, itemID, message)),
        rowFixed: row => dispatch(replaceHeldRow(row)),
    };
}

export default connect(
    mapStateToProps,
    mapDispatchToProps,
)(withStyles(makeHeldRowsStyles)(HeldRows));
