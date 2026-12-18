import React, { useEffect, useState } from 'react';
import { func, number, oneOf, oneOfType, shape, string } from 'prop-types';
import CircularProgress from '@material-ui/core/CircularProgress';

import {
    decideList,
    errorText,
    fetchDecisionEmailPreview,
    plural,
} from '../../util/listModeration';
import { T } from './styles';
import { Btn, Callout, ErrorCallout, Field, fieldStyles, Modal } from './ui';

const APPROVE = 'approve';
const REJECT = 'reject';

const styles = Object.freeze({
    loading: Object.freeze({
        display: 'flex',
        justifyContent: 'center',
        padding: '24px',
    }),
    to: Object.freeze({ fontSize: '16px', color: T.ink2, marginTop: '4px' }),
    spacer: Object.freeze({ marginLeft: 'auto' }),
});

const Summary = ({ decision, counts }) => {
    if (decision === REJECT) {
        return (
            <>
                <b>No rows</b> will be loaded. The contributor gets one email
                explaining why.
            </>
        );
    }
    const out =
        (counts.remove || 0) + (counts.removed || 0) + (counts.unread || 0);
    return (
        <>
            <b>{plural(counts.load || counts.approve || 0, 'row')}</b> will be
            loaded to OS Hub and <b>{out}</b> removed. The contributor gets one
            email.
        </>
    );
};

Summary.propTypes = {
    decision: string.isRequired,
    counts: shape({ remove: number, approve: number, removed: number })
        .isRequired,
};

/*
 * The last step of guided moderation: the email built from the
 * critical error tags on the rows that are not being approved, for the
 * moderator to read and edit before anything is sent. Nothing happens
 * to the list until they confirm here.
 */
const DecisionDialog = ({ listID, decision, counts, onClose, onDecided }) => {
    const [loading, setLoading] = useState(true);
    const [sending, setSending] = useState(false);
    const [error, setError] = useState('');
    const [draft, setDraft] = useState({ subject: '', body: '' });
    const [to, setTo] = useState('');
    const [subject, setSubject] = useState('');
    const [body, setBody] = useState('');
    const [reason, setReason] = useState('');

    useEffect(() => {
        let live = true;
        setLoading(true);
        setError('');
        fetchDecisionEmailPreview(listID, decision)
            .then(preview => {
                if (!live) return;
                setTo(preview.to || '');
                setSubject(preview.subject || '');
                setBody(preview.body || '');
                setDraft({
                    subject: preview.subject || '',
                    body: preview.body || '',
                });
                setLoading(false);
            })
            .catch(e => {
                if (!live) return;
                setError(errorText(e, 'The email could not be prepared.'));
                setLoading(false);
            });
        return () => {
            live = false;
        };
    }, [listID, decision]);

    const confirm = () => {
        setSending(true);
        setError('');
        decideList(listID, { decision, subject, body, reason })
            .then(data => onDecided(data))
            .catch(e => {
                setError(errorText(e, 'The decision could not be saved.'));
                setSending(false);
            });
    };

    const isReject = decision === REJECT;
    const blocked =
        loading ||
        sending ||
        !subject.trim() ||
        !body.trim() ||
        !!(isReject && !reason.trim());
    const edited = subject !== draft.subject || body !== draft.body;

    return (
        <Modal
            title={`${
                isReject ? 'Reject list' : 'Approve list'
            }: check the email`}
            locked={sending}
            onClose={onClose}
            footer={
                <>
                    <Btn onClick={onClose} disabled={sending}>
                        Back
                    </Btn>
                    <Btn
                        kind="ghost"
                        disabled={loading || sending || !edited}
                        onClick={() => {
                            setSubject(draft.subject);
                            setBody(draft.body);
                        }}
                    >
                        Reset to the generated draft
                    </Btn>
                    <span style={styles.spacer} />
                    <Btn
                        kind={isReject ? 'danger' : 'primary'}
                        onClick={confirm}
                        disabled={blocked}
                    >
                        {isReject ? 'Reject and send' : 'Approve and send'}
                    </Btn>
                </>
            }
        >
            <Callout icon="✉">
                <Summary decision={decision} counts={counts} /> This draft was
                written from the critical tags on the rows that were not
                approved. Edit anything you want before it goes.
            </Callout>
            {error && <ErrorCallout>{error}</ErrorCallout>}
            {loading ? (
                <div style={styles.loading}>
                    <CircularProgress />
                </div>
            ) : (
                <>
                    {isReject && (
                        <Field
                            id="list-moderation-reason"
                            label="Rejection reason (saved on the list)"
                            value={reason}
                            onChange={setReason}
                        />
                    )}
                    {to && (
                        <>
                            <span style={fieldStyles.label}>To</span>
                            <div style={styles.to}>{to}</div>
                        </>
                    )}
                    <Field
                        id="list-moderation-subject"
                        label="Subject"
                        value={subject}
                        onChange={setSubject}
                    />
                    <Field
                        id="list-moderation-body"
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

DecisionDialog.propTypes = {
    listID: oneOfType([number, string]).isRequired,
    decision: oneOf([APPROVE, REJECT]).isRequired,
    counts: shape({ remove: number, approve: number, removed: number })
        .isRequired,
    onClose: func.isRequired,
    onDecided: func.isRequired,
};

export default DecisionDialog;
