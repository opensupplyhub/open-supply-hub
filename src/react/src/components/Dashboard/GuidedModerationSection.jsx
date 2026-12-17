import React from 'react';
import {
    arrayOf,
    bool,
    func,
    instanceOf,
    number,
    shape,
    string,
} from 'prop-types';
import Checkbox from '@material-ui/core/Checkbox';
import Chip from '@material-ui/core/Chip';
import Paper from '@material-ui/core/Paper';
import Table from '@material-ui/core/Table';
import TableBody from '@material-ui/core/TableBody';
import TableCell from '@material-ui/core/TableCell';
import TableHead from '@material-ui/core/TableHead';
import TableRow from '@material-ui/core/TableRow';
import TableSortLabel from '@material-ui/core/TableSortLabel';
import Typography from '@material-ui/core/Typography';

import {
    ASC,
    SECTION_TO_REMOVE,
    SORT_ERRORS,
    SORT_ROW,
    SORT_SECTION,
    columnSortKey,
    fileRowNumber,
    sortRows,
} from './guidedModerationSorting';

const styles = Object.freeze({
    section: Object.freeze({ marginBottom: '32px' }),
    heading: Object.freeze({ marginBottom: '8px' }),
    empty: Object.freeze({ padding: '16px', fontStyle: 'italic' }),
    criticalChip: Object.freeze({ marginRight: '4px' }),
    suggestionChip: Object.freeze({ marginRight: '4px', opacity: 0.65 }),
    incomplete: Object.freeze({ fontStyle: 'italic' }),
    /*
     * The whole list goes on one page, so the box scrolls rather than the
     * page: a moderator keeps the controls and the headers in view while
     * working down a list of any length.
     */
    scrollBox: Object.freeze({
        maxHeight: '60vh',
        overflow: 'auto',
    }),
    /*
     * MUI v3's Table collapses its borders, and a browser does not honour
     * `position: sticky` on a cell inside a collapsed-border table. Separating
     * them (with no spacing, so nothing moves) is what makes the header pin -
     * the same thing MUI v4's `stickyHeader` does.
     */
    table: Object.freeze({
        borderCollapse: 'separate',
        borderSpacing: 0,
    }),
    /*
     * Sticky goes on each header cell, not on the row: a row's background does
     * not paint over the cells scrolling beneath it, so a sticky row shows the
     * body through itself.
     */
    stickyCell: Object.freeze({
        position: 'sticky',
        top: 0,
        zIndex: 2,
        backgroundColor: '#fff',
    }),
});

const SectionLabel = ({ section }) => (
    <Typography variant="caption">
        {section === SECTION_TO_REMOVE ? 'To remove' : 'To approve'}
    </Typography>
);

SectionLabel.propTypes = { section: string.isRequired };

/*
 * The table both views are made of. Which section a row is in is decided by
 * the server from the row's tags, so this component never works that out - it
 * renders what it is handed, and sorting only changes the order.
 */
