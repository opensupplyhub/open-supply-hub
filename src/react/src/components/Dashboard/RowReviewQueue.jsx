import React from 'react';
import { arrayOf, func, number, shape, string } from 'prop-types';
import Button from '@material-ui/core/Button';
import Paper from '@material-ui/core/Paper';
import Table from '@material-ui/core/Table';
import TableBody from '@material-ui/core/TableBody';
import TableCell from '@material-ui/core/TableCell';
import TableHead from '@material-ui/core/TableHead';
import TableRow from '@material-ui/core/TableRow';
import Typography from '@material-ui/core/Typography';

/*
 * A contributor whose row is held can ask for a person to look at it. This
 * is that queue, for the list in front of the moderator.
 *
 * It offers one answer: leave the row where it is, with a reason. The other
 * answer - agreeing with the contributor - is made by deleting the error tag
 * in the sections below, which releases the row as a consequence of the tag
 * going. A button here that released a row without deleting the tag holding
 * it would be a second source of truth about whether the row may go out.
 */
const QUEUE_HELP =
    'These contributors have asked for a person to look at a row that is ' +
    'being held. To agree with one, delete the error tag on their row in ' +
    'the sections below - that releases the row and answers them. To ' +
    'disagree, leave the row waiting and say why.';

const styles = Object.freeze({
    section: Object.freeze({ marginBottom: '32px' }),
    heading: Object.freeze({ marginBottom: '8px' }),
    empty: Object.freeze({ padding: '16px', fontStyle: 'italic' }),
    message: Object.freeze({
        whiteSpace: 'pre-wrap',
        maxWidth: '420px',
        display: 'block',
    }),
    error: Object.freeze({ color: '#b00020', marginBottom: '8px' }),
    waited: Object.freeze({ whiteSpace: 'nowrap' }),
});

/*
 * Whole days, from the contributor's side of it. The server sends the
 * timestamp rather than a duration, and "asked today" is a truer thing to
 * show a moderator at the top of a queue than a date they have to subtract.
 */
export const daysWaiting = (askedAt, now = new Date()) => {
    const asked = new Date(askedAt);
    if (Number.isNaN(asked.getTime())) {
        return null;
    }
    return Math.max(
        0,
        Math.floor((now.getTime() - asked.getTime()) / (24 * 60 * 60 * 1000)),
    );
};

export const waitedLabel = days => {
    if (days === null) {
        return 'unknown';
    }
    if (days === 0) {
        return 'today';
    }
    return days === 1 ? '1 day' : `${days} days`;
};

const RowReviewQueue = ({ requests, count, answered, error, onAnswer }) => {
    /*
     * Nothing to show on a list nobody has asked about - which is most of
     * them - but once this moderator has answered something the section
     * stays, saying so. Vanishing on the last answer would read as the
     * answer having gone nowhere.
     *
     * `error` is checked here and not only further down. A failed fetch
     * leaves the queue empty, which is the same state as "nobody asked" -
     * so hiding on empty alone would render a 500 as an all-clear, and a
     * moderator would decide the list believing nobody was waiting.
     */
    if (count === 0 && requests.length === 0 && answered === 0 && !error) {
        return null;
    }

    return (
        <div style={styles.section}>
            <Typography variant="title" style={styles.heading}>
                {`Rows a contributor has asked about (${requests.length})`}
            </Typography>
            <Typography variant="body1" style={styles.heading}>
                {QUEUE_HELP}
            </Typography>
            {error && (
                <Typography style={styles.error}>
                    {`${
                        Array.isArray(error) ? error.join(' ') : String(error)
                    } Until this loads, treat this list as though someone may `}
                    be waiting.
                </Typography>
            )}
            <Paper>
                {requests.length === 0 ? (
                    <Typography style={styles.empty}>
                        {(() => {
                            if (error) {
                                return 'The review requests could not be read, so this is not a list of them.';
                            }
                            if (answered > 0) {
                                return `Answered. ${
                                    count === 0
                                        ? 'Nothing else'
                                        : `${count} more row(s)`
                                } on this list is waiting.`;
                            }
                            return 'Nothing is waiting for an answer.';
                        })()}
                    </Typography>
                ) : (
                    <Table>
                        <TableHead>
                            <TableRow>
                                <TableCell>Row</TableCell>
                                <TableCell>Facility</TableCell>
                                <TableCell>Held by</TableCell>
                                <TableCell>What they said</TableCell>
                                <TableCell>Waiting</TableCell>
                                <TableCell>Answer</TableCell>
                            </TableRow>
                        </TableHead>
                        <TableBody>
                            {requests.map(request => (
                                <TableRow key={request.id}>
                                    <TableCell>{request.row_number}</TableCell>
                                    <TableCell>
                                        {request.name || '(no name)'}
                                        <br />
                                        {request.address}
                                    </TableCell>
                                    <TableCell>
                                        {/*
                                         * The codes, not the contributor
                                         * wording: this is the moderator's
                                         * view, and they are deciding about
                                         * the tag itself.
                                         */}
                                        {request.codes.length === 0
                                            ? 'checks did not finish'
                                            : request.codes.join(', ')}
                                    </TableCell>
                                    <TableCell>
                                        <span style={styles.message}>
                                            {request.message}
                                        </span>
                                    </TableCell>
                                    <TableCell style={styles.waited}>
                                        {waitedLabel(
                                            daysWaiting(request.created_at),
                                        )}
                                    </TableCell>
                                    <TableCell>
                                        <Button
                                            variant="outlined"
                                            onClick={() => onAnswer(request)}
                                        >
                                            Keep waiting
                                        </Button>
                                    </TableCell>
                                </TableRow>
                            ))}
                        </TableBody>
                    </Table>
                )}
            </Paper>
        </div>
    );
};

RowReviewQueue.defaultProps = {
    error: null,
    answered: 0,
};

RowReviewQueue.propTypes = {
    requests: arrayOf(
        shape({
            id: number.isRequired,
            item_id: number.isRequired,
            row_number: number,
            message: string,
            created_at: string,
            codes: arrayOf(string),
        }),
    ).isRequired,
    count: number.isRequired,
    // Answered here, in this sitting - not a total from the server.
    answered: number,
    error: arrayOf(string),
    onAnswer: func.isRequired,
};

export default RowReviewQueue;
