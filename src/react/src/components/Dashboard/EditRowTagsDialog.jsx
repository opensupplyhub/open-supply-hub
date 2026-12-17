import React, { useState } from 'react';
import { withStyles } from '@material-ui/core/styles';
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
import Chip from '@material-ui/core/Chip';
import CircularProgress from '@material-ui/core/CircularProgress';
import Dialog from '@material-ui/core/Dialog';
import DialogActions from '@material-ui/core/DialogActions';
import DialogContent from '@material-ui/core/DialogContent';
import DialogTitle from '@material-ui/core/DialogTitle';
import MenuItem from '@material-ui/core/MenuItem';
import Select from '@material-ui/core/Select';
import Typography from '@material-ui/core/Typography';
import { makeEditRowTagsDialogStyles } from '../../util/styles';
import { fileRowNumber } from './guidedModerationSorting';

/*
 * What a moderator is actually deciding, said once where the decision is
 * made. Which section a row sits in is derived from its tags, so this is
 * not a detail of the page - it is the rule the whole page runs on.
 */
const SECTION_RULE =
    'A row carrying a critical error is a row to remove. Take away its ' +
    'last critical error and it moves to the rows to approve; add one and ' +
    'it moves back.';

const SETTLED =
    'This row has already gone out, so its errors can no longer be changed.';

/*
 * Why a row comes back without a verdict, in a moderator's terms.
 *
 * It is worth saying plainly, because the failure is invisible from here
 * and reads as the checks having found nothing. The deterministic rules
 * run per row and almost always report; the judgment pass runs in batches
 * against a model, and a batch that times out, is rate-limited or returns
 * something unparseable leaves every row in it unjudged. So it is a
 * property of the batch, not of the row - which is exactly why running the
 * checks again on those rows alone usually resolves it, and why a row that
 * keeps coming back unjudged is a sign the pipeline is unwell rather than
 * the row being peculiar.
 */
const WHY_UNFINISHED =
    'This happens when the batch this row was judged in did not come ' +
    'back - usually a timeout, a rate limit, or a reply the pipeline ' +
    'could not read. It is a property of the batch rather than of this ' +
    'row, which is why running the checks again on these rows alone ' +
    'usually settles it.';

/*
 * The two decisions a moderator can take on an unjudged row.
 *
 * Deliberately not "publish regardless": judging a row clean says a person
 * looked and found nothing, and the row is then treated on its tags like
 * any other - so one that also carries a critical error stays held on that
 * error. Merging the two would let one button bypass the error machinery.
 */
const DECIDE_HELP =
    'If the checks will not settle, you can give the verdict yourself. ' +
    'Judging it clean means you looked and found nothing; the row is then ' +
    'treated on its errors like any other, so a critical error still ' +
    'holds it back. Removing it takes it off the list for good.';

