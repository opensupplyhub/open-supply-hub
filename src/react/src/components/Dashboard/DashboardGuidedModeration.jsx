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
import {
    ASC,
    SORT_ROW,
    SORT_SECTION,
    combineSections,
    nextSort,
} from './guidedModerationSorting';
import {
    addGuidedModerationTag,
    clearGuidedModeration,
    fetchGuidedModeration,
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
    fetchList,
    clearList,
    toggleRow,
    addTag,
    removeTag,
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

    const canApply = selected.length > 0 && code !== '' && !applying;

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

            {combined ? (
                <GuidedModerationSection
                    title="All rows"
                    description={COMBINED_DESCRIPTION}
                    rows={combineSections(toRemove, toApprove)}
                    columns={columns}
                    selected={selected}
                    onToggleRow={toggleRow}
                    sortBy={sort.sortBy}
                    order={sort.order}
                    onSort={onSort}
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
                    />
                </React.Fragment>
            )}
        </div>
    );
};

DashboardGuidedModeration.defaultProps = {
    error: null,
    applyError: null,
    list: null,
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
    fetchList: func.isRequired,
    clearList: func.isRequired,
    toggleRow: func.isRequired,
    addTag: func.isRequired,
    removeTag: func.isRequired,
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
    };
}

export default connect(
    mapStateToProps,
    mapDispatchToProps,
)(DashboardGuidedModeration);
