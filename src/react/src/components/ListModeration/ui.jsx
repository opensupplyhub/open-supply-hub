import React from 'react';
import {
    arrayOf,
    bool,
    func,
    node,
    number,
    object,
    oneOf,
    oneOfType,
    shape,
    string,
} from 'prop-types';
import { Link } from 'react-router-dom';
import Dialog from '@material-ui/core/Dialog';

import { formatWhen } from '../../util/listModeration';
import { T, TONE, band, chip, notice } from './styles';

/*
 * The small pieces every list-moderation screen is built from:
 * buttons, segmented controls, stat tiles, chips, notices, section
 * bands and the modal frame.
 */

const buttonBase = Object.freeze({
    display: 'inline-flex',
    alignItems: 'center',
    justifyContent: 'center',
    borderWidth: '1px',
    borderStyle: 'solid',
    borderColor: T.lineStrong,
    background: T.surface,
    color: T.ink,
    padding: '7px 15px',
    borderRadius: '7px',
    fontFamily: 'inherit',
    fontSize: '17px',
    fontWeight: 900,
    lineHeight: 1.3,
    cursor: 'pointer',
    whiteSpace: 'nowrap',
    textDecoration: 'none',
    boxSizing: 'border-box',
});

const buttonKinds = Object.freeze({
    plain: Object.freeze({}),
    primary: Object.freeze({
        background: T.action,
        borderColor: T.actionDark,
        color: T.actionInk,
    }),
    danger: Object.freeze({
        borderColor: 'rgba(216, 52, 42, 0.55)',
        color: T.remove,
    }),
    ghost: Object.freeze({
        borderColor: 'transparent',
        background: 'transparent',
        color: T.purpleDeep,
    }),
    onDark: Object.freeze({
        background: 'rgba(255,255,255,.10)',
        borderColor: 'rgba(255,255,255,.28)',
        color: '#fff',
    }),
});

const buttonSmall = Object.freeze({
    padding: '3px 10px',
    fontSize: '15px',
    borderRadius: '6px',
});

export const Btn = ({
    kind,
    small,
    disabled,
    to,
    style,
    children,
    ...rest
}) => {
    const look = {
        ...buttonBase,
        ...buttonKinds[kind],
        ...(small ? buttonSmall : {}),
        ...(disabled ? { opacity: 0.42, cursor: 'not-allowed' } : {}),
        ...style,
    };
    if (to && !disabled) {
        return (
            <Link to={to} style={look} {...rest}>
                {children}
            </Link>
        );
    }
    return (
        <button type="button" disabled={disabled} style={look} {...rest}>
            {children}
        </button>
    );
};

Btn.defaultProps = {
    kind: 'plain',
    small: false,
    disabled: false,
    to: null,
    style: null,
};

Btn.propTypes = {
    kind: oneOf(Object.keys(buttonKinds)),
    small: bool,
    disabled: bool,
    to: string,
    style: object, // eslint-disable-line react/forbid-prop-types
    children: node.isRequired,
};

const segStyles = Object.freeze({
    group: Object.freeze({
        display: 'inline-flex',
        padding: '3px',
        gap: '3px',
        background: T.paper,
        borderWidth: '1px',
        borderStyle: 'solid',
        borderColor: T.line,
        borderRadius: '7px',
    }),
    button: Object.freeze({
        border: 0,
        background: 'transparent',
        padding: '4px 12px',
        borderRadius: '5px',
        cursor: 'pointer',
        fontFamily: 'inherit',
        fontWeight: 900,
        fontSize: '16px',
        color: T.ink3,
        whiteSpace: 'nowrap',
    }),
    on: Object.freeze({
        background: T.surface,
        color: T.ink,
        boxShadow: '0 1px 2px rgba(13,17,40,.12)',
    }),
});

