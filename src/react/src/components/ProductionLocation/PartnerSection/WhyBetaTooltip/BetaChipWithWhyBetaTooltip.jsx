import React, { useEffect, useRef, useState } from 'react';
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
    TAP_SLOP_PX,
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
 *  - the chip is a disclosure button (WAI-ARIA disclosure pattern):
 *    focus alone does not open it; Enter, Space, a click or a tap
 *    toggles it without moving focus (a tap gives the chip none at all,
 *    since its touchend is cancelled), and the card's text is announced
 *    through a polite live region so a screen reader user hears it
 *    without going looking; Tab from the open chip moves into
 *    the link (the popper is portaled, so Tab alone would not reach
 *    it); from the link, Tab moves on past the chip, Shift+Tab goes
 *    back to it, and Escape returns to it, each closing the tooltip;
 *  - a press anywhere outside the chip and the tooltip closes it.
 * Escape, the outside press, the one-open-at-a-time rule and the return
 * of focus to the chip on any close come from `useInteractiveTooltip`.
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
        openNow,
        closeNow,
        isInPopper,
        pressInPopperRef,
        handleTriggerEnter,
        handleTriggerLeave,
        handlePopperEnter,
    } = useInteractiveTooltip({
        enterDelayMs: WHY_BETA_ENTER_DELAY_MS,
        popperId: tooltipIdRef.current,
        triggerRef,
    });

    // What the live region says: the card's text once the chip has been
    // activated (not on hover, which a screen reader user rarely does by
    // accident), cleared on close so the next activation is announced
    // again.
    const [announcement, setAnnouncement] = useState('');
    // Where a touch on the chip started, so a finger that drifts a little
    // during a tap still counts as a tap and a real scroll does not.
    const touchStartRef = useRef(null);

    useEffect(() => {
        if (!open) {
            setAnnouncement('');
        }
    }, [open]);

    const focusTrigger = () => triggerRef.current?.focus();

    const toggle = () => {
        if (open) {
            closeNow();
            return;
        }
        setAnnouncement(`${WHY_BETA_TITLE} ${WHY_BETA_BODY}`);
        openNow();
    };

    const handleTriggerMouseEnter = () => {
        // Coming back from the tooltip onto the chip: it is already open,
        // so no delay, or it would dip and re-grow.
        if (open) {
            openNow();
        } else {
            handleTriggerEnter();
        }
    };

    // Tabbing off the chip closes it, unless focus is moving into the
    // tooltip or a press inside the tooltip caused the blur (Safari gives
    // such a blur no relatedTarget).
    const handleTriggerBlur = event => {
        if (isInPopper(event.relatedTarget) || pressInPopperRef.current) {
            return;
        }
        handleTriggerLeave();
    };

    const handleTriggerKeyDown = event => {
        if (event.key === 'Enter' || event.key === ' ') {
            event.preventDefault();
            toggle();
            return;
        }
        // The open card is the next thing after the chip, as a disclosure
        // panel would be, though the popper sits at the end of the body.
        if (event.key === 'Tab' && !event.shiftKey && open) {
            const link = contentRef.current?.querySelector('a');
            if (link) {
                event.preventDefault();
                link.focus();
            }
        }
    };

    // iOS Safari does not promise a click on an element that is not a
    // link or control, so a tap is handled from its touch events. The
    // touchend's default is cancelled so the click the browser would
    // synthesise after it neither toggles again nor lands on the link
    // once the tooltip has rendered.
    const touchPoint = event => {
        const touch = event.touches?.[0] ?? event.changedTouches?.[0];
        return touch ? { x: touch.clientX, y: touch.clientY } : null;
    };
    const handleTriggerTouchStart = event => {
        touchStartRef.current = touchPoint(event);
    };
    const handleTriggerTouchMove = event => {
        const start = touchStartRef.current;
        const now = touchPoint(event);
        if (
            start &&
            now &&
            Math.hypot(now.x - start.x, now.y - start.y) > TAP_SLOP_PX
        ) {
            touchStartRef.current = null;
        }
    };
    const handleTriggerTouchEnd = event => {
        if (!touchStartRef.current) {
            return;
        }
        touchStartRef.current = null;
        if (event.cancelable) {
            event.preventDefault();
        }
        toggle();
    };

    // The tooltip sits at the end of the document, so Tab from the link
    // would run off the page and Shift+Tab would land before the popper.
    // Both close it and put focus back on the chip first. Shift+Tab then
    // stays there; Tab is left to run its default from the chip, so
    // focus moves on to whatever follows it in the page.
    const handleLinkKeyDown = event => {
        if (event.key !== 'Tab') {
            return;
        }
        closeNow();
        focusTrigger();
        if (event.shiftKey) {
            event.preventDefault();
        }
    };

    // Focus leaving the link some other way closes the tooltip, unless it
    // lands on the chip or inside the tooltip, or a press inside the
    // tooltip caused the blur.
    const handleLinkBlur = event => {
        const { relatedTarget } = event;
        if (
            relatedTarget === triggerRef.current ||
            isInPopper(relatedTarget) ||
            pressInPopperRef.current
        ) {
            return;
        }
        closeNow();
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
                onKeyDown={handleLinkKeyDown}
                onBlur={handleLinkBlur}
            >
                {WHY_BETA_LINK_TEXT}
            </a>
        </div>
    );

    return (
        <>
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
                    // Delayed, so a move back onto the chip cancels it.
                    onMouseLeave: handleTriggerLeave,
                }}
            >
                <span
                    ref={triggerRef}
                    className={classes.trigger}
                    role="button"
                    tabIndex={0}
                    aria-expanded={open}
                    onMouseEnter={handleTriggerMouseEnter}
                    onMouseLeave={handleTriggerLeave}
                    onBlur={handleTriggerBlur}
                    onClick={toggle}
                    onKeyDown={handleTriggerKeyDown}
                    onTouchStart={handleTriggerTouchStart}
                    onTouchMove={handleTriggerTouchMove}
                    onTouchEnd={handleTriggerTouchEnd}
                    data-testid="why-beta-chip"
                >
                    <BetaChip />
                </span>
            </Tooltip>
            {/* Beside the chip, not inside it, so the card's text does not
                become part of the button's name. */}
            <span
                className={classes.srOnly}
                aria-live="polite"
                aria-atomic="true"
                data-testid="why-beta-announcement"
            >
                {announcement}
            </span>
        </>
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
