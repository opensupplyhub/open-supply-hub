import React, { useCallback, useEffect, useRef, useState } from 'react';
import { bool, func, number, object, shape } from 'prop-types';
import { connect } from 'react-redux';
import Button from '@material-ui/core/Button';
import Typography from '@material-ui/core/Typography';

import {
    fetchFacilityListCleaning,
    resetFacilityListCleaning,
} from '../actions/facilityListCleaning';
import ListCleaningReviewDialog from './ListCleaningReviewDialog';
import { DownloadFixedList, plural } from './FacilityListCleaningSuggestions';
import COLOURS from '../util/COLOURS';

/*
 * v3 of the list-cleaning feedback (OSDEV-3726): the list page no longer
 * carries the review itself. It carries one line about where the
 * contributor's single submission stands, and, while the window is still
 * open, a way for the owner to get back to the review screen. Once the
 * run has closed on a submission or a lapse, the fixed list is offered
 * here too (OSDEV-3934): the review's own download goes with the review,
 * and that file is the only place the rows the checks could not read
 * are tagged. A clean run offers nothing: that file would be the upload
 * again, next to the download of the submitted file.
 */
const styles = Object.freeze({
    box: Object.freeze({
        display: 'flex',
        flexWrap: 'wrap',
        alignItems: 'center',
        gap: '12px',
        padding: '12px 16px',
        margin: '0 0.5rem 20px 0.5rem',
        borderLeftWidth: '4px',
        borderLeftStyle: 'solid',
        borderLeftColor: COLOURS.NAVY_BLUE,
        background: '#F0F4FF',
    }),
    closed: Object.freeze({
        borderLeftColor: COLOURS.DARK_GREY,
        background: COLOURS.LIGHT_GREY,
    }),
    text: Object.freeze({ flex: '1 1 320px' }),
});

const when = iso =>
    new Date(iso).toLocaleString(undefined, {
        hour: 'numeric',
        minute: '2-digit',
        day: 'numeric',
        month: 'short',
    });

const openText = (run, isListOwner, isAdminUser) => {
    if (isListOwner) {
        return `You can still review and submit changes to this list until ${when(
            run.review_until,
        )}. After that it goes to a human moderator with whatever you have decided by then.`;
    }
    const forAdmin = isAdminUser
        ? ' Approve and reject are unavailable until then.'
        : '';
    return `The contributor can still submit changes until ${when(
        run.review_until,
    )}.${forAdmin}`;
};

const submittedText = (run, data) => {
    const applied = data.summary?.changes_applied || 0;
    const how = applied
        ? `with ${plural(applied, 'change')} from the automated checks`
        : 'as uploaded';
    return `Submitted ${when(
        run.submitted_at,
    )} ${how}. No further changes are possible; a human moderator will review it.`;
};

const statusText = (run, data, { open, isListOwner, isAdminUser }) => {
    if (open) return openText(run, isListOwner, isAdminUser);
    if (run.closed_reason === 'clean') {
        return (
            'The automated checks found nothing to fix, so the list went ' +
            'straight to a human moderator as uploaded.'
        );
    }
    if (run.closed_reason === 'submitted') return submittedText(run, data);
    const applied = data.summary?.changes_applied || 0;
    const how = applied
        ? `with the ${plural(applied, 'change')} decided by then`
        : 'as uploaded';
    return `The review window closed ${when(
        run.closed_at,
    )} without a submission, so the list went through ${how}.`;
};

