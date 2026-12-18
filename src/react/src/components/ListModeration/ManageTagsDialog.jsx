import React, { useEffect, useState } from 'react';
import { bool, func, object, string } from 'prop-types';
import CircularProgress from '@material-ui/core/CircularProgress';

import {
    REMOVED_TAG,
    errorText,
    fetchListModerationConfig,
    saveListEmailTemplate,
    saveListErrorTag,
} from '../../util/listModeration';
import { T, card } from './styles';
import { Btn, ErrorCallout, Field, Modal, Seg } from './ui';

const TEMPLATE_TITLES = Object.freeze({
    approve: 'Approved (some rows may have been removed)',
    reject: 'Rejected',
    auto: 'Auto-approved (some rows may be pending)',
});

const styles = Object.freeze({
    panel: Object.freeze({
        padding: '4px 16px 14px',
        marginBottom: '14px',
        borderWidth: '1px',
        borderStyle: 'solid',
        borderColor: T.line,
        borderRadius: T.radius,
        background: T.surface,
    }),
    panelHeader: Object.freeze({
        display: 'flex',
        flexWrap: 'wrap',
        alignItems: 'flex-end',
        gap: '12px',
    }),
    code: Object.freeze({
        fontFamily: T.mono,
        fontSize: '13px',
        color: T.ink3,
        paddingBottom: '10px',
    }),
    switches: Object.freeze({
        display: 'flex',
        flexWrap: 'wrap',
        gap: '6px 18px',
        marginTop: '10px',
    }),
    toggle: Object.freeze({
        display: 'inline-flex',
        alignItems: 'center',
        gap: '7px',
        fontSize: '16px',
        color: T.ink2,
        cursor: 'pointer',
    }),
    checkbox: Object.freeze({
        width: '15px',
        height: '15px',
        margin: 0,
        accentColor: T.purple,
    }),
    footer: Object.freeze({
        display: 'flex',
        alignItems: 'center',
        gap: '12px',
        marginTop: '12px',
    }),
    saved: Object.freeze({ color: T.approve, fontSize: '15px' }),
    failed: Object.freeze({ color: T.remove, fontSize: '15px' }),
    help: Object.freeze({
        fontSize: '16px',
        color: T.ink2,
        margin: '0 0 14px',
        maxWidth: '75ch',
    }),
    subheading: Object.freeze({
        fontSize: '20px',
        fontWeight: 900,
        margin: '18px 0 8px',
    }),
    loading: Object.freeze({
        display: 'flex',
        justifyContent: 'center',
        padding: '24px',
    }),
    tabs: Object.freeze({
        padding: '10px 20px',
        borderBottom: `1px solid ${T.line}`,
        background: T.surface2,
    }),
});

const codeFromLabel = label =>
    label
        .toLowerCase()
        .replace(/[^a-z0-9]+/g, '_')
        .replace(/^_+|_+$/g, '');

const Toggle = ({ id, label, checked, disabled, onChange }) => (
    <label htmlFor={id} style={styles.toggle}>
        <input
            id={id}
            type="checkbox"
            style={styles.checkbox}
            checked={checked}
            disabled={disabled}
            onChange={e => onChange(e.target.checked)}
        />
        {label}
    </label>
);

Toggle.defaultProps = { disabled: false };

Toggle.propTypes = {
    id: string.isRequired,
    label: string.isRequired,
    checked: bool.isRequired,
    disabled: bool,
    onChange: func.isRequired,
};

