import React, { useEffect, useState } from 'react';
import { func, number, oneOfType, string } from 'prop-types';
import CircularProgress from '@material-ui/core/CircularProgress';

import {
    errorText,
    fetchFeedbackEmail,
    sendFeedbackEmail,
} from '../../util/listModeration';
import { T } from './styles';
import { Btn, Callout, ErrorCallout, Field, fieldStyles, Modal } from './ui';

const styles = Object.freeze({
    loading: Object.freeze({
        display: 'flex',
        justifyContent: 'center',
        padding: '24px',
    }),
    to: Object.freeze({ fontSize: '16px', color: T.ink2, marginTop: '4px' }),
    spacer: Object.freeze({ marginLeft: 'auto' }),
});

/*
 * The feedback email on its own: written from the tags on the rows as
 * they are now, shown to the moderator, and sent when they say so.
 * Sending it does not approve or reject the list.
 */
const FeedbackEmailDialog = ({ listID, onClose, onSent }) => {
    const [loading, setLoading] = useState(true);
    const [sending, setSending] = useState(false);
    const [error, setError] = useState('');
    const [draft, setDraft] = useState({ subject: '', body: '' });
    const [failed, setFailed] = useState(false);
    const [to, setTo] = useState('');
    const [subject, setSubject] = useState('');
    const [body, setBody] = useState('');

    useEffect(() => {
        let live = true;
        fetchFeedbackEmail(listID)
            .then(email => {
                if (!live) return;
                setTo(email.to || '');
                setSubject(email.subject || '');
                setBody(email.body || '');
                setDraft({
                    subject: email.subject || '',
                    body: email.body || '',
                });
                setLoading(false);
            })
            .catch(e => {
                if (!live) return;
                // An empty form would look like an empty email.
                setFailed(true);
                setError(
                    e && e.response && e.response.status === 403
                        ? 'The email could not be written: you are not signed in as a moderator. If you signed in to another account in this browser, sign back in as a moderator and try again.'
                        : errorText(e, 'The email could not be written.'),
                );
                setLoading(false);
            });
        return () => {
            live = false;
        };
    }, [listID]);

    const send = () => {
        setSending(true);
        setError('');
        sendFeedbackEmail(listID, { subject, body })
            .then(data => onSent(data))
            .catch(e => {
                setError(errorText(e, 'The email could not be sent.'));
                setSending(false);
            });
    };

    const edited = subject !== draft.subject || body !== draft.body;
    const blocked =
        loading || sending || !to || !subject.trim() || !body.trim();

    return (
        <Modal
            title="Feedback email"
            locked={sending}
            onClose={onClose}
            footer={
                <>
                    <Btn onClick={onClose} disabled={sending}>
                        Cancel
                    </Btn>
                    <Btn
                        kind="ghost"
                        disabled={loading || sending || !edited}
                        onClick={() => {
                            setSubject(draft.subject);
                            setBody(draft.body);
                        }}
                    >
                        Reset to the generated email
                    </Btn>
                    <span style={styles.spacer} />
                    <Btn kind="primary" onClick={send} disabled={blocked}>
                        Send email
                    </Btn>
                </>
            }
        >
            <Callout icon="✉">
                Written from the tags on this list’s rows as they are now.
                Sending it does <b>not</b> approve or reject the list.
            </Callout>
            {error && <ErrorCallout>{error}</ErrorCallout>}
            {loading && (
                <div style={styles.loading}>
                    <CircularProgress />
                </div>
            )}
            {!loading && !failed && (
                <>
                    <span style={fieldStyles.label}>To</span>
                    <div style={styles.to}>
                        {to || 'This contributor has no email address.'}
                    </div>
                    <Field
                        id="list-feedback-subject"
                        label="Subject"
                        value={subject}
                        onChange={setSubject}
                    />
                    <Field
                        id="list-feedback-body"
                        label="Email"
                        value={body}
                        onChange={setBody}
                        rows={15}
                    />
                </>
            )}
        </Modal>
    );
};

FeedbackEmailDialog.propTypes = {
    listID: oneOfType([number, string]).isRequired,
    onClose: func.isRequired,
    onSent: func.isRequired,
};

export default FeedbackEmailDialog;
