import React from 'react';
import { object, oneOf, string } from 'prop-types';
import { withStyles } from '@material-ui/core/styles';
import { VERIFICATION_OPTION_TAGS } from './constants';
import styles from './styles';

/**
 * A choice in a verification dropdown, with a small tag that says this
 * kind of proof can delay the review.
 */
const VerificationOptionLabel = ({ label, tag, classes }) => (
    <span className={classes.root}>
        <span className={classes.label}>{label}</span>
        <span className={classes.tag}>{tag}</span>
    </span>
);

VerificationOptionLabel.propTypes = {
    label: string.isRequired,
    tag: oneOf(Object.values(VERIFICATION_OPTION_TAGS)).isRequired,
    classes: object.isRequired,
};

const StyledVerificationOptionLabel = withStyles(styles)(
    VerificationOptionLabel,
);

/**
 * How an option in a verification dropdown is drawn (react-select's
 * `formatOptionLabel`). In the open list an option that has a `tag` shows
 * it beside its label. An option without one, and the chosen value, show
 * the label alone. The tag is display only: the option's `label` is what
 * the claim stores, so the tag must never be folded into it.
 */
export const formatVerificationOptionLabel = (option, { context }) =>
    context === 'menu' && option.tag ? (
        <StyledVerificationOptionLabel label={option.label} tag={option.tag} />
    ) : (
        option.label
    );

const positionOf = (items, item) =>
    items && items.length
        ? `${items.indexOf(item) + 1} of ${items.length}`
        : '';

/**
 * What a screen reader is told as the focus moves through a
 * verification dropdown (react-select's `ariaLiveMessages`). The tag is
 * only drawn, so without this it is never read out. react-select
 * replaces its whole focus message with `onFocus`, so this keeps the
 * library's own wording (react-select 4) and adds the tag after the
 * label of an option that has one.
 */
export const verificationAriaLiveMessages = Object.freeze({
    onFocus: ({
        context,
        focused = {},
        options,
        label = '',
        selectValue,
        isDisabled,
        isSelected,
    }) => {
        if (context === 'value' && selectValue) {
            return `value ${label} focused, ${positionOf(
                selectValue,
                focused,
            )}.`;
        }
        if (context === 'menu') {
            const tag = focused.tag ? `, ${focused.tag},` : '';
            const status = `${isSelected ? 'selected' : 'focused'}${
                isDisabled ? ' disabled' : ''
            }`;
            return `option ${label}${tag} ${status}, ${positionOf(
                options,
                focused,
            )}.`;
        }
        return '';
    },
});

export default StyledVerificationOptionLabel;