// One panel per tag, each saved on its own, so changing one tag's
// wording cannot overwrite an edit someone else made to another.
const TagPanel = ({ tag, isNew, onSaved }) => {
    const [draft, setDraft] = useState(tag);
    const [state, setState] = useState({ saving: false, saved: false });
    const [error, setError] = useState('');
    const set = patch => {
        setDraft(current => ({ ...current, ...patch }));
        setState({ saving: false, saved: false });
    };
    const code = isNew ? codeFromLabel(draft.label || '') : draft.code;
    const save = () => {
        setState({ saving: true, saved: false });
        setError('');
        saveListErrorTag({
            code,
            label: draft.label,
            is_critical: !!draft.is_critical,
            auto_flag: !!draft.auto_flag,
            email_text: draft.email_text || '',
            is_active: !!draft.is_active,
        })
            .then(saved => {
                setState({ saving: false, saved: true });
                onSaved(saved, isNew);
            })
            .catch(e => {
                setState({ saving: false, saved: false });
                setError(errorText(e, 'The tag could not be saved.'));
            });
    };
    const key = isNew ? 'new' : draft.code;
    return (
        <div style={styles.panel}>
            <div style={styles.panelHeader}>
                <div style={{ flex: '1 1 280px' }}>
                    <Field
                        id={`tag-label-${key}`}
                        label={isNew ? 'New tag name' : 'Tag name'}
                        value={draft.label || ''}
                        onChange={value => set({ label: value })}
                    />
                </div>
                <span style={styles.code}>{code || 'code'}</span>
            </div>
            <div style={styles.switches}>
                <Toggle
                    id={`tag-critical-${key}`}
                    label="Critical (moves the row to “To remove”)"
                    checked={!!draft.is_critical}
                    onChange={value => set({ is_critical: value })}
                />
                <Toggle
                    id={`tag-auto-${key}`}
                    label="Added automatically when the checks find it"
                    checked={!!draft.auto_flag}
                    disabled={!!draft.locked}
                    onChange={value => set({ auto_flag: value })}
                />
                <Toggle
                    id={`tag-active-${key}`}
                    label="In use"
                    checked={!!draft.is_active}
                    onChange={value => set({ is_active: value })}
                />
            </div>
            <Field
                id={`tag-email-${key}`}
                label="Email wording for this tag"
                help="Shown in the contributor email once for each tag, followed by the rows it is on."
                value={draft.email_text || ''}
                onChange={value => set({ email_text: value })}
                rows={3}
            />
            <div style={styles.footer}>
                <Btn
                    kind="primary"
                    small
                    onClick={save}
                    disabled={
                        state.saving || !code || !(draft.label || '').trim()
                    }
                >
                    {isNew ? 'Add tag' : 'Save tag'}
                </Btn>
                {state.saved && <span style={styles.saved}>Saved</span>}
                {error && (
                    <span role="alert" style={styles.failed}>
                        {error}
                    </span>
                )}
            </div>
        </div>
    );
};

TagPanel.defaultProps = { isNew: false };

TagPanel.propTypes = {
    tag: object.isRequired, // eslint-disable-line react/forbid-prop-types
    isNew: bool,
    onSaved: func.isRequired,
};

const TemplatePanel = ({ template, onSaved }) => {
    const [draft, setDraft] = useState(template);
    const [state, setState] = useState({ saving: false, saved: false });
    const [error, setError] = useState('');
    const set = patch => {
        setDraft(current => ({ ...current, ...patch }));
        setState({ saving: false, saved: false });
    };
    const save = () => {
        setState({ saving: true, saved: false });
        setError('');
        saveListEmailTemplate({
            key: draft.key,
            subject: draft.subject || '',
            intro: draft.intro || '',
            closing: draft.closing || '',
        })
            .then(saved => {
                setState({ saving: false, saved: true });
                onSaved(saved);
            })
            .catch(e => {
                setState({ saving: false, saved: false });
                setError(errorText(e, 'The template could not be saved.'));
            });
    };
    return (
        <div style={styles.panel}>
            <h4 style={styles.subheading}>
                {TEMPLATE_TITLES[draft.key] || draft.key}
            </h4>
            <Field
                id={`template-subject-${draft.key}`}
                label="Subject"
                value={draft.subject || ''}
                onChange={value => set({ subject: value })}
            />
            <Field
                id={`template-intro-${draft.key}`}
                label="Opening (before the tag sections)"
                value={draft.intro || ''}
                onChange={value => set({ intro: value })}
                rows={4}
            />
            <Field
                id={`template-closing-${draft.key}`}
                label="Closing (after the tag sections)"
                value={draft.closing || ''}
                onChange={value => set({ closing: value })}
                rows={3}
            />
            <div style={styles.footer}>
                <Btn
                    kind="primary"
                    small
                    onClick={save}
                    disabled={state.saving}
                >
                    Save template
                </Btn>
                {state.saved && <span style={styles.saved}>Saved</span>}
                {error && (
                    <span role="alert" style={styles.failed}>
                        {error}
                    </span>
                )}
            </div>
        </div>
    );
};

