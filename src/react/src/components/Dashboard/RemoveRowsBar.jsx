import React, { useState } from 'react';
import { withStyles } from '@material-ui/core/styles';
import { bool, func, number, object } from 'prop-types';
import Button from '@material-ui/core/Button';
import Dialog from '@material-ui/core/Dialog';
import DialogActions from '@material-ui/core/DialogActions';
import DialogContent from '@material-ui/core/DialogContent';
import DialogContentText from '@material-ui/core/DialogContentText';
import DialogTitle from '@material-ui/core/DialogTitle';
import Typography from '@material-ui/core/Typography';

import { makeBulkRemoveBarStyles } from '../../util/styles';
import { NOTHING_CHECKED, removeLabel } from './BulkRemoveBar';

/*
 * Removing rows from a list that has already been decided.
 *
 * The bar on an open list asks for a reason, because the reason is what
 * the contributor is sent. Here there is nothing to send - the email went
 * when the list was decided - so the bar asks for confirmation instead,
 * and the confirmation is the only place the consequence is stated.
 *
 * Worth being blunt about: for a row that is already on Open Supply Hub
 * this is not a tag change that someone reviews later. It deactivates the
 * row's matches, which is to say it takes the row back off the site.
 */
export const confirmTitle = live =>
    live ? 'Take these rows off Open Supply Hub?' : 'Remove these rows?';

export const confirmBody = (count, live) => {
    const rows = count === 1 ? 'row' : 'rows';
    if (live) {
        return (
            `${count} ${rows} will stop being shown on Open Supply Hub. ` +
            'The contributor was told this list was approved and has ' +
            'already had their feedback email, so nothing here tells ' +
            'them why it went.'
        );
    }
    return (
        `${count} ${rows} will be removed from this list. They stop ` +
        'waiting for the contributor, and any question asked about them ' +
        'is closed.'
    );
};

export const RemoveRowsBar = ({
    classes,
    checkedCount,
    busy,
    live,
    onRemove,
}) => {
    const [asking, setAsking] = useState(false);

    const ready = checkedCount > 0 && !busy;

    const confirm = () => {
        setAsking(false);
        onRemove();
    };

    return (
        <div className={classes.bar}>
            <Typography variant="body2" className={classes.count}>
                {checkedCount === 0
                    ? NOTHING_CHECKED
                    : `${checkedCount} checked`}
            </Typography>
            <Button
                variant="contained"
                color="secondary"
                disabled={!ready}
                onClick={() => setAsking(true)}
            >
                {removeLabel(checkedCount)}
            </Button>
            <Dialog open={asking} onClose={() => setAsking(false)}>
                <DialogTitle>{confirmTitle(live)}</DialogTitle>
                <DialogContent>
                    <DialogContentText>
                        {confirmBody(checkedCount, live)}
                    </DialogContentText>
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setAsking(false)}>Cancel</Button>
                    <Button
                        variant="contained"
                        color="secondary"
                        onClick={confirm}
                    >
                        {removeLabel(checkedCount)}
                    </Button>
                </DialogActions>
            </Dialog>
        </div>
    );
};

RemoveRowsBar.defaultProps = {
    busy: false,
    live: false,
};

RemoveRowsBar.propTypes = {
    classes: object.isRequired,
    checkedCount: number.isRequired,
    busy: bool,
    live: bool,
    onRemove: func.isRequired,
};

export default withStyles(makeBulkRemoveBarStyles)(RemoveRowsBar);