export const Seg = ({ label, value, options, onChange }) => (
    <div role="group" aria-label={label} style={segStyles.group}>
        {options.map(option => (
            <button
                key={option.value}
                type="button"
                aria-pressed={value === option.value}
                style={{
                    ...segStyles.button,
                    ...(value === option.value ? segStyles.on : {}),
                }}
                onClick={() => onChange(option.value)}
            >
                {option.label}
            </button>
        ))}
    </div>
);

Seg.propTypes = {
    label: string.isRequired,
    value: oneOfType([string, number]).isRequired,
    options: arrayOf(
        shape({
            value: oneOfType([string, number]).isRequired,
            label: string.isRequired,
        }),
    ).isRequired,
    onChange: func.isRequired,
};

const statStyles = Object.freeze({
    tile: Object.freeze({
        minWidth: '104px',
        borderWidth: '1px',
        borderStyle: 'solid',
        borderRadius: T.radius,
        padding: '8px 13px 9px',
        boxSizing: 'border-box',
    }),
    number: Object.freeze({
        fontFamily: T.mono,
        fontSize: '26px',
        fontWeight: 700,
        lineHeight: 1.05,
        letterSpacing: '-0.02em',
    }),
    label: Object.freeze({
        fontSize: '14px',
        letterSpacing: '0.05em',
        textTransform: 'uppercase',
        fontWeight: 900,
        marginTop: '2px',
    }),
});

export const Stat = ({ tone, label, value }) => {
    const look = TONE[tone];
    const plain = tone === 'plain';
    return (
        <div
            style={{
                ...statStyles.tile,
                borderColor: look.line,
                background: look.band,
            }}
        >
            <div style={{ ...statStyles.number, color: look.color }}>
                {value === null || value === undefined ? 0 : value}
            </div>
            <div
                style={{
                    ...statStyles.label,
                    color: plain ? T.ink3 : look.color,
                }}
            >
                {label}
            </div>
        </div>
    );
};

Stat.defaultProps = { tone: 'plain', value: 0 };

Stat.propTypes = {
    tone: oneOf(Object.keys(TONE)),
    label: string.isRequired,
    value: node,
};

export const Chip = ({ tone, title, children }) => (
    <span title={title} style={{ ...chip.base, ...chip[tone] }}>
        {children}
    </span>
);

Chip.defaultProps = { tone: 'suggestion', title: undefined };

Chip.propTypes = {
    tone: oneOf(['critical', 'suggestion', 'clean', 'pending']),
    title: string,
    children: node.isRequired,
};

const shortName = who => (who || '').split('@')[0];

export const tagMarker = tag => {
    if (tag.source === 'moderator') return shortName(tag.added_by) || 'mod';
    if (tag.source === 'system') return 'upload';
    return 'bot';
};

export const tagTitle = tag => {
    let who = 'ListBot';
    if (tag.source === 'moderator') who = tag.added_by || 'a moderator';
    if (tag.source === 'system') who = 'the upload checks';
    return [
        `${tag.label || tag.code} (${
            tag.is_critical ? 'critical' : 'suggestion'
        })`,
        `added by ${who}`,
        tag.added_at ? formatWhen(tag.added_at) : '',
        tag.note || '',
    ]
        .filter(Boolean)
        .join(' · ');
};

