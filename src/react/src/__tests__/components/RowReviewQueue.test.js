import React from 'react';
import { fireEvent, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';

import renderWithProviders from '../../util/testUtils/renderWithProviders';
import DashboardGuidedModeration from '../../components/Dashboard/DashboardGuidedModeration';
import RowReviewQueue, {
    daysWaiting,
    waitedLabel,
} from '../../components/Dashboard/RowReviewQueue';
import KeepRowWaitingDialog from '../../components/Dashboard/KeepRowWaitingDialog';
import apiRequest from '../../util/apiRequest';
import reducer from '../../reducers/GuidedModerationReducer';
import {
    completeFetchRowReviewQueue,
    completeKeepRowWaiting,
    noteRequestsClosedByRelease,
    openKeepRowWaiting,
    closeKeepRowWaiting,
    editKeepRowWaiting,
    failKeepRowWaiting,
} from '../../actions/guidedModeration';
import {
    makeRowReviewQueueURL,
    makeKeepRowWaitingURL,
} from '../../util/util';

jest.mock('../../util/apiRequest');

const request = (id, overrides = {}) => ({
    id,
    item_id: id * 10,
    row_number: id + 2,
    name: `Facility ${id}`,
    address: 'PO Box 1',
    country_code: 'BD',
    message: 'It is a building name, not a PO box.',
    created_at: '2026-12-01T00:00:00Z',
    asked_by: 'contrib@example.com',
    codes: ['address_po_box'],
    ...overrides,
});

const queuePayload = {
    list: { id: 7, name: 'Test List' },
    count: 1,
    review_requests: [request(1)],
};

const poBoxTag = {
    id: 1,
    code: 'address_po_box',
    label: 'PO Box address',
    is_critical: true,
    field: 'address',
    note: '',
    source: 'AUTOMATED',
};

const row = (id, status = 'ITEM_PENDING', tags = []) => ({
    id,
    row_index: id,
    status,
    columns: { country: 'BD', name: `Facility ${id}`, address: 'PO Box 1' },
    automated_check_incomplete: false,
    tags,
});

const listPayload = {
    list: {
        id: 7,
        name: 'Test List',
        status: 'APPROVED',
        contributor: 'Acme',
        still_releasing: true,
    },
    columns: ['country', 'name', 'address'],
    counts: {
        total: 1,
        to_remove: 1,
        to_approve: 0,
        incomplete_checks: 0,
        waiting: 1,
    },
    to_remove: [row(10, 'ITEM_PENDING', [poBoxTag])],
    to_approve: [],
    catalog: [{ code: 'address_po_box', label: 'PO Box address' }],
};

describe('review request URLs', () => {
    it('sit under the list they belong to', () => {
        expect(makeRowReviewQueueURL(7)).toBe(
            '/api/facility-lists/7/guided-moderation/review-requests/',
        );
        expect(makeKeepRowWaitingURL(7)).toBe(
            '/api/facility-lists/7/guided-moderation/review-requests/keep/',
        );
    });
});

describe('how long someone has waited', () => {
    const now = new Date('2026-12-10T12:00:00Z');

    it('counts whole days from when they asked', () => {
        expect(daysWaiting('2026-12-10T00:00:00Z', now)).toBe(0);
        expect(daysWaiting('2026-12-09T00:00:00Z', now)).toBe(1);
        expect(daysWaiting('2026-12-01T00:00:00Z', now)).toBe(9);
    });

    it('never reports a negative wait', () => {
        // Clock skew between the server and the browser would otherwise
        // print "-1 days", which reads as a bug in the queue.
        expect(daysWaiting('2026-12-11T00:00:00Z', now)).toBe(0);
    });

    it('says so rather than guessing when the date is unreadable', () => {
        expect(daysWaiting('not a date', now)).toBeNull();
        expect(waitedLabel(null)).toBe('unknown');
    });

    it('reads as a person would say it', () => {
        expect(waitedLabel(0)).toBe('today');
        expect(waitedLabel(1)).toBe('1 day');
        expect(waitedLabel(5)).toBe('5 days');
    });
});

describe('RowReviewQueue', () => {
    const renderQueue = (props = {}) =>
        renderWithProviders(
            <RowReviewQueue
                requests={[request(1)]}
                count={1}
                error={null}
                onAnswer={jest.fn()}
                {...props}
            />,
        );

    it('shows what the contributor actually wrote', () => {
        renderQueue();

        expect(
            screen.getByText(/It is a building name, not a PO box\./),
        ).toBeVisible();
    });

    it('names the error codes, not the contributor wording', () => {
        // The moderator is deciding about the tag itself, so this is the
        // one place the internal code is the right thing to show.
        renderQueue();

        expect(screen.getByText('address_po_box')).toBeVisible();
    });

    it('says so when a row is held with no tag on it', () => {
        // A row held because its checks did not finish carries no tag, and
        // an empty cell would read as "held by nothing".
        renderQueue({ requests: [request(1, { codes: [] })] });

        expect(screen.getByText('checks did not finish')).toBeVisible();
    });

    it('stays off the page entirely when nobody has asked', () => {
        const { container } = renderQueue({ requests: [], count: 0 });

        expect(container).toBeEmptyDOMElement();
    });

    it('shows a failed fetch rather than reading as an all-clear', () => {
        /*
         * A failed fetch leaves the queue empty, which is the same state as
         * "nobody asked". Hiding on empty alone rendered a 500 as an
         * all-clear, and a moderator would decide the list believing no
         * contributor was waiting on a held row.
         */
        renderQueue({
            requests: [],
            count: 0,
            answered: 0,
            error: ['The server said no.'],
        });

        expect(screen.getByText(/The server said no\./)).toBeVisible();
        expect(screen.getByText(/someone may/)).toBeVisible();
        expect(
            screen.getByText(/could not be read, so this is not a list/),
        ).toBeVisible();
    });

    it('stays on the page once this moderator has answered something', () => {
        renderQueue({ requests: [], count: 0, answered: 1 });

        expect(screen.getByText(/Answered\./)).toBeVisible();
        expect(screen.getByText(/Nothing else/)).toBeVisible();
    });

    it('says how many are left when more are still waiting', () => {
        renderQueue({ requests: [], count: 3, answered: 1 });

        expect(screen.getByText(/3 more row\(s\)/)).toBeVisible();
    });

    it('offers only the answer that leaves the row where it is', () => {
        // Releasing a row is done by deleting its tag in the sections
        // below. A second way to publish a row would be a second source of
        // truth about whether it may go out.
        renderQueue();

        expect(screen.getByText('Keep waiting')).toBeVisible();
        expect(screen.queryByText(/Release/)).not.toBeInTheDocument();
    });
});

describe('KeepRowWaitingDialog', () => {
    const renderDialog = (props = {}) =>
        renderWithProviders(
            <KeepRowWaitingDialog
                request={request(1)}
                response=""
                saving={false}
                error={null}
                onEdit={jest.fn()}
                onClose={jest.fn()}
                onConfirm={jest.fn()}
                {...props}
            />,
        );

    it('will not send an answer with no reason in it', () => {
        // "No" with nothing attached leaves the contributor with a row they
        // cannot publish and nothing to do about it.
        renderDialog({ response: '   ' });

        expect(
            screen.getAllByText('Keep waiting')[0].closest('button'),
        ).toBeDisabled();
    });

    it('sends the reason the moderator wrote', () => {
        const onConfirm = jest.fn();
        renderDialog({ response: 'The deed shows a PO box.', onConfirm });

        fireEvent.click(screen.getAllByText('Keep waiting')[0]);

        // The request's id travels with the row's: the server refuses an
        // answer against anything but the request this dialog was opened
        // on, which a stale queue could otherwise mismatch.
        expect(onConfirm).toHaveBeenCalledWith(
            10,
            1,
            'The deed shows a PO box.',
        );
    });

    it('says plainly that this does not move the row', () => {
        renderDialog();

        expect(
            screen.getByText(/It stays held and off Open Supply Hub/),
        ).toBeVisible();
    });

    it('shows nothing when no request is being answered', () => {
        const { container } = renderDialog({ request: null });

        expect(container).toBeEmptyDOMElement();
    });
});

describe('GuidedModerationReducer, the review queue', () => {
    const withQueue = reducer(
        undefined,
        completeFetchRowReviewQueue(queuePayload),
    );

    it('holds the queue the server sent', () => {
        expect(withQueue.reviewQueue.requests).toHaveLength(1);
        expect(withQueue.reviewQueue.count).toBe(1);
        expect(withQueue.reviewQueue.fetching).toBe(false);
    });

    it('keeps the whole request being answered, not just its id', () => {
        // The dialog names the row and shows what the contributor wrote.
        // Reading that back out of the queue by id would break the moment
        // the queue is refetched under the open dialog.
        const open = reducer(withQueue, openKeepRowWaiting(request(1)));

        expect(open.reviewQueue.answering.message).toContain('building name');
        expect(open.reviewQueue.response).toBe('');
    });

    it('takes the answered row off the queue', () => {
        const open = reducer(withQueue, openKeepRowWaiting(request(1)));
        const after = reducer(
            open,
            completeKeepRowWaiting({
                item_id: 10,
                outcome: 'KEPT',
                open_requests: 0,
            }),
        );

        expect(after.reviewQueue.requests).toHaveLength(0);
        expect(after.reviewQueue.count).toBe(0);
        expect(after.reviewQueue.answering).toBeNull();
    });

    it('keeps the count and the table telling the same story', () => {
        /*
         * The server knows about requests raised while the moderator was
         * reading; the table does not show them yet. Adopting the server's
         * count here printed a heading of 0 over a message saying two more
         * rows were waiting, with no way to see them. The refetch that
         * follows brings both into line from one source.
         */
        const after = reducer(
            withQueue,
            completeKeepRowWaiting({ item_id: 10, open_requests: 2 }),
        );

        expect(after.reviewQueue.requests).toHaveLength(0);
        expect(after.reviewQueue.count).toBe(0);
    });

    it('counts a row released by a tag change as an answer too', () => {
        // Releasing the row is the answer the queue steers moderators
        // toward, and it closes the request server-side. Without this the
        // section vanishes on the last one, saying nothing happened.
        const after = reducer(withQueue, noteRequestsClosedByRelease([10]));

        expect(after.reviewQueue.requests).toHaveLength(0);
        expect(after.reviewQueue.count).toBe(0);
        expect(after.reviewQueue.answered).toBe(1);
    });

    it('ignores a release of rows nobody had asked about', () => {
        const after = reducer(withQueue, noteRequestsClosedByRelease([999]));

        expect(after.reviewQueue.requests).toHaveLength(1);
        expect(after.reviewQueue.answered).toBe(0);
    });

    it('keeps the dialog open when the answer fails', () => {
        const open = reducer(withQueue, openKeepRowWaiting(request(1)));
        const edited = reducer(open, editKeepRowWaiting('Because.'));
        const failed = reducer(edited, failKeepRowWaiting(['Nope.']));

        expect(failed.reviewQueue.answering).not.toBeNull();
        expect(failed.reviewQueue.response).toBe('Because.');
        expect(failed.reviewQueue.saveError).toEqual(['Nope.']);
        expect(failed.reviewQueue.saving).toBe(false);
    });

    it('throws the draft reason away when cancelled', () => {
        const open = reducer(withQueue, openKeepRowWaiting(request(1)));
        const edited = reducer(open, editKeepRowWaiting('Half an answer'));
        const closed = reducer(edited, closeKeepRowWaiting());

        expect(closed.reviewQueue.answering).toBeNull();
        expect(closed.reviewQueue.response).toBe('');
        // And the request is still queued: cancelling answers nobody.
        expect(closed.reviewQueue.requests).toHaveLength(1);
    });
});

describe('DashboardGuidedModeration with a queue', () => {
    const renderPage = () =>
        renderWithProviders(
            <MemoryRouter>
                <DashboardGuidedModeration match={{ params: { listID: '7' } }} />
            </MemoryRouter>,
        );

    beforeEach(() => {
        jest.clearAllMocks();
        apiRequest.get.mockImplementation(url =>
            Promise.resolve({
                data: url.includes('review-requests')
                    ? queuePayload
                    : listPayload,
            }),
        );
        apiRequest.post.mockResolvedValue({
            data: { item_id: 10, outcome: 'KEPT', open_requests: 0 },
        });
    });

    it('reads the queue beside the list', async () => {
        renderPage();

        await screen.findByText(/Rows a contributor has asked about/);
        expect(apiRequest.get).toHaveBeenCalledWith(
            '/api/facility-lists/7/guided-moderation/review-requests/',
        );
    });

    it('answers a request and takes it off the queue', async () => {
        renderPage();
        await screen.findByText(/Rows a contributor has asked about/);

        fireEvent.click(screen.getByText('Keep waiting'));
        fireEvent.change(
            await screen.findByLabelText('Why the row stays as it is'),
            { target: { value: 'The deed shows a PO box.' } },
        );
        fireEvent.click(screen.getAllByText('Keep waiting').slice(-1)[0]);

        await waitFor(() =>
            expect(apiRequest.post).toHaveBeenCalledWith(
                '/api/facility-lists/7/guided-moderation/review-requests/keep/',
                {
                    item_id: 10,
                    request_id: 1,
                    response: 'The deed shows a PO box.',
                },
            ),
        );
        // The section stays, saying the answer landed. Vanishing on the
        // last answer would read as the answer having gone nowhere.
        await waitFor(() =>
            expect(screen.getByText(/Answered\./)).toBeVisible(),
        );
        expect(
            screen.getByText(/Rows a contributor has asked about \(0\)/),
        ).toBeVisible();
    });

    it('re-reads the queue when a tag change releases a row', async () => {
        /*
         * Deleting the last critical tag releases the row, and the server
         * closes the open request against it as part of that. Left alone
         * the queue would go on offering "keep waiting" on a row that is
         * already on Open Supply Hub.
         */
        apiRequest.post.mockResolvedValue({
            data: {
                changed: [10],
                unchanged: [],
                released: [10],
                list: { ...listPayload.list, still_releasing: false },
                counts: { ...listPayload.counts, waiting: 0 },
                to_remove: [],
                to_approve: [row(10, 'PARSED')],
            },
        });
        renderPage();
        await screen.findByText(/Rows a contributor has asked about/);
        const before = apiRequest.get.mock.calls.filter(([url]) =>
            url.includes('review-requests'),
        ).length;

        fireEvent.click(screen.getByLabelText(/^Edit the errors on row 12/));
        fireEvent.click(await screen.findByLabelText('Remove PO Box address'));

        await waitFor(() =>
            expect(
                apiRequest.get.mock.calls.filter(([url]) =>
                    url.includes('review-requests'),
                ).length,
            ).toBeGreaterThan(before),
        );
    });
});
