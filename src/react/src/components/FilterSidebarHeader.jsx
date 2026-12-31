import React from 'react';
import { object, bool, number, string } from 'prop-types';
import { withStyles, Grid } from '@material-ui/core';
import { connect } from 'react-redux';
import { get } from 'lodash';

import FacilityIcon from './FacilityIcon';
import ResultsSortDropdown from './ResultsSortDropdown';
import ShowOnly from './ShowOnly';
import DownloadLimitInfo from './DownloadLimitInfo';
import ResultsHeaderActions from './ResultsHeaderActions';
import ClaimedFacilitiesToggle from './ClaimedFacilitiesToggle';
import FeatureFlag from './FeatureFlag';
import { filterSidebarHeaderStyles } from '../util/styles';
import { PRIVATE_INSTANCE } from '../util/constants';
import { userPropType } from '../util/propTypes';

const FilterSidebarHeader = ({
    multiLine,
    facilitiesCount,
    classes,
    embed,
    user,
    isSameContributor,
    hasAppliedFilters,
    vectorTileFlagIsActive,
}) => (
    <div
        className={`${classes.header} ${
            vectorTileFlagIsActive ? classes.headerWithActions : ''
        } results-height-subtract`}
    >
        {/* With vector tiles on, the results list (FilterSidebarFacilitiesTab)
            has no header row of its own: Download and Copy Link sit on the
            title line and the claimed toggle on the count line. */}
        <div className={classes.titleLine}>
            <h1 className={classes.headerText}>
                <FacilityIcon /> Facilities
            </h1>
            <ShowOnly when={vectorTileFlagIsActive}>
                <ResultsHeaderActions />
            </ShowOnly>
        </div>
        <Grid
            container
            justify="space-between"
            alignItems="center"
            className={classes.countRow}
        >
            <Grid item className={classes.countLine}>
                <span className={multiLine ? classes.numberResults : ''}>
                    {facilitiesCount} results
                </span>
                <ShowOnly when={vectorTileFlagIsActive && !embed}>
                    <ClaimedFacilitiesToggle label="Claimed only" />
                </ShowOnly>
            </Grid>
            <ShowOnly when={!embed}>
                <Grid item>
                    <ResultsSortDropdown />
                </Grid>
            </ShowOnly>
        </Grid>
        <ShowOnly
            when={
                !embed &&
                !user.isAnon &&
                facilitiesCount > user.allowed_records_number &&
                hasAppliedFilters
            }
        >
            <FeatureFlag
                flag={PRIVATE_INSTANCE}
                isSameContributor={isSameContributor}
                alternative={<DownloadLimitInfo />}
            >
                <></>
            </FeatureFlag>
        </ShowOnly>
    </div>
);

FilterSidebarHeader.defaultProps = {
    hasAppliedFilters: false,
    vectorTileFlagIsActive: false,
};

FilterSidebarHeader.propTypes = {
    multiLine: bool.isRequired,
    facilitiesCount: number.isRequired,
    embed: string.isRequired,
    classes: object.isRequired,
    user: userPropType.isRequired,
    isSameContributor: bool.isRequired,
    hasAppliedFilters: bool,
    vectorTileFlagIsActive: bool,
};

const mapStateToProps = ({
    embeddedMap: { embed },
    facilities: {
        facilities: { data: facilities, hasAppliedFilters },
    },
    auth: {
        user: { user },
    },
    featureFlags,
}) => ({
    vectorTileFlagIsActive: get(featureFlags, 'flags.vector_tile', false),
    embed,
    facilitiesCount: get(facilities, 'count', null),
    user,
    isSameContributor: get(facilities, 'is_same_contributor', false),
    hasAppliedFilters,
});

export default withStyles(filterSidebarHeaderStyles)(
    connect(mapStateToProps)(FilterSidebarHeader),
);
