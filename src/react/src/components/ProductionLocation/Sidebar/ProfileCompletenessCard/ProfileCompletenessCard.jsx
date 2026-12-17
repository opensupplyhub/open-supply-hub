import React from 'react';
import { bool, func, object, string } from 'prop-types';
import { connect } from 'react-redux';
import { withStyles } from '@material-ui/core/styles';
import Typography from '@material-ui/core/Typography';
import Button from '@material-ui/core/Button';

import BetaChip from '../../../Shared/BetaChip/BetaChip';
import LevelsInfo from '../../ProfileCompleteness/LevelsInfo';
import ProfileCompletenessIndicator from '../../ProfileCompleteness/ProfileCompletenessIndicator';
import useProfileCompleteness from '../../ProfileCompleteness/hooks';
import {
    LEVEL_DESCRIPTIONS,
    PROFILE_COMPLETENESS_LABEL,
    PROFILE_COMPLETENESS_SECTION_ID,
} from '../../ProfileCompleteness/constants';
import { capitalize } from '../../ProfileCompleteness/utils';
import { setScrollTargetSection } from '../../../../actions/sectionNavigation';
import profileCompletenessCardStyles from './styles';

/*
The at-a-glance profile completeness level, as a sidebar card in the same
shape as Supply Chain Network: title, the level, a grey line, and a link
that opens the full section further down the page.

Hidden on small screens: there the sidebar stacks below the main content,
so the card would land after the section it links to.
*/
const ProfileCompletenessCard = ({ classes, osId, isEmbed, dispatch }) => {
    const score = useProfileCompleteness(osId, { skip: isEmbed });

    if (!score?.level) {
        return null;
    }

    return (
        <div
            className={classes.container}
            data-testid="profile-completeness-card"
        >
            <div className={classes.titleRow}>
                <Typography className={classes.title} component="h3">
                    {PROFILE_COMPLETENESS_LABEL}
                </Typography>
                <LevelsInfo testId="profile-completeness-card-levels-info" />
                <span
                    className={classes.beta}
                    data-testid="profile-completeness-beta"
                >
                    <BetaChip />
                </span>
            </div>
            <div className={classes.level}>
                <ProfileCompletenessIndicator score={score} />
            </div>
            <Typography className={classes.subtitle} component="p">
                {capitalize(LEVEL_DESCRIPTIONS[score.level])}
            </Typography>
            <Button
                className={classes.triggerButton}
                onClick={() =>
                    dispatch(
                        setScrollTargetSection(PROFILE_COMPLETENESS_SECTION_ID),
                    )
                }
                disableRipple
                data-testid="profile-completeness-card-details"
            >
                How it&apos;s calculated
            </Button>
        </div>
    );
};

ProfileCompletenessCard.propTypes = {
    classes: object.isRequired,
    osId: string,
    isEmbed: bool,
    dispatch: func.isRequired,
};

ProfileCompletenessCard.defaultProps = {
    osId: null,
    isEmbed: false,
};

const mapStateToProps = ({
    facilities: { singleFacility: { data } = {} } = {},
    embeddedMap: { embed } = {},
}) => ({
    osId: data?.properties?.os_id ?? null,
    isEmbed: !!embed,
});

export default connect(mapStateToProps)(
    withStyles(profileCompletenessCardStyles)(ProfileCompletenessCard),
);
