import React from 'react';
import { screen, fireEvent, act } from '@testing-library/react';
import renderWithProviders from '../../util/testUtils/renderWithProviders';
import {
    reviewData,
    cleaningState,
} from '../../util/testUtils/listCleaningFixtures';
import ListCleaningReviewDialog from '../../components/ListCleaningReviewDialog';
import {
    applyFacilityListCleaning,
    completeApplyFacilityListCleaning,
    completeFetchFacilityListCleaning,
    failFetchFacilityListCleaning,
    recordFacilityListCleaningEvent,
    submitFacilityListCleaningDecisions,
    submitFacilityListCleaningGroupDecisions,
} from '../../actions/facilityListCleaning';

// The thunks are mocked; the plain action creators stay real, so the
// store's reducer still answers to them and a test can feed it a reply.
jest.mock('../../actions/facilityListCleaning', () => ({
    ...jest.requireActual('../../actions/facilityListCleaning'),
    fetchFacilityListCleaning: jest.fn(() => () => Promise.resolve()),
    resetFacilityListCleaning: jest.fn(() => ({
        type: 'RESET_FACILITY_LIST_CLEANING',
    })),
    submitFacilityListCleaningDecisions: jest.fn(() => () =>
        Promise.resolve(),
    ),
    submitFacilityListCleaningGroupDecisions: jest.fn(() => () =>
        Promise.resolve(),
    ),
    applyFacilityListCleaning: jest.fn(() => () => Promise.resolve()),
    recordFacilityListCleaningEvent: jest.fn(() => Promise.resolve(null)),
    beaconFacilityListCleaningEvent: jest.fn(),
}));


const actions = jest.requireMock('../../actions/facilityListCleaning');
const thunk = () => () => Promise.resolve();
const installMocks = () => {
    actions.fetchFacilityListCleaning.mockImplementation(thunk);
    actions.resetFacilityListCleaning.mockImplementation(() => ({
        type: 'RESET_FACILITY_LIST_CLEANING',
    }));
    actions.submitFacilityListCleaningDecisions.mockImplementation(thunk);
    actions.submitFacilityListCleaningGroupDecisions.mockImplementation(thunk);
    actions.applyFacilityListCleaning.mockImplementation(thunk);
    actions.recordFacilityListCleaningEvent.mockImplementation(() =>
        Promise.resolve(null),
    );
    actions.beaconFacilityListCleaningEvent.mockImplementation(() => {});
};

const renderDialog = (data, extra = {}, props = {}) => {
    const onContinue = jest.fn();
    const utils = renderWithProviders(
        <ListCleaningReviewDialog listID={42} open onContinue={onContinue} {...props} />,
        { preloadedState: cleaningState(data, extra) },
    );
    return { ...utils, onContinue };
};

const closeTour = () =>
    act(() => {
        window.dispatchEvent(new window.KeyboardEvent('keydown', { key: 'Escape' }));
    });

