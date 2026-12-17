import React, { useEffect } from 'react';
import { connect } from 'react-redux';
import { arrayOf, bool, func, number, shape, string } from 'prop-types';
import Button from '@material-ui/core/Button';
import CircularProgress from '@material-ui/core/CircularProgress';
import Paper from '@material-ui/core/Paper';
import Typography from '@material-ui/core/Typography';

import AppGrid from './AppGrid';
import RequireAuthNotice from './RequireAuthNotice';
import AskAboutRowDialog from './AskAboutRowDialog';
import {
    fetchHeldRows,
    clearHeldRows,
    openRowReviewRequest,
    editRowReviewRequest,
    closeRowReviewRequest,
    askAboutRow,
} from '../actions/heldRows';

const TITLE = 'Rows waiting on you';

/*
 * What a held row is, in the contributor's terms rather than ours. The
 * distinction that matters to them is that the row has not been deleted and
 * is still theirs to fix - which is the whole difference this feature makes
 * to them, and not something they would infer from a list of errors.
 */
const INTRO =
    'These rows from your list are not on Open Supply Hub yet. They have ' +
    'not been deleted - fix what is listed against a row and it goes up ' +
    'on its own, without anyone having to approve the list again. The rest ' +
    'of your list is already live.';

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

const styles = Object.freeze({
    intro: Object.freeze({ marginBottom: '24px' }),
    /*
     * Full width, or each card sizes to its own longest line and the rows
     * render as a ragged staircase of different widths.
     */
    row: Object.freeze({
        padding: '16px',
        marginBottom: '16px',
        width: '100%',
        boxSizing: 'border-box',
    }),
    rowHeading: Object.freeze({ marginBottom: '8px' }),
    error: Object.freeze({ color: '#b00020', marginBottom: '16px' }),
    fix: Object.freeze({ marginBottom: '8px' }),
    field: Object.freeze({ fontWeight: 600 }),
    note: Object.freeze({ fontStyle: 'italic', marginTop: '8px' }),
    answer: Object.freeze({
        marginTop: '12px',
        padding: '12px',
        background: '#f5f5f5',
        borderLeft: '3px solid #ccc',
        whiteSpace: 'pre-wrap',
    }),
    actions: Object.freeze({ marginTop: '12px' }),
});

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

export const HeldRow = ({ row, onAsk }) => {
    const request = row.review_request || null;
    const answer = answerFor(request);
    const waitingOnAPerson = request !== null && !request.outcome;

    return (
        <Paper style={styles.row}>
            <Typography variant="title" style={styles.rowHeading}>
                {`Row ${row.row_number}: ${row.name || '(no name)'}`}
            </Typography>
            <Typography variant="body1">{row.address}</Typography>

            {row.errors.map(error => (
                <Typography
                    key={`${error.code}-${error.field || ''}`}
                    variant="body1"
                    style={styles.fix}
                >
                    {error.field && (
                        <span style={styles.field}>{`${error.field}: `}</span>
                    )}
                    {error.what_to_do}
                </Typography>
            ))}

            {row.checks_did_not_finish && (
                <Typography variant="body1" style={styles.note}>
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
                <Typography variant="body1" style={styles.note}>
                    {NEEDS_A_PERSON}
                </Typography>
            )}

            {answer && (
                <Typography variant="body1" style={styles.answer}>
                    {answer}
                </Typography>
            )}

            <div style={styles.actions}>
                {waitingOnAPerson ? (
                    <Typography variant="body1" style={styles.note}>
                        {ASKED_ALREADY}
                    </Typography>
                ) : (
                    <Button variant="outlined" onClick={() => onAsk(row)}>
                        {answer
                            ? 'Ask again about this row'
                            : 'Ask a person to look at this'}
                    </Button>
                )}
            </div>
        </Paper>
    );
};

HeldRow.propTypes = {
    row: shape({
        id: number.isRequired,
        row_number: number,
        errors: arrayOf(shape({ what_to_do: string })).isRequired,
    }).isRequired,
    onAsk: func.isRequired,
};

const HeldRows = ({
    listID,
    fetching,
    error,
    list,
    rows,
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
}) => {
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
                <Typography style={styles.error}>
                    {Array.isArray(error) ? error.join(' ') : String(error)}
                </Typography>
            </AppGrid>
        );
    }

    return (
        <AppGrid title={list ? `${TITLE}: ${list.name}` : TITLE}>
            <Typography variant="body1" style={styles.intro}>
                {rows.length === 0 ? NOTHING_WAITING : INTRO}
            </Typography>

            {rows.map(row => (
                <HeldRow key={row.id} row={row} onAsk={openAsk} />
            ))}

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
    sendError: null,
    list: null,
    asking: null,
};

HeldRows.propTypes = {
    listID: string.isRequired,
    fetching: bool.isRequired,
    error: arrayOf(string),
    list: shape({ name: string }),
    rows: arrayOf(shape({ id: number })).isRequired,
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
};

function mapStateToProps(
    {
        heldRows: {
            fetching,
            error,
            list,
            rows,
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
        clearRows: () => dispatch(clearHeldRows()),
        openAsk: row => dispatch(openRowReviewRequest(row)),
        editAsk: value => dispatch(editRowReviewRequest(value)),
        closeAsk: () => dispatch(closeRowReviewRequest()),
        sendAsk: (listID, itemID, message) =>
            dispatch(askAboutRow(listID, itemID, message)),
    };
}

export default connect(mapStateToProps, mapDispatchToProps)(HeldRows);