const ListCleaningStatusNote = ({
    listID,
    isListOwner,
    isAdminUser,
    data,
    fetchCleaning,
    clearCleaning,
    onSubmitted,
}) => {
    const [reviewing, setReviewing] = useState(false);
    // The parent passes a new onSubmitted on every render, which makes
    // react-redux rebuild the dispatchers; keep the latest in refs so the
    // fetch-on-mount and clear-on-unmount happen once per list, not once
    // per render (a mid-submission clear would wipe the dialog's state).
    const fetchRef = useRef(fetchCleaning);
    fetchRef.current = fetchCleaning;
    const clearRef = useRef(clearCleaning);
    clearRef.current = clearCleaning;
    const submittedRef = useRef(onSubmitted);
    submittedRef.current = onSubmitted;
    useEffect(() => {
        fetchRef.current();
        return () => clearRef.current();
    }, [listID]);
    const backFromReview = useCallback(() => {
        setReviewing(false);
        if (submittedRef.current) submittedRef.current();
    }, []);
    // The review dialog clears the store slice when it unmounts, so the
    // refetch that brings this line up to date goes out once the dialog
    // has gone (an unmounting child's cleanup runs before this effect),
    // not from backFromReview: sent before the clear, its reply would
    // name a list the cleared store no longer does and be dropped.
    const wasReviewing = useRef(reviewing);
    useEffect(() => {
        if (wasReviewing.current && !reviewing) fetchRef.current();
        wasReviewing.current = reviewing;
    }, [reviewing]);

    // A ticking refetch while the window is open, so the line flips to
    // "closed" on its own when the hour runs out.
    const open = !!data?.window_open;
    useEffect(() => {
        if (!open || reviewing) return undefined;
        const ms = Math.min(60000, (data.seconds_left + 1) * 1000);
        const timer = setTimeout(() => fetchRef.current(), ms);
        return () => clearTimeout(timer);
    }, [open, reviewing, data]);

    // When the window closes while this line is on screen (the ticking
    // refetch found it lapsed), the rows below carry pre-settlement
    // values: tell the parent, as coming back from the review does. Not
    // on first render, which can already show a closed run, and not
    // while the review is on screen, whose own close reports then.
    const wasOpen = useRef(open);
    useEffect(() => {
        const closedNow = wasOpen.current && !open && !!data?.run;
        wasOpen.current = open;
        if (closedNow && !reviewing && submittedRef.current) {
            submittedRef.current();
        }
    }, [open, reviewing, data]);

    const run = data?.run;
    if (run?.status !== 'COMPLETE') return null;
    const text = statusText(run, data, { open, isListOwner, isAdminUser });
    const downloadable =
        !open &&
        (run.closed_reason === 'submitted' || run.closed_reason === 'lapsed') &&
        (isListOwner || isAdminUser);

    return (
        <>
            <div style={{ ...styles.box, ...(open ? {} : styles.closed) }}>
                <Typography style={styles.text}>{text}</Typography>
                {open && isListOwner && (
                    <Button
                        variant="contained"
                        color="primary"
                        size="small"
                        onClick={() => setReviewing(true)}
                    >
                        Resume review
                    </Button>
                )}
                {downloadable && (
                    <DownloadFixedList
                        listID={listID}
                        applied={!!data.summary?.changes_applied}
                        closed
                    />
                )}
            </div>
            {reviewing && (
                <ListCleaningReviewDialog
                    listID={listID}
                    open
                    resumed
                    onContinue={backFromReview}
                />
            )}
        </>
    );
};

ListCleaningStatusNote.defaultProps = {
    data: null,
    onSubmitted: null,
};

ListCleaningStatusNote.propTypes = {
    listID: number.isRequired,
    isListOwner: bool.isRequired,
    isAdminUser: bool.isRequired,
    data: shape({ run: object, window_open: bool }),
    fetchCleaning: func.isRequired,
    clearCleaning: func.isRequired,
    onSubmitted: func,
};

const mapStateToProps = ({ facilityListCleaning: { data } }) => ({ data });

const mapDispatchToProps = (dispatch, { listID }) => ({
    fetchCleaning: () =>
        dispatch(fetchFacilityListCleaning(listID, { silent: true })),
    clearCleaning: () => dispatch(resetFacilityListCleaning()),
});

export default connect(
    mapStateToProps,
    mapDispatchToProps,
)(ListCleaningStatusNote);
