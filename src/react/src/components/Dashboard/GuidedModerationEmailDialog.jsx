import React from 'react';
import { withStyles } from '@material-ui/core/styles';
import { arrayOf, bool, func, number, object, shape, string } from 'prop-types';
import Button from '@material-ui/core/Button';
import CircularProgress from '@material-ui/core/CircularProgress';
import Dialog from '@material-ui/core/Dialog';
import DialogActions from '@material-ui/core/DialogActions';
import DialogContent from '@material-ui/core/DialogContent';
import DialogTitle from '@material-ui/core/DialogTitle';
import TextField from '@material-ui/core/TextField';
import Typography from '@material-ui/core/Typography';
import { makeGuidedModerationEmailDialogStyles } from '../../util/styles';

const APPROVE = 'approve';

const approveNote = rowsNotApproved =>
    rowsNotApproved === 0
        ? 'No rows are being removed. Approving loads the whole list and ' +
          'sends this email.'
        : `${rowsNotApproved} row(s) will be removed and will not go on ` +
          'Open Supply Hub. The rest will be loaded, and this email will ' +
          'be sent.';

const REJECT_NOTE =
    'No rows from this list will be loaded. This email will be sent to the ' +
    'contributor.';

/*
 * Step 7 of guided moderation: the moderator reads the email the sender wrote,
 * edits it if they want to, and only then confirms. Nothing has happened to
 * the list at the point this opens - the decision is carried out by the
 * confirm button here, not by the button that opened it.
 */
const GuidedModerationEmailDialog = ({
    classes,
    email,
    deciding,
    decideError,
    onEdit,
    onClose,
    onConfirm,
}) => {
    const approving = email.decision === APPROVE;
    const edited =
        Boolean(email.generated) &&
        (email.subject !== email.generated.subject ||
            email.body !== email.generated.body);
    const ready =
        !email.fetching &&
        !deciding &&
        email.subject.trim() !== '' &&
        email.body.trim() !== '';

    return (
        <Dialog
            open={email.open}
            onClose={onClose}
            fullWidth
            maxWidth="md"
            /*
             * Not closeable while the decision is in flight. Cancel is
             * disabled for the same reason, and a backdrop click that got
             * round it would take the only place `decideError` is shown off
             * the screen - leaving a failed decision looking like nothing
             * had happened at all.
             */
            disableBackdropClick={deciding}
            disableEscapeKeyDown={deciding}
        >
            <DialogTitle>
                {approving
                    ? 'Approve this list and email the contributor'
                    : 'Reject this list and email the contributor'}
            </DialogTitle>
            <DialogContent>
                {email.fetching ? (
                    <CircularProgress />
                ) : (
                    <div>
                        <Typography className={classes.note}>
                            {approving
                                ? approveNote(email.rowsNotApproved)
                                : REJECT_NOTE}
                        </Typography>

                        {email.error && (
                            <Typography className={classes.error}>
                                {Array.isArray(email.error)
                                    ? email.error.join(' ')
                                    : String(email.error)}
                            </Typography>
                        )}

                        {email.codesWithoutWording.length > 0 && (
                            /*
                             * A critical error with no contributor wording is
                             * left out of the email. Saying so here is the
                             * only way a moderator finds out before sending
                             * that an error they can see is not described.
                             */
                            <Typography className={classes.warning}>
                                {'These errors are on the list but have no ' +
                                    'contributor wording, so they are not ' +
                                    `described below: ${email.codesWithoutWording.join(
                                        ', ',
                                    )}.`}
                            </Typography>
                        )}

                        <TextField
                            label="Subject"
                            value={email.subject}
                            onChange={event =>
                                onEdit('subject', event.target.value)
                            }
                            fullWidth
                            className={classes.field}
                            inputProps={{ 'aria-label': 'Email subject' }}
                        />
                        <TextField
                            label="Message"
                            value={email.body}
                            onChange={event =>
                                onEdit('body', event.target.value)
                            }
                            fullWidth
                            multiline
                            rows={18}
                            className={classes.field}
                            inputProps={{ 'aria-label': 'Email message' }}
                        />

                        {decideError && (
                            <Typography className={classes.error}>
                                {Array.isArray(decideError)
                                    ? decideError.join(' ')
                                    : String(decideError)}
                            </Typography>
                        )}
                    </div>
                )}
            </DialogContent>
            <DialogActions>
                {edited && (
                    <Typography variant="caption">
                        Edited from the generated email.
                    </Typography>
                )}
                <div className={classes.spacer} />
                {deciding && <CircularProgress size={24} />}
                <Button onClick={onClose} disabled={deciding}>
                    Cancel
                </Button>
                <Button
                    variant="contained"
                    color="primary"
                    disabled={!ready}
                    onClick={() =>
                        onConfirm(
                            email.decision,
                            email.subject,
                            email.body,
                            email.revision,
                        )
                    }
                >
                    {approving ? 'Approve and send' : 'Reject and send'}
                </Button>
            </DialogActions>
        </Dialog>
    );
};

GuidedModerationEmailDialog.defaultProps = {
    decideError: null,
};

GuidedModerationEmailDialog.propTypes = {
    classes: object.isRequired,
    email: shape({
        open: bool.isRequired,
        decision: string,
        fetching: bool.isRequired,
        error: arrayOf(string),
        subject: string.isRequired,
        body: string.isRequired,
        generated: shape({ subject: string, body: string }),
        rowsNotApproved: number.isRequired,
        codesWithoutWording: arrayOf(string).isRequired,
    }).isRequired,
    deciding: bool.isRequired,
    decideError: arrayOf(string),
    onEdit: func.isRequired,
    onClose: func.isRequired,
    onConfirm: func.isRequired,
};

export default withStyles(makeGuidedModerationEmailDialogStyles)(
    GuidedModerationEmailDialog,
);
