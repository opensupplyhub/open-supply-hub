import React, { useState } from 'react';
import { withStyles } from '@material-ui/core/styles';
import {
    arrayOf,
    func,
    instanceOf,
    node,
    number,
    object,
    shape,
    string,
} from 'prop-types';
import Button from '@material-ui/core/Button';
import Checkbox from '@material-ui/core/Checkbox';
import Paper from '@material-ui/core/Paper';
import Table from '@material-ui/core/Table';
import TableBody from '@material-ui/core/TableBody';
import TableCell from '@material-ui/core/TableCell';
import TableHead from '@material-ui/core/TableHead';
import TableRow from '@material-ui/core/TableRow';
import Typography from '@material-ui/core/Typography';

import { makePublishedRowsSectionStyles } from '../../util/styles';
import { fileRowNumber } from './guidedModerationSorting';

/*
 * The rows of a part-published list that already went out.
 *
 * Until now the page said they existed - "the rest of the list is already
 * on Open Supply Hub" - without showing them, so a moderator looking at
 * six held rows had no way to see the thirty-nine that went live and no
 * way to check what had been published in their name.
 *
 * Their tags are not shown and there is no Edit column: the checks that
 * would have produced a tag are spent, and a row that is already live is
 * not waiting on anyone's judgement. What a moderator can still do is
 * take one back off, which is what the checkboxes are for when the page
 * passes a selection in.
 */
export const PUBLISHED_HELP =
    'These rows went out when the list was approved and are on Open ' +
    'Supply Hub now. Check any that should not be, and they will be ' +
    'taken back off the site.';

/*
 * Said instead when the page offers no selection - a list whose rows a
 * moderator may read but not change.
 */
export const PUBLISHED_HELP_READ_ONLY =
    'These rows went out when the list was approved. They are on Open ' +
    'Supply Hub now and cannot be changed from this page.';

/*
 * Collapsed by default. The rows above are the ones a moderator came to
 * act on, and opening the page onto a long list of rows they cannot touch
 * would bury them.
 */
export const PublishedRowsSection = ({
    classes,
    published,
    columns,
    checked,
    onCheck,
    actions,
}) => {
    const [open, setOpen] = useState(false);

    if (!published || !published.total) {
        return null;
    }

    const { total, shown, rows } = published;
    const capped = shown < total;

    /*
     * Only the rows actually on screen can be checked. The section shows
     * a capped sample of a long list, and a check-all that quietly took
     * in rows nobody had seen would remove them unseen.
     */
    const choosing = checked !== null;
    const checkedHere = choosing ? rows.filter(row => checked.has(row.id)) : [];
    const allChecked =
        choosing && rows.length > 0 && checkedHere.length === rows.length;

    const toggleRow = row => {
        const next = new Set(checked);
        if (next.has(row.id)) {
            next.delete(row.id);
        } else {
            next.add(row.id);
        }
        onCheck(Array.from(next));
    };

    const toggleAll = () => {
        const next = new Set(checked);
        rows.forEach(row => {
            if (allChecked) {
                next.delete(row.id);
            } else {
                next.add(row.id);
            }
        });
        onCheck(Array.from(next));
    };

    return (
        <Paper className={classes.section}>
            <div className={classes.header}>
                <Typography variant="title" className={classes.title}>
                    {`Already on Open Supply Hub (${total})`}
                </Typography>
                <Button onClick={() => setOpen(!open)}>
                    {open ? 'Hide' : 'Show'}
                </Button>
            </div>
            <Typography variant="body1" className={classes.prose}>
                {choosing ? PUBLISHED_HELP : PUBLISHED_HELP_READ_ONLY}
            </Typography>
            {open && (
                <React.Fragment>
                    {/*
                     * Said whenever the sample is short of the whole, so a
                     * moderator counting rows on screen against the number
                     * in the heading is not left wondering where the rest
                     * went. The cap is deliberate: rendering every row is
                     * what made a long list refuse to open at all, which
                     * left its held rows with nothing able to release them.
                     */}
                    {capped && (
                        <Typography variant="body2" className={classes.capped}>
                            {`Showing the first ${shown} of ${total}.`}
                        </Typography>
                    )}
                    <Table className={classes.table}>
                        <TableHead>
                            <TableRow>
                                {choosing && (
                                    <TableCell padding="checkbox">
                                        <Checkbox
                                            checked={allChecked}
                                            onChange={toggleAll}
                                            inputProps={{
                                                'aria-label':
                                                    'Check every published row shown',
                                            }}
                                        />
                                    </TableCell>
                                )}
                                <TableCell>Row</TableCell>
                                {columns.map(column => (
                                    <TableCell key={column}>{column}</TableCell>
                                ))}
                            </TableRow>
                        </TableHead>
                        <TableBody>
                            {rows.map(row => (
                                <TableRow key={row.id}>
                                    {choosing && (
                                        <TableCell padding="checkbox">
                                            <Checkbox
                                                checked={checked.has(row.id)}
                                                onChange={() => toggleRow(row)}
                                                inputProps={{
                                                    'aria-label': `Check published row ${fileRowNumber(
                                                        row,
                                                    )}`,
                                                }}
                                            />
                                        </TableCell>
                                    )}
                                    <TableCell>{fileRowNumber(row)}</TableCell>
                                    {columns.map(column => (
                                        <TableCell key={column}>
                                            {row.columns[column] || ''}
                                        </TableCell>
                                    ))}
                                </TableRow>
                            ))}
                        </TableBody>
                    </Table>
                    {actions}
                </React.Fragment>
            )}
        </Paper>
    );
};

PublishedRowsSection.defaultProps = {
    published: null,
    checked: null,
    onCheck: () => {},
    actions: null,
};

PublishedRowsSection.propTypes = {
    classes: object.isRequired,
    published: shape({
        total: number.isRequired,
        shown: number.isRequired,
        rows: arrayOf(object).isRequired,
    }),
    columns: arrayOf(string).isRequired,
    checked: instanceOf(Set),
    onCheck: func,
    actions: node,
};

export default withStyles(makePublishedRowsSectionStyles)(PublishedRowsSection);
