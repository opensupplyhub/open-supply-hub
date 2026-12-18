import React from 'react';
import { fireEvent, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';

import renderWithProviders from '../../util/testUtils/renderWithProviders';
import DashboardGuidedModeration from '../../components/Dashboard/DashboardGuidedModeration';
import apiRequest from '../../util/apiRequest';
import reducer from '../../reducers/GuidedModerationReducer';
import { completeApplyGuidedModerationTag } from '../../actions/guidedModeration';

jest.mock('../../util/apiRequest');

const WAITING = 'ITEM_PENDING';

const row = (id, status, tags = []) => ({
    id,
    row_index: id,
    status,
    columns: { country: 'BD', name: `Facility ${id}`, address: 'PO Box 1' },
    automated_check_incomplete: false,
    tags,
});

const criticalTag = {
    id: 1,
    code: 'address_po_box',
    label: 'PO Box address',
    is_critical: true,
    field: 'address',
    note: '',
    source: 'AUTOMATED',
};

/*
 * A v2 list after auto-approval: the clean rows went out, and the one
 * carrying a critical error is held back for its contributor to fix.
 */
const releasingPayload = {
    list: {
        id: 7,
        name: 'Test List',
        status: 'APPROVED',
        contributor: 'Acme',
        still_releasing: true,
    },
    columns: ['country', 'name', 'address'],
    counts: {
        total: 2,
        to_remove: 1,
        to_approve: 1,
        incomplete_checks: 0,
        waiting: 1,
    },
    to_remove: [row(1, WAITING, [criticalTag])],
    to_approve: [row(2, 'PARSED')],
    /*
     * The rows that already went out. The page says "the rest of the list
     * is already on Open Supply Hub" in its summary, so it has to be able
     * to show them.
     */
    published: {
        total: 1,
        shown: 1,
        rows: [
            {
                id: 2,
                row_index: 2,
                name: 'Facility 2',
                address: 'PO Box 1',
                country_code: 'BD',
                status: 'PARSED',
                columns: {
                    country: 'BD',
                    name: 'Facility 2',
                    address: 'PO Box 1',
                },
            },
        ],
    },
    catalog: [{ code: 'address_po_box', label: 'PO Box address' }],
};

const moderatedPayload = {
    ...releasingPayload,
    published: null,
    list: {
        id: 7,
        name: 'Test List',
        status: 'PENDING',
        contributor: 'Acme',
        still_releasing: false,
    },
    counts: { ...releasingPayload.counts, waiting: 0 },
    to_remove: [row(1, 'PARSED', [criticalTag])],
    to_approve: [row(2, 'PARSED')],
};

const renderPage = () =>
    renderWithProviders(
        <MemoryRouter>
            <DashboardGuidedModeration match={{ params: { listID: '7' } }} />
        </MemoryRouter>,
    );

// Editable or not, every row has one control that opens it.
const openRow = id =>
    fireEvent.click(
        screen.getByLabelText(
            new RegExp(`^(Edit the errors on row|Row) ${id}\\b`),
        ),
    );

const removeButton = () => screen.queryByLabelText('Remove PO Box address');

// The section heading carries its row count, so match the name only.
const sectionHeading = title => screen.getByText(new RegExp(`^${title} \\(`));

const queryHeading = title =>
    screen.queryByText(new RegExp(`^${title} \\(`));


describe('DashboardGuidedModeration, a list still releasing rows', () => {
    beforeEach(() => {
        jest.clearAllMocks();
        apiRequest.get.mockResolvedValue({ data: releasingPayload });
        apiRequest.post.mockResolvedValue({
            data: {
                changed: [1],
                unchanged: [],
                released: [1],
                list: { ...releasingPayload.list, still_releasing: false },
                counts: { ...releasingPayload.counts, waiting: 0 },
                to_remove: [],
                to_approve: [row(1, 'PARSED'), row(2, 'PARSED')],
            },
        });
    });

    it('still lets a moderator tag the rows that are waiting', async () => {
        /*
         * The list is APPROVED, which the page reads as finished. Before
         * `still_releasing` it disabled every tag control on exactly the
         * rows the server would still accept a change to, so there was no
         * way to release a held row from the page at all.
         */
        renderPage();
        await screen.findByText('Test List');

        openRow(3);

        await waitFor(() => expect(removeButton()).toBeEnabled());
    });

    it('sends the moderator clearing a held row to the server', async () => {
        renderPage();
        await screen.findByText('Test List');
        openRow(3);

        fireEvent.click(removeButton());

        await waitFor(() =>
            expect(apiRequest.post).toHaveBeenCalledWith(
                '/api/facility-lists/7/guided-moderation/remove-tag/',
                { item_ids: [1], code: 'address_po_box' },
            ),
        );
    });

    it('leaves the releasing phase once the last held row goes', async () => {
        renderPage();
        await screen.findByText('Test List');
        openRow(3);

        fireEvent.click(removeButton());

        // The server says the phase is over; the page stops saying it is on.
        await waitFor(() =>
            expect(
                screen.queryByText(/approved automatically/),
            ).not.toBeInTheDocument(),
        );
        expect(screen.getByText(/already been approved/)).toBeVisible();
    });

    it('offers no way to change a row that has gone out', async () => {
        // Row 1 is held (file row 3); row 2 is already on OS Hub (file row 4).
        renderPage();
        await screen.findByText('Test List');

        openRow(3);
        expect(removeButton()).toBeEnabled();
        fireEvent.click(screen.getByText('Done'));

        openRow(4);
        expect(removeButton()).not.toBeInTheDocument();
        expect(screen.getByText(/already gone out/)).toBeVisible();
    });

    it('says why a published row cannot be changed', async () => {
        renderPage();
        await screen.findByText('Test List');

        expect(
            screen.getByLabelText(/Row 4 has already gone out/),
        ).toBeInTheDocument();
    });

    it('explains the phase instead of offering a decision again', async () => {
        renderPage();
        await screen.findByText('Test List');

        expect(screen.getByText(/approved automatically/)).toBeVisible();
        expect(screen.queryAllByText('Approve list')).toHaveLength(0);
        expect(screen.queryAllByText('Reject list')).toHaveLength(0);
        // Not the v1 "already been approved" dead end, which says the
        // contributor has been emailed and nothing more will happen.
        expect(
            screen.queryByText(/already been approved/),
        ).not.toBeInTheDocument();
    });

    it('counts the rows the contributor is still being waited on', async () => {
        renderPage();
        await screen.findByText('Test List');

        const waiting = screen.getByText('Waiting for the contributor');

        expect(waiting.previousSibling.textContent).toBe('1');
    });

    it('describes the sections by what holds a row, not what will happen', async () => {
        renderPage();
        await screen.findByText('Test List');

        expect(sectionHeading('Rows with a critical error')).toBeVisible();
        expect(sectionHeading('Rows with no critical error')).toBeVisible();
        expect(queryHeading('Rows to remove')).not.toBeInTheDocument();
    });
});

describe('DashboardGuidedModeration, a list that is closed', () => {
    beforeEach(() => {
        jest.clearAllMocks();
        apiRequest.get.mockResolvedValue({
            data: {
                ...moderatedPayload,
                list: {
                    ...moderatedPayload.list,
                    status: 'APPROVED',
                    still_releasing: false,
                },
            },
        });
    });

    it('opens every row read-only', async () => {
        /*
         * Every row has gone out and the server refuses a tag change to all
         * of them. The row still opens, because a moderator asked about one
         * needs to see what was found on it; what it does not offer is a
         * change the server would refuse.
         */
        renderPage();
        await screen.findByText('Test List');

        openRow(3);
        expect(removeButton()).not.toBeInTheDocument();
        expect(screen.getByText(/already gone out/)).toBeVisible();
        fireEvent.click(screen.getByText('Done'));

        openRow(4);
        expect(screen.getByText(/already gone out/)).toBeVisible();
        fireEvent.click(screen.getByText('Done'));

        expect(screen.getByText(/already been approved/)).toBeVisible();
    });
});

describe('DashboardGuidedModeration, a list being moderated', () => {
    beforeEach(() => {
        jest.clearAllMocks();
        apiRequest.get.mockResolvedValue({ data: moderatedPayload });
    });

    it('leaves every row open to a change', async () => {
        renderPage();
        await screen.findByText('Test List');

        openRow(3);
        expect(screen.getByText('Add an error')).toBeInTheDocument();
        fireEvent.click(screen.getByText('Done'));

        openRow(4);
        expect(screen.getByText('Add an error')).toBeInTheDocument();
    });

    it('keeps the v1 wording and the decision buttons', async () => {
        renderPage();
        await screen.findByText('Test List');

        expect(sectionHeading('Rows to remove')).toBeVisible();
        expect(screen.getAllByText('Approve list')[0]).toBeVisible();
        expect(
            screen.queryByText(/approved automatically/),
        ).not.toBeInTheDocument();
        expect(
            screen.queryByText('Waiting for the contributor'),
        ).not.toBeInTheDocument();
    });
});

describe('GuidedModerationReducer, a tag change while releasing', () => {
    const releasing = {
        ...reducer(undefined, { type: 'noop' }),
        list: releasingPayload.list,
        counts: releasingPayload.counts,
    };

    it('takes the list as the server now reports it', () => {
        /*
         * Releasing the last held row ends the phase. A page left holding
         * the old block would go on showing releasing wording and offering
         * checkboxes on rows the server has just published.
         */
        const after = reducer(
            releasing,
            completeApplyGuidedModerationTag({
                changed: [1],
                unchanged: [],
                released: [1],
                list: { ...releasingPayload.list, still_releasing: false },
                counts: { ...releasingPayload.counts, waiting: 0 },
                to_remove: [],
                to_approve: [row(1, 'PARSED'), row(2, 'PARSED')],
            }),
        );

        expect(after.list.still_releasing).toBe(false);
        expect(after.counts.waiting).toBe(0);
        expect(after.list.contributor).toBe('Acme');
    });

    it('stays releasing while another row is still held', () => {
        const after = reducer(
            releasing,
            completeApplyGuidedModerationTag({
                changed: [1],
                unchanged: [],
                released: [1],
                list: releasingPayload.list,
                counts: { ...releasingPayload.counts, waiting: 1 },
                to_remove: [row(3, WAITING, [criticalTag])],
                to_approve: [row(1, 'PARSED'), row(2, 'PARSED')],
            }),
        );

        expect(after.list.still_releasing).toBe(true);
        expect(after.counts.waiting).toBe(1);
    });
});

/*
 * The server sent these all along and the section was built to show them,
 * but the reducer dropped the field on its way through, so the prop stayed
 * at its default of null and the section rendered nothing. The page told a
 * moderator the rest of the list was already on Open Supply Hub and then
 * showed them none of it.
 */
describe('the rows that already went out', () => {
    beforeEach(() => {
        jest.clearAllMocks();
        apiRequest.get.mockResolvedValue({ data: releasingPayload });
    });

    it('reaches the page from the response', async () => {
        renderPage();

        // The heading carries its count; the summary sentence above says
        // the same words, so match the heading's shape rather than the
        // phrase.
        await waitFor(() =>
            expect(
                sectionHeading('Auto-approved and on Open Supply Hub'),
            ).toBeInTheDocument(),
        );
    });

    it('is not drawn on a list still being moderated', async () => {
        apiRequest.get.mockResolvedValue({ data: moderatedPayload });
        renderPage();

        await waitFor(() => sectionHeading('Rows to remove'));
        expect(
            queryHeading('Auto-approved and on Open Supply Hub'),
        ).not.toBeInTheDocument();
    });
});
