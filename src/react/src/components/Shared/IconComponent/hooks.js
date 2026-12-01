import { useState, useRef, useCallback, useEffect } from 'react';

import LEAVE_TRIGGER_DELAY_MS from './constants';

/**
 * Open state for a tooltip the pointer can move into: leaving the
 * trigger schedules the close, and entering the popper cancels it.
 *
 * `enterDelayMs` (default 0, as the section info icon opens at once)
 * holds the open until the pointer has rested on the trigger that long,
 * so a tooltip on an element the pointer sweeps across, such as the
 * Beta chip in a field's title row, does not flash (OSDEV-3940).
 * Leaving the trigger before the delay elapses cancels the open.
 */
const useInteractiveTooltip = ({ enterDelayMs = 0 } = {}) => {
    const [open, setOpen] = useState(false);
    const closeTimerRef = useRef(null);
    const openTimerRef = useRef(null);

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
        clearCloseTimer,
        clearOpenTimer,
        handleTriggerEnter,
        handleTriggerLeave,
        handlePopperEnter,
        handlePopperLeave,
    };
};

export default useInteractiveTooltip;
