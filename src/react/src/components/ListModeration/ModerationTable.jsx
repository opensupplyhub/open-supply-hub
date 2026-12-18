import React, {
    memo,
    useCallback,
    useEffect,
    useMemo,
    useRef,
    useState,
} from 'react';
import { createPortal } from 'react-dom';
import {
    arrayOf,
    bool,
    func,
    instanceOf,
    number,
    object,
    shape,
    string,
} from 'prop-types';

import {
    ROW_HEIGHT,
    SECTION,
    TAG_LINE_HEIGHT,
    rowReasons,
    splitReasons,
    entryOffsets,
    formatWhen,
    SORT_ROW,
    SORT_TAGS,
    buildEntries,
    columnLabel,
    VALUE_LINE,
    widthOf,
    currentGroup,
    isHeld,
    isRemoved,
    isSentToModerator,
    noteTag,
    pendingStateText,
    rowHasTag,
    selectionState,
    visibleTags,
    windowAt,
} from '../../util/listModeration';
import { T, TONE, chip } from './styles';
import { BandInner, Btn, Chip, TagChip } from './ui';

/*
 * The whole list in one scrolling box, with no pages: the sections
 * follow one another under coloured bands, and the band of the section
 * in view stays pinned under the column headings. Only the lines in
 * view are in the DOM (a row is as tall as its tags need, worked out
 * from the row, and each line is placed inside a spacer as tall as the
 * list), which is what keeps a list of
 * ten thousand rows and fifteen columns smooth. Sorting and selection
 * are the parent's; this draws what it is given.
 */
const HEADER_HEIGHT = 36;
const BAND_HEIGHT = 36;
const CHECK_WIDTH = 44;
const ROW_NUMBER_WIDTH = 92;
const TAGS_WIDTH = 200;
const ACTION_WIDTH = 190;
const STRIPE = 4;

