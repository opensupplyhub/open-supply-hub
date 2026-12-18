import React from 'react';
import { withStyles } from '@material-ui/core/styles';
import {
    arrayOf,
    bool,
    func,
    instanceOf,
    node,
    number,
    object,
    shape,
    string,
} from 'prop-types';
import Button from '@material-ui/core/Button';
import AddIcon from '@material-ui/icons/Add';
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
    note,
    rows,
    columns,
    selectableRowIds,
    checked,
    onCheck,
    actions,
    onEditRow,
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

    /*
     * The checkbox column is off unless the page hands in a `checked` set,
     * because most sections have no bulk action to run on a selection and
     * a column of checkboxes that does nothing is an invitation to click
     * one and wonder what happened.
     *
     * Only rows this list would accept a change to are offered: checking
     * a row that is already on Open Supply Hub would build a selection the
     * server refuses.
     */
    const choosing = checked !== null;
    const choosable = choosing ? sorted.filter(isSelectable) : [];
    const checkedHere = choosable.filter(row => checked.has(row.id));
    const allChecked =
        choosable.length > 0 && checkedHere.length === choosable.length;

    /*
     * More than one section can offer checkboxes at a time, and they all
     * read and write the same selection. Each handler rebuilds only its
     * own rows and carries everything else through untouched - otherwise
     * ticking a row here would silently clear a row ticked further down
     * the page, and the bar beside it would go back to nothing checked.
     */
    const here = new Set(sorted.map(row => row.id));
    const elsewhere = choosing
        ? Array.from(checked).filter(id => !here.has(id))
        : [];

    const toggleAll = () =>
        onCheck([
            ...elsewhere,
            ...(allChecked ? [] : choosable.map(row => row.id)),
        ]);

    const toggleRow = row =>
        onCheck([
            ...elsewhere,
            ...(checked.has(row.id)
                ? checkedHere.filter(r => r.id !== row.id).map(r => r.id)
                : [...checkedHere.map(r => r.id), row.id]),
        ]);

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
            {/*
             * The description is about the rows in this section, so with
             * none it asserts all of that about nothing - "They are
             * waiting because their automated checks did not finish"
             * directly above "No rows." The note is about rows in another
             * section, which is exactly when an empty one still has
             * something to say, so it is not held back with it.
             */}
            {rows.length > 0 && (
                <Typography variant="body1" className={classes.description}>
                    {description}
                </Typography>
            )}
            {note !== '' && (
                <Typography variant="body1" className={classes.description}>
                    {note}
                </Typography>
            )}
            {/*
             * Directly above the rows it acts on. The list decision sits
             * at the end of the page, so a bulk action put there would be
             * a button a moderator has to scroll away from the rows to
             * find, which is the thing that was hard to spot.
             */}
            {actions}
            <Paper>
                {rows.length === 0 ? (
                    <Typography className={classes.empty}>No rows.</Typography>
                ) : (
                    <div className={classes.scrollBox}>
                        <Table className={classes.table}>
                            <TableHead>
                                <TableRow>
                                    {choosing && (
                                        <TableCell
                                            className={classes.stickyCell}
                                            padding="checkbox"
                                        >
                                            <Checkbox
                                                checked={allChecked}
                                                indeterminate={
                                                    checkedHere.length > 0 &&
                                                    !allChecked
                                                }
                                                onChange={toggleAll}
                                                inputProps={{
                                                    'aria-label': `Check every row in ${title}`,
                                                }}
                                            />
                                        </TableCell>
                                    )}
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
                                    <TableCell
                                        className={classes.stickyCell}
                                        scope="col"
                                    >
                                        Edit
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
                                        {choosing && (
                                            <TableCell padding="checkbox">
                                                {/*
                                                 * The row itself opens the
                                                 * edit dialog, so the click
                                                 * stops here - checking a
                                                 * row must not also open it.
                                                 */}
                                                <Checkbox
                                                    checked={checked.has(
                                                        row.id,
                                                    )}
                                                    disabled={
                                                        !isSelectable(row)
                                                    }
                                                    onClick={event =>
                                                        event.stopPropagation()
                                                    }
                                                    onChange={() =>
                                                        toggleRow(row)
                                                    }
                                                    inputProps={{
                                                        'aria-label': `Check row ${fileRowNumber(
                                                            row,
                                                        )}`,
                                                    }}
                                                />
                                            </TableCell>
                                        )}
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
                                            <div className={classes.tagList}>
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
                                                        className={
                                                            tag.is_critical
                                                                ? classes.criticalChip
                                                                : classes.suggestionChip
                                                        }
                                                    />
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
                                        <TableCell>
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
    note: '',
    sortBy: SORT_ROW,
    order: ASC,
    showSection: false,
    numericColumns: null,
    selectableRowIds: null,
    checked: null,
    onCheck: () => {},
    actions: null,
};

GuidedModerationSection.propTypes = {
    classes: object.isRequired,
    title: string.isRequired,
    description: string.isRequired,
    /*
     * Something true about rows that are not in this section - which is
     * why it shows even when this one is empty.
     */
    note: string,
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
    // null means every row; a list is only restricted while it is still
    // releasing rows to their contributor.
    selectableRowIds: arrayOf(number),
    /*
     * A Set of checked row ids, or null for no checkbox column at all.
     * The page owns it, because what a selection is for lives there.
     */
    checked: instanceOf(Set),
    onCheck: func,
    // What to do with a selection; rendered just above the rows.
    actions: node,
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
