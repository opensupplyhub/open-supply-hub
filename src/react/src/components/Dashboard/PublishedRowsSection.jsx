import React, { useState } from 'react';
import { withStyles } from '@material-ui/core/styles';
import { arrayOf, bool, number, object, shape, string } from 'prop-types';
import Button from '@material-ui/core/Button';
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
 * Read-only, and visibly so: no checkboxes, no Edit column, no tags. The
 * server refuses changes to these rows, and a control that looked live
 * would promise something it cannot do.
 */
const PUBLISHED_HELP =
    'These rows went out when the list was approved. They are on Open ' +
    'Supply Hub now and cannot be changed from this page - a row that was ' +
    'published in error is a moderator task on the production location ' +
    'itself, not a tag change here.';

/*
 * Collapsed by default. The rows above are the ones a moderator came to
 * act on, and opening the page onto a long list of rows they cannot touch
 * would bury them.
 */
export const PublishedRowsSection = ({
    classes,
    published,
    columns,
    startOpen,
}) => {
    const [open, setOpen] = useState(startOpen);

    if (!published || !published.total) {
        return null;
    }

    const { total, shown, rows } = published;
    const capped = shown < total;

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
                {PUBLISHED_HELP}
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
                                <TableCell>Row</TableCell>
                                {columns.map(column => (
                                    <TableCell key={column}>{column}</TableCell>
                                ))}
                            </TableRow>
                        </TableHead>
                        <TableBody>
                            {rows.map(row => (
                                <TableRow key={row.id}>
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
                </React.Fragment>
            )}
        </Paper>
    );
};

PublishedRowsSection.defaultProps = {
    published: null,
    startOpen: false,
};

PublishedRowsSection.propTypes = {
    classes: object.isRequired,
    published: shape({
        total: number.isRequired,
        shown: number.isRequired,
        rows: arrayOf(object).isRequired,
    }),
    columns: arrayOf(string).isRequired,
    startOpen: bool,
};

export default withStyles(makePublishedRowsSectionStyles)(PublishedRowsSection);