const styles = Object.freeze({
    box: Object.freeze({
        overflow: 'auto',
        background: T.surface,
        position: 'relative',
        overscrollBehavior: 'contain',
    }),
    pinned: Object.freeze({
        position: 'sticky',
        top: 0,
        zIndex: 3,
        background: T.surface,
    }),
    header: Object.freeze({
        display: 'flex',
        height: `${HEADER_HEIGHT}px`,
        borderBottom: `1px solid ${T.lineStrong}`,
        boxSizing: 'border-box',
    }),
    headerCell: Object.freeze({
        display: 'flex',
        alignItems: 'center',
        padding: '0 11px',
        boxSizing: 'border-box',
        flex: '0 0 auto',
        border: 'none',
        background: 'transparent',
        fontFamily: 'inherit',
        fontWeight: 900,
        fontSize: '14px',
        letterSpacing: '0.05em',
        textTransform: 'uppercase',
        textAlign: 'left',
        color: T.ink3,
        whiteSpace: 'nowrap',
        overflow: 'hidden',
    }),
    arrow: Object.freeze({
        color: T.purple,
        fontSize: '12px',
        marginLeft: '4px',
    }),
    bandLine: Object.freeze({
        height: `${BAND_HEIGHT}px`,
        borderBottom: `1px solid ${T.lineStrong}`,
        boxSizing: 'border-box',
    }),
    bandInner: Object.freeze({
        position: 'sticky',
        left: 0,
        height: '100%',
    }),
    line: Object.freeze({
        position: 'absolute',
        left: 0,
        display: 'flex',
        alignItems: 'flex-start',
        height: `${ROW_HEIGHT}px`,
        borderBottom: `1px solid ${T.line}`,
        boxSizing: 'border-box',
        fontSize: '16px',
    }),
    selected: Object.freeze({ background: T.purpleTint }),
    cell: Object.freeze({
        flex: '0 0 auto',
        padding: '0 11px',
        boxSizing: 'border-box',
        whiteSpace: 'nowrap',
        overflow: 'hidden',
        textOverflow: 'ellipsis',
        lineHeight: `${ROW_HEIGHT - 1}px`,
    }),
    // A cell of the contributor's data: its value, then any tag or
    // note that is about this cell.
    dataCell: Object.freeze({
        flex: '0 0 auto',
        alignSelf: 'stretch',
        padding: '0 11px',
        boxSizing: 'border-box',
        overflow: 'hidden',
    }),
    valueLine: Object.freeze({
        display: 'flex',
        alignItems: 'center',
        gap: '6px',
        height: `${ROW_HEIGHT - 1}px`,
    }),
    value: Object.freeze({
        flex: '1 1 auto',
        minWidth: 0,
        whiteSpace: 'nowrap',
        overflow: 'hidden',
        textOverflow: 'ellipsis',
    }),
    valueLineWrap: Object.freeze({
        display: 'flex',
        alignItems: 'flex-start',
        gap: '6px',
        minHeight: `${ROW_HEIGHT - 1}px`,
        padding: `${(ROW_HEIGHT - 1 - VALUE_LINE) / 2}px 0`,
        boxSizing: 'border-box',
    }),
    valueWrap: Object.freeze({
        flex: '1 1 auto',
        minWidth: 0,
        whiteSpace: 'normal',
        overflowWrap: 'anywhere',
        lineHeight: `${VALUE_LINE}px`,
    }),
    resizer: Object.freeze({
        position: 'absolute',
        top: 0,
        right: 0,
        bottom: 0,
        width: '9px',
        cursor: 'col-resize',
        borderRight: `2px solid ${T.line}`,
    }),
    dupe: Object.freeze({
        display: 'inline-block',
        lineHeight: '18px',
        verticalAlign: 'middle',
        marginRight: '6px',
        padding: '0 4px',
        borderRadius: '4px',
        background: T.purpleTint,
        fontFamily: T.mono,
        fontSize: '11px',
        fontWeight: 700,
        color: T.purpleDeep,
        whiteSpace: 'nowrap',
    }),
    cellAdd: Object.freeze({
        flex: '0 0 auto',
        width: '20px',
        height: '20px',
        padding: 0,
        lineHeight: '16px',
        fontSize: '15px',
        fontFamily: 'inherit',
        color: T.ink3,
        background: 'transparent',
        border: `1px dashed ${T.lineStrong}`,
        borderRadius: '4px',
        cursor: 'pointer',
    }),
    // The cell a tag or a note is about.
    flagged: Object.freeze({
        boxShadow: 'inset 0 0 0 2px rgba(216, 52, 42, 0.4)',
    }),
    unreadRow: Object.freeze({
        background: TONE.unread.bg,
        color: T.ink3,
        fontFamily: T.mono,
    }),
    rowNumber: Object.freeze({
        fontFamily: T.mono,
        fontSize: '13px',
        color: T.ink3,
        textAlign: 'right',
    }),
    name: Object.freeze({ fontWeight: 900 }),
    address: Object.freeze({ color: T.ink2 }),
    struck: Object.freeze({ textDecoration: 'line-through' }),
    changed: Object.freeze({ background: T.changed }),
    checkCell: Object.freeze({
        flex: '0 0 auto',
        width: `${CHECK_WIDTH}px`,
        height: `${ROW_HEIGHT - 1}px`,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        boxSizing: 'border-box',
    }),
    checkbox: Object.freeze({
        width: '15px',
        height: '15px',
        margin: 0,
        cursor: 'pointer',
        accentColor: T.purple,
    }),
    tagsCell: Object.freeze({
        flex: '0 0 auto',
        padding: '7px 11px',
        boxSizing: 'border-box',
        overflow: 'hidden',
    }),
    // One tag or one note, with what it says beside it.
    tagLine: Object.freeze({
        display: 'flex',
        alignItems: 'center',
        gap: '7px',
        height: `${TAG_LINE_HEIGHT}px`,
        whiteSpace: 'nowrap',
    }),
    popBackdrop: Object.freeze({
        position: 'fixed',
        top: 0,
        right: 0,
        bottom: 0,
        left: 0,
        zIndex: 1300,
    }),
    pop: Object.freeze({
        position: 'fixed',
        zIndex: 1301,
        width: '340px',
        maxWidth: 'calc(100vw - 24px)',
        boxSizing: 'border-box',
        padding: '14px 16px',
        background: '#fff',
        border: `1px solid ${T.lineStrong}`,
        borderRadius: '8px',
        boxShadow: '0 12px 32px -8px rgba(13, 17, 40, 0.35)',
        fontSize: '16px',
        lineHeight: 1.45,
        color: T.ink,
    }),
    popTitle: Object.freeze({ fontWeight: 900, marginBottom: '2px' }),
    popMeta: Object.freeze({
        fontSize: '13px',
        color: T.ink3,
        marginBottom: '8px',
    }),
    popActions: Object.freeze({
        display: 'flex',
        gap: '8px',
        marginTop: '12px',
    }),
    lockedReason: Object.freeze({
        fontSize: '14px',
        color: T.ink3,
        fontStyle: 'italic',
    }),
    empty: Object.freeze({
        padding: '0 14px',
        color: T.ink3,
        fontSize: '16px',
    }),
    approveButton: Object.freeze({
        marginRight: '6px',
        borderColor: 'rgba(63, 138, 76, 0.55)',
        color: T.approve,
        background: 'transparent',
    }),
    approveButtonOn: Object.freeze({
        marginRight: '6px',
        borderColor: T.approve,
        color: '#fff',
        background: T.approve,
        cursor: 'default',
    }),
    removeButtonOn: Object.freeze({
        borderColor: T.remove,
        color: '#fff',
        background: T.remove,
        cursor: 'default',
    }),
    removeButton: Object.freeze({
        borderColor: 'rgba(216, 52, 42, 0.45)',
        color: T.remove,
        background: 'transparent',
        fontSize: '14px',
        padding: '3px 11px',
    }),
});

