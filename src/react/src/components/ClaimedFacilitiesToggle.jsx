import React from 'react';
import { bool, func, string } from 'prop-types';
import { connect } from 'react-redux';
import FormControlLabel from '@material-ui/core/FormControlLabel';
import Switch from '@material-ui/core/Switch';
import { withStyles } from '@material-ui/core/styles';
import noop from 'lodash/noop';

import { updateClaimedFilter } from '../actions/filters';
import { fetchFacilities } from '../actions/facilities';
import { FACILITIES_REQUEST_PAGE_SIZE } from '../util/constants';

const styles = theme =>
    Object.freeze({
        // FormControlLabel keeps a 48px-tall box even around a small
        // Switch; pin it to the switch's height so no gap opens up
        // between the toggle and the results list.
        root: Object.freeze({
            height: '28px',
            marginLeft: '-4px',
            marginRight: 0,
        }),
        label: Object.freeze({
            fontFamily: theme.typography.fontFamily,
            fontSize: '16px',
            fontWeight: theme.typography.fontWeightSemiBoldPlus,
        }),
    });

// Sends `claimed=true` to the old /api/facilities/ API when on, and drops
// the param when off, then reruns the current search. Unlike the Search
// button, a single result does not open that facility's page: the user
// stays on the list, next to the switch.
function ClaimedFacilitiesToggle({
    label,
    claimedOnly,
    disabled,
    onToggle,
    classes,
}) {
    return (
        <FormControlLabel
            classes={{ root: classes.root, label: classes.label }}
            control={
                <Switch
                    size="small"
                    color="primary"
                    checked={claimedOnly}
                    onChange={e => onToggle(e.target.checked)}
                    disabled={disabled}
                    inputProps={{ 'data-testid': 'claimed-facilities-toggle' }}
                />
            }
            label={label}
        />
    );
}

ClaimedFacilitiesToggle.defaultProps = {
    label: 'Show only claimed facilities',
};

ClaimedFacilitiesToggle.propTypes = {
    label: string,
    claimedOnly: bool.isRequired,
    disabled: bool.isRequired,
    onToggle: func.isRequired,
};

const mapStateToProps = ({
    filters: { claimed },
    facilities: {
        facilities: { fetching, isInfiniteLoading },
    },
}) => ({
    claimedOnly: claimed === 'true',
    // A next-page request still in flight would append the old search's
    // results to the new list.
    disabled: fetching || isInfiniteLoading,
});

const mapDispatchToProps = dispatch => ({
    onToggle: checked => {
        dispatch(updateClaimedFilter(checked ? 'true' : ''));
        return dispatch(
            fetchFacilities({
                pageSize: FACILITIES_REQUEST_PAGE_SIZE,
                pushNewRoute: noop,
            }),
        );
    },
});

export default connect(
    mapStateToProps,
    mapDispatchToProps,
)(withStyles(styles)(ClaimedFacilitiesToggle));