const GuidedModerationSection = ({
    title,
    description,
    rows,
    columns,
    selected,
    selectableRowIds,
    onToggleRow,
    sortBy,
    order,
    onSort,
    showSection,
    numericColumns,
}) => {
    const sorted = sortRows(rows, sortBy, order, numericColumns);

    /*
     * `null` means every row may be selected, which is the ordinary case
     * while a list is being moderated. A list that is still releasing
     * passes the held rows, and the rows that have gone out are shown
     * without a working checkbox rather than hidden - a moderator reading
     * the list needs to see what went out, and offering a checkbox the
     * server would refuse is worse than showing the row as settled.
     */
    const selectable =
        selectableRowIds === null ? null : new Set(selectableRowIds);
    const isSelectable = row => selectable === null || selectable.has(row.id);

    const sortableHeader = (key, label) => (
        <TableCell
            key={key}
            style={styles.stickyCell}
            // Tells a screen reader which column is sorted, and which way.
            sortDirection={sortBy === key ? order : false}
        >
            <TableSortLabel
                active={sortBy === key}
                direction={order}
                onClick={() => onSort(key)}
            >
                {label}
            </TableSortLabel>
        </TableCell>
    );

    return (
        <div style={styles.section}>
            <Typography variant="title" style={styles.heading}>
                {`${title} (${rows.length})`}
            </Typography>
            <Typography variant="body1" style={styles.heading}>
                {description}
            </Typography>
            <Paper>
                {rows.length === 0 ? (
                    <Typography style={styles.empty}>No rows.</Typography>
                ) : (
                    <div style={styles.scrollBox}>
                        <Table style={styles.table}>
                            <TableHead>
                                <TableRow>
                                    <TableCell
                                        padding="checkbox"
                                        style={styles.stickyCell}
                                    />
                                    {showSection &&
                                        sortableHeader(SORT_SECTION, 'Section')}
                                    {sortableHeader(SORT_ROW, 'Row')}
                                    {columns.map(column =>
                                        sortableHeader(
                                            columnSortKey(column),
                                            column,
                                        ),
                                    )}
                                    {sortableHeader(SORT_ERRORS, 'Errors')}
                                </TableRow>
                            </TableHead>
                            <TableBody>
                                {sorted.map(row => (
                                    <TableRow key={row.id} hover>
                                        <TableCell padding="checkbox">
                                            <Checkbox
                                                checked={selected.includes(
                                                    row.id,
                                                )}
                                                disabled={!isSelectable(row)}
                                                onChange={() =>
                                                    onToggleRow(row.id)
                                                }
                                                inputProps={{
                                                    'aria-label': isSelectable(
                                                        row,
                                                    )
                                                        ? `Select row ${fileRowNumber(
                                                              row,
                                                          )}`
                                                        : `Row ${fileRowNumber(
                                                              row,
                                                          )} has already gone out and cannot be changed`,
                                                }}
                                            />
                                        </TableCell>
                                        {showSection && (
                                            <TableCell>
                                                <SectionLabel
                                                    section={row.section}
                                                />
                                            </TableCell>
                                        )}
                                        <TableCell>
                                            {fileRowNumber(row)}
                                        </TableCell>
                                        {columns.map(column => (
                                            <TableCell key={column}>
                                                {row.columns[column] || ''}
                                            </TableCell>
                                        ))}
                                        <TableCell>
                                            {row.tags.map(tag => (
                                                <Chip
                                                    key={`${tag.code}-${tag.field}`}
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
                                                    style={
                                                        tag.is_critical
                                                            ? styles.criticalChip
                                                            : styles.suggestionChip
                                                    }
                                                />
                                            ))}
                                            {row.automated_check_incomplete && (
                                                <Typography
                                                    variant="caption"
                                                    style={styles.incomplete}
                                                >
                                                    Automated checks did not
                                                    finish for this row.
                                                </Typography>
                                            )}
                                        </TableCell>
                                    </TableRow>
                                ))}
                            </TableBody>
                        </Table>
                    </div>
                )}
            </Paper>
        </div>
    );
};

GuidedModerationSection.defaultProps = {
    sortBy: SORT_ROW,
    order: ASC,
    showSection: false,
    numericColumns: null,
    selectableRowIds: null,
};

GuidedModerationSection.propTypes = {
    title: string.isRequired,
    description: string.isRequired,
    rows: arrayOf(
        shape({
            id: number.isRequired,
            row_index: number.isRequired,
            columns: shape({}).isRequired,
            automated_check_incomplete: bool,
            section: string,
            tags: arrayOf(
                shape({
                    code: string.isRequired,
                    label: string.isRequired,
                    field: string,
                    is_critical: bool,
                }),
            ).isRequired,
        }),
    ).isRequired,
    columns: arrayOf(string).isRequired,
    selected: arrayOf(number).isRequired,
    // null means every row; a list is only restricted while it is still
    // releasing rows to their contributor.
    selectableRowIds: arrayOf(number),
    onToggleRow: func.isRequired,
    sortBy: string,
    order: string,
    onSort: func.isRequired,
    showSection: bool,
    // A Set of sort keys, from `numericSortColumns` over every row on the
    // page; null lets the rows handed in decide for themselves.
    numericColumns: instanceOf(Set),
};

export default GuidedModerationSection;