const Row = memo(
    ({
        row,
        tone,
        top,
        height,
        width,
        tagsWidth,
        columns,
        layout,
        dupe,
        catalog,
        selected,
        disabled: tableDisabled,
        pendingOnly,
        canRemoveRows,
        onToggleRow,
        onOpenReason,
        onAddTag,
        onRemoveRow,
        onApproveRow,
        onPutBack,
    }) => {
        const removed = isRemoved(row);
        const disabled = tableDisabled;
        // After an automatic approval a live row can still be tagged,
        // which pulls it back to pending.
        const editable = !disabled && !row.locked && !removed;
        // Both choices sit on every row a moderator can change, with
        // the one in force filled in. A row already on OS Hub has no
        // choice to make: tagging it is what takes it back.
        const heldOrRemoved =
            !!row.pending && ['pending', 'removed'].includes(row.pending.state);
        const canChoose =
            !disabled && !row.locked && !(pendingOnly && !heldOrRemoved);
        const unread = row.section === SECTION.UNREAD;
        const inReview = row.section === SECTION.REVIEW && !removed;
        const willLoad = row.section === SECTION.APPROVE && !removed;
        // Before the decision, "Remove" is on for every row that will
        // not load. On an automatically approved list a pending row is
        // only held, so "Remove" is on once a moderator has removed it.
        const willNotLoad = pendingOnly ? removed : !willLoad && !inReview;
        const changed = row.changed || [];
        const tags = visibleTags(row);
        const notes = (row.notes || []).filter(
            note => !rowHasTag(row, note.code),
        );
        const dim = removed ? { opacity: 0.55 } : {};
        // Clicking a chip opens what it means, with the one thing a
        // moderator can do about it.
        const open = (reason, event) =>
            onOpenReason({
                row,
                reason,
                editable,
                rect: event.currentTarget.getBoundingClientRect(),
            });
        const lines = rowReasons(row).map(reason => {
            if (reason.kind === 'tag') {
                return {
                    ...reason,
                    chip: (
                        <TagChip
                            tag={reason.tag}
                            rowNumber={row.row}
                            onClick={event => open(reason, event)}
                        />
                    ),
                };
            }
            if (reason.kind === 'pending') {
                return {
                    ...reason,
                    chip: (
                        <Chip
                            tone={isHeld(row) ? 'pending' : 'clean'}
                            title={reason.text || pendingStateText(row.pending)}
                        >
                            {isSentToModerator(row)
                                ? 'sent to a moderator'
                                : pendingStateText(row.pending)}
                        </Chip>
                    ),
                };
            }
            if (reason.kind === 'edit') {
                return {
                    ...reason,
                    chip: (
                        <span
                            role="button"
                            tabIndex={0}
                            onKeyDown={event => {
                                if (
                                    event.key === 'Enter' ||
                                    event.key === ' '
                                ) {
                                    event.preventDefault();
                                    open(reason, event);
                                }
                            }}
                            title={`The contributor edited this. It was: ${
                                reason.edit.old || '(blank)'
                            }`}
                            aria-label={`Show the contributor's edit to ${reason.field} on row ${row.row}`}
                            style={{
                                ...chip.base,
                                ...chip.pending,
                                cursor: 'pointer',
                            }}
                            onClick={event => open(reason, event)}
                        >
                            contributor edited
                        </span>
                    ),
                };
            }
            const { note } = reason;
            return {
                ...reason,
                chip: (
                    <span
                        role="button"
                        tabIndex={0}
                        onKeyDown={event => {
                            if (event.key === 'Enter' || event.key === ' ') {
                                event.preventDefault();
                                open(reason, event);
                            }
                        }}
                        title="ListBot’s note. Click for what it says."
                        aria-label={`Show note ${note.code} on row ${row.row}`}
                        style={{
                            ...chip.base,
                            ...chip.suggestion,
                            cursor: 'pointer',
                        }}
                        onClick={event => open(reason, event)}
                    >
                        {note.code}
                        <span style={chip.by}>note</span>
                    </span>
                ),
            };
        });
        const split = splitReasons(lines, columns);
        const underTags = split.rest;
        const block = line => (
            <div key={line.key}>
                <div style={styles.tagLine}>{line.chip}</div>
            </div>
        );
        if (!underTags.length) {
            underTags.push({
                key: 'none',
                text: '',
                chip: row.locked ? (
                    <span style={styles.lockedReason}>{row.locked_reason}</span>
                ) : (
                    !lines.length && <Chip tone="clean">no errors</Chip>
                ),
            });
        }
        return (
            <div
                role="row"
                data-testid={`moderation-row-${row.id}`}
                data-section={removed ? SECTION.REMOVED : row.section}
                style={{
                    ...styles.line,
                    ...(unread ? styles.unreadRow : {}),
                    ...(selected ? styles.selected : {}),
                    top: `${top}px`,
                    height: `${height}px`,
                    width: `${width}px`,
                    borderLeft: `${STRIPE}px solid ${TONE[tone].color}`,
                }}
            >
                <div role="cell" style={styles.checkCell}>
                    <input
                        type="checkbox"
                        style={styles.checkbox}
                        checked={selected}
                        disabled={!editable}
                        onChange={() => onToggleRow(row.id)}
                        aria-label={`Tick row ${row.row}`}
                    />
                </div>
                <div
                    role="cell"
                    style={{
                        ...styles.cell,
                        ...styles.rowNumber,
                        ...dim,
                        width: `${ROW_NUMBER_WIDTH}px`,
                    }}
                >
                    <span>
                        {dupe > 0 && (
                            <span
                                style={styles.dupe}
                                title={`Duplicate group ${dupe}: rows with this mark look like the same production location`}
                            >
                                D{dupe}
                            </span>
                        )}
                        {row.row}
                    </span>
                </div>
                {columns.map(column => {
                    const value = (row.values || {})[column];
                    const isChanged = changed.includes(column);
                    const inCell = split.cells[column] || [];
                    return (
                        <div
                            key={column}
                            role="cell"
                            style={{
                                ...styles.dataCell,
                                ...(isChanged ? styles.changed : {}),
                                ...(inCell.length ? styles.flagged : {}),
                                ...dim,
                                width: `${widthOf(column, layout)}px`,
                            }}
                        >
                            <div
                                style={
                                    layout.wrap
                                        ? styles.valueLineWrap
                                        : styles.valueLine
                                }
                            >
                                <span
                                    title={
                                        isChanged
                                            ? `${
                                                  value || ''
                                              } (changed by the contributor)`
                                            : value || ''
                                    }
                                    style={{
                                        ...(layout.wrap
                                            ? styles.valueWrap
                                            : styles.value),
                                        ...(column === 'name'
                                            ? styles.name
                                            : {}),
                                        ...(column === 'address'
                                            ? styles.address
                                            : {}),
                                        ...(removed &&
                                        (column === 'name' ||
                                            column === 'address')
                                            ? styles.struck
                                            : {}),
                                    }}
                                >
                                    {value}
                                </span>
                                {editable && (
                                    <button
                                        type="button"
                                        style={styles.cellAdd}
                                        title={`Add a tag to this ${columnLabel(
                                            column,
                                        ).toLowerCase()}`}
                                        aria-label={`Add a tag to ${column} of row ${row.row}`}
                                        onClick={() => onAddTag(row, column)}
                                    >
                                        +
                                    </button>
                                )}
                            </div>
                            {inCell.map(block)}
                        </div>
                    );
                })}
                <div
                    role="cell"
                    style={{
                        ...styles.tagsCell,
                        ...dim,
                        width: `${tagsWidth}px`,
                    }}
                >
                    {underTags.map(line => (
                        <div key={line.key}>
                            <div style={styles.tagLine}>{line.chip}</div>
                        </div>
                    ))}
                </div>
                <div
                    role="cell"
                    style={{ ...styles.cell, width: `${ACTION_WIDTH}px` }}
                >
                    {canChoose && (
                        <Btn
                            small
                            style={
                                willLoad
                                    ? styles.approveButtonOn
                                    : styles.approveButton
                            }
                            aria-pressed={willLoad}
                            title={
                                willLoad
                                    ? 'This row will go onto OS Hub'
                                    : 'Put this row onto OS Hub: deletes its critical tags and marks it reviewed'
                            }
                            aria-label={`Approve row ${row.row}`}
                            onClick={() => !willLoad && onApproveRow(row)}
                        >
                            Approve
                        </Btn>
                    )}
                    {canChoose && canRemoveRows && (
                        <Btn
                            small
                            style={
                                willNotLoad
                                    ? styles.removeButtonOn
                                    : styles.removeButton
                            }
                            aria-pressed={willNotLoad}
                            title={
                                willNotLoad
                                    ? 'This row will be left off OS Hub'
                                    : 'Leave this row off OS Hub'
                            }
                            aria-label={`Remove row ${row.row}`}
                            onClick={() => !willNotLoad && onRemoveRow(row)}
                        >
                            Remove
                        </Btn>
                    )}
                </div>
            </div>
        );
    },
);
Row.displayName = 'Row';

