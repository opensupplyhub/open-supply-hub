import React from 'react';
import { connect } from 'react-redux';
import { bool } from 'prop-types';
import CircularProgress from '@material-ui/core/CircularProgress';
import { Link, Route, Switch } from 'react-router-dom';

import DashboardLists from './DashboardLists';
import DashboardClaims from './DashboardClaims';
import DashboardClaimsDetails from './DashboardClaimsDetails';
import DashboardDeleteFacility from './DashboardDeleteFacility';
import DashboardMergeFacilities from './DashboardMergeFacilities';
import DashboardAdjustFacilityMatches from './DashboardAdjustFacilityMatches';
import DashboardUpdateFacilityLocation from './DashboardUpdateFacilityLocation';
import DashboardApiBlocks from './DashboardApiBlocks';
import DashboardActivityReports from './DashboardActivityReports';
import DashboardApiBlock from './DashboardApiBlock';
import DashboardLinkToOsId from './DashboardLinkToOsId';
import DashboardGeocoder from './DashboardGeocoder';
import DashboardModerationQueue from './Dashboard/DashboardModerationQueue';
import DashboardGuidedModeration from './Dashboard/DashboardGuidedModeration';
import DashboardAutomationReport from './Dashboard/DashboardAutomationReport';
import DashboardContributionRecord from './Dashboard/DashboardContributionRecord';
import ClaimsV2Dashboard from './ClaimsV2/ClaimsV2Dashboard';
import FeatureFlag from './FeatureFlag';
import RouteNotFound from './RouteNotFound';
import RequireAuthNotice from './RequireAuthNotice';

import { checkWhetherUserHasDashboardAccess } from '../util/util';

import {
    CLAIM_A_FACILITY,
    ENABLE_GUIDED_MODERATION,
    ENABLE_CLAIMS_V2_DASHBOARD,
    OARFont,
    dashboardRoute,
    dashboardListsRoute,
    dashboardClaimsRoute,
    dashboardClaimsV2Route,
    dashboardClaimsDetailsRoute,
    dashboardDeleteFacilityRoute,
    dashboardMergeFacilitiesRoute,
    dashboardAdjustFacilityMatchesRoute,
    dashboardUpdateFacilityLocationRoute,
    dashboardApiBlocksRoute,
    dashboardApiBlockRoute,
    dashboardActivityReportsRoute,
    dashboardGeocoderRoute,
    dashboardLinkOsIdRoute,
    dashboardModerationQueueRoute,
    dashboardContributionRecordRoute,
    dashboardGuidedModerationRoute,
    dashboardAutomationReportRoute,
} from '../util/constants';

import AppGrid from './AppGrid';
import AppOverflow from './AppOverflow';

const dashboardStyles = Object.freeze({
    linkSectionStyles: Object.freeze({
        display: 'flex',
        flexDirection: 'column',
    }),
    appGridStyles: Object.freeze({
        marginBottom: '100px',
    }),
    fullWidthPageStyles: Object.freeze({
        padding: '0 24px',
        marginBottom: '100px',
    }),
    fullWidthTitleStyles: Object.freeze({
        fontFamily: OARFont,
        fontWeight: 'normal',
        fontSize: '32px',
    }),
});

const TITLE = 'Dashboard';

const makeClickableSecondaryLink = ({ route, screenTitle }) => (
    <React.Fragment>
        {' / '}
        <Link to={route} href={route}>
            {screenTitle}
        </Link>
    </React.Fragment>
);

const makeClickableDashboardLinkFn = (screenTitle, secondaryLink) => () => (
    <span>
        <Link to={dashboardRoute} href={dashboardRoute}>
            Dashboard
        </Link>
        {secondaryLink && makeClickableSecondaryLink(secondaryLink)}
        {` / ${screenTitle}`}
    </span>
);

/*
 * Guided moderation is one feature across several routes, so the four of
 * them gate the same way: the page itself answers as a missing route, and
 * the breadcrumb above it renders nothing rather than a second 404.
 */
const whenGuidedModerationIsOn = (render, alternative = null) => props => (
    <FeatureFlag flag={ENABLE_GUIDED_MODERATION} alternative={alternative}>
        {render(props)}
    </FeatureFlag>
);