// A tag on a row: its code, who put it there, and a way to delete it.
// `plain` is for the contributor, who is shown the tag alone: not who
// or what added it.
export const TagChip = ({ tag, rowNumber, onRemove, onClick, plain }) => {
    let title = onClick ? 'Click for what this tag means' : tagTitle(tag);
    if (plain) title = tag.label || tag.code;
    return (
        <span
            {...(onClick
                ? {
                      role: 'button',
                      tabIndex: 0,
                      onKeyDown: event => {
                          if (event.key === 'Enter' || event.key === ' ') {
                              event.preventDefault();
                              onClick(event);
                          }
                      },
                      onClick,
                      'aria-label': `Show tag ${tag.code} on row ${rowNumber}`,
                  }
                : {})}
            title={title}
            style={{
                ...(onClick ? { cursor: 'pointer' } : {}),
                ...chip.base,
                ...(tag.is_critical ? chip.critical : chip.suggestion),
                ...(tag.source === 'moderator' ? chip.byModerator : {}),
            }}
        >
            {tag.code}
            {!plain && <span style={chip.by}>{tagMarker(tag)}</span>}
            {!plain && tag.recheck === 'cleared' && (
                <span
                    style={{ ...chip.by, color: T.approve }}
                    title="ListBot did not find this again when the list was re-checked"
                >
                    not found again
                </span>
            )}
            {!plain && tag.recheck === 'remains' && (
                <span
                    style={chip.by}
                    title="ListBot found this again when the list was re-checked"
                >
                    still there
                </span>
            )}
            {onRemove && (
                <button
                    type="button"
                    style={chip.remove}
                    aria-label={`Delete tag ${tag.code} from row ${rowNumber}`}
                    onClick={onRemove}
                >
                    ×
                </button>
            )}
        </span>
    );
};

TagChip.defaultProps = {
    rowNumber: '',
    onRemove: null,
    onClick: null,
    plain: false,
};

TagChip.propTypes = {
    tag: object.isRequired, // eslint-disable-line react/forbid-prop-types
    rowNumber: oneOfType([string, number]),
    onRemove: func,
    onClick: func,
    plain: bool,
};

export const Callout = ({ tone, icon, role, style, children }) => (
    <div
        role={role}
        style={{
            ...notice.base,
            ...(tone ? notice[tone] : {}),
            alignItems: 'flex-start',
            flexWrap: 'nowrap',
            ...style,
        }}
    >
        {icon && <span aria-hidden="true">{icon}</span>}
        <div style={{ flex: '1 1 auto', minWidth: 0 }}>{children}</div>
    </div>
);

Callout.defaultProps = { tone: null, icon: null, role: undefined, style: null };

Callout.propTypes = {
    tone: oneOf(['warning', 'success', 'error', 'closed']),
    icon: node,
    role: string,
    style: object, // eslint-disable-line react/forbid-prop-types
    children: node.isRequired,
};

export const ErrorCallout = ({ children, action }) => (
    <Callout tone="error" role="alert">
        <div
            style={{
                display: 'flex',
                flexWrap: 'wrap',
                gap: '10px',
                alignItems: 'center',
            }}
        >
            <span style={{ flex: '1 1 260px' }}>{children}</span>
            {action}
        </div>
    </Callout>
);

ErrorCallout.defaultProps = { action: null };
ErrorCallout.propTypes = { children: node.isRequired, action: node };

// The coloured heading of one section of a table.
export const BandInner = ({ tone, title, count, hint, style }) => {
    const look = TONE[tone];
    return (
        <div
            style={{
                ...band.inner,
                background: look.bg,
                color: look.color,
                ...style,
            }}
        >
            <span>{title}</span>
            <span style={band.count}>{count}</span>
            {hint && <span style={band.hint}>{hint}</span>}
        </div>
    );
};

BandInner.defaultProps = { tone: 'plain', hint: '', style: null };

BandInner.propTypes = {
    tone: oneOf(Object.keys(TONE)),
    title: string.isRequired,
    count: oneOfType([string, number]).isRequired,
    hint: string,
    style: object, // eslint-disable-line react/forbid-prop-types
};

export const BandRow = ({ colSpan, ...rest }) => (
    <tr>
        <td
            colSpan={colSpan}
            style={{ padding: 0, borderBottom: `1px solid ${T.lineStrong}` }}
        >
            <BandInner {...rest} />
        </td>
    </tr>
);

BandRow.propTypes = { colSpan: number.isRequired };

