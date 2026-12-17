import React, { useEffect, useState } from 'react';
import { connect } from 'react-redux';
import { arrayOf, bool, func, number, shape, string } from 'prop-types';
import Button from '@material-ui/core/Button';
import CircularProgress from '@material-ui/core/CircularProgress';
import FormControlLabel from '@material-ui/core/FormControlLabel';
import MenuItem from '@material-ui/core/MenuItem';
import Paper from '@material-ui/core/Paper';
import Select from '@material-ui/core/Select';
import Switch from '@material-ui/core/Switch';
import Typography from '@material-ui/core/Typography';

import GuidedModerationSection from './GuidedModerationSection';
import GuidedModerationEmailDialog from './GuidedModerationEmailDialog';
import {
    ASC,
    SORT_ROW,
    SORT_SECTION,
    combineSections,
    nextSort,
    numericSortColumns,
} from './guidedModerationSorting';
import {
    addGuidedModerationTag,
    clearGuidedModeration,
    closeGuidedModerationEmail,
    decideGuidedModeration,
    editGuidedModerationEmail,
    fetchGuidedModeration,
    fetchGuidedModerationEmail,
    removeGuidedModerationTag,
    toggleGuidedModerationRow,
} from '../../actions/guidedModeration';

const TO_REMOVE_DESCRIPTION =
    'These rows carry an error serious enough that they should not go on ' +
    'Open Supply Hub until it is fixed. Clearing every such error on a row ' +
    'moves it down to the rows to approve.';

const TO_APPROVE_DESCRIPTION =
    'Nothing on these rows holds them back. Adding a critical error to a ' +
    'row moves it up to the rows to remove.';

/*
 * A moderator presses Approve even when nothing is being removed: with lists
 * as OS Hub stores them, approving is the step that loads the rows, so a list
 * left undecided never reaches the site at all.
 */
const DECIDE_HELP =
    'When the two sections are right, approve or reject the list. You read ' +
    'and can edit the contributor email before anything happens. Approve ' +
    'even when there is nothing to remove - it is what loads the rows.';

const decidedMessage = (decision, list) => {
    /*
     * The list was decided before this page was opened, so there is no
     * outcome from this session to report - only the state it is now in.
     */
    if (decision === null) {
        return list.status === 'APPROVED'
            ? 'This list has already been approved. Its rows have been ' +
                  'loaded and its contributor has been emailed.'
            : 'This list has already been rejected. No rows were loaded ' +
                  'and its contributor has been emailed.';
    }
    const sent = decision.feedback_email.will_send
        ? `The email was sent to ${decision.feedback_email.recipient}.`
        : 'No contributor email address was on file, so no email was sent.';
    return decision.list.status === 'APPROVED'
        ? `Approved. ${decision.removed_item_ids.length} row(s) were removed ` +
              `and the rest are being loaded. ${sent}`
        : `Rejected. No rows were loaded. ${sent}`;
};

const COMBINED_DESCRIPTION =
    'Every submitted row, in one list. The Section column says which side a ' +
    'row is on, and sorting by it brings the rows to remove to the top.';

const styles = Object.freeze({
    /*
     * The controls stay with the moderator down the page. In the split view
     * there are two scrolling boxes stacked, so the page itself still scrolls
     * and the tag picker would otherwise leave the viewport while they work
     * through the second section.
     */
    controls: Object.freeze({
        padding: '16px',
        marginBottom: '24px',
        display: 'flex',
        alignItems: 'center',
        flexWrap: 'wrap',
        gap: '12px',
        position: 'sticky',
        top: 0,
        zIndex: 3,
    }),
    select: Object.freeze({ minWidth: '260px' }),
    decision: Object.freeze({
        padding: '16px',
        marginBottom: '24px',
        display: 'flex',
        alignItems: 'center',
        flexWrap: 'wrap',
        gap: '12px',
    }),
    error: Object.freeze({ color: '#b00020', marginBottom: '16px' }),
    summary: Object.freeze({ marginBottom: '16px' }),
    spacer: Object.freeze({ flexGrow: 1 }),
});

