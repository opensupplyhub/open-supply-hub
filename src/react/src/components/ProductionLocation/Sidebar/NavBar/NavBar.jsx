import React, { useMemo } from 'react';
import { connect } from 'react-redux';

import { withStyles } from '@material-ui/core/styles';
import MenuItem from '@material-ui/core/MenuItem';
import MenuList from '@material-ui/core/MenuList';
import Tab from '@material-ui/icons/Tab';
import BarChart from '@material-ui/icons/BarChart';
import Typography from '@material-ui/core/Typography';
import OverviewIcon from '../../../Icons/Overview';
import GeneralInformationIcon from '../../../Icons/GeneralInformation';
import OperationalDetailsIcon from '../../../Icons/OperationalDetails';

import { setScrollTargetSection } from '../../../../actions/sectionNavigation';
import { getClaimDisplayData } from '../../../../selectors/claimDataSelectors';
import { getVisiblePartnerGroups } from '../../../../selectors/partnerFieldGroupsSelectors';
import useProfileCompleteness from '../../ProfileCompleteness/hooks';
import {
    PROFILE_COMPLETENESS_LABEL,
    PROFILE_COMPLETENESS_SECTION_ID,
} from '../../ProfileCompleteness/constants';
import navBarStyles from './styles';
import { getIconURL, scrollToSection } from './utils';

const NavBar = ({
    classes,
    partnerFieldGroups: { groups },
    dispatch,
    hasOperationalDetails,
    osId,
    isEmbed,
}) => {
    // The profile completeness section is last on the page, so it is last here.
    const profileCompleteness = useProfileCompleteness(osId, {
        skip: isEmbed,
    });
    const hasProfileCompleteness = !!profileCompleteness?.level;

    const navItems = useMemo(() => {
        function handleOperationalDetailsClick(event) {
            event.preventDefault();
            dispatch(setScrollTargetSection('operational-details'));
        }

        function handleGroupClick(id) {
            return event => {
                event.preventDefault();
                dispatch(setScrollTargetSection(id));
            };
        }

        function handleDefaultSectionClick(id) {
            return event => {
                event.preventDefault();
                const element = document.getElementById(id);
                scrollToSection(element);
            };
        }

        return [
            ...[
                {
                    to: '#overview',
                    label: 'Overview',
                    Icon: OverviewIcon,
                    handler: handleDefaultSectionClick('overview'),
                    testId: 'jump-to-overview-link',
                },
                {
                    to: '#general-information',
                    label: 'General Information',
                    Icon: GeneralInformationIcon,
                    handler: handleDefaultSectionClick('general-information'),
                    testId: 'jump-to-general-information-link',
                },
            ],
            ...(hasOperationalDetails
                ? [
                      {
                          to: '#operational-details',
                          label: 'Operational Details',
                          Icon: OperationalDetailsIcon,
                          handler: handleOperationalDetailsClick,
                          testId: 'jump-to-operational-details-link',
                      },
                  ]
                : []),
            ...groups.map(group => ({
                to: `#${group.uuid}`,
                label: group.name,
                handler: handleGroupClick(group.uuid),
                testId: `jump-to-${group.name
                    .toLowerCase()
                    .replace(/\s+/g, '-')}-link`,
                Image: group.icon_file
                    ? () => (
                          <img
                              src={getIconURL(group.icon_file)}
                              width={18}
                              height={18}
                              alt={group.name}
                          />
                      )
                    : () => <Tab style={{ height: 18, width: 18 }} />,
            })),
            ...(hasProfileCompleteness
                ? [
                      {
                          to: `#${PROFILE_COMPLETENESS_SECTION_ID}`,
                          label: PROFILE_COMPLETENESS_LABEL,
                          Icon: BarChart,
                          handler: handleGroupClick(
                              PROFILE_COMPLETENESS_SECTION_ID,
                          ),
                          testId: 'jump-to-profile-completeness-link',
                      },
                  ]
                : []),
        ];
    }, [groups, hasOperationalDetails, hasProfileCompleteness]);

    return (
        <div
            className={`${classes.container} ${classes.navContainer}`}
            data-testid="jump-to-section"
        >
            <Typography
                variant="title"
                className={classes.title}
                component="h3"
            >
                Jump to
            </Typography>
            <MenuList className={classes.menuList}>
                {navItems.map(
                    ({ to, label, Icon, Image, active, handler, testId }) => (
                        <MenuItem
                            key={to}
                            className={`${classes.menuItem} ${
                                active ? classes.menuItemActive : ''
                            }`}
                            disableGutters
                            onClick={handler}
                            data-testid={testId}
                        >
                            {Image ? (
                                <Image
                                    className={`${classes.menuImage} ${
                                        active ? classes.menuImageActive : ''
                                    }`}
                                />
                            ) : (
                                <Icon
                                    className={`${classes.menuIcon} ${
                                        active ? classes.menuIconActive : ''
                                    }`}
                                />
                            )}
                            <Typography
                                variant="body1"
                                className={`${classes.menuLabel} ${
                                    active ? classes.menuLabelActive : ''
                                }`}
                            >
                                {label}
                            </Typography>
                        </MenuItem>
                    ),
                )}
            </MenuList>
        </div>
    );
};

const mapStateToProps = state => {
    const { fetching } = state.partnerFieldGroups;
    const { hasDisplayableFields } = getClaimDisplayData(state);

    return {
        partnerFieldGroups: {
            groups: getVisiblePartnerGroups(state),
            fetching,
        },
        hasOperationalDetails: hasDisplayableFields,
        osId: state.facilities?.singleFacility?.data?.properties?.os_id ?? null,
        isEmbed: !!state.embeddedMap?.embed,
    };
};

export default connect(mapStateToProps)(withStyles(navBarStyles)(NavBar));
