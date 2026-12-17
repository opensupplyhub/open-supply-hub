import React from 'react';
import { number, object, shape, string } from 'prop-types';
import { withStyles } from '@material-ui/core/styles';

import { PROFILE_COMPLETENESS_LABEL } from './constants';
import { formatLevel } from './utils';
import profileCompletenessStyles from './styles';

/*
One to three filled bars with the level's name, shown next to the score.
*/
const ProfileCompletenessIndicator = ({ classes, score }) => {
    if (!score?.level) {
        return null;
    }

    const { level, level_name: levelName, max_level: maxLevel } = score;
    const bars = Array.from({ length: maxLevel }, (_, index) => index + 1);

    return (
        <span
            className={classes.indicator}
            aria-label={`${PROFILE_COMPLETENESS_LABEL}: ${formatLevel(
                score,
            )}`}
            role="img"
            data-testid="profile-completeness-indicator"
        >
            <span className={classes.bars} aria-hidden="true">
                {bars.map(bar => (
                    <span
                        key={bar}
                        className={[
                            classes.bar,
                            classes[`barHeight${bar}`],
                            bar <= level ? classes.barFilled : '',
                        ]
                            .filter(Boolean)
                            .join(' ')}
                        data-testid={
                            bar <= level
                                ? 'profile-completeness-bar-filled'
                                : 'profile-completeness-bar-empty'
                        }
                    />
                ))}
            </span>
            {levelName && (
                <span
                    className={classes.levelName}
                    data-testid="profile-completeness-level-name"
                >
                    {levelName}
                </span>
            )}
        </span>
    );
};

ProfileCompletenessIndicator.propTypes = {
    classes: object.isRequired,
    score: shape({
        level: number,
        level_name: string,
        max_level: number,
    }),
};

ProfileCompletenessIndicator.defaultProps = {
    score: null,
};

export default withStyles(profileCompletenessStyles)(
    ProfileCompletenessIndicator,
);