describe('ListCleaningReviewDialog', () => {
    beforeEach(() => {
        jest.clearAllMocks();
        installMocks();
    });

    test('waits while the checks run and lets the contributor skip', () => {
        const { onContinue } = renderDialog(reviewData({ run: { status: 'RUNNING' } }));
        expect(screen.getByText('Checking your list for problems')).toBeInTheDocument();
        expect(
            screen.getByText(/makes it more likely that your list will be accepted/),
        ).toBeInTheDocument();
        expect(
            screen.getByText('under a minute', { selector: 'strong' }),
        ).toBeInTheDocument();
        expect(screen.getByText(/Reading your file/)).toBeInTheDocument();
        expect(screen.getByRole('progressbar', { name: /Estimated progress/ })).toBeInTheDocument();
        fireEvent.click(screen.getByRole('button', { name: /Skip and go to my list/ }));
        expect(onContinue).toHaveBeenCalled();
    });

    test('explains when the checks could not run', () => {
        renderDialog(reviewData({ run: { status: 'FAILED', error: 'x' } }));
        expect(screen.getByText('Automatic checks unavailable')).toBeInTheDocument();
    });

    // The dialog opens before the upload's parse job has run, so the
    // server reports the parse beside the run (OSDEV-4020).
    const noRun = (parse, extra = {}) => ({
        run: null,
        summary: null,
        rows: [],
        enabled: true,
        tour_seen: false,
        parse,
        parsing_errors: [],
        ...extra,
    });

    test('while the file is still being read, the steps say so', () => {
        renderDialog(noRun('pending'));
        expect(screen.getByText('Checking your list for problems')).toBeInTheDocument();
        const reading = screen.getByText(/Reading your file/);
        expect(reading.textContent).toMatch(/^\u2022/);
        expect(screen.getByText(/Checking every row/).textContent).toMatch(/^\u2022/);
    });

    test('once the file is read, reading is ticked while the run starts', () => {
        renderDialog(noRun('done'));
        expect(screen.getByText(/Reading your file/).textContent).toMatch(/^\u2713/);
    });

    test('a file the parse rejected shows its errors and goes to the list', () => {
        const { onContinue } = renderDialog(
            noRun('failed', {
                parsing_errors: [
                    {
                        message: 'Required Fields are missing: name, address, country.',
                        field: 'non_field_errors',
                        type: 'RequiredFieldsMissingError',
                    },
                    { message: 'Sheet "Data" is empty.', type: 'Other' },
                ],
            }),
        );
        expect(screen.getByText('We could not read your file')).toBeInTheDocument();
        expect(screen.queryByText('Checking your list for problems')).not.toBeInTheDocument();
        // The raw message is replaced by the list page's mapped copy, with
        // its template link, so the two screens never disagree.
        expect(screen.getByText(/required columns are missing/)).toBeInTheDocument();
        expect(screen.getByRole('link', { name: /template/ })).toBeInTheDocument();
        expect(screen.getByText('Sheet "Data" is empty.')).toBeInTheDocument();
        expect(screen.getByText(/continue to have trouble/)).toBeInTheDocument();
        fireEvent.click(screen.getByRole('button', { name: /Go to my list/ }));
        expect(onContinue).toHaveBeenCalled();
    });

    test('with the checks switched off and no run, it does not wait', () => {
        renderDialog(noRun('done', { enabled: false }));
        expect(screen.getByText('Automatic checks unavailable')).toBeInTheDocument();
    });

    test('switched off but the file still being read, it waits for the parse', () => {
        // The parse may yet reject the file; the switch decides nothing
        // until it has reported.
        renderDialog(noRun('pending', { enabled: false }));
        expect(screen.getByText('Checking your list for problems')).toBeInTheDocument();
        expect(screen.queryByText('Automatic checks unavailable')).not.toBeInTheDocument();
    });

    test('repeated failures to get the status say so, and a reply recovers', () => {
        const { reduxStore, onContinue } = renderDialog(noRun('pending'));
        const fail = () =>
            reduxStore.dispatch(
                failFetchFacilityListCleaning({
                    listID: 42,
                    error: ['An error prevented fetching the automated checks for this list'],
                }),
            );
        // One failed request is noise.
        act(() => {
            fail();
        });
        expect(screen.getByText('Checking your list for problems')).toBeInTheDocument();
        // Two in a row is a message, not a parse that is still running.
        act(() => {
            fail();
        });
        expect(screen.getByText('We could not check your list')).toBeInTheDocument();
        expect(screen.getByText(/An error prevented fetching/)).toBeInTheDocument();
        expect(screen.queryByText(/Reading your file/)).not.toBeInTheDocument();
        // The polling behind it carries on, so a reply moves the dialog on.
        act(() => {
            reduxStore.dispatch(
                completeFetchFacilityListCleaning({
                    listID: 42,
                    mutation: 0,
                    data: reviewData({ run: { status: 'RUNNING' } }),
                }),
            );
        });
        expect(screen.getByText('Checking your list for problems')).toBeInTheDocument();
        expect(screen.queryByText('We could not check your list')).not.toBeInTheDocument();
        fireEvent.click(screen.getByRole('button', { name: /Skip and go to my list/ }));
        expect(onContinue).toHaveBeenCalled();
    });

    test('a parse that failed on our side does not blame the file', () => {
        renderDialog(
            noRun('failed', {
                parsing_errors: [
                    {
                        message:
                            'We are currently experiencing an issue with our system and will address it as soon as we can. Please wait and try your upload again.',
                        type: 'InternalError',
                    },
                ],
            }),
        );
        expect(screen.getByText('Something went wrong on our side')).toBeInTheDocument();
        expect(screen.queryByText(/Fix the file/)).not.toBeInTheDocument();
        expect(screen.getByText(/try your upload again/)).toBeInTheDocument();
    });

    test('after the wait limit the file is still being read, and polling slows', () => {
        // 'modern' so Date.now() advances with the clock (the limit is
        // measured from when the dialog opened).
        jest.useFakeTimers('modern');
        try {
            renderDialog(noRun('pending'));
            // Mounting fetches once; every 3 s poll adds one.
            const before = actions.fetchFacilityListCleaning.mock.calls.length;
            act(() => {
                jest.advanceTimersByTime(30 * 1000);
            });
            expect(actions.fetchFacilityListCleaning.mock.calls.length).toBe(before + 10);
            act(() => {
                jest.advanceTimersByTime(3 * 60 * 1000);
            });
            expect(screen.getByText('Still reading your file')).toBeInTheDocument();
            expect(screen.getByText(/Your file is still being read/)).toBeInTheDocument();
            expect(screen.getByRole('button', { name: /Continue to my list/ })).toBeInTheDocument();
            // Past the limit the poll runs every 15 s, not every 3 s.
            const slowFrom = actions.fetchFacilityListCleaning.mock.calls.length;
            act(() => {
                jest.advanceTimersByTime(60 * 1000);
            });
            expect(actions.fetchFacilityListCleaning.mock.calls.length).toBe(slowFrom + 4);
        } finally {
            jest.useRealTimers();
        }
    });

    test('the review step shows the journey, the tracker, the tiers and the one submission', () => {
        renderDialog(reviewData());
        expect(screen.getByText('Review issues')).toBeInTheDocument();
        expect(screen.getByText('Submit for manual review')).toBeInTheDocument();
        expect(screen.getByText(/Submit within 30 min/)).toBeInTheDocument();
        // the walkthrough opens with the review
        expect(screen.getByText('Where you are in the upload')).toBeInTheDocument();
        closeTour();
        expect(screen.getByRole('button', { name: /Show me around/ })).toBeInTheDocument();
        expect(screen.getByText(/A few issues in your list need your review/)).toBeInTheDocument();
        expect(screen.getByText('Your review is 0% done')).toBeInTheDocument();
        expect(screen.getByText('Needs review (3)')).toBeInTheDocument();
        expect(screen.getByRole('button', { name: /Apply 2 changes and submit/ })).toBeInTheDocument();
        expect(recordFacilityListCleaningEvent).toHaveBeenCalledWith(
            42, 'opened', expect.objectContaining({ seconds_left: 1800 }),
        );
    });

    test('closing the walkthrough is recorded once, against the user', () => {
        renderDialog(reviewData());
        expect(screen.getByText('Where you are in the upload')).toBeInTheDocument();
        fireEvent.click(screen.getByRole('button', { name: 'Skip tour' }));
        expect(recordFacilityListCleaningEvent).toHaveBeenCalledWith(
            42, 'tour_dismissed', { how: 'skipped' },
        );
        // brought back from the header and closed again: not recorded twice
        fireEvent.click(screen.getByRole('button', { name: /Show me around/ }));
        expect(screen.getByText('Where you are in the upload')).toBeInTheDocument();
        closeTour();
        const dismissals = recordFacilityListCleaningEvent.mock.calls.filter(
            ([, kind]) => kind === 'tour_dismissed',
        );
        expect(dismissals).toHaveLength(1);
    });

    test('a user who has closed the walkthrough before starts without it', () => {
        renderDialog(reviewData({ tour_seen: true }));
        expect(screen.queryByText('Where you are in the upload')).toBeNull();
        expect(screen.getByText(/A few issues in your list need your review/)).toBeInTheDocument();
        fireEvent.click(screen.getByRole('button', { name: /Show me around/ }));
        expect(screen.getByText('Where you are in the upload')).toBeInTheDocument();
        closeTour();
        expect(recordFacilityListCleaningEvent).not.toHaveBeenCalledWith(
            42, 'tour_dismissed', expect.anything(),
        );
    });

    test('decisions go through the actions with the list id', () => {
        renderDialog(reviewData());
        closeTour();
        fireEvent.click(screen.getByRole('button', { name: /Accept all 1 fix/ }));
        expect(submitFacilityListCleaningGroupDecisions).toHaveBeenCalledWith(42, [
            { key: 'CORRECTION:workers_format:number_of_workers', decision: 'ACCEPTED' },
        ]);
        fireEvent.click(screen.getByRole('tab', { name: /Address is a PO Box/ }));
        fireEvent.click(screen.getByRole('button', { name: /^Remove 1 row$/ }));
        fireEvent.click(screen.getByLabelText('Select row 3'));
        fireEvent.click(screen.getByRole('button', { name: /^Keep original values$/ }));
        expect(submitFacilityListCleaningDecisions).toHaveBeenCalledWith(42, [
            { id: 3, decision: 'REJECTED' },
        ]);
    });

    test('resolve everything sends one request that accepts fixes and removes rows', () => {
        renderDialog(reviewData());
        closeTour();
        fireEvent.click(screen.getByRole('button', { name: /Resolve everything/ }));
        expect(submitFacilityListCleaningGroupDecisions).toHaveBeenCalledWith(42, [
            { key: 'ISSUE:address_po_box:address', decision: 'REMOVED' },
            { key: 'CORRECTION:workers_format:number_of_workers', decision: 'ACCEPTED' },
            { key: 'ISSUE:repeated_names:name', decision: 'REJECTED' },
        ]);
    });

    test('submitting as uploaded warns while anything is still flagged', () => {
        renderDialog(reviewData());
        closeTour();
        fireEvent.click(screen.getByRole('button', { name: /Continue with no changes/ }));
        expect(screen.getByText('We may not be able to approve your list')).toBeInTheDocument();
        fireEvent.click(screen.getByRole('button', { name: /Go back and fix/ }));
        expect(screen.queryByText('We may not be able to approve your list')).toBeNull();
        expect(applyFacilityListCleaning).not.toHaveBeenCalled();
        // the closing warning briefly hides the rest of the page from
        // the accessibility tree, so find the button by its text
        fireEvent.click(screen.getByText('Continue with no changes'));
        fireEvent.click(screen.getByRole('button', { name: /Continue anyway/ }));
        expect(applyFacilityListCleaning).toHaveBeenCalledWith(42, { asUploaded: true });
    });

    test('a risky submission warns with the share of flagged rows', () => {
        // 1 flagged row of 6 is over the 15% share
        renderDialog(reviewData());
        closeTour();
        fireEvent.click(screen.getByRole('button', { name: /Apply 2 changes and submit/ }));
        expect(screen.getByText(/1 row still has a required fix/)).toBeInTheDocument();
        expect(screen.getByText(/That is 17% of your list/)).toBeInTheDocument();
        fireEvent.click(screen.getByRole('button', { name: /Continue anyway/ }));
        expect(applyFacilityListCleaning).toHaveBeenCalledWith(42, {});
    });

    test('a safe submission goes straight through', () => {
        renderDialog(reviewData({ summary: { rows_flagged_unresolved: 0, rows_total: 500 } }));
        closeTour();
        fireEvent.click(screen.getByRole('button', { name: /Apply 2 changes and submit/ }));
        expect(screen.queryByText(/still has a required fix/)).toBeNull();
        expect(applyFacilityListCleaning).toHaveBeenCalledWith(42, {});
    });

    test('deciding later records a left event and returns to the list', () => {
        const { onContinue } = renderDialog(reviewData());
        closeTour();
        fireEvent.click(screen.getByRole('button', { name: /Decide later/ }));
        expect(recordFacilityListCleaningEvent).toHaveBeenCalledWith(
            42, 'left', expect.objectContaining({ via: 'button' }),
        );
        expect(onContinue).toHaveBeenCalled();
    });

    test('after the server confirms, the done screen says what happens next', () => {
        renderDialog(
            reviewData({
                summary: { rows_removed: 1, rows_flagged_unresolved: 1, changes_applied: 2 },
            }),
            { lastApplied: { applied: 2, reverted: 0 } },
        );
        expect(screen.getByText('Your list has been submitted for review')).toBeInTheDocument();
        expect(screen.getByText(/2 fixes were applied to your list, including 1 row removed/)).toBeInTheDocument();
        expect(screen.getByText(/1 row still has a required fix/)).toBeInTheDocument();
        expect(screen.getByRole('link', { name: 'standard processing times' })).toHaveAttribute(
            'href',
            'https://info.opensupplyhub.org/resources/data-processing-timelines',
        );
        expect(screen.getByText(/the download below stays available there/)).toBeInTheDocument();
        expect(
            screen.getByRole('button', { name: 'Download fixed list (CSV)' }),
        ).toHaveAttribute('href', '/api/facility-lists/42/cleaning/download/');
        expect(screen.getByRole('button', { name: /Go to my list/ })).toBeInTheDocument();
    });

    test('a submission that applied nothing offers no download', () => {
        // every fix declined and no automatic ones: the list page shows
        // no download for this list, so the done screen promises none
        renderDialog(
            reviewData({ summary: { rows_flagged_unresolved: 0, changes_applied: 0 } }),
            { lastApplied: { applied: 0, reverted: 0 } },
        );
        expect(screen.getByText(/0 fixes were applied to your list/)).toBeInTheDocument();
        expect(screen.queryByRole('button', { name: /Download .* list \(CSV\)/ })).toBeNull();
        expect(screen.queryByText(/stays available there/)).toBeNull();
        expect(screen.getByText(/go to your list page\.$/)).toBeInTheDocument();
    });

    test('a submission as uploaded offers no download', () => {
        const { reduxStore } = renderDialog(reviewData());
        closeTour();
        fireEvent.click(screen.getByRole('button', { name: /Continue with no changes/ }));
        fireEvent.click(screen.getByRole('button', { name: /Continue anyway/ }));
        // the server's reply to the submission closes the run
        act(() => {
            reduxStore.dispatch(
                completeApplyFacilityListCleaning(
                    reviewData({
                        window_open: false,
                        seconds_left: 0,
                        run: {
                            closed_reason: 'submitted',
                            submitted_at: '2026-11-09T10:40:00Z',
                            closed_at: '2026-11-09T10:40:00Z',
                        },
                        applied: { applied: 0, reverted: 0 },
                    }),
                ),
            );
        });
        expect(screen.getByText(/It went exactly as uploaded/)).toBeInTheDocument();
        // nothing changed, so the upload itself is the file: no download
        expect(screen.queryByRole('button', { name: /Download .* list \(CSV\)/ })).toBeNull();
        expect(screen.getByText(/go to your list page\.$/)).toBeInTheDocument();
    });

    test('unread rows keep the download even when nothing was applied', () => {
        // rows the parser could not read never reach the checks, so the
        // tagged CSV is the only place they are pointed out
        renderDialog(
            reviewData({
                summary: { rows_flagged_unresolved: 0, changes_applied: 0, rows_unread: 2 },
            }),
            { lastApplied: { applied: 0, reverted: 0 } },
        );
        expect(
            screen.getByRole('button', { name: 'Download fixed list (CSV)' }),
        ).toHaveAttribute('href', '/api/facility-lists/42/cleaning/download/');
        expect(screen.getByText(/the download below stays available there/)).toBeInTheDocument();
    });

    test('a closed window explains itself', () => {
        const { unmount } = renderDialog(
            reviewData({
                window_open: false,
                seconds_left: 0,
                run: { closed_reason: 'lapsed', closed_at: '2026-11-09T11:00:00Z' },
            }),
        );
        expect(screen.getByText('The review window has closed')).toBeInTheDocument();
        expect(screen.getByText(/went to a human moderator exactly as uploaded/)).toBeInTheDocument();
        expect(screen.queryByRole('button', { name: /Download .* list \(CSV\)/ })).toBeNull();
        expect(screen.getByRole('button', { name: /Go to my list/ })).toBeInTheDocument();
        unmount();
        const lapsedWithChanges = renderDialog(
            reviewData({
                window_open: false,
                seconds_left: 0,
                run: { closed_reason: 'lapsed', closed_at: '2026-11-09T11:00:00Z' },
                summary: { changes_applied: 2 },
            }),
        );
        expect(
            screen.getByText(/with the 2 changes you had decided by then/),
        ).toBeInTheDocument();
        expect(
            screen.getByRole('button', { name: 'Download fixed list (CSV)' }),
        ).toHaveAttribute('href', '/api/facility-lists/42/cleaning/download/');
        lapsedWithChanges.unmount();
        const lapsedWithUnreadRows = renderDialog(
            reviewData({
                window_open: false,
                seconds_left: 0,
                run: { closed_reason: 'lapsed', closed_at: '2026-11-09T11:00:00Z' },
                summary: { changes_applied: 0, rows_unread: 1 },
            }),
        );
        expect(screen.getByText(/exactly as uploaded/)).toBeInTheDocument();
        expect(
            screen.getByRole('button', { name: 'Download fixed list (CSV)' }),
        ).toHaveAttribute('href', '/api/facility-lists/42/cleaning/download/');
        lapsedWithUnreadRows.unmount();
        // exact repeats the parser dropped at upload are tagged in the
        // file too, so a lapse nobody opened still has something to show
        const lapsedWithParserDuplicates = renderDialog(
            reviewData({
                window_open: false,
                seconds_left: 0,
                run: { closed_reason: 'lapsed', closed_at: '2026-11-09T11:00:00Z' },
                summary: { changes_applied: 0, rows_duplicate: 1 },
            }),
        );
        expect(screen.getByText(/exactly as uploaded/)).toBeInTheDocument();
        expect(
            screen.getByRole('button', { name: 'Download fixed list (CSV)' }),
        ).toHaveAttribute('href', '/api/facility-lists/42/cleaning/download/');
        lapsedWithParserDuplicates.unmount();
        renderDialog(
            reviewData({
                window_open: false,
                run: { closed_reason: 'submitted', submitted_at: '2026-11-09T10:40:00Z', closed_at: '2026-11-09T10:40:00Z' },
                summary: { changes_applied: 3 },
            }),
        );
        expect(screen.getByText('This list has already been submitted')).toBeInTheDocument();
        expect(screen.getByText(/with 3 changes\. No further changes/)).toBeInTheDocument();
        expect(
            screen.getByRole('button', { name: 'Download fixed list (CSV)' }),
        ).toHaveAttribute('title', expect.stringMatching(/as it went to the moderator/));
    });

    test('a clean list goes straight to moderation', () => {
        renderDialog(
            reviewData({
                window_open: false,
                rows: [],
                groups: [],
                run: { closed_reason: 'clean', closed_at: '2026-11-09T10:00:05Z' },
                summary: { removals: 0, list_findings: 0, rows_to_review: 0, rows_pending_review: 0 },
            }),
        );
        expect(screen.getByText('Your list looks good')).toBeInTheDocument();
        expect(screen.getByText(/gone straight to a human moderator/)).toBeInTheDocument();
    });
});
