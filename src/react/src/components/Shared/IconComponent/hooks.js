import { useState, useRef, useCallback, useEffect } from 'react';

import LEAVE_TRIGGER_DELAY_MS from './constants';

// The close function of the tooltip that is open right now, so that a
// tooltip opening elsewhere closes it: one open at a time, however each
// was opened (a chip focused by keyboard keeps no mouseleave coming).
let closeActiveTooltip = null;

/**
 * Open state for a tooltip the pointer can move into: leaving the
 * trigger schedules the close, and entering the popper cancels it.
 *
 * `enterDelayMs` (default 0, as the section info icon opens at once)
 * holds the open until the pointer has rested on the trigger that long,
 * so a tooltip on an element the pointer sweeps across, such as the
 * Beta chip in a field's title row, does not flash (OSDEV-3940).
 * Leaving the trigger before the delay elapses cancels the open.
 *
 * A tooltip that also opens on click, tap or keyboard needs a way to
 * dismiss it that hover does not: pass `popperId` (the id given to the
 * Material-UI Tooltip, which it puts on the popper root) and
 * `triggerRef` (the trigger element), and while open the hook closes on
 * Escape (returning focus to the trigger when focus was inside the
 * popper) and on a press anywhere outside the trigger and the popper.
 * `isInPopper(node)` and `pressInPopperRef` let the caller tell a blur
 * caused by a press inside the popper from one that should close it.
 */
const useInteractiveTooltip = ({
    enterDelayMs = 0,
    popperId = null,
    triggerRef = null,
} = {}) => {
    const [open, setOpen] = useState(false);
    const closeTimerRef = useRef(null);
    const openTimerRef = useRef(null);
    // Set while a press (mouse or touch) that started inside the popper
    // is in progress.
    const pressInPopperRef = useRef(false);

    const clearCloseTimer = useCallback(() => {
        if (closeTimerRef.current) {
            clearTimeout(closeTimerRef.current);
            closeTimerRef.current = null;
        }
    }, []);

    const clearOpenTimer = useCallback(() => {
        if (openTimerRef.current) {
            clearTimeout(openTimerRef.current);
            openTimerRef.current = null;
        }
    }, []);

    const openNow = useCallback(() => {
        clearOpenTimer();
        clearCloseTimer();
        setOpen(true);
    }, [clearCloseTimer, clearOpenTimer]);

    const closeNow = useCallback(() => {
        clearOpenTimer();
        clearCloseTimer();
        setOpen(false);
    }, [clearCloseTimer, clearOpenTimer]);

    const handleTriggerEnter = useCallback(() => {
        clearCloseTimer();
        if (!enterDelayMs) {
            setOpen(true);
            return;
        }
        clearOpenTimer();
        openTimerRef.current = setTimeout(() => {
            openTimerRef.current = null;
            setOpen(true);
        }, enterDelayMs);
    }, [clearCloseTimer, clearOpenTimer, enterDelayMs]);

    const handleTriggerLeave = useCallback(() => {
        clearOpenTimer();
        clearCloseTimer();
        closeTimerRef.current = setTimeout(
            () => setOpen(false),
            LEAVE_TRIGGER_DELAY_MS,
        );
    }, [clearCloseTimer, clearOpenTimer]);

    const handlePopperEnter = useCallback(() => {
        clearOpenTimer();
        clearCloseTimer();
        setOpen(true);
    }, [clearCloseTimer, clearOpenTimer]);

    const handlePopperLeave = useCallback(() => setOpen(false), []);

    // The popper root is the element Material-UI gives the tooltip id,
    // so this covers the padded card as well as the content inside it.
    // `node` is an event target or relatedTarget: a DOM node or null.
    const isInPopper = useCallback(
        node => {
            if (!node || !popperId) {
                return false;
            }
            const popper = document.getElementById(popperId);
            return !!popper && popper.contains(node);
        },
        [popperId],
    );

    // One tooltip open at a time.
    useEffect(() => {
        if (!open) {
            return undefined;
        }
        if (closeActiveTooltip && closeActiveTooltip !== closeNow) {
            closeActiveTooltip();
        }
        closeActiveTooltip = closeNow;
        return () => {
            if (closeActiveTooltip === closeNow) {
                closeActiveTooltip = null;
            }
        };
    }, [open, closeNow]);

    // Escape and outside press, for a tooltip that opens on more than
    // hover.
    useEffect(() => {
        if (!open || !popperId) {
            return undefined;
        }
        const trigger = () => triggerRef?.current ?? null;
        const handleKeyDown = event => {
            if (event.key === 'Escape' || event.key === 'Esc') {
                const focusWasInPopper = isInPopper(document.activeElement);
                closeNow();
                if (focusWasInPopper) {
                    trigger()?.focus();
                }
            }
        };
        const handlePressStart = event => {
            if (isInPopper(event.target)) {
                pressInPopperRef.current = true;
                return;
            }
            if (!trigger()?.contains(event.target)) {
                closeNow();
            }
        };
        const handlePressEnd = () => {
            pressInPopperRef.current = false;
        };
        document.addEventListener('keydown', handleKeyDown);
        document.addEventListener('mousedown', handlePressStart);
        document.addEventListener('touchstart', handlePressStart);
        document.addEventListener('mouseup', handlePressEnd);
        document.addEventListener('touchend', handlePressEnd);
        // A touch the browser takes over (a scroll, say) ends in
        // touchcancel, not touchend.
        document.addEventListener('touchcancel', handlePressEnd);
        return () => {
            document.removeEventListener('keydown', handleKeyDown);
            document.removeEventListener('mousedown', handlePressStart);
            document.removeEventListener('touchstart', handlePressStart);
            document.removeEventListener('mouseup', handlePressEnd);
            document.removeEventListener('touchend', handlePressEnd);
            document.removeEventListener('touchcancel', handlePressEnd);
            pressInPopperRef.current = false;
        };
    }, [open, popperId, triggerRef, closeNow, isInPopper]);

    useEffect(
        () => () => {
            clearCloseTimer();
            clearOpenTimer();
        },
        [clearCloseTimer, clearOpenTimer],
    );

    return {
        open,
        setOpen,
        openNow,
        closeNow,
        clearCloseTimer,
        clearOpenTimer,
        isInPopper,
        pressInPopperRef,
        handleTriggerEnter,
        handleTriggerLeave,
        handlePopperEnter,
        handlePopperLeave,
    };
};

export default useInteractiveTooltip;