Row.propTypes = {
    layout: object.isRequired, // eslint-disable-line react/forbid-prop-types
    dupe: number.isRequired,
    row: object.isRequired, // eslint-disable-line react/forbid-prop-types
    tone: string.isRequired,
    top: number.isRequired,
    height: number.isRequired,
    width: number.isRequired,
    tagsWidth: number.isRequired,
    columns: arrayOf(string).isRequired,
    catalog: arrayOf(object).isRequired,
    selected: bool.isRequired,
    disabled: bool.isRequired,
    pendingOnly: bool.isRequired,
    canRemoveRows: bool.isRequired,
    onToggleRow: func.isRequired,
    onOpenReason: func.isRequired,
    onAddTag: func.isRequired,
    onRemoveRow: func.isRequired,
    onApproveRow: func.isRequired,
    onPutBack: func.isRequired,
};

const SortHeader = ({ label, sortKey, width, sort, onSort, onResize }) => {
    const active = sort.key === sortKey;
    let ariaSort = 'none';
    if (active) {
        ariaSort = sort.direction === 'desc' ? 'descending' : 'ascending';
    }
    return (
        <button
            type="button"
            role="columnheader"
            aria-sort={ariaSort}
            title={`Sort by ${label}`}
            style={{
                ...styles.headerCell,
                cursor: 'pointer',
                position: 'relative',
                width: `${width}px`,
            }}
            onClick={() => onSort(sortKey)}
        >
            {label}
            {active && (
                <span style={styles.arrow}>
                    {sort.direction === 'desc' ? '▼' : '▲'}
                </span>
            )}
            {onResize && (
                <span
                    role="separator"
                    aria-orientation="vertical"
                    aria-label={`Drag to resize ${label}`}
                    title="Drag to make this column wider or narrower. Double-click to reset."
                    style={styles.resizer}
                    onClick={event => event.stopPropagation()}
                    onDoubleClick={event => {
                        event.stopPropagation();
                        onResize(sortKey, null);
                    }}
                    onMouseDown={event => {
                        event.preventDefault();
                        event.stopPropagation();
                        const startX = event.clientX;
                        const move = e =>
                            onResize(
                                sortKey,
                                Math.max(90, width + e.clientX - startX),
                            );
                        const up = () => {
                            window.removeEventListener('mousemove', move);
                            window.removeEventListener('mouseup', up);
                        };
                        window.addEventListener('mousemove', move);
                        window.addEventListener('mouseup', up);
                    }}
                />
            )}
        </button>
    );
};

