import React from 'react';
import { connect } from 'react-redux';
import { arrayOf, bool, func, number, object, shape, string } from 'prop-types';
import { withStyles } from '@material-ui/core/styles';
import Typography from '@material-ui/core/Typography';
import InfoOutlined from '@material-ui/icons/InfoOutlined';

import IconComponent from '../../Shared/IconComponent/IconComponent';

import BetaChip from '../../Shared/BetaChip/BetaChip';
import { toggleSectionOpen } from '../../../actions/sectionNavigation';
import { useScrollToSection } from '../PartnerSection/PartnerSectionItem/useScrollToSection';
import CollapsibleSection from './CollapsibleSection';
import LevelsInfo from './LevelsInfo';

import {
    CALCULATION_HEADING,
    COMPONENT_INFO,
    PROFILE_COMPLETENESS_LABEL,
    PROFILE_COMPLETENESS_SECTION_ID,
    STEP_ACTOR_LABELS,
    STEP_ACTORS,
    STRENGTHEN_SECTION_TITLE,
} from './constants';
import {
    formatComponentValue,
    formatLevelDescription,
    formatScore,
    getStrengthenSteps,
} from './utils';
import profileCompletenessStyles from './styles';

const StepActor = ({ classes, actor }) => {
    return (
        <span
            className={`${classes.stepActor} ${classes[`stepActor_${actor}`]}`}
            title={`Action for the ${
                actor === STEP_ACTORS.FACILITY ? 'facility' : 'supply network'
            }`}
        >
            {STEP_ACTOR_LABELS[actor]}
        </span>
    );
};

/*
The profile completeness section, after the other sections and opening and
closing like them. The level itself is shown in the sidebar card; this
section holds the score, how it was reached and what would strengthen the
profile.
*/
const ProfileCompletenessSections = ({
    classes,
    className,
    profileCompleteness: score,
    isOpen,
    scrollTargetId,
    dispatch,
}) => {
    // Opened and scrolled to from the sidebar card and "Jump to", the same
    // way as Operational Details.
    const containerRef = useScrollToSection(
        scrollTargetId,
        PROFILE_COMPLETENESS_SECTION_ID,
        dispatch,
    );

    if (!score?.level) {
        return null;
    }

    const steps = getStrengthenSteps(score.components);

    return (
        <div
            id={PROFILE_COMPLETENESS_SECTION_ID}
            ref={containerRef}
            className={`${classes.sections} ${className}`}
        >
            <CollapsibleSection
                classes={classes}
                testId="profile-completeness-section"
                title={PROFILE_COMPLETENESS_LABEL}
                meta={
                    <>
                        <LevelsInfo testId="profile-completeness-levels-info" />
                        <span
                            className={classes.headerBeta}
                            data-testid="profile-completeness-beta"
                        >
                            <BetaChip />
                        </span>
                    </>
                }
                isOpen={isOpen}
                onToggle={() =>
                    dispatch(toggleSectionOpen(PROFILE_COMPLETENESS_SECTION_ID))
                }
            >
                <div data-testid="profile-completeness-calculation">
                    <div className={classes.totalLine}>
                        <span
                            className={classes.totalValue}
                            data-testid="profile-completeness-score"
                        >
                            {formatScore(score.value)}
                        </span>
                        <p
                            className={classes.levelDescription}
                            data-testid="profile-completeness-level-description"
                        >
                            {formatLevelDescription(score)}
                        </p>
                    </div>
                    <Typography
                        variant="title"
                        component="h4"
                        className={classes.subheading}
                    >
                        {CALCULATION_HEADING}
                    </Typography>
                    <p className={`${classes.note} ${classes.calculationNote}`}>
                        Completeness is the average of the components below,
                        from 0 to 1.
                        It reflects how complete, recent and widely
                        contributed-to this profile is.
                    </p>
                    <ul className={classes.breakdown}>
                        {score.components.map(component => (
                            <li
                                key={component.key}
                                className={classes.component}
                            >
                                <span className={classes.componentName}>
                                    {component.label}
                                    {COMPONENT_INFO[component.key] && (
                                        <IconComponent
                                            title={COMPONENT_INFO[component.key]}
                                            icon={InfoOutlined}
                                            className={classes.componentInfoIcon}
                                            data-testid={`profile-completeness-info-${component.key}`}
                                        />
                                    )}
                                </span>
                                <span className={classes.componentValue}>
                                    {formatComponentValue(component.value)}
                                </span>
                                <span className={classes.componentTrack}>
                                    <span
                                        className={classes.componentFill}
                                        style={{
                                            width: `${
                                                (component.value || 0) * 100
                                            }%`,
                                            display: 'block',
                                        }}
                                    />
                                </span>
                            </li>
                        ))}
                    </ul>
                </div>

                {steps.length > 0 && (
                    <div
                        className={classes.strengthen}
                        data-testid="profile-completeness-strengthen"
                    >
                        <Typography
                            variant="title"
                            component="h4"
                            className={classes.subheading}
                        >
                            {STRENGTHEN_SECTION_TITLE}
                        </Typography>
                        <ul className={classes.steps}>
                            {steps.map(step => (
                                <li
                                    key={step.key}
                                    className={classes.step}
                                    data-testid="profile-completeness-step"
                                >
                                    <div className={classes.stepText}>
                                        {step.text}
                                    </div>
                                    <div className={classes.stepDetail}>
                                        {step.detail}
                                    </div>
                                    <StepActor
                                        classes={classes}
                                        actor={step.actor}
                                    />
                                </li>
                            ))}
                        </ul>
                    </div>
                )}
            </CollapsibleSection>
        </div>
    );
};

ProfileCompletenessSections.propTypes = {
    classes: object.isRequired,
    className: string,
    profileCompleteness: shape({
        value: number,
        level: number,
        level_name: string,
        max_level: number,
        components: arrayOf(
            shape({
                key: string.isRequired,
                label: string.isRequired,
                value: number,
            }),
        ),
        scorer_version: string,
        run_date: string,
    }),
    isOpen: bool.isRequired,
    scrollTargetId: string,
    dispatch: func.isRequired,
};

ProfileCompletenessSections.defaultProps = {
    className: '',
    profileCompleteness: null,
    scrollTargetId: null,
};

const mapStateToProps = ({
    sectionNavigation: { openSectionIds, scrollTargetId },
}) => ({
    isOpen: !!openSectionIds[PROFILE_COMPLETENESS_SECTION_ID],
    scrollTargetId,
});

export default connect(mapStateToProps)(
    withStyles(profileCompletenessStyles)(ProfileCompletenessSections),
);