export const EditRowTagsDialog = ({
    classes,
    row,
    columns,
    catalog,
    editable,
    applying,
    applyError,
    onAdd,
    onRemove,
    onDecide,
    deciding,
    decideError,
    onClose,
}) => {
    const [code, setCode] = useState('');

    if (!row) {
        return null;
    }

    const held = new Set(row.tags.map(tag => tag.code));
    /*
     * A code already on the row is left out rather than shown and refused:
     * adding it again is a no-op the server collapses, so offering it
     * promises an effect that cannot happen.
     */
    const addable = catalog.filter(tag => !held.has(tag.code));

    const add = () => {
        if (!code) {
            return;
        }
        onAdd(code);
        setCode('');
    };

    return (
        <Dialog open onClose={onClose} fullWidth maxWidth="sm">
            <DialogTitle>{`Row ${fileRowNumber(row)}`}</DialogTitle>
            <DialogContent>
                <div className={classes.values}>
                    {columns.map(column => (
                        <Typography key={column} variant="body1">
                            <span
                                className={classes.label}
                            >{`${column}: `}</span>
                            {row.columns[column] || '(blank)'}
                        </Typography>
                    ))}
                </div>

                {/*
                 * Said with the errors in view, so it has to be true with
                 * errors listed beside it: the deterministic rules report
                 * as they go, and it is the judgment pass that may never
                 * come back. What is listed was found; what is missing is
                 * unknown. "Nothing has judged it" read as a flat
                 * contradiction of the tags right below.
                 */}
                {row.automated_check_incomplete && (
                    <React.Fragment>
                        <Typography variant="body1" className={classes.warning}>
                            The automated checks did not finish for this row.
                            Anything listed below was found before they stopped,
                            so it is real - but the list is not complete, and no
                            errors here would not mean the row is clean.
                        </Typography>
                        <Typography variant="body1" className={classes.prose}>
                            {WHY_UNFINISHED}
                        </Typography>
                        {editable && onDecide && (
                            <React.Fragment>
                                <Typography
                                    variant="body1"
                                    className={classes.prose}
                                >
                                    {DECIDE_HELP}
                                </Typography>
                                {decideError && (
                                    <Typography className={classes.error}>
                                        {Array.isArray(decideError)
                                            ? decideError.join(' ')
                                            : String(decideError)}
                                    </Typography>
                                )}
                                <div className={classes.decisions}>
                                    <Button
                                        variant="outlined"
                                        disabled={deciding}
                                        onClick={() => onDecide('judged_clean')}
                                    >
                                        I checked it - judge it clean
                                    </Button>
                                    <Button
                                        variant="outlined"
                                        disabled={deciding}
                                        onClick={() => onDecide('removed')}
                                    >
                                        Remove this row
                                    </Button>
                                </div>
                            </React.Fragment>
                        )}
                    </React.Fragment>
                )}

                <Typography variant="subheading" className={classes.heading}>
                    Errors on this row
                </Typography>
                {row.tags.length === 0 ? (
                    <Typography variant="body1" className={classes.empty}>
                        No errors on this row.
                    </Typography>
                ) : (
                    <div className={classes.tags}>
                        {row.tags.map(tag => (
                            <div
                                key={`${tag.code}-${tag.field}`}
                                className={classes.tagRow}
                            >
                                <Chip
                                    label={
                                        tag.field
                                            ? `${tag.label} (${tag.field})`
                                            : tag.label
                                    }
                                    color={
                                        tag.is_critical
                                            ? 'secondary'
                                            : 'default'
                                    }
                                    className={classes.chip}
                                />
                                {editable && (
                                    <Button
                                        size="small"
                                        disabled={applying}
                                        onClick={() => onRemove(tag.code)}
                                        /*
                                         * Named for the error it removes.
                                         * Several "Remove" buttons down a
                                         * dialog tell a screen reader
                                         * nothing about which is which.
                                         */
                                        aria-label={`Remove ${tag.label}`}
                                    >
                                        Remove
                                    </Button>
                                )}
                            </div>
                        ))}
                    </div>
                )}

                <Typography variant="body1" className={classes.rule}>
                    {editable ? SECTION_RULE : SETTLED}
                </Typography>

                {editable && (
                    <div className={classes.add}>
                        <Select
                            value={code}
                            onChange={event => setCode(event.target.value)}
                            displayEmpty
                            className={classes.select}
                            inputProps={{ 'aria-label': 'Error to add' }}
                            SelectDisplayProps={{
                                'aria-label': 'Error to add',
                                role: 'button',
                            }}
                        >
                            <MenuItem value="">
                                <em>Add an error</em>
                            </MenuItem>
                            {addable.map(tag => (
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
                            disabled={!code || applying}
                            onClick={add}
                        >
                            Add
                        </Button>
                        {applying && <CircularProgress size={24} />}
                    </div>
                )}

                {applyError && (
                    <Typography className={classes.error}>
                        {Array.isArray(applyError)
                            ? applyError.join(' ')
                            : String(applyError)}
                    </Typography>
                )}
            </DialogContent>
            <DialogActions>
                <Button onClick={onClose}>Done</Button>
            </DialogActions>
        </Dialog>
    );
};

EditRowTagsDialog.defaultProps = { row: null, applyError: null };

EditRowTagsDialog.propTypes = {
    classes: object.isRequired,
    row: shape({
        id: number.isRequired,
        tags: arrayOf(shape({ code: string.isRequired })).isRequired,
    }),
    columns: arrayOf(string).isRequired,
    catalog: arrayOf(shape({ code: string.isRequired })).isRequired,
    editable: bool.isRequired,
    applying: bool.isRequired,
    // The server's messages, as the page holds them.
    applyError: arrayOf(string),
    onAdd: func.isRequired,
    onRemove: func.isRequired,
    onDecide: func,
    deciding: bool,
    decideError: oneOfType([string, arrayOf(string)]),
    onClose: func.isRequired,
};

EditRowTagsDialog.defaultProps = {
    onDecide: null,
    deciding: false,
    decideError: null,
};

export default withStyles(makeEditRowTagsDialogStyles)(EditRowTagsDialog);
