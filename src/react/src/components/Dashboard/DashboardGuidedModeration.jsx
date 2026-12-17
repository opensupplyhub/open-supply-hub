import React, { useEffect, useState } from 'react';
import { connect } from 'react-redux';
import { arrayOf, bool, func, number, shape, string } from 'prop-types';
import Button from '@material-ui/core/Button';
import CircularProgress from '@material-ui/core/CircularProgress';
import MenuItem from '@material-ui/core/MenuItem';
import Paper from '@material-ui/core/Paper';
import Select from '@material-ui/core/Select';
import Typography from '@material-ui/core/Typography';

import GuidedModerationSection from './GuidedModerationSection';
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

const styles = Object.freeze({
    controls: Object.freeze({
        padding: '16px',
        marginBottom: '24px',
        display: 'flex',
        alignItems: 'center',
        flexWrap: 'wrap',
        gap: '12px',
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
                {applying && <CircularProgress size={24} />}
            </Paper>

            {applyError && (
                <Typography style={styles.error}>
                    {Array.isArray(applyError)
                        ? applyError.join(' ')
                        : String(applyError)}
                </Typography>
            )}

            <GuidedModerationSection
                title="Rows to remove"
                description={TO_REMOVE_DESCRIPTION}
                rows={toRemove}
                columns={columns}
                selected={selected}
                onToggleRow={toggleRow}
            />
            <GuidedModerationSection
                title="Rows to approve"
                description={TO_APPROVE_DESCRIPTION}
                rows={toApprove}
                columns={columns}
                selected={selected}
                onToggleRow={toggleRow}
            />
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