SortHeader.defaultProps = { onResize: null };

SortHeader.propTypes = {
    onResize: func,
    label: string.isRequired,
    sortKey: string.isRequired,
    width: number.isRequired,
    sort: shape({ key: string, direction: string }).isRequired,
    onSort: func.isRequired,
};

/*
 * What a tag or a note means, shown when its chip is clicked: its name,
 * who put it there, what it says, and the one action a moderator has.
 */
const ReasonPopover = ({
    open,
    catalog,
    onClose,
    onRemoveTag,
    onAddNoteTag,
}) => {
    const { row, reason, editable, rect } = open;
    const isTag = reason.kind === 'tag';
    const tag = isTag ? reason.tag : null;
    const { note } = reason;
    const left = Math.max(12, Math.min(rect.left, window.innerWidth - 352));
    const below = rect.bottom + 260 < window.innerHeight;
    const place = below
        ? { top: `${rect.bottom + 6}px` }
        : { bottom: `${window.innerHeight - rect.top + 6}px` };
    if (reason.kind === 'edit') {
        const { edit } = reason;
        return (
            <>
                <div
                    style={styles.popBackdrop}
                    onClick={onClose}
                    role="presentation"
                />
                <div
                    role="dialog"
                    aria-label={`Contributor's edit, row ${row.row}`}
                    style={{ ...styles.pop, left: `${left}px`, ...place }}
                >
                    <div style={styles.popTitle}>Edited by the contributor</div>
                    <div style={styles.popMeta}>
                        {columnLabel(edit.field)} ·{' '}
                        {edit.where === 'review'
                            ? 'in their review, before submitting'
                            : 'on the pending rows page'}
                    </div>
                    <div>
                        <b>Was:</b> {edit.old || '(blank)'}
                    </div>
                    <div style={{ marginTop: '6px' }}>
                        <b>Now:</b> {edit.new || '(blank)'}
                    </div>
                    <div style={{ ...styles.popMeta, margin: '8px 0 0' }}>
                        The new value has not been checked again.
                    </div>
                    <div style={styles.popActions}>
                        <Btn small onClick={onClose}>
                            Close
                        </Btn>
                    </div>
                </div>
            </>
        );
    }
    let who = 'ListBot';
    if (isTag && tag.source === 'moderator')
        who = tag.added_by || 'a moderator';
    if (isTag && tag.source === 'system') who = 'the upload checks';
    const kind = isTag
        ? `${tag.is_critical ? 'Critical tag' : 'Tag, not critical'}`
        : 'Note, not a tag yet';
    const where = reason.field ? `${columnLabel(reason.field)} · ` : '';
    const when = isTag && tag.added_at ? ` · ${formatWhen(tag.added_at)}` : '';
    const canRemove = isTag && editable && !tag.locked;
    const canAdd = !isTag && editable && !!noteTag(note, catalog);
    const label = isTag ? tag.label || tag.code : note.label || note.code;
    const said = isTag ? tag.note : note.note;
    return (
        <>
            <div
                style={styles.popBackdrop}
                onClick={onClose}
                role="presentation"
            />
            <div
                role="dialog"
                aria-label={`${label}, row ${row.row}`}
                style={{ ...styles.pop, left: `${left}px`, ...place }}
            >
                <div style={styles.popTitle}>{label}</div>
                <div style={styles.popMeta}>
                    {where}
                    {kind} · added by {who}
                    {when}
                </div>
                {said && <div>{said}</div>}
                {isTag && tag.recheck === 'cleared' && (
                    <div style={{ marginTop: '8px', color: T.approve }}>
                        ListBot did not find this again on the re-check.
                    </div>
                )}
                {isTag && tag.recheck === 'remains' && (
                    <div style={{ marginTop: '8px' }}>
                        ListBot found this again on the re-check.
                    </div>
                )}
                {isTag && tag.locked && (
                    <div style={{ ...styles.popMeta, margin: '8px 0 0' }}>
                        {row.locked_reason} This tag cannot be removed.
                    </div>
                )}
                <div style={styles.popActions}>
                    {canRemove && (
                        <Btn
                            small
                            kind="danger"
                            aria-label={`Delete tag ${tag.code} from row ${row.row}`}
                            onClick={() => {
                                onClose();
                                onRemoveTag(row, tag);
                            }}
                        >
                            Remove tag
                        </Btn>
                    )}
                    {canAdd && (
                        <Btn
                            small
                            kind="primary"
                            aria-label={`Add noted tag ${note.code} to row ${row.row}`}
                            onClick={() => {
                                onClose();
                                onAddNoteTag(row, note);
                            }}
                        >
                            Make it a tag
                        </Btn>
                    )}
                    <Btn small onClick={onClose}>
                        Close
                    </Btn>
                </div>
            </div>
        </>
    );
};

