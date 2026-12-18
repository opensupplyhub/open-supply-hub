import React, { useEffect, useState } from 'react';
import { withStyles } from '@material-ui/core/styles';
import { func, object, string } from 'prop-types';
import Button from '@material-ui/core/Button';
import CircularProgress from '@material-ui/core/CircularProgress';
import Dialog from '@material-ui/core/Dialog';
import DialogActions from '@material-ui/core/DialogActions';
import DialogContent from '@material-ui/core/DialogContent';
import DialogTitle from '@material-ui/core/DialogTitle';
import TextField from '@material-ui/core/TextField';
import Typography from '@material-ui/core/Typography';

import apiRequest from '../../util/apiRequest';
import { makeHeldRowsFeedbackURL } from '../../util/util';
import { makeAskAboutRowDialogStyles } from '../../util/styles';

/*
 * Said in the dialog because "send feedback" on a moderation page reads as
 * a decision, and this is not one: the list is already approved and no row
 * moves when the email goes.
 */
const WHAT_THIS_DOES =
    'This emails the contributor the rows still held on their list, why, ' +
    'and a link to fix them. It does not change the list or any row.';

const detailOf = (err, fallback) => err?.response?.data?.detail || fallback;

const HeldRowsFeedbackDialog = ({ classes, listID, onClose, onSent }) => {
    const [loading, setLoading] = useState(true);
    const [subject, setSubject] = useState('');
    const [body, setBody] = useState('');
    const [sending, setSending] = useState(false);
    const [error, setError] = useState(null);
    // No draft means no form: an empty box under a failed load invites the
    // moderator to write and send an email the page knows nothing about.
    const [failed, setFailed] = useState(false);

    useEffect(() => {
        let live = true;
        apiRequest
            .get(makeHeldRowsFeedbackURL(listID))
            .then(({ data }) => {
                if (!live) return;
                setSubject(data.subject);
                setBody(data.body);
                setLoading(false);
            })
            .catch(err => {
                if (!live) return;
                setFailed(true);
                setLoading(false);
                setError(
                    detailOf(err, 'An error prevented writing the email.'),
                );
            });
        return () => {
            live = false;
        };
    }, [listID]);

    const send = () => {
        setSending(true);
        setError(null);
        apiRequest
            .post(makeHeldRowsFeedbackURL(listID), { subject, body })
            .then(({ data }) => onSent(data))
            .catch(err => {
                setSending(false);
                setError(
                    detailOf(err, 'An error prevented sending the email.'),
                );
            });
    };

    const canSend =
        !loading &&
        !failed &&
        !sending &&
        subject.trim() !== '' &&
        body.trim() !== '';

    return (
        <Dialog open onClose={onClose} maxWidth="md" fullWidth>
            <DialogTitle>Send feedback to contributor</DialogTitle>
            <DialogContent>
                {loading && <CircularProgress size={24} />}
                {!loading && !failed && (
                    <React.Fragment>
                        <Typography variant="body1">
                            {WHAT_THIS_DOES}
                        </Typography>
                        <TextField
                            label="Subject"
                            value={subject}
                            onChange={event => setSubject(event.target.value)}
                            fullWidth
                            disabled={sending}
                            className={classes.field}
                            inputProps={{ 'aria-label': 'Subject' }}
                        />
                        <TextField
                            label="Email"
                            value={body}
                            onChange={event => setBody(event.target.value)}
                            multiline
                            rows={16}
                            fullWidth
                            disabled={sending}
                            className={classes.field}
                            inputProps={{ 'aria-label': 'Email' }}
                        />
                    </React.Fragment>
                )}
                {error && (
                    <Typography className={classes.error}>{error}</Typography>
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
                    onClick={send}
                >
                    Send email
                </Button>
                {sending && <CircularProgress size={24} />}
            </DialogActions>
        </Dialog>
    );
};

HeldRowsFeedbackDialog.propTypes = {
    classes: object.isRequired,
    listID: string.isRequired,
    onClose: func.isRequired,
    onSent: func.isRequired,
};

export default withStyles(makeAskAboutRowDialogStyles)(HeldRowsFeedbackDialog);
