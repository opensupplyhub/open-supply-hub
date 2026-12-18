import React, { useEffect, useState } from 'react';
import { withStyles } from '@material-ui/core/styles';
import { arrayOf, bool, func, number, object, shape, string } from 'prop-types';
import Button from '@material-ui/core/Button';
import Dialog from '@material-ui/core/Dialog';
import DialogActions from '@material-ui/core/DialogActions';
import DialogContent from '@material-ui/core/DialogContent';
import DialogTitle from '@material-ui/core/DialogTitle';
import TextField from '@material-ui/core/TextField';
import Typography from '@material-ui/core/Typography';

import { makeAskAboutRowDialogStyles } from '../../util/styles';

const HELP =
    'This row will not go on Open Supply Hub, and removing it cannot be ' +
    'undone here. Its contributor sees the reason below.';

/*
 * The reason a moderator removes a row is what is tagged on it, so the box
 * starts with exactly that: one line per tag, its label and then the note
 * written against it. The server builds the same text when the box is sent
 * empty, so the two cannot disagree about what "the reason" is.
 */
export const reasonFromTags = tags => {
    const lines = [];
    (tags || []).forEach(tag => {
        let line = tag.label;
        if (tag.field) {
            line = `${line} (${tag.field})`;
        }
        if (tag.note) {
            line = `${line}: ${tag.note}`;
        }
        if (!lines.includes(line)) {
            lines.push(line);
        }
    });
    return lines.join('\n');
};

const RemoveRowDialog = ({ classes, row, deciding, onClose, onConfirm }) => {
    const [reason, setReason] = useState('');

    // Reset only when a different row is opened, not when its tags are
    // redrawn underneath an open dialog.
    const rowID = row ? row.id : null;
    useEffect(() => {
        setReason(row ? reasonFromTags(row.tags) : '');
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [rowID]);

    if (!row) {
        return null;
    }
    const rowNumber = row.row_index + 2;

    return (
        <Dialog open onClose={onClose} fullWidth maxWidth="sm">
            <DialogTitle>Remove row {rowNumber}</DialogTitle>
            <DialogContent style={{ overflowX: 'hidden' }}>
                <Typography className={classes.help}>{HELP}</Typography>
                <TextField
                    label="Reason"
                    value={reason}
                    onChange={event => setReason(event.target.value)}
                    multiline
                    rows={4}
                    fullWidth
                    variant="outlined"
                    margin="normal"
                    inputProps={{ 'aria-label': 'Reason', maxLength: 1000 }}
                />
            </DialogContent>
            <DialogActions>
                <Button onClick={onClose} disabled={deciding}>
                    Cancel
                </Button>
                <Button
                    variant="contained"
                    color="primary"
                    disabled={deciding}
                    onClick={() => onConfirm(reason)}
                >
                    Remove row
                </Button>
            </DialogActions>
        </Dialog>
    );
};

RemoveRowDialog.defaultProps = {
    row: null,
    deciding: false,
};

RemoveRowDialog.propTypes = {
    classes: object.isRequired,
    row: shape({
        id: number.isRequired,
        row_index: number.isRequired,
        tags: arrayOf(shape({ label: string })),
    }),
    deciding: bool,
    onClose: func.isRequired,
    onConfirm: func.isRequired,
};

export default withStyles(makeAskAboutRowDialogStyles)(RemoveRowDialog);
