import React, { useState } from 'react';
import { withStyles } from '@material-ui/core/styles';
import { arrayOf, bool, func, number, object, shape, string } from 'prop-types';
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
import { RemoveConfirmDialog } from './RemoveRowsBar';

/*
 * The rows of a part-published list that already went out.
 *
 * Until now the page said they existed - "the rest of the list is already
 * on Open Supply Hub" - without showing them, so a moderator looking at
 * six held rows had no way to see the thirty-nine that went live and no
 * way to check what had been published in their name.
 *
 * Named for how they got there, not only for where they are. The section
 * only exists on a list auto-approval released, and nobody read these
 * rows before they went out: that is the fact a moderator opening them
 * needs, and "already on Open Supply Hub" alone does not say it.
 *
 * No tags and no Edit column: the checks that would have produced a tag
 * are spent, and a row that is already live is not waiting on anyone's
 * judgement. The one thing left to do with one is take it back off,
 * which each row offers for itself - a checkbox and a bar would be two
 * clicks and a hunt for the bar, for something done to one row at a time.
 */
export const PUBLISHED_TITLE = 'Auto-approved and on Open Supply Hub';

export const PUBLISHED_HELP =
    'These rows passed every check, so they went onto Open Supply Hub ' +
    'automatically when the list was approved - no moderator read them. ' +
    'Remove any that should not have gone out and it comes back off the ' +
    'site.';

/*
 * Said instead when the page offers no removal - a list whose rows a
 * moderator may read but not change.
 */
export const PUBLISHED_HELP_READ_ONLY =
    'These rows passed every check and went onto Open Supply Hub ' +
    'automatically when the list was approved. They cannot be changed ' +
    'from this page.';

/*
 * Collapsed by default. The rows above are the ones a moderator came to
 * act on, and opening the page onto a long list of rows they mostly do
 * not need would bury them.
 *
 * The whole header opens it, not just the word at the end of the line. A
 * moderator reading the sentence about these rows has their eye and
 * their pointer on the sentence, and sending them to a small target on
 * the far right to act on what they have just read is a step for
 * nothing.
 */
export const PublishedRowsSection = ({
    classes,
    published,
    columns,
    onRemoveRow,
    busy,
}) => {
    const [open, setOpen] = useState(false);
    const [removing, setRemoving] = useState(null);

    if (!published || !published.total) {
        return null;
    }

    const { total, shown, rows } = published;
    const capped = shown < total;
    const canRemove = onRemoveRow !== null;

    const toggle = () => setOpen(!open);

    /*
     * Enter and space, because the header is a div rather than a button:
     * a real button here would have to contain the heading and the
     * prose, and a paragraph inside a button is neither valid nor much
     * use to a screen reader.
     */
    const onKeyDown = event => {
        if (event.key === 'Enter' || event.key === ' ') {
            event.preventDefault();
            toggle();
        }
    };

    const confirmRemoval = () => {
        const row = removing;
        setRemoving(null);
        if (row) {
            onRemoveRow(row);
        }
    };

    return (
        <Paper className={classes.section}>
            <div
                className={classes.headerTarget}
                role="button"
                tabIndex={0}
                aria-expanded={open}
                onClick={toggle}
                onKeyDown={onKeyDown}
            >
                <div className={classes.header}>
                    <Typography variant="title" className={classes.title}>
                        {`${PUBLISHED_TITLE} (${total})`}
                    </Typography>
                    {/*
                     * Not a button any more - the header around it is
                     * the target - so it has to read as an action on
                     * its own: the colour and the weight are all that
                     * is left saying this box does something.
                     */}
                    <Typography
                        variant="body2"
                        color="secondary"
                        className={classes.toggle}
                    >
                        {open ? 'Hide' : 'Show'}
                    </Typography>
                </div>
                <Typography variant="body1" className={classes.prose}>
                    {canRemove ? PUBLISHED_HELP : PUBLISHED_HELP_READ_ONLY}
                </Typography>
            </div>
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
                                {canRemove && <TableCell padding="none" />}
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
                                    {canRemove && (
                                        <TableCell padding="none">
                                            <Button
                                                size="small"
                                                color="secondary"
                                                disabled={busy}
                                                className={
                                                    classes.rowRemoveButton
                                                }
                                                aria-label={`Remove row ${fileRowNumber(
                                                    row,
                                                )} from Open Supply Hub`}
                                                onClick={() => setRemoving(row)}
                                            >
                                                Remove
                                            </Button>
                                        </TableCell>
                                    )}
                                </TableRow>
                            ))}
                        </TableBody>
                    </Table>
                </React.Fragment>
            )}
            <RemoveConfirmDialog
                open={removing !== null}
                count={1}
                live
                onCancel={() => setRemoving(null)}
                onConfirm={confirmRemoval}
            />
        </Paper>
    );
};

PublishedRowsSection.defaultProps = {
    published: null,
    onRemoveRow: null,
    busy: false,
};

PublishedRowsSection.propTypes = {
    classes: object.isRequired,
    published: shape({
        total: number.isRequired,
        shown: number.isRequired,
        rows: arrayOf(object).isRequired,
    }),
    columns: arrayOf(string).isRequired,
    onRemoveRow: func,
    busy: bool,
};

export default withStyles(makePublishedRowsSectionStyles)(PublishedRowsSection);
