import React from 'react';
import { object, string } from 'prop-types';
import { withStyles } from '@material-ui/core/styles';
import InfoOutlined from '@material-ui/icons/InfoOutlined';

import IconComponent from '../../Shared/IconComponent/IconComponent';
import { LEVEL_NAMES, LEVELS_INFO_INTRO } from './constants';
import { formatLevelDescription } from './utils';
import profileCompletenessStyles from './styles';

/*
Info tip listing what each of the three levels means. It sits in clickable
headers, so clicks and key presses stop here instead of opening or closing
the section, as in Operational Details.
*/
const LevelsInfo = ({ classes, className, testId }) => (
    <span
        onClick={event => event.stopPropagation()}
        onKeyDown={event => event.stopPropagation()}
        role="presentation"
        className={classes.levelsInfoTrigger}
    >
        <IconComponent
            title={
                <>
                    {LEVELS_INFO_INTRO}
                    <ul className={classes.levelsInfoList}>
                        {Object.entries(LEVEL_NAMES).map(([level, name]) => (
                            <li key={level}>
                                {formatLevelDescription({
                                    level: Number(level),
                                    level_name: name,
                                })}
                            </li>
                        ))}
                    </ul>
                </>
            }
            icon={InfoOutlined}
            className={`${classes.levelsInfoIcon} ${className}`}
            data-testid={testId}
        />
    </span>
);

LevelsInfo.propTypes = {
    classes: object.isRequired,
    className: string,
    testId: string,
};

LevelsInfo.defaultProps = {
    className: '',
    testId: 'profile-completeness-levels-info',
};

export default withStyles(profileCompletenessStyles)(LevelsInfo);
