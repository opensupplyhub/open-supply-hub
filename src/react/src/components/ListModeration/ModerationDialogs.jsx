import React from 'react';
import { arrayOf, func, object, string } from 'prop-types';

import { formatWhen } from '../../util/listModeration';
import { T } from './styles';
import { Btn, Callout, Modal } from './ui';

const styles = Object.freeze({
    list: Object.freeze({
        display: 'flex',
        flexDirection: 'column',
        gap: '3px',
    }),
    option: Object.freeze({
        display: 'flex',
        alignItems: 'center',
        gap: '11px',
        padding: '8px 11px',
        borderRadius: '7px',
        cursor: 'pointer',
        borderWidth: '1px',
        borderStyle: 'solid',
        borderColor: T.line,
        textAlign: 'left',
        background: 'transparent',
        width: '100%',
        fontFamily: 'inherit',
        fontSize: '16px',
        color: T.ink,
    }),
    code: Object.freeze({ fontWeight: 900, display: 'block' }),
    description: Object.freeze({ color: T.ink3, fontSize: '15px' }),
    severity: Object.freeze({
        marginLeft: 'auto',
        fontFamily: T.mono,
        fontSize: '10px',
        letterSpacing: '0.07em',
        textTransform: 'uppercase',
        padding: '2px 7px',
        borderRadius: '999px',
        fontWeight: 600,
        whiteSpace: 'nowrap',
    }),
    critical: Object.freeze({ background: T.removeBg, color: T.remove }),
    suggestion: Object.freeze({
        background: T.surface2,
        color: T.ink3,
        border: `1px solid ${T.line}`,
    }),
    footnote: Object.freeze({ color: T.ink3, fontSize: '15px' }),
    intro: Object.freeze({
        margin: '0 0 12px',
        color: T.ink2,
        fontSize: '16px',
        maxWidth: '70ch',
    }),
    log: Object.freeze({
        fontFamily: T.mono,
        fontSize: '12.5px',
        lineHeight: 1.6,
        color: T.ink2,
        background: T.surface2,
        border: `1px solid ${T.line}`,
        borderRadius: T.radius,
        padding: '11px 14px',
        maxHeight: '50vh',
        overflow: 'auto',
    }),
    who: Object.freeze({ color: T.purpleDeep }),
});

/*
 * Choosing a tag to put on one row or on every ticked row: each tag's
 * code, what it means, and whether it is critical.
 */
export const TagPickerDialog = ({ title, tags, onPick, onClose }) => (
    <Modal
        title={title}
        narrow
        onClose={onClose}
        footer={
            <span style={styles.footnote}>
                Only a critical tag moves a row between sections.
            </span>
        }
    >
        <div style={styles.list}>
            {tags.map(tag => (
                <button
                    key={tag.code}
                    type="button"
                    style={{
                        ...styles.option,
                        ...(tag.applied ? { opacity: 0.5 } : {}),
                    }}
                    aria-label={`Add tag ${tag.code}`}
                    disabled={!!tag.applied}
                    onClick={() => onPick(tag.code)}
                >
                    <span>
                        <span style={styles.code}>{tag.code}</span>
                        <span style={styles.description}>{tag.label}</span>
                    </span>
                    <span
                        style={{
                            ...styles.severity,
                            ...(tag.is_critical
                                ? styles.critical
                                : styles.suggestion),
                        }}
                    >
                        {tag.applied && 'already on this row'}
                        {!tag.applied &&
                            (tag.is_critical ? 'critical' : 'suggestion')}
                    </span>
                </button>
            ))}
        </div>
    </Modal>
);

TagPickerDialog.propTypes = {
    title: string.isRequired,
    tags: arrayOf(object).isRequired,
    onPick: func.isRequired,
    onClose: func.isRequired,
};

const logSentence = entry => {
    if (entry.code === 'removed_by_moderator') {
        return entry.action === 'added' ? 'removed' : 'put back';
    }
    return entry.action;
};

/*
 * Every time a moderator overruled the automated checks on this list:
 * who, when, which tag and which row.
 */
export const OverrideLogDialog = ({ log, onClose }) => (
    <Modal
        title="Override log"
        onClose={onClose}
        footer={
            <Btn style={{ marginLeft: 'auto' }} onClick={onClose}>
                Close
            </Btn>
        }
    >
        <p style={styles.intro}>
            Every time a moderator overrules the automated checks it is written
            down. This record is what tells us which critical errors moderators
            agree with and which they routinely overturn.
        </p>
        {log.length ? (
            <div style={styles.log}>
                {log.map(entry => (
                    <div
                        key={`${entry.at}-${entry.action}-${entry.code}-${entry.row}`}
                    >
                        {formatWhen(entry.at)}{' '}
                        <span style={styles.who}>{entry.by}</span>{' '}
                        {logSentence(entry)}{' '}
                        {entry.code === 'removed_by_moderator' ? (
                            ''
                        ) : (
                            <b>{entry.code} on </b>
                        )}
                        row {entry.row}
                        {entry.name ? ` (${entry.name})` : ''}
                    </div>
                ))}
            </div>
        ) : (
            <Callout style={{ marginBottom: 0 }}>
                Nothing yet. Add or delete a tag and it is recorded here, with
                who did it and when.
            </Callout>
        )}
    </Modal>
);

OverrideLogDialog.propTypes = {
    log: arrayOf(object).isRequired,
    onClose: func.isRequired,
};
