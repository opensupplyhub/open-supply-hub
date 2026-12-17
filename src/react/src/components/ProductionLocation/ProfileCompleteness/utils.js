import moment from 'moment';

import {
    LEVEL_DESCRIPTIONS,
    MAX_STRENGTHEN_STEPS,
    STRENGTHEN_HIDE_ABOVE,
    STRENGTHEN_STEPS,
} from './constants';

export const formatScore = value =>
    typeof value === 'number' ? value.toFixed(2) : null;

export const formatComponentValue = value =>
    typeof value === 'number' ? value.toFixed(2) : '–';

export const formatRunDate = date => {
    if (!date) return null;
    const parsed = moment(date);
    return parsed.isValid() ? parsed.format('LL') : null;
};

// "Enhanced (level 2 of 3)": the word leads, the number backs it up.
export const formatLevel = ({ level, level_name: name, max_level: maxLevel }) =>
    name
        ? `${name} (level ${level} of ${maxLevel})`
        : `Level ${level} of ${maxLevel}`;

export const capitalize = text =>
    text ? `${text.charAt(0).toUpperCase()}${text.slice(1)}` : text;

// "Extensive: a detailed…" for the section; the card shows only the sentence.
export const formatLevelDescription = ({ level, level_name: name }) => {
    const description = LEVEL_DESCRIPTIONS[level];
    if (!description) return null;
    return name ? `${name}: ${description}` : capitalize(description);
};

const componentsByKey = components =>
    (components || []).reduce(
        (acc, { key, value }) => ({ ...acc, [key]: value }),
        {},
    );

export const getStrengthenSteps = components => {
    const values = componentsByKey(components);
    const all = Object.values(values);
    if (
        all.length > 0 &&
        all.every(
            value => typeof value === 'number' && value > STRENGTHEN_HIDE_ABOVE,
        )
    ) {
        return [];
    }
    return STRENGTHEN_STEPS.filter(step => step.applies(values)).slice(
        0,
        MAX_STRENGTHEN_STEPS,
    );
};
