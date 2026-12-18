import React from 'react';
import { withStyles } from '@material-ui/core/styles';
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
import Button from '@material-ui/core/Button';
import AddIcon from '@material-ui/icons/Add';
import Chip from '@material-ui/core/Chip';
import Paper from '@material-ui/core/Paper';
import Table from '@material-ui/core/Table';
import TableBody from '@material-ui/core/TableBody';
import TableCell from '@material-ui/core/TableCell';
import TableHead from '@material-ui/core/TableHead';
import TableRow from '@material-ui/core/TableRow';
import TableSortLabel from '@material-ui/core/TableSortLabel';
import Tooltip from '@material-ui/core/Tooltip';
import Typography from '@material-ui/core/Typography';
import { makeGuidedModerationSectionStyles } from '../../util/styles';

import {
    ASC,
    SECTION_TO_APPROVE,
    SECTION_TO_REMOVE,
    SECTION_UNFINISHED,
    SORT_ERRORS,
    SORT_ROW,
    SORT_SECTION,
    columnSortKey,
    fileRowNumber,
    hasCriticalError,
    sortRows,
} from './guidedModerationSorting';

/*
 * What an unfinished row says about itself. The three cases are different
 * facts, not shades of one: a critical error found before the checks
 * stopped still decides the row, a non-critical one is real but partial,
 * and nothing found at all says nothing either way.
 */
const incompleteNote = row => {
    if (hasCriticalError(row)) {
        return (
            'Automated checks did not finish, but the critical error ' +
            'shown was found before they stopped - approving the list ' +
            'still removes this row.'
        );
    }
    if (row.tags.length > 0) {
        return (
            'Automated checks did not finish. What is listed was found ' +
            'before they stopped; there may be more.'
        );
    }
    return (
        'Automated checks did not finish for this row, and found nothing ' +
        'before they stopped.'
    );
};

const SECTION_LABELS = Object.freeze({
    [SECTION_UNFINISHED]: 'Checks did not finish',
    [SECTION_TO_REMOVE]: 'To remove',
    [SECTION_TO_APPROVE]: 'To approve',
});

const SectionLabel = ({ section }) => (
    <Typography variant="caption">
        {SECTION_LABELS[section] || 'To approve'}
    </Typography>
);

SectionLabel.propTypes = { section: string.isRequired };

/*
 * The table both views are made of. Which section a row is in is decided by
 * the server from the row's tags, so this component never works that out - it
 * renders what it is handed, and sorting only changes the order.
 */
