import React, { useState } from 'react';
import { withStyles } from '@material-ui/core/styles';
import { arrayOf, func, number, object, shape, string } from 'prop-types';
import Button from '@material-ui/core/Button';
import CircularProgress from '@material-ui/core/CircularProgress';
import Dialog from '@material-ui/core/Dialog';
import DialogActions from '@material-ui/core/DialogActions';
import DialogContent from '@material-ui/core/DialogContent';
import DialogTitle from '@material-ui/core/DialogTitle';
import TextField from '@material-ui/core/TextField';
import Typography from '@material-ui/core/Typography';

import apiRequest from '../util/apiRequest';
import { makeFixHeldRowURL } from '../util/util';
import { makeAskAboutRowDialogStyles } from '../util/styles';

/*
 * Said before the contributor types anything, because the natural reading
 * of "fix this row" is that fixing it puts it up. It does not: nothing
 * checks the new value, so a moderator looks before the row goes anywhere.
 */
const NOT_A_RELEASE =
    'Saving sends this row to a moderator with your changes. It goes on ' +
    'Open Supply Hub once they have checked it.';

const NOTHING_CHANGED = 'Change at least one value before saving.';

/*
 * The edit was saved, but the quick checks that run straight away still
 * find a problem, so no moderator has been asked to look yet.
 */
const stillFound = labels =>
    `Your change is saved, but our checks still find: ${labels.join(
        ', ',
    )}. Fix that and save again, or close this and ask a person to look ` +
    'if you think it is wrong.';

// Values long enough to need more than one line to read in full.
const LONG_VALUE = 40;

const label = column => column.replace(/_/g, ' ');

const errorText = err => {
    const detail = err?.response?.data?.detail;
    return detail || 'An error prevented saving that row.';
};

const FixHeldRowDialog = ({
    classes,
    listID,
    row,
    onClose,
    onFixed,
    onSaved,
}) => {
    const [saved, setSaved] = useState(null);
    const columns = saved || (row && row.columns) || {};
    const [values, setValues] = useState(columns);
    const [saving, setSaving] = useState(false);
    const [error, setError] = useState(null);

    if (row === null) {
        return null;
    }

    const changed = Object.keys(columns).filter(
        column => (values[column] || '') !== (columns[column] || ''),
    );
    const flagged = new Set(row.errors.map(rowError => rowError.field));

    const save = () => {
        if (changed.length === 0) {
            setError(NOTHING_CHANGED);
            return;
        }
        setSaving(true);
        setError(null);
        apiRequest
            .post(makeFixHeldRowURL(listID), {
                item_id: row.id,
                values: changed.reduce(
                    (acc, column) => ({ ...acc, [column]: values[column] }),
                    {},
                ),
            })
            .then(({ data }) => {
                if (data.sent) {
                    onFixed(data.row);
                    return;
                }
                // Saved, not sent: keep the dialog open on the saved
                // values so the contributor can finish the fix.
                onSaved(data.row);
                setSaved(data.row.columns || {});
                setSaving(false);
                setError(stillFound(data.still_found || []));
            })
            .catch(err => {
                setSaving(false);
                setError(errorText(err));
            });
    };

    return (
        <Dialog open onClose={onClose} maxWidth="md" fullWidth>
            <DialogTitle>{`Fix row ${row.row_number}`}</DialogTitle>
            <DialogContent>
                {row.errors.map(rowError => (
                    <Typography
                        key={`${rowError.code}-${rowError.field || ''}`}
                        variant="body1"
                        className={classes.held}
                    >
                        {rowError.what_to_do}
                    </Typography>
                ))}
                {Object.keys(columns).map(column => {
                    const value = values[column] || '';
                    const long =
                        value.length > LONG_VALUE ||
                        column === 'name' ||
                        column === 'address';
                    return (
                        <TextField
                            key={column}
                            label={
                                flagged.has(column)
                                    ? `${label(column)} (needs fixing)`
                                    : label(column)
                            }
                            value={value}
                            onChange={event =>
                                setValues({
                                    ...values,
                                    [column]: event.target.value,
                                })
                            }
                            multiline={long}
                            fullWidth
                            disabled={saving}
                            className={classes.field}
                            inputProps={{ 'aria-label': label(column) }}
                        />
                    );
                })}
                <Typography variant="body1" className={classes.note}>
                    {NOT_A_RELEASE}
                </Typography>
                {error && (
                    <Typography className={classes.error}>{error}</Typography>
                )}
            </DialogContent>
            <DialogActions>
                <Button onClick={onClose} disabled={saving}>
                    Cancel
                </Button>
                <Button
                    variant="contained"
                    color="primary"
                    disabled={saving}
                    onClick={save}
                >
                    Save and send to a moderator
                </Button>
                {saving && <CircularProgress size={24} />}
            </DialogActions>
        </Dialog>
    );
};

FixHeldRowDialog.defaultProps = {
    row: null,
};

FixHeldRowDialog.propTypes = {
    classes: object.isRequired,
    listID: string.isRequired,
    row: shape({
        id: number.isRequired,
        row_number: number,
        columns: object,
        errors: arrayOf(shape({ what_to_do: string })),
    }),
    onClose: func.isRequired,
    onFixed: func.isRequired,
    onSaved: func.isRequired,
};

export default withStyles(makeAskAboutRowDialogStyles)(FixHeldRowDialog);