const DashboardGuidedModeration = ({
    listID,
    fetching,
    error,
    applying,
    applyError,
    list,
    columns,
    counts,
    toRemove,
    toApprove,
    catalog,
    selected,
    email,
    deciding,
    decideError,
    decision,
    fetchList,
    clearList,
    toggleRow,
    addTag,
    removeTag,
    openEmail,
    editEmail,
    closeEmail,
    decide,
}) => {
    const [code, setCode] = useState('');
    const [combined, setCombined] = useState(false);
    /*
     * One sort for the page, not one per table: in the split view a moderator
     * reading down "to remove" and then "to approve" is comparing the same
     * thing, so the two tables must be in the same order.
     */
    const [sort, setSort] = useState({ sortBy: SORT_ROW, order: ASC });

    const onSort = clicked =>
        setSort(current => nextSort(current.sortBy, current.order, clicked));

    /*
     * Leaving the combined view drops the Section column, so a sort on it
     * would leave the page sorted by a column with no header to click and no
     * way back. Fall back to the row order the page opens on.
     */
    const onToggleCombined = next => {
        setCombined(next);
        if (!next) {
            setSort(current =>
                current.sortBy === SORT_SECTION
                    ? { sortBy: SORT_ROW, order: ASC }
                    : current,
            );
        }
    };

    /*
     * `mapDispatchToProps` here takes only `dispatch`, so connect builds it
     * once and these two are stable across renders - listing them does not
     * turn this into a refetch on every render.
     */
    useEffect(() => {
        fetchList(listID);
        return clearList;
    }, [listID, fetchList, clearList]);

    if (fetching && !list) {
        return <CircularProgress />;
    }

    if (error) {
        return (
            <Typography style={styles.error}>
                {Array.isArray(error) ? error.join(' ') : String(error)}
            </Typography>
        );
    }

    if (!list) {
        return null;
    }

    /*
     * Decided from the list's own status as well as from this page's state,
     * so returning to a list someone already approved does not offer the
     * buttons again - the server refuses a second decision, but only after
     * the moderator has read and edited an email that could never be sent.
     */
    const decided =
        decision !== null ||
        list.status === 'APPROVED' ||
        list.status === 'REJECTED';
    const canApply =
        selected.length > 0 && code !== '' && !applying && !decided;
    /*
     * Both sections decide together which columns are numbers, so the same
     * header cannot sort as numbers in one table and as text in the other.
     */
    const allRows = combineSections(toRemove, toApprove);
    const numericColumns = numericSortColumns(allRows, columns);

    return (
        <div>
            <Typography variant="headline">{list.name}</Typography>
            <Typography variant="body1" style={styles.summary}>
                {`${counts.total} rows from ${
                    list.contributor || 'an unknown contributor'
                }. ${counts.to_remove} to remove, ${
                    counts.to_approve
                } to approve.`}
                {counts.incomplete_checks > 0 &&
                    ` ${counts.incomplete_checks} row(s) were not fully
                      checked.`}
            </Typography>

            <Paper style={styles.controls}>
                <Typography>
                    {selected.length === 0
                        ? 'Select rows to tag'
                        : `${selected.length} row(s) selected`}
                </Typography>
                <Select
                    value={code}
                    onChange={event => setCode(event.target.value)}
                    displayEmpty
                    style={styles.select}
                    inputProps={{ 'aria-label': 'Error tag' }}
                    /*
                     * `inputProps` labels the hidden input the form submits.
                     * The element a person (or a screen reader) actually
                     * reaches is the display div, so it needs the label too.
                     */
                    SelectDisplayProps={{
                        'aria-label': 'Error tag',
                        role: 'button',
                    }}
                >
                    <MenuItem value="">
                        <em>Choose an error tag</em>
                    </MenuItem>
                    {catalog.map(tag => (
                        <MenuItem key={tag.code} value={tag.code}>
                            {tag.is_critical
                                ? `${tag.label} (critical)`
                                : tag.label}
                        </MenuItem>
                    ))}
                </Select>
                <Button
                    variant="contained"
                    color="primary"
                    disabled={!canApply}
                    onClick={() => addTag(listID, selected, code)}
                >
                    Add tag
                </Button>
                <Button
                    variant="outlined"
                    disabled={!canApply}
                    onClick={() => removeTag(listID, selected, code)}
                >
                    Remove tag
                </Button>
                <div style={styles.spacer} />
                <FormControlLabel
                    control={
                        <Switch
                            checked={combined}
                            onChange={event =>
                                onToggleCombined(event.target.checked)
                            }
                            inputProps={{ 'aria-label': 'Show as one list' }}
                        />
                    }
                    label="Show as one list"
                />
                {applying && <CircularProgress size={24} />}
            </Paper>

            {applyError && (
                <Typography style={styles.error}>
                    {Array.isArray(applyError)
                        ? applyError.join(' ')
                        : String(applyError)}
                </Typography>
            )}

            <Paper style={styles.decision}>
                {decided ? (
                    <Typography>{decidedMessage(decision, list)}</Typography>
                ) : (
                    <React.Fragment>
                        <Typography>{DECIDE_HELP}</Typography>
                        <div style={styles.spacer} />
                        {/*
                         * Not while a tag action is in flight: the draft is
                         * built from the tags as they stand, and asking for
                         * it before the tag commits would show the moderator
                         * an email describing a different split from the one
                         * the decision then acts on.
                         */}
                        <Button
                            variant="outlined"
                            disabled={applying}
                            onClick={() => openEmail(listID, 'reject')}
                        >
                            Reject list
                        </Button>
                        <Button
                            variant="contained"
                            color="primary"
                            disabled={applying}
                            onClick={() => openEmail(listID, 'approve')}
                        >
                            Approve list
                        </Button>
                    </React.Fragment>
                )}
            </Paper>

            <GuidedModerationEmailDialog
                email={email}
                deciding={deciding}
                decideError={decideError}
                onEdit={(field, value) => editEmail({ field, value })}
                onClose={closeEmail}
                onConfirm={(whichDecision, subject, body) =>
                    decide(listID, whichDecision, subject, body)
                }
            />

            {combined ? (
                <GuidedModerationSection
                    title="All rows"
                    description={COMBINED_DESCRIPTION}
                    rows={allRows}
                    columns={columns}
                    selected={selected}
                    onToggleRow={toggleRow}
                    sortBy={sort.sortBy}
                    order={sort.order}
                    onSort={onSort}
                    numericColumns={numericColumns}
                    showSection
                />
            ) : (
                <React.Fragment>
                    <GuidedModerationSection
                        title="Rows to remove"
                        description={TO_REMOVE_DESCRIPTION}
                        rows={toRemove}
                        columns={columns}
                        selected={selected}
                        onToggleRow={toggleRow}
                        sortBy={sort.sortBy}
                        order={sort.order}
                        onSort={onSort}
                        numericColumns={numericColumns}
                    />
                    <GuidedModerationSection
                        title="Rows to approve"
                        description={TO_APPROVE_DESCRIPTION}
                        rows={toApprove}
                        columns={columns}
                        selected={selected}
                        onToggleRow={toggleRow}
                        sortBy={sort.sortBy}
                        order={sort.order}
                        onSort={onSort}
                        numericColumns={numericColumns}
                    />
                </React.Fragment>
            )}
        </div>
    );
};