ReasonPopover.propTypes = {
    open: shape({
        row: object.isRequired, // eslint-disable-line react/forbid-prop-types
        reason: object.isRequired, // eslint-disable-line react/forbid-prop-types
        editable: bool,
        rect: object.isRequired, // eslint-disable-line react/forbid-prop-types
    }).isRequired,
    catalog: arrayOf(object).isRequired, // eslint-disable-line react/forbid-prop-types
    onClose: func.isRequired,
    onRemoveTag: func.isRequired,
    onAddNoteTag: func.isRequired,
};

const rowTone = (row, tones) => {
    if (isRemoved(row)) return 'gone';
    if (row.section === SECTION.UNREAD) return 'unread';
    if (row.section === SECTION.REVIEW) {
        // On a decided list a row with a note is pending only if held.
        const held = tones.review !== 'pending' || isHeld(row);
        return tones.review && held ? tones.review : tones.approve;
    }
    return row.section === SECTION.REMOVE ? tones.remove : tones.approve;
};

const ModerationTable = ({
    groups,
    columns,
    catalog,
    selected,
    sort,
    height,
    disabled,
    pendingOnly,
    canRemoveRows,
    tones,
    label,
    wrap,
    dupes,
    onSort,
    onToggleRow,
    onToggleAll,
    onRemoveTag,
    onAddNoteTag,
    onAddTag,
    onRemoveRow,
    onApproveRow,
    onPutBack,
}) => {
    const boxRef = useRef(null);
    const [scrollTop, setScrollTop] = useState(0);
    const [openReason, setOpenReason] = useState(null);
    const [widths, setWidths] = useState({});
    const layout = useMemo(() => ({ widths, wrap }), [widths, wrap]);
    const onResize = useCallback(
        (column, value) =>
            setWidths(current => {
                const next = { ...current };
                if (value) next[column] = value;
                else delete next[column];
                return next;
            }),
        [],
    );
    const [size, setSize] = useState({ height, width: 0 });

    useEffect(() => {
        const measure = () => {
            const box = boxRef.current;
            setSize({
                height: (box && box.clientHeight) || height,
                width: (box && box.clientWidth) || 0,
            });
        };
        measure();
        window.addEventListener('resize', measure);
        return () => window.removeEventListener('resize', measure);
    }, [height]);

    const handleScroll = useCallback(event => {
        setScrollTop(event.currentTarget.scrollTop);
        setOpenReason(null);
    }, []);
    useEffect(() => {
        if (!openReason) return undefined;
        const onKey = event => {
            if (event.key === 'Escape') setOpenReason(null);
        };
        window.addEventListener('keydown', onKey);
        return () => window.removeEventListener('keydown', onKey);
    }, [openReason]);

    const entries = useMemo(() => buildEntries(groups), [groups]);
    const allRows = useMemo(
        () =>
            groups.reduce(
                (all, group) =>
                    all.concat(group.rows.filter(row => !isRemoved(row))),
                [],
            ),
        [groups],
    );

    const fixedWidth =
        CHECK_WIDTH +
        STRIPE +
        ROW_NUMBER_WIDTH +
        ACTION_WIDTH +
        columns.reduce((sum, column) => sum + widthOf(column, layout), 0);
    // The tags take whatever room is left over, so the box is filled.
    const tagsWidth = Math.max(TAGS_WIDTH, size.width - fixedWidth);
    const width = fixedWidth + tagsWidth;
    const { offsets, heights, total } = useMemo(
        () => entryOffsets(entries, tagsWidth, columns, layout),
        [entries, tagsWidth, columns, layout],
    );

    const viewport = Math.max(0, size.height - HEADER_HEIGHT - BAND_HEIGHT);
    const { start, end, first } = windowAt({
        offsets,
        scrollTop,
        viewportHeight: viewport,
    });
    const pinned = currentGroup(groups, entries, first);
    const showBand = !!(pinned && pinned.title);
    const { ids, all, some } = selectionState(allRows, selected);
    const bandWidth = size.width ? `${size.width}px` : '100%';

    return (
        <div
            ref={boxRef}
            role="table"
            aria-label={label}
            aria-rowcount={allRows.length}
            style={{ ...styles.box, height: `${height}px` }}
            onScroll={handleScroll}
        >
            <div style={{ width: `${width}px` }}>
                <div style={styles.pinned}>
                    <div role="row" style={styles.header}>
                        <div
                            style={{
                                ...styles.checkCell,
                                width: `${CHECK_WIDTH + STRIPE}px`,
                                paddingLeft: `${STRIPE}px`,
                            }}
                        >
                            <input
                                type="checkbox"
                                style={styles.checkbox}
                                checked={all}
                                ref={input => {
                                    if (input) {
                                        // eslint-disable-next-line no-param-reassign
                                        input.indeterminate = some;
                                    }
                                }}
                                disabled={
                                    disabled || pendingOnly || ids.length === 0
                                }
                                onChange={() => onToggleAll(ids, !all)}
                                aria-label="Tick every row"
                            />
                        </div>
                        <SortHeader
                            label="Row"
                            sortKey={SORT_ROW}
                            width={ROW_NUMBER_WIDTH}
                            sort={sort}
                            onSort={onSort}
                        />
                        {columns.map(column => (
                            <SortHeader
                                key={column}
                                label={columnLabel(column)}
                                sortKey={column}
                                width={widthOf(column, layout)}
                                onResize={onResize}
                                sort={sort}
                                onSort={onSort}
                            />
                        ))}
                        <SortHeader
                            label="Tags"
                            sortKey={SORT_TAGS}
                            width={tagsWidth}
                            sort={sort}
                            onSort={onSort}
                        />
                        <div
                            role="columnheader"
                            style={{
                                ...styles.headerCell,
                                width: `${ACTION_WIDTH}px`,
                            }}
                        >
                            Decision
                        </div>
                    </div>
                    {showBand && (
                        <div style={styles.bandLine} data-testid="pinned-band">
                            <BandInner
                                tone={pinned.tone}
                                title={pinned.title}
                                count={pinned.rows.length}
                                hint={pinned.hint}
                                style={{
                                    ...styles.bandInner,
                                    width: bandWidth,
                                }}
                            />
                        </div>
                    )}
                </div>
                <div
                    style={{
                        position: 'relative',
                        height: `${total}px`,
                    }}
                >
                    {entries.slice(start, end).map((entry, offset) => {
                        const top = offsets[start + offset];
                        if (entry.type === 'band') {
                            return (
                                <div
                                    key={entry.key}
                                    style={{
                                        ...styles.line,
                                        top: `${top}px`,
                                        width: `${width}px`,
                                        borderBottom: `1px solid ${T.lineStrong}`,
                                    }}
                                >
                                    <BandInner
                                        tone={entry.group.tone}
                                        title={entry.group.title}
                                        count={entry.group.rows.length}
                                        hint={entry.group.hint}
                                        style={{
                                            ...styles.bandInner,
                                            width: bandWidth,
                                        }}
                                    />
                                </div>
                            );
                        }
                        if (entry.type === 'empty') {
                            return (
                                <div
                                    key={entry.key}
                                    style={{
                                        ...styles.line,
                                        ...styles.empty,
                                        alignItems: 'center',
                                        top: `${top}px`,
                                        width: `${width}px`,
                                    }}
                                >
                                    {entry.text}
                                </div>
                            );
                        }
                        const { row } = entry;
                        return (
                            <Row
                                key={entry.key}
                                row={row}
                                tone={rowTone(row, tones)}
                                top={top}
                                height={heights[start + offset]}
                                width={width}
                                tagsWidth={tagsWidth}
                                columns={columns}
                                layout={layout}
                                dupe={(dupes && dupes[row.id]) || 0}
                                catalog={catalog}
                                selected={selected.has(row.id)}
                                disabled={disabled}
                                pendingOnly={pendingOnly}
                                canRemoveRows={canRemoveRows}
                                onToggleRow={onToggleRow}
                                onOpenReason={setOpenReason}
                                onAddTag={onAddTag}
                                onRemoveRow={onRemoveRow}
                                onApproveRow={onApproveRow}
                                onPutBack={onPutBack}
                            />
                        );
                    })}
                </div>
            </div>
            {openReason &&
                createPortal(
                    <ReasonPopover
                        open={openReason}
                        catalog={catalog}
                        onClose={() => setOpenReason(null)}
                        onRemoveTag={onRemoveTag}
                        onAddNoteTag={onAddNoteTag}
                    />,
                    document.body,
                )}
        </div>
    );
};

