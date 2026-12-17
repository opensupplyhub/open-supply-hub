import React from 'react';
import { arrayOf, bool, func, number, shape, string } from 'prop-types';
import Button from '@material-ui/core/Button';
import CircularProgress from '@material-ui/core/CircularProgress';
import Dialog from '@material-ui/core/Dialog';
import DialogActions from '@material-ui/core/DialogActions';
import DialogContent from '@material-ui/core/DialogContent';
import DialogTitle from '@material-ui/core/DialogTitle';
import TextField from '@material-ui/core/TextField';
import Typography from '@material-ui/core/Typography';

/*
 * Asking a person to look at a held row.
 *
 * The dialog says plainly that this does not put the row up, because the
 * natural reading of "ask a person to look at this" is that the row is now
 * under appeal and may go live - and it will not. It goes up when the thing
 * holding it is gone, and not before.
 */
const NOT_AN_APPEAL =
    'This does not put the row on Open Supply Hub. It stays where it is ' +
    'until a moderator agrees with you, and they will reply here either ' +
    'way. If you would rather fix the row yourself, that works too and is ' +
    'usually faster.';

/*
 * What `raise_request` will accept. Enforced here as well as there so that
 * a long message is cut while it is being written rather than refused as a
 * generic failure after the contributor has pressed Send, with nothing to
 * say that length was the problem.
 */
const MAX_MESSAGE_LENGTH = 2000;

const styles = Object.freeze({
    held: Object.freeze({ margin: '12px 0' }),
    field: Object.freeze({ marginTop: '12px' }),
    note: Object.freeze({ marginTop: '12px', fontStyle: 'italic' }),
    error: Object.freeze({ color: '#b00020', marginTop: '8px' }),
});

const AskAboutRowDialog = ({
    row,
    message,
    sending,
    error,
    onEdit,
    onClose,
    onConfirm,
}) => {
    if (row === null) {
        return null;
    }

    const canSend = message.trim() !== '' && !sending;

    return (
        <Dialog open onClose={onClose} maxWidth="sm" fullWidth>
            <DialogTitle>{`Ask about row ${row.row_number}`}</DialogTitle>
            <DialogContent>
                <Typography variant="body1">
                    {`${row.name || '(no name)'} - ${row.address}`}
                </Typography>
                {row.errors.map(rowError => (
                    <Typography
                        key={`${rowError.code}-${rowError.field || ''}`}
                        variant="body1"
                        style={styles.held}
                    >
                        {rowError.what_to_do}
                    </Typography>
                ))}
                <TextField
                    label="What should a moderator know about this row?"
                    value={message}
                    onChange={event => onEdit(event.target.value)}
                    multiline
                    rows={5}
                    fullWidth
                    style={styles.field}
                    helperText={`${message.length} of ${MAX_MESSAGE_LENGTH} characters`}
                    inputProps={{
                        maxLength: MAX_MESSAGE_LENGTH,
                        'aria-label':
                            'What should a moderator know about this row?',
                    }}
                />
                <Typography variant="body1" style={styles.note}>
                    {NOT_AN_APPEAL}
                </Typography>
                {error && (
                    <Typography style={styles.error}>
                        {Array.isArray(error) ? error.join(' ') : String(error)}
                    </Typography>
                )}
            </DialogContent>
            <DialogActions>
                <Button onClick={onClose} disabled={sending}>
                    Cancel
                </Button>
                <Button
                    variant="contained"
                    color="primary"
                    disabled={!canSend}
                    onClick={() => onConfirm(row.id, message)}
                >
                    Send
                </Button>
                {sending && <CircularProgress size={24} />}
            </DialogActions>
        </Dialog>
    );
};

AskAboutRowDialog.defaultProps = {
    row: null,
    error: null,
};

AskAboutRowDialog.propTypes = {
    row: shape({
        id: number.isRequired,
        row_number: number,
        errors: arrayOf(shape({ what_to_do: string })),
    }),
    message: string.isRequired,
    sending: bool.isRequired,
    error: arrayOf(string),
    onEdit: func.isRequired,
    onClose: func.isRequired,
    onConfirm: func.isRequired,
};

export default AskAboutRowDialog;