const modalStyles = Object.freeze({
    paper: Object.freeze({
        borderRadius: '12px',
        boxShadow: T.shadowLift,
        borderWidth: '1px',
        borderStyle: 'solid',
        borderColor: T.line,
        color: T.ink,
        fontSize: '17px',
        overflow: 'hidden',
    }),
    header: Object.freeze({
        display: 'flex',
        alignItems: 'center',
        gap: '12px',
        padding: '15px 20px',
        borderBottom: `1px solid ${T.line}`,
        flex: '0 0 auto',
    }),
    title: Object.freeze({
        margin: 0,
        fontSize: '24px',
        fontWeight: 900,
        lineHeight: 1.1,
    }),
    close: Object.freeze({
        marginLeft: 'auto',
        border: 0,
        background: 'transparent',
        fontSize: '24px',
        lineHeight: 1,
        cursor: 'pointer',
        color: T.ink3,
        padding: '0 4px',
        fontFamily: 'inherit',
    }),
    body: Object.freeze({
        padding: '18px 20px',
        overflowY: 'auto',
        flex: '1 1 auto',
    }),
    footer: Object.freeze({
        display: 'flex',
        flexWrap: 'wrap',
        gap: '10px',
        alignItems: 'center',
        padding: '14px 20px',
        borderTop: `1px solid ${T.line}`,
        background: T.surface2,
        flex: '0 0 auto',
    }),
});

export const Modal = ({
    title,
    narrow,
    locked,
    onClose,
    tabs,
    footer,
    children,
}) => (
    <Dialog
        open
        fullWidth
        maxWidth={narrow ? 'xs' : 'md'}
        onClose={locked ? null : onClose}
        aria-label={title}
        PaperProps={{ style: modalStyles.paper }}
    >
        <div style={modalStyles.header}>
            <h3 style={modalStyles.title}>{title}</h3>
            <button
                type="button"
                style={modalStyles.close}
                aria-label="Close"
                disabled={locked}
                onClick={onClose}
            >
                ×
            </button>
        </div>
        {tabs}
        <div style={modalStyles.body}>{children}</div>
        {footer && <div style={modalStyles.footer}>{footer}</div>}
    </Dialog>
);

Modal.defaultProps = {
    narrow: false,
    locked: false,
    tabs: null,
    footer: null,
};

Modal.propTypes = {
    title: string.isRequired,
    narrow: bool,
    locked: bool,
    onClose: func.isRequired,
    tabs: node,
    footer: node,
    children: node.isRequired,
};

export const fieldStyles = Object.freeze({
    label: Object.freeze({
        display: 'block',
        fontSize: '14px',
        fontWeight: 900,
        letterSpacing: '0.05em',
        textTransform: 'uppercase',
        color: T.ink3,
        margin: '12px 0 4px',
    }),
    input: Object.freeze({
        width: '100%',
        boxSizing: 'border-box',
        fontFamily: 'inherit',
        fontSize: '16px',
        lineHeight: 1.5,
        color: T.ink,
        background: T.surface2,
        borderWidth: '1px',
        borderStyle: 'solid',
        borderColor: T.lineStrong,
        borderRadius: T.radius,
        padding: '8px 12px',
    }),
});

// A labelled text box or text area in the guide's look.
export const Field = ({ id, label, value, onChange, rows, disabled, help }) => (
    <div>
        <label htmlFor={id} style={fieldStyles.label}>
            {label}
        </label>
        {rows ? (
            <textarea
                id={id}
                value={value}
                rows={rows}
                disabled={disabled}
                spellCheck={false}
                style={{ ...fieldStyles.input, resize: 'vertical' }}
                onChange={e => onChange(e.target.value)}
            />
        ) : (
            <input
                id={id}
                type="text"
                value={value}
                disabled={disabled}
                style={fieldStyles.input}
                onChange={e => onChange(e.target.value)}
            />
        )}
        {help && (
            <div style={{ fontSize: '14px', color: T.ink3, marginTop: '3px' }}>
                {help}
            </div>
        )}
    </div>
);

Field.defaultProps = { rows: 0, disabled: false, help: '' };

Field.propTypes = {
    id: string.isRequired,
    label: string.isRequired,
    value: string.isRequired,
    onChange: func.isRequired,
    rows: number,
    disabled: bool,
    help: string,
};