ModerationTable.defaultProps = {
    wrap: false,
    dupes: null,
    height: 620,
    disabled: false,
    pendingOnly: false,
    canRemoveRows: true,
    tones: { remove: 'remove', approve: 'approve' },
};

ModerationTable.propTypes = {
    wrap: bool,
    dupes: object, // eslint-disable-line react/forbid-prop-types
    groups: arrayOf(
        shape({
            key: string.isRequired,
            tone: string,
            title: string,
            hint: string,
            emptyText: string,
            rows: arrayOf(object).isRequired,
        }),
    ).isRequired,
    columns: arrayOf(string).isRequired,
    catalog: arrayOf(object).isRequired,
    selected: instanceOf(Set).isRequired,
    sort: shape({ key: string, direction: string }).isRequired,
    height: number,
    disabled: bool,
    pendingOnly: bool,
    canRemoveRows: bool,
    tones: shape({ remove: string, approve: string }),
    label: string.isRequired,
    onSort: func.isRequired,
    onToggleRow: func.isRequired,
    onToggleAll: func.isRequired,
    onRemoveTag: func.isRequired,
    onAddNoteTag: func.isRequired,
    onAddTag: func.isRequired,
    onRemoveRow: func.isRequired,
    onApproveRow: func.isRequired,
    onPutBack: func.isRequired,
};

export default ModerationTable;