TemplatePanel.propTypes = {
    template: object.isRequired, // eslint-disable-line react/forbid-prop-types
    onSaved: func.isRequired,
};

const NEW_TAG = Object.freeze({
    code: '',
    label: '',
    is_critical: true,
    auto_flag: false,
    email_text: '',
    is_active: true,
});

/*
 * Where staff change the list of error tags (which are critical, which
 * the automated checks add on their own, which are in use) and the
 * wording each one puts in the contributor email, without a deploy.
 */
const ManageTagsDialog = ({ onClose }) => {
    const [tab, setTab] = useState(0);
    const [config, setConfig] = useState(null);
    const [error, setError] = useState('');
    const [changed, setChanged] = useState(false);
    const [newKey, setNewKey] = useState(0);

    useEffect(() => {
        let live = true;
        fetchListModerationConfig()
            .then(data => {
                if (live) setConfig(data);
            })
            .catch(e => {
                if (live) {
                    setError(errorText(e, 'The tag list could not be loaded.'));
                }
            });
        return () => {
            live = false;
        };
    }, []);

    const tagSaved = (saved, isNew) => {
        setChanged(true);
        if (!isNew || !saved || !saved.code) return;
        setConfig(current => ({
            ...current,
            tags: [
                ...current.tags.filter(tag => tag.code !== saved.code),
                saved,
            ],
        }));
        setNewKey(key => key + 1);
    };

    let content = (
        <div style={styles.loading}>
            <CircularProgress />
        </div>
    );
    if (error) {
        content = <ErrorCallout>{error}</ErrorCallout>;
    } else if (config && tab === 0) {
        content = (
            <>
                <p style={styles.help}>
                    A critical tag keeps a row off OS Hub until it is fixed.
                    Changes apply to lists from now on; tags already on rows
                    stay.
                </p>
                {config.tags
                    .filter(tag => tag.code !== REMOVED_TAG)
                    .map(tag => (
                        <TagPanel key={tag.code} tag={tag} onSaved={tagSaved} />
                    ))}
                <h4 style={styles.subheading}>Add a tag</h4>
                <TagPanel
                    key={`new-${newKey}`}
                    tag={NEW_TAG}
                    isNew
                    onSaved={tagSaved}
                />
            </>
        );
    } else if (config) {
        content = (
            <>
                <p style={styles.help}>
                    Each email is the opening, then one section per critical tag
                    with its wording and rows, then the closing. You can use{' '}
                    {'{list_name}'}, {'{contributor_name}'}, {'{rows_loaded}'},{' '}
                    {'{rows_removed}'} and {'{rows_pending}'}.
                </p>
                {(config.templates || []).map(template => (
                    <TemplatePanel
                        key={template.key}
                        template={template}
                        onSaved={() => setChanged(true)}
                    />
                ))}
            </>
        );
    }

    return (
        <Modal
            title="Manage tags and email wording"
            onClose={() => onClose(changed)}
            tabs={
                <div style={styles.tabs}>
                    <Seg
                        label="What to manage"
                        value={tab}
                        onChange={setTab}
                        options={[
                            { value: 0, label: 'Error tags' },
                            { value: 1, label: 'Email templates' },
                        ]}
                    />
                </div>
            }
            footer={
                <>
                    <span style={card.spacer} />
                    <Btn onClick={() => onClose(changed)}>Done</Btn>
                </>
            }
        >
            {content}
        </Modal>
    );
};

ManageTagsDialog.propTypes = {
    onClose: func.isRequired,
};

export default ManageTagsDialog;
