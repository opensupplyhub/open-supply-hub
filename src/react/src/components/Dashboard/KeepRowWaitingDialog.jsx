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
 * Answering a contributor by leaving their row where it is.
 *
 * The reason is required, and that is the point of the dialog rather than a
 * detail of it: "no" with nothing attached leaves the contributor with a row
 * they cannot publish and nothing to do about it, which is the position this
 * whole feature exists to get them out of.
 */
const styles = Object.freeze({
    said: Object.freeze({
        whiteSpace: 'pre-wrap',
        margin: '12px 0',
        padding: '12px',
        background: '#f5f5f5',
        borderLeft: '3px solid #ccc',
    }),
    field: Object.freeze({ marginTop: '12px' }),
    error: Object.freeze({ color: '#b00020', marginTop: '8px' }),
    note: Object.freeze({ marginTop: '12px', fontStyle: 'italic' }),
});

const NOT_AN_ANSWER =
    'This does not change the row. It stays held and off Open Supply Hub, ' +
    'and the contributor reads your reply beside it. To release the row ' +
    'instead, close this and delete the error tag holding it.';

const KeepRowWaitingDialog = ({
    request,
    response,
    saving,
    error,
    onEdit,
    onClose,
    onConfirm,
}) => {
    if (request === null) {
        return null;
    }

    const canSend = response.trim() !== '' && !saving;

    return (
        <Dialog open onClose={onClose} maxWidth="sm" fullWidth>
            <DialogTitle>
                {`Keep row ${request.row_number} waiting`}
            </DialogTitle>
            <DialogContent>
                <Typography variant="body1">
                    {`${request.name || '(no name)'} - ${request.address}`}
                </Typography>
                <Typography variant="body1" style={styles.said}>
                    {request.message}
                </Typography>
                <TextField
                    label="Why the row stays as it is"
                    value={response}
                    onChange={event => onEdit(event.target.value)}
                    multiline
                    rows={5}
                    fullWidth
                    style={styles.field}
                    inputProps={{ 'aria-label': 'Why the row stays as it is' }}
                />
                <Typography variant="body1" style={styles.note}>
                    {NOT_AN_ANSWER}
                </Typography>
                {error && (
                    <Typography style={styles.error}>
                        {Array.isArray(error) ? error.join(' ') : String(error)}
                    </Typography>
                )}
            </DialogContent>
            <DialogActions>
                <Button onClick={onClose} disabled={saving}>
                    Cancel
                </Button>
                <Button
                    variant="contained"
                    color="primary"
                    disabled={!canSend}
                    onClick={() => onConfirm(request.item_id, response)}
                >
                    Keep waiting
                </Button>
                {saving && <CircularProgress size={24} />}
            </DialogActions>
        </Dialog>
    );
};

KeepRowWaitingDialog.defaultProps = {
    request: null,
    error: null,
};

KeepRowWaitingDialog.propTypes = {
    request: shape({
        item_id: number.isRequired,
        row_number: number,
        message: string,
    }),
    response: string.isRequired,
    saving: bool.isRequired,
    error: arrayOf(string),
    onEdit: func.isRequired,
    onClose: func.isRequired,
    onConfirm: func.isRequired,
};

export default KeepRowWaitingDialog;