DashboardGuidedModeration.defaultProps = {
    error: null,
    applyError: null,
    decideError: null,
    list: null,
    decision: null,
};

DashboardGuidedModeration.propTypes = {
    listID: string.isRequired,
    fetching: bool.isRequired,
    // logErrorAndDispatchFailure dispatches a list of messages, not an object.
    error: arrayOf(string),
    applying: bool.isRequired,
    applyError: arrayOf(string),
    list: shape({ name: string, contributor: string }),
    columns: arrayOf(string).isRequired,
    counts: shape({}).isRequired,
    toRemove: arrayOf(shape({ id: number })).isRequired,
    toApprove: arrayOf(shape({ id: number })).isRequired,
    catalog: arrayOf(shape({ code: string })).isRequired,
    selected: arrayOf(number).isRequired,
    email: shape({ open: bool.isRequired }).isRequired,
    deciding: bool.isRequired,
    decideError: arrayOf(string),
    decision: shape({
        list: shape({ status: string }),
        removed_item_ids: arrayOf(number),
        feedback_email: shape({ will_send: bool, recipient: string }),
    }),
    fetchList: func.isRequired,
    clearList: func.isRequired,
    toggleRow: func.isRequired,
    addTag: func.isRequired,
    removeTag: func.isRequired,
    openEmail: func.isRequired,
    editEmail: func.isRequired,
    closeEmail: func.isRequired,
    decide: func.isRequired,
};

function mapStateToProps(
    {
        guidedModeration: {
            fetching,
            error,
            applying,
            applyError,
            list,
            columns,
            counts,
            toRemove,
            toApprove,
            catalog,
            selected,
            email,
            deciding,
            decideError,
            decision,
        },
    },
    {
        match: {
            params: { listID },
        },
    },
) {
    return {
        listID,
        fetching,
        error,
        applying,
        applyError,
        list,
        columns,
        counts,
        toRemove,
        toApprove,
        catalog,
        selected,
        email,
        deciding,
        decideError,
        decision,
    };
}

function mapDispatchToProps(dispatch) {
    return {
        fetchList: listID => dispatch(fetchGuidedModeration(listID)),
        clearList: () => dispatch(clearGuidedModeration()),
        toggleRow: itemID => dispatch(toggleGuidedModerationRow(itemID)),
        addTag: (listID, itemIDs, code) =>
            dispatch(addGuidedModerationTag(listID, itemIDs, code)),
        removeTag: (listID, itemIDs, code) =>
            dispatch(removeGuidedModerationTag(listID, itemIDs, code)),
        openEmail: (listID, decision) =>
            dispatch(fetchGuidedModerationEmail(listID, decision)),
        editEmail: edit => dispatch(editGuidedModerationEmail(edit)),
        closeEmail: () => dispatch(closeGuidedModerationEmail()),
        decide: (listID, decision, subject, body) =>
            dispatch(decideGuidedModeration(listID, decision, subject, body)),
    };
}

export default connect(
    mapStateToProps,
    mapDispatchToProps,
)(DashboardGuidedModeration);
