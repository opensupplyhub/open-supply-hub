import React, { useCallback, useEffect, useRef, useState } from 'react';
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
 *  - focus opens at once; Enter or Space also moves focus to the link
 *    (the popper is portaled, so Tab alone would not reach it); Escape
 *    closes and returns focus to the chip;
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

    // Set while a press (mouse or touch) that started inside the tooltip is
    // in progress: the press blurs the chip, and that blur must not close
    // the tooltip under the press (Safari gives such a blur no
    // relatedTarget, so the flag is the only tell).
    const pressInContentRef = useRef(false);
    // Set by Enter or Space on the chip: once the tooltip is open, move
    // focus to its link, since the popper is portaled to the end of the
    // body and Tab would not reach it otherwise. The counter re-runs the
    // focus effect when the tooltip was already open.
    const focusLinkOnOpenRef = useRef(false);
    const [focusLinkRequest, setFocusLinkRequest] = useState(0);
    // Set while Escape returns focus to the chip, so that focus does not
    // reopen the tooltip it just closed.
    const ignoreNextFocusRef = useRef(false);

    // `node` is an event target or relatedTarget: a DOM node or null.
    const isInContent = node => !!node && !!contentRef.current?.contains(node);

    const focusTrigger = useCallback(() => {
        if (!triggerRef.current) {
            return;
        }
        ignoreNextFocusRef.current = true;
        triggerRef.current.focus();
        ignoreNextFocusRef.current = false;
    }, []);

    // While open: Escape closes wherever focus is (the chip, or the link
    // inside the tooltip) and hands focus back to the chip; a press outside
    // the chip and the tooltip closes, which is the only way to dismiss it
    // on a touch screen.
    useEffect(() => {
        if (!open) {
            return undefined;
        }
        const handleKeyDown = event => {
            if (event.key === 'Escape' || event.key === 'Esc') {
                const focusWasInContent = isInContent(document.activeElement);
                closeNow();
                if (focusWasInContent) {
                    focusTrigger();
                }
            }
        };
        const handlePressStart = event => {
            if (isInContent(event.target)) {
                pressInContentRef.current = true;
                return;
            }
            if (!triggerRef.current?.contains(event.target)) {
                closeNow();
            }
        };
        const handlePressEnd = () => {
            pressInContentRef.current = false;
        };
        document.addEventListener('keydown', handleKeyDown);
        document.addEventListener('mousedown', handlePressStart);
        document.addEventListener('touchstart', handlePressStart);
        document.addEventListener('mouseup', handlePressEnd);
        document.addEventListener('touchend', handlePressEnd);
        return () => {
            document.removeEventListener('keydown', handleKeyDown);
            document.removeEventListener('mousedown', handlePressStart);
            document.removeEventListener('touchstart', handlePressStart);
            document.removeEventListener('mouseup', handlePressEnd);
            document.removeEventListener('touchend', handlePressEnd);
            pressInContentRef.current = false;
        };
    }, [open, closeNow, focusTrigger]);

    // The popper mounts a tick after `open` turns true, so the focus move
    // Enter or Space asked for waits for it.
    useEffect(() => {
        if (!open || !focusLinkOnOpenRef.current) {
            return undefined;
        }
        const timer = setTimeout(() => {
            focusLinkOnOpenRef.current = false;
            contentRef.current?.querySelector('a')?.focus();
        }, 0);
        return () => clearTimeout(timer);
    }, [open, focusLinkRequest]);

    const handleTriggerMouseEnter = () => {
        // Coming back from the tooltip onto the chip: it is already open,
        // so no delay, or it would dip and re-grow.
        if (open) {
            openNow();
        } else {
            handleTriggerEnter();
        }
    };

    const handleTriggerFocus = () => {
        if (!ignoreNextFocusRef.current) {
            openNow();
        }
    };

    const handleTriggerBlur = event => {
        if (isInContent(event.relatedTarget) || pressInContentRef.current) {
            return;
        }
        handleTriggerLeave();
    };

    const handleTriggerKeyDown = event => {
        if (event.key === 'Enter' || event.key === ' ') {
            event.preventDefault();
            focusLinkOnOpenRef.current = true;
            setFocusLinkRequest(count => count + 1);
            openNow();
        }
    };

    // Tabbing out of the link, forwards or back to the chip, closes it
    // unless focus lands back on the chip (which keeps it open).
    const handleLinkBlur = event => {
        const { relatedTarget } = event;
        if (
            relatedTarget === triggerRef.current ||
            isInContent(relatedTarget) ||
            pressInContentRef.current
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
                onBlur={handleLinkBlur}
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
                aria-controls={open ? tooltipIdRef.current : undefined}
                onMouseEnter={handleTriggerMouseEnter}
                onMouseLeave={handleTriggerLeave}
                onFocus={handleTriggerFocus}
                onBlur={handleTriggerBlur}
                onClick={openNow}
                onKeyDown={handleTriggerKeyDown}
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