const GuidedModerationSection = ({
    classes,
    title,
    description,
    rows,
    columns,
    selectableRowIds,
    onEditRow,
    onDecideRow,
    deciding,
    sortBy,
    order,
    onSort,
    showSection,
    numericColumns,
}) => {
    const sorted = sortRows(rows, sortBy, order, numericColumns);

    /*
     * `null` means every row may be edited, which is the ordinary case
     * while a list is being moderated. A list that is still releasing
     * passes the held rows, and the rows that have gone out are shown
     * read-only rather than hidden - a moderator reading the list needs to
     * see what went out, and the dialog says why that row is settled
     * rather than silently refusing an edit.
     */
    const selectable =
        selectableRowIds === null ? null : new Set(selectableRowIds);
    const isSelectable = row => selectable === null || selectable.has(row.id);

    const sortableHeader = (key, label) => (
        <TableCell
            key={key}
            className={classes.stickyCell}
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
        <div className={classes.section}>
            <Typography variant="title" className={classes.heading}>
                {`${title} (${rows.length})`}
            </Typography>
            <Typography variant="body1" className={classes.description}>
                {description}
            </Typography>
            <Paper>
                {rows.length === 0 ? (
                    <Typography className={classes.empty}>No rows.</Typography>
                ) : (
                    <div className={classes.scrollBox}>
                        <Table className={classes.table}>
                            <TableHead>
                                <TableRow>
                                    {showSection &&
                                        sortableHeader(SORT_SECTION, 'Section')}
                                    {sortableHeader(SORT_ROW, 'Row')}
                                    {sortableHeader(SORT_ERRORS, 'Errors')}
                                    {columns.map(column =>
                                        sortableHeader(
                                            columnSortKey(column),
                                            column,
                                        ),
                                    )}
                                    <TableCell
                                        className={classes.actionHead}
                                        scope="col"
                                    >
                                        {onDecideRow ? 'Decision' : 'Edit'}
                                    </TableCell>
                                </TableRow>
                            </TableHead>
                            <TableBody>
                                {sorted.map(row => (
                                    <TableRow
                                        key={row.id}
                                        hover
                                        className={classes.clickableRow}
                                        onClick={() => onEditRow(row.id)}
                                    >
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
                                        <TableCell>
                                            <div className={classes.tagList}>
                                                {row.tags.map(tag => (
                                                    <React.Fragment
                                                        key={`${tag.code}-${tag.field}`}
                                                    >
                                                        <Chip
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
                                                            className={
                                                                tag.is_critical
                                                                    ? classes.criticalChip
                                                                    : classes.suggestionChip
                                                            }
                                                        />
                                                        {/*
                                                         * The contributor
                                                         * changed the flagged
                                                         * value and nothing
                                                         * has checked it since.
                                                         * The note says what
                                                         * changed; hovering
                                                         * shows it.
                                                         */}
                                                        {tag.contributor_edited && (
                                                            <Tooltip
                                                                title={tag.note}
                                                            >
                                                                <Chip
                                                                    label="contributor edited"
                                                                    variant="outlined"
                                                                    className={
                                                                        classes.suggestionChip
                                                                    }
                                                                />
                                                            </Tooltip>
                                                        )}
                                                    </React.Fragment>
                                                ))}
                                            </div>
                                            {row.automated_check_incomplete && (
                                                /*
                                                 * An unfinished row is
                                                 * drawn out of both
                                                 * sections, so it is read
                                                 * away from the ones
                                                 * saying what happens to
                                                 * them. A critical error
                                                 * found before the checks
                                                 * stopped still takes the
                                                 * row off on approve, and
                                                 * that is said on the row
                                                 * itself rather than left
                                                 * to the section above it.
                                                 */
                                                <Typography
                                                    variant="caption"
                                                    className={
                                                        classes.incomplete
                                                    }
                                                >
                                                    {incompleteNote(row)}
                                                </Typography>
                                            )}
                                        </TableCell>
                                        {columns.map(column => (
                                            <TableCell
                                                key={column}
                                                className={classes.dataCell}
                                            >
                                                {row.columns[column] || ''}
                                            </TableCell>
                                        ))}
                                        <TableCell
                                            className={classes.actionCell}
                                        >
                                            {/*
                                             * The row itself is clickable,
                                             * but a table row cannot be
                                             * focused or reached from the
                                             * keyboard. This button is the
                                             * control; the row click is a
                                             * convenience on top of it. It
                                             * is outlined rather than flat
                                             * because nothing else in the
                                             * table is clickable, so a
                                             * moderator has no reason to
                                             * guess that a row opens.
                                             */}
                                            <Button
                                                size="small"
                                                variant="outlined"
                                                className={classes.editButton}
                                                onClick={event => {
                                                    event.stopPropagation();
                                                    onEditRow(row.id);
                                                }}
                                                aria-label={
                                                    isSelectable(row)
                                                        ? `Edit the errors on row ${fileRowNumber(
                                                              row,
                                                          )}`
                                                        : `Row ${fileRowNumber(
                                                              row,
                                                          )} has already gone out; see its errors`
                                                }
                                            >
                                                {isSelectable(row) && (
                                                    <AddIcon
                                                        className={
                                                            classes.editIcon
                                                        }
                                                    />
                                                )}
                                                {isSelectable(row)
                                                    ? 'Edit'
                                                    : 'View'}
                                            </Button>
                                            {/*
                                             * A moderator's own verdict on
                                             * a held row. Approve lets it
                                             * out whatever was tagged on
                                             * it; Remove takes it out
                                             * without having to call a
                                             * note an error first.
                                             */}
                                            {onDecideRow && isSelectable(row) && (
                                                <span
                                                    className={
                                                        classes.decideButtons
                                                    }
                                                >
                                                    <Button
                                                        size="small"
                                                        variant="outlined"
                                                        disabled={deciding}
                                                        className={
                                                            classes.approveButton
                                                        }
                                                        onClick={event => {
                                                            event.stopPropagation();
                                                            onDecideRow(
                                                                row,
                                                                'approved',
                                                            );
                                                        }}
                                                        aria-label={`Approve row ${fileRowNumber(
                                                            row,
                                                        )}`}
                                                    >
                                                        Approve
                                                    </Button>
                                                    <Button
                                                        size="small"
                                                        variant="outlined"
                                                        disabled={deciding}
                                                        className={
                                                            classes.removeButton
                                                        }
                                                        onClick={event => {
                                                            event.stopPropagation();
                                                            onDecideRow(
                                                                row,
                                                                'removed',
                                                            );
                                                        }}
                                                        aria-label={`Remove row ${fileRowNumber(
                                                            row,
                                                        )}`}
                                                    >
                                                        Remove
                                                    </Button>
                                                </span>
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
    onDecideRow: null,
    deciding: false,
};

GuidedModerationSection.propTypes = {
    classes: object.isRequired,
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
    // Given only where a row can be approved or removed one at a time.
    onDecideRow: func,
    deciding: bool,
    // null means every row; a list is only restricted while it is still
    // releasing rows to their contributor.
    selectableRowIds: arrayOf(number),
    onEditRow: func.isRequired,
    sortBy: string,
    order: string,
    onSort: func.isRequired,
    showSection: bool,
    // A Set of sort keys, from `numericSortColumns` over every row on the
    // page; null lets the rows handed in decide for themselves.
    numericColumns: instanceOf(Set),
};

export default withStyles(makeGuidedModerationSectionStyles)(
    GuidedModerationSection,
);
