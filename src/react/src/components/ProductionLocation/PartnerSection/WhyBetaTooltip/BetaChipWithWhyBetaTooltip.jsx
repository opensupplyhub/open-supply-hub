import React, { useCallback, useEffect, useRef } from 'react';
import { object, shape, string } from 'prop-types';
import Tooltip from '@material-ui/core/Tooltip';
import Typography from '@material-ui/core/Typography';
import { withStyles } from '@material-ui/core/styles';

import BetaChip from '../../../Shared/BetaChip/BetaChip';
import useInteractiveTooltip from '../../../Shared/IconComponent/hooks';
import {
    GA_LINK_PLACEMENT,
    sendLocationPartnerBetaFeedbackLinkClick,
} from '../../../../util/analytics/gaCustomEvents';
import useViewerUserIdForAnalytics from '../../../../util/analytics/hooks';
import whyBetaTooltipStyles from './styles';
import {
    WHY_BETA_TITLE,
    WHY_BETA_BODY,
    WHY_BETA_LINK_TEXT,
    WHY_BETA_LINK_HREF,
    WHY_BETA_ENTER_DELAY_MS,
} from './constants';

let nextTooltipId = 0;

/**
 * The Beta chip beside a beta partner field's title, with the "Why beta?"
 * explanation as a tooltip (OSDEV-3940; it replaces the fixed card
 * OSDEV-3778 put at the end of the section).
 *
 * The tooltip is controlled here rather than by Material-UI's own
 * listeners so that one set of rules covers every input:
 *  - hover opens after a short rest on the chip and closes when the
 *    pointer has left both the chip and the tooltip, so the suggestions
 *    link inside it can be clicked;
 *  - focus opens at once and Escape closes, for keyboard users;
 *  - a tap opens at once (there is no hover on touch) and a tap or click
 *    anywhere outside the chip and the tooltip closes.
 *
 * A click on the suggestions link sends the
 * LOCATION_PARTNER_BETA_FEEDBACK_LINK_CLICK analytics event when
 * `gaSpotlightContext` names the section (partner group, OS ID and this
 * field's label), as the other Spotlight links do.
 */
const BetaChipWithWhyBetaTooltip = ({ classes, gaSpotlightContext }) => {
    const viewerUserId = useViewerUserIdForAnalytics();
    const tooltipIdRef = useRef(null);
    if (tooltipIdRef.current === null) {
        nextTooltipId += 1;
        tooltipIdRef.current = `why-beta-tooltip-${nextTooltipId}`;
    }
    const triggerRef = useRef(null);
    const contentRef = useRef(null);

    const {
        open,
        setOpen,
        clearCloseTimer,
        clearOpenTimer,
        handleTriggerEnter,
        handleTriggerLeave,
        handlePopperEnter,
        handlePopperLeave,
    } = useInteractiveTooltip({ enterDelayMs: WHY_BETA_ENTER_DELAY_MS });

    const openNow = useCallback(() => {
        clearOpenTimer();
        clearCloseTimer();
        setOpen(true);
    }, [clearCloseTimer, clearOpenTimer, setOpen]);

    const closeNow = useCallback(() => {
        clearOpenTimer();
        clearCloseTimer();
        setOpen(false);
    }, [clearCloseTimer, clearOpenTimer, setOpen]);

    // While open: Escape closes wherever focus is (the chip, or the link
    // inside the tooltip), and a press outside the chip and the tooltip
    // closes, which is the only way to dismiss it on a touch screen.
    useEffect(() => {
        if (!open) {
            return undefined;
        }
        const handleKeyDown = event => {
            if (event.key === 'Escape' || event.key === 'Esc') {
                closeNow();
            }
        };
        const handlePressOutside = event => {
            const inTrigger = triggerRef.current?.contains(event.target);
            const inContent = contentRef.current?.contains(event.target);
            if (!inTrigger && !inContent) {
                closeNow();
            }
        };
        document.addEventListener('keydown', handleKeyDown);
        document.addEventListener('mousedown', handlePressOutside);
        document.addEventListener('touchstart', handlePressOutside);
        return () => {
            document.removeEventListener('keydown', handleKeyDown);
            document.removeEventListener('mousedown', handlePressOutside);
            document.removeEventListener('touchstart', handlePressOutside);
        };
    }, [open, closeNow]);

    const handleKeyDown = event => {
        if (event.key === 'Enter' || event.key === ' ') {
            event.preventDefault();
            openNow();
        }
    };

    const handleSuggestionsClick = () => {
        if (!gaSpotlightContext) {
            return;
        }
        sendLocationPartnerBetaFeedbackLinkClick({
            partnerGroup: gaSpotlightContext.partner_group,
            linkPlacement: GA_LINK_PLACEMENT.BETA_CHIP_TOOLTIP,
            destinationUrl: WHY_BETA_LINK_HREF,
            osId: gaSpotlightContext.os_id,
            partnerFieldName: gaSpotlightContext.partner_field_name,
            viewerUserId,
        });
    };

    const content = (
        <div ref={contentRef} data-testid="why-beta-tooltip">
            <Typography component="h4" className={classes.title}>
                {WHY_BETA_TITLE}
            </Typography>
            <Typography component="p" className={classes.body}>
                {WHY_BETA_BODY}
            </Typography>
            <a
                href={WHY_BETA_LINK_HREF}
                className={classes.link}
                onClick={handleSuggestionsClick}
            >
                {WHY_BETA_LINK_TEXT}
            </a>
        </div>
    );

    return (
        <Tooltip
            id={tooltipIdRef.current}
            title={content}
            placement="top"
            open={open}
            disableHoverListener
            disableFocusListener
            disableTouchListener
            classes={{ popper: classes.popper, tooltip: classes.tooltip }}
            PopperProps={{
                onMouseEnter: handlePopperEnter,
                onMouseLeave: handlePopperLeave,
            }}
        >
            <span
                ref={triggerRef}
                className={classes.trigger}
                role="button"
                tabIndex={0}
                aria-label={`Beta. ${WHY_BETA_TITLE}`}
                onMouseEnter={handleTriggerEnter}
                onMouseLeave={handleTriggerLeave}
                onFocus={openNow}
                onBlur={handleTriggerLeave}
                onClick={openNow}
                onKeyDown={handleKeyDown}
                data-testid="why-beta-chip"
            >
                <BetaChip />
            </span>
        </Tooltip>
    );
};

BetaChipWithWhyBetaTooltip.propTypes = {
    classes: object.isRequired,
    gaSpotlightContext: shape({
        partner_group: string,
        os_id: string,
        partner_field_name: string,
    }),
};

BetaChipWithWhyBetaTooltip.defaultProps = {
    gaSpotlightContext: null,
};

export default withStyles(whyBetaTooltipStyles)(BetaChipWithWhyBetaTooltip);
