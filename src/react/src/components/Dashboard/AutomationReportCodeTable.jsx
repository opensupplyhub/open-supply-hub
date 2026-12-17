import React from 'react';
import { arrayOf, bool, func, number, shape, string } from 'prop-types';
import Table from '@material-ui/core/Table';
import TableBody from '@material-ui/core/TableBody';
import TableCell from '@material-ui/core/TableCell';
import TableHead from '@material-ui/core/TableHead';
import TableRow from '@material-ui/core/TableRow';
import Typography from '@material-ui/core/Typography';

/*
 * Per error code: what the checks did with it, and what people did about
 * that.
 *
 * The two human columns are deliberately never added together. A moderator
 * who deletes a tag in answer to a contributor's request writes an override
 * *and* closes that request as upheld - one person disagreeing about one row
 * once, recorded by two mechanisms. A "total disagreements" column would
 * double it, and would do so hardest for the codes being disputed most,
 * which are the ones somebody is most likely to act on.
 */
const NOT_A_TOTAL =
    'A moderator answering a contributor by deleting the tag appears in ' +
    'both “moderator deleted” and “upheld”: one disagreement recorded ' +
    'twice. The columns are not added together here, and should not be ' +
    'added together anywhere else.';

/*
 * `applied_now` is current state in a report that is otherwise history, and
 * it is the number most likely to be mistaken for a denominator. The next
 * run of the checks rewrites every tag it counts.
 */
const STANDING_NOW =
    'Tags standing right now on lists uploaded in this window. The next ' +
    'run of the checks rewrites them, so this is not what a deletion ' +
    'count should be divided by.';

const NOTHING_TOUCHED =
    'Nobody has added, deleted or challenged an error code in this ' +
    'window. That is not the same as the checks being right - it is ' +
    'nobody having said otherwise, which on a quiet month is also what ' +
    'nobody looking produces.';

const styles = Object.freeze({
    note: Object.freeze({
        fontStyle: 'italic',
        marginBottom: '12px',
    }),
    retired: Object.freeze({ color: '#666' }),
    numeric: Object.freeze({ textAlign: 'right' }),
    toggle: Object.freeze({
        background: 'none',
        border: 'none',
        padding: 0,
        color: '#1a73e8',
        cursor: 'pointer',
        font: 'inherit',
        textDecoration: 'underline',
    }),
});

export const touchedByAHuman = row =>
    Boolean(row.moderator_deleted || row.moderator_added || row.challenged);

/*
 * What a code is, in one word, for a reader who has not memorised the
 * catalog. A retired entry still has to appear: its history is why it was
 * retired, and dropping it would make the record of that disappear with it.
 */
export const describeCode = row => {
    if (!row.is_active) {
        return 'retired';
    }
    return row.is_critical ? 'holds the row' : 'suggestion';
};

const AutomationReportCodeTable = ({
    codes,
    showEveryCode,
    onToggleEveryCode,
}) => {
    const touched = codes.filter(touchedByAHuman);
    const shown = showEveryCode ? codes : touched;
    const hidden = codes.length - touched.length;

    return (
        <>
            <Typography variant="body1" style={styles.note}>
                {NOT_A_TOTAL}
            </Typography>
            <Typography variant="body1" style={styles.note}>
                {STANDING_NOW}
            </Typography>

            {touched.length === 0 && !showEveryCode && (
                <Typography variant="body1" style={styles.note}>
                    {NOTHING_TOUCHED}
                </Typography>
            )}

            {hidden > 0 && (
                <Typography variant="body1" style={styles.note}>
                    <button
                        type="button"
                        style={styles.toggle}
                        onClick={onToggleEveryCode}
                    >
                        {showEveryCode
                            ? 'Show only codes someone acted on'
                            : `Show all ${codes.length} codes, including the ${hidden} nobody acted on`}
                    </button>
                </Typography>
            )}

            <Table>
                <TableHead>
                    <TableRow>
                        <TableCell>Code</TableCell>
                        <TableCell>Kind</TableCell>
                        <TableCell style={styles.numeric}>
                            Standing now
                        </TableCell>
                        <TableCell style={styles.numeric}>
                            Moderator deleted
                        </TableCell>
                        <TableCell style={styles.numeric}>
                            Moderator added
                        </TableCell>
                        <TableCell style={styles.numeric}>Challenged</TableCell>
                        <TableCell style={styles.numeric}>Upheld</TableCell>
                        <TableCell style={styles.numeric}>Refused</TableCell>
                    </TableRow>
                </TableHead>
                <TableBody>
                    {shown.map(row => (
                        <TableRow key={row.code}>
                            <TableCell>
                                <div>{row.label}</div>
                                <div style={styles.retired}>{row.code}</div>
                            </TableCell>
                            <TableCell style={styles.retired}>
                                {describeCode(row)}
                            </TableCell>
                            <TableCell style={styles.numeric}>
                                {row.applied_now}
                            </TableCell>
                            <TableCell style={styles.numeric}>
                                {row.moderator_deleted}
                            </TableCell>
                            <TableCell style={styles.numeric}>
                                {row.moderator_added}
                            </TableCell>
                            <TableCell style={styles.numeric}>
                                {row.challenged}
                            </TableCell>
                            <TableCell style={styles.numeric}>
                                {row.challenge_upheld}
                            </TableCell>
                            <TableCell style={styles.numeric}>
                                {row.challenge_refused}
                            </TableCell>
                        </TableRow>
                    ))}
                </TableBody>
            </Table>
        </>
    );
};

AutomationReportCodeTable.propTypes = {
    codes: arrayOf(
        shape({
            code: string.isRequired,
            label: string,
            is_critical: bool,
            is_active: bool,
            applied_now: number,
            moderator_deleted: number,
            moderator_added: number,
            challenged: number,
            challenge_upheld: number,
            challenge_refused: number,
        }),
    ).isRequired,
    showEveryCode: bool.isRequired,
    onToggleEveryCode: func.isRequired,
};

export default AutomationReportCodeTable;
