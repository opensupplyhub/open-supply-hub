import React from 'react';
import { bool, func, string } from 'prop-types';
import { connect } from 'react-redux';
import FormControlLabel from '@material-ui/core/FormControlLabel';
import Switch from '@material-ui/core/Switch';
import { withStyles } from '@material-ui/core/styles';
import noop from 'lodash/noop';

import BadgeClaimed from './BadgeClaimed';
import COLOURS from '../util/COLOURS';

import { updateSearchClaimStatusFilter } from '../actions/filters';
import { fetchFacilities } from '../actions/facilities';
import { FACILITIES_REQUEST_PAGE_SIZE } from '../util/constants';

const styles = theme =>
    Object.freeze({
        // FormControlLabel keeps the Switch's 48px-tall box (its ripple
        // area); pin it to 28px so no gap opens up around the toggle.
        root: Object.freeze({
            height: '28px',
            marginLeft: '-4px',
            marginRight: 0,
        }),
        label: Object.freeze({
            display: 'inline-flex',
            alignItems: 'center',
            gap: '4px',
            fontFamily: theme.typography.fontFamily,
            fontSize: '16px',
            fontWeight: theme.typography.fontWeightSemiBoldPlus,
        }),
        // Band mode: a full-width strip, grey when off and in the claimed
        // badge's greens when on, so the state reads at a glance.
        band: Object.freeze({
            display: 'flex',
            alignItems: 'center',
            minHeight: '40px',
            padding: '0 24px',
            boxSizing: 'border-box',
        }),
        bandOff: Object.freeze({
            backgroundColor: 'rgba(13, 17, 40, 0.05)',
        }),
        bandOn: Object.freeze({
            backgroundColor: COLOURS.GREEN,
            '& $label': {
                color: COLOURS.GREEN_TEXT,
            },
        }),
        // The band's switch uses color="default", so the theme's purple
        // never applies; checked, its knob (`switchBase`) and track (`bar`,
        // Material UI 3's name for it) take the claimed badge's greens.
        switchBase: Object.freeze({
            '&$checked': {
                color: COLOURS.GREEN_TEXT,
                '& + $bar': {
                    backgroundColor: COLOURS.DARK_GREEN,
                },
            },
        }),
        checked: Object.freeze({}),
        bar: Object.freeze({}),
    });

// Sends `claim_status=claimed` to the old /api/facilities/ API when on
// (the v1 API's name and value), and drops
// the param when off, then reruns the current search. Unlike the Search
// button, a single result does not open that facility's page: the user
// stays on the list, next to the switch.
function ClaimedFacilitiesToggle({
    label,
    band,
    className,
    claimedOnly,
    disabled,
    onToggle,
    classes,
}) {
    const toggle = (
        <FormControlLabel
            classes={{ root: classes.root, label: classes.label }}
            control={
                <Switch
                    color={band ? 'default' : 'primary'}
                    classes={
                        band
                            ? {
                                  switchBase: classes.switchBase,
                                  checked: classes.checked,
                                  bar: classes.bar,
                              }
                            : undefined
                    }
                    checked={claimedOnly}
                    onChange={e => onToggle(e.target.checked)}
                    disabled={disabled}
                    inputProps={{ 'data-testid': 'claimed-facilities-toggle' }}
                />
            }
            label={
                band ? (
                    <>
                        <BadgeClaimed
                            color={
                                claimedOnly
                                    ? COLOURS.GREEN_TEXT
                                    : COLOURS.DARK_GREY
                            }
                        />
                        {claimedOnly
                            ? 'Showing only claimed facilities'
                            : label}
                    </>
                ) : (
                    label
                )
            }
        />
    );

    if (!band) {
        return toggle;
    }

    return (
        <div
            className={`${classes.band} ${
                claimedOnly ? classes.bandOn : classes.bandOff
            } ${className}`}
        >
            {toggle}
        </div>
    );
}

ClaimedFacilitiesToggle.defaultProps = {
    label: 'Show only claimed facilities',
    band: false,
    className: '',
};

ClaimedFacilitiesToggle.propTypes = {
    label: string,
    band: bool,
    className: string,
    claimedOnly: bool.isRequired,
    disabled: bool.isRequired,
    onToggle: func.isRequired,
};

const mapStateToProps = ({
    filters: { claimStatus },
    facilities: {
        facilities: { fetching, isInfiniteLoading },
    },
}) => ({
    claimedOnly: claimStatus === 'claimed',
    // A next-page request still in flight would append the old search's
    // results to the new list.
    disabled: fetching || isInfiniteLoading,
});

const mapDispatchToProps = dispatch => ({
    onToggle: checked => {
        dispatch(updateSearchClaimStatusFilter(checked ? 'claimed' : ''));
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