function Dashboard({
    userWithAccessHasSignedIn,
    fetchingSessionSignIn,
    userHasSignedIn,
}) {
    if (fetchingSessionSignIn) {
        return (
            <AppGrid title={TITLE}>
                <CircularProgress />
            </AppGrid>
        );
    }

    if (!userHasSignedIn) {
        return (
            <RequireAuthNotice
                title={TITLE}
                text="Sign in to view your Open Supply Hub Dashboard"
            />
        );
    }

    if (!userWithAccessHasSignedIn) {
        return <RouteNotFound />;
    }

    const linkSection = (
        <div style={dashboardStyles.linkSectionStyles}>
            <Link to={dashboardListsRoute}>View Contributor Lists</Link>
            <FeatureFlag flag={CLAIM_A_FACILITY}>
                <Link to={dashboardClaimsRoute}>View Facility Claims</Link>
            </FeatureFlag>
            <FeatureFlag flag={ENABLE_CLAIMS_V2_DASHBOARD}>
                <Link to={dashboardClaimsV2Route}>
                    Claims Moderation v2 (beta)
                </Link>
            </FeatureFlag>
            <Link to={dashboardDeleteFacilityRoute}>Delete a Facility</Link>
            <Link to={dashboardMergeFacilitiesRoute}>Merge Two Facilities</Link>
            <Link to={dashboardModerationQueueRoute}>Moderation Queue</Link>
            <Link to={dashboardAdjustFacilityMatchesRoute}>
                Adjust Facility Matches
            </Link>
            <Link to={dashboardUpdateFacilityLocationRoute}>
                Update Facility Location
            </Link>
            <Link to={dashboardApiBlocksRoute}>View API Blocks</Link>
            <Link to={dashboardActivityReportsRoute}>View Status Reports</Link>
            <Link to={dashboardLinkOsIdRoute}>Link to New OS ID</Link>
            <Link to={dashboardGeocoderRoute}>Geocode</Link>
            <FeatureFlag flag={ENABLE_GUIDED_MODERATION}>
                <Link to={dashboardAutomationReportRoute}>
                    What the Automated Checks Are Doing
                </Link>
            </FeatureFlag>
        </div>
    );

    /*
     * The Queue workspace needs the full viewport width (rail +
     * verification + evidence-beside-composer), so its route renders
     * outside AppGrid's centered sm={9} column with its own
     * breadcrumb. Every other dashboard route keeps the shared
     * AppGrid layout.
     */
    const claimsV2FullWidthPage = (
        <div style={dashboardStyles.fullWidthPageStyles}>
            <FeatureFlag
                flag={ENABLE_CLAIMS_V2_DASHBOARD}
                alternative={<RouteNotFound />}
            >
                <h2 style={dashboardStyles.fullWidthTitleStyles}>
                    {makeClickableDashboardLinkFn('Claims Moderation v2')()}
                </h2>
                <Route component={ClaimsV2Dashboard} />
            </FeatureFlag>
        </div>
    );

    return (
        <AppOverflow>
            <Switch>
                <Route
                    exact
                    path={dashboardClaimsV2Route}
                    render={() => claimsV2FullWidthPage}
                />
                <Route>
                    <AppGrid
                        style={dashboardStyles.appGridStyles}
                        title={
                            <Switch>
                                <Route
                                    exact
                                    path={dashboardListsRoute}
                                    render={makeClickableDashboardLinkFn(
                                        'Contributor Lists',
                                    )}
                                />
                                <Route
                                    exact
                                    path={dashboardClaimsDetailsRoute}
                                    render={() => (
                                        <FeatureFlag
                                            flag={CLAIM_A_FACILITY}
                                            alternative={TITLE}
                                        >
                                            {makeClickableDashboardLinkFn(
                                                'Facility Claim Details',
                                                {
                                                    route: dashboardClaimsRoute,
                                                    screenTitle:
                                                        'Facility Claims',
                                                },
                                            )()}
                                        </FeatureFlag>
                                    )}
                                />
                                <Route
                                    exact
                                    path={dashboardClaimsRoute}
                                    render={() => (
                                        <FeatureFlag
                                            flag={CLAIM_A_FACILITY}
                                            alternative={TITLE}
                                        >
                                            {makeClickableDashboardLinkFn(
                                                'Facility Claims',
                                            )()}
                                        </FeatureFlag>
                                    )}
                                />
                                <Route
                                    exact
                                    path={dashboardDeleteFacilityRoute}
                                    render={makeClickableDashboardLinkFn(
                                        'Delete Facility',
                                    )}
                                />
                                <Route
                                    exact
                                    path={dashboardMergeFacilitiesRoute}
                                    render={makeClickableDashboardLinkFn(
                                        'Merge Facilities',
                                    )}
                                />
                                <Route
                                    exact
                                    path={dashboardAdjustFacilityMatchesRoute}
                                    render={makeClickableDashboardLinkFn(
                                        'Adjust Facility Matches',
                                    )}
                                />
                                <Route
                                    exact
                                    path={dashboardUpdateFacilityLocationRoute}
                                    render={makeClickableDashboardLinkFn(
                                        'Update Facility Location',
                                    )}
                                />
                                <Route
                                    exact
                                    path={dashboardApiBlockRoute}
                                    render={makeClickableDashboardLinkFn(
                                        'API Block',
                                    )}
                                />
                                <Route
                                    exact
                                    path={dashboardApiBlocksRoute}
                                    render={makeClickableDashboardLinkFn(
                                        'API Blocks',
                                    )}
                                />
                                <Route
                                    exact
                                    path={dashboardActivityReportsRoute}
                                    render={makeClickableDashboardLinkFn(
                                        'Status Reports',
                                    )}
                                />
                                <Route
                                    exact
                                    path={dashboardLinkOsIdRoute}
                                    render={makeClickableDashboardLinkFn(
                                        'Link to New OS ID',
                                    )}
                                />
                                <Route
                                    exact
                                    path={dashboardGeocoderRoute}
                                    render={makeClickableDashboardLinkFn(
                                        'Geocoder',
                                    )}
                                />
                                <Route
                                    exact
                                    path={dashboardRoute}
                                    render={() => 'Dashboard'}
                                />
                                <Route
                                    exact
                                    path={dashboardModerationQueueRoute}
                                    render={makeClickableDashboardLinkFn(
                                        'Moderation Queue',
                                    )}
                                />
                                <Route
                                    exact
                                    path={dashboardContributionRecordRoute}
                                    render={makeClickableDashboardLinkFn(
                                        'Contribution Record',
                                        {
                                            route: dashboardModerationQueueRoute,
                                            screenTitle: 'Moderation Queue',
                                        },
                                    )}
                                />
                                <Route
                                    exact
                                    path={dashboardAutomationReportRoute}
                                    render={whenGuidedModerationIsOn(
                                        makeClickableDashboardLinkFn(
                                            'List Automation Report',
                                        ),
                                    )}
                                />
                                <Route
                                    exact
                                    path={dashboardGuidedModerationRoute}
                                    render={whenGuidedModerationIsOn(
                                        makeClickableDashboardLinkFn(
                                            'Guided Moderation',
                                            {
                                                route: dashboardListsRoute,
                                                screenTitle:
                                                    'Contributor Lists',
                                            },
                                        ),
                                    )}
                                />
                            </Switch>
                        }
                    >
                        <Switch>
                            <Route
                                exact
                                path={dashboardListsRoute}
                                component={DashboardLists}
                            />
                            <Route
                                exact
                                path={dashboardDeleteFacilityRoute}
                                component={DashboardDeleteFacility}
                            />
                            <Route
                                exact
                                path={dashboardMergeFacilitiesRoute}
                                component={DashboardMergeFacilities}
                            />
                            <Route
                                exact
                                path={dashboardAdjustFacilityMatchesRoute}
                                component={DashboardAdjustFacilityMatches}
                            />
                            <Route
                                exact
                                path={dashboardUpdateFacilityLocationRoute}
                                component={DashboardUpdateFacilityLocation}
                            />
                            <Route
                                exact
                                path={dashboardModerationQueueRoute}
                                component={DashboardModerationQueue}
                            />
                            <Route
                                exact
                                path={dashboardContributionRecordRoute}
                                component={DashboardContributionRecord}
                            />
                            <Route
                                exact
                                path={dashboardAutomationReportRoute}
                                render={whenGuidedModerationIsOn(
                                    props => (
                                        <DashboardAutomationReport {...props} />
                                    ),
                                    <RouteNotFound />,
                                )}
                            />
                            <Route
                                exact
                                path={dashboardGuidedModerationRoute}
                                render={whenGuidedModerationIsOn(
                                    props => (
                                        <DashboardGuidedModeration {...props} />
                                    ),
                                    <RouteNotFound />,
                                )}
                            />
                            <Route
                                exact
                                path={dashboardClaimsDetailsRoute}
                                render={() => (
                                    <FeatureFlag
                                        flag={CLAIM_A_FACILITY}
                                        alternative={linkSection}
                                    >
                                        <Route
                                            component={DashboardClaimsDetails}
                                        />
                                    </FeatureFlag>
                                )}
                            />
                            <Route
                                exact
                                path={dashboardClaimsRoute}
                                render={() => (
                                    <FeatureFlag
                                        flag={CLAIM_A_FACILITY}
                                        alternative={linkSection}
                                    >
                                        <Route component={DashboardClaims} />
                                    </FeatureFlag>
                                )}
                            />
                            <Route
                                exact
                                path={dashboardApiBlockRoute}
                                component={DashboardApiBlock}
                            />
                            <Route
                                exact
                                path={dashboardApiBlocksRoute}
                                component={DashboardApiBlocks}
                            />
                            <Route
                                exact
                                path={dashboardActivityReportsRoute}
                                component={DashboardActivityReports}
                            />
                            <Route
                                exact
                                path={dashboardLinkOsIdRoute}
                                component={DashboardLinkToOsId}
                            />
                            <Route
                                exact
                                path={dashboardGeocoderRoute}
                                component={DashboardGeocoder}
                            />
                            <Route
                                exact
                                path={dashboardRoute}
                                render={() => linkSection}
                            />
                            <Route render={() => <RouteNotFound />} />
                        </Switch>
                    </AppGrid>
                </Route>
            </Switch>
        </AppOverflow>
    );
}
Dashboard.propTypes = {
    userWithAccessHasSignedIn: bool.isRequired,
    fetchingSessionSignIn: bool.isRequired,
    userHasSignedIn: bool.isRequired,
};
function mapStateToProps({
    auth: {
        user: { user },
        session: { fetching },
    },
}) {
    return {
        userWithAccessHasSignedIn: checkWhetherUserHasDashboardAccess(user),
        fetchingSessionSignIn: fetching,
        userHasSignedIn: !user.isAnon,
    };
}
export default connect(mapStateToProps)(Dashboard);
