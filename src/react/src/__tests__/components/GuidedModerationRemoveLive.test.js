import React from 'react';
import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';

import renderWithProviders from '../../util/testUtils/renderWithProviders';
import DashboardGuidedModeration from '../../components/Dashboard/DashboardGuidedModeration';
import apiRequest from '../../util/apiRequest';
import {
    confirmBody,
    confirmTitle,
} from '../../components/Dashboard/RemoveRowsBar';
import {
    PUBLISHED_HELP,
    PUBLISHED_HELP_READ_ONLY,
} from '../../components/Dashboard/PublishedRowsSection';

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

const publishedRow = id => ({
    id,
    row_index: id,
    status: 'CONFIRMED_MATCH',
    columns: { country: 'BD', name: `Facility ${id}`, address: '12 Mill Rd' },
});

/*
 * A part-published list: two rows held for their contributor, two already
 * on Open Supply Hub. This is the state a moderator reaches a day after
 * auto-approval, and until now it offered them nothing to do.
 */
const releasingPayload = {
    list: {
        id: 7,
        name: 'Test List',
        status: 'IN_PROGRESS',
        contributor: 'Acme',
        still_releasing: true,
    },
    columns: ['country', 'name', 'address'],
    counts: {
        total: 4,
        to_remove: 1,
        to_approve: 1,
        incomplete_checks: 0,
        waiting: 2,
    },
    to_remove: [row(1, WAITING, [criticalTag])],
    to_approve: [row(2, WAITING)],
    published: { total: 2, shown: 2, rows: [publishedRow(3), publishedRow(4)] },
    catalog: [
        { code: 'address_po_box', label: 'PO Box address', is_critical: true },
    ],
};

/*
 * The same rows on a list nobody has decided yet. Removal there means
 * tagging, so none of the controls below should be on the page.
 */
const openPayload = {
    ...releasingPayload,
    published: null,
    list: {
        id: 7,
        name: 'Test List',
        status: 'PENDING',
        contributor: 'Acme',
        still_releasing: false,
    },
    counts: { ...releasingPayload.counts, total: 2, waiting: 0 },
    to_remove: [row(1, 'PARSED', [criticalTag])],
    to_approve: [row(2, 'PARSED')],
};

const renderPage = () =>
    renderWithProviders(
        <MemoryRouter>
            <DashboardGuidedModeration match={{ params: { listID: '7' } }} />
        </MemoryRouter>,
    );

const show = () => fireEvent.click(screen.getByText('Show'));

const removeButtons = () =>
    screen.queryAllByRole('button', { name: /^Remove( \d+ rows?)?$/ });

describe('removing rows from a list that has already been decided', () => {
    beforeEach(() => {
        jest.clearAllMocks();
        apiRequest.get.mockResolvedValue({ data: releasingPayload });
        apiRequest.post.mockResolvedValue({ data: {} });
    });

    it('offers nothing to remove until a row is checked', async () => {
        renderPage();
        await screen.findByText('Test List');

        expect(screen.getAllByText('Check a row to remove it.').length).toBe(2);
        removeButtons().forEach(button => expect(button).toBeDisabled());
    });

    it('removes a held row through the list remove endpoint', async () => {
        renderPage();
        await screen.findByText('Test List');

        fireEvent.click(screen.getByLabelText('Check row 3'));
        fireEvent.click(screen.getByRole('button', { name: 'Remove 1 row' }));
        fireEvent.click(
            within(screen.getByRole('dialog')).getByRole('button', {
                name: 'Remove 1 row',
            }),
        );

        await waitFor(() =>
            expect(apiRequest.post).toHaveBeenCalledWith(
                '/api/facility-lists/7/remove/',
                { list_item_id: 1 },
            ),
        );
    });

    /*
     * The reason this is not the tag endpoint: a tag on a decided list
     * moves a row between two sections and removes nothing.
     */
    it('does not tag the row it removes', async () => {
        renderPage();
        await screen.findByText('Test List');

        fireEvent.click(screen.getByLabelText('Check row 3'));
        fireEvent.click(screen.getByRole('button', { name: 'Remove 1 row' }));
        fireEvent.click(
            within(screen.getByRole('dialog')).getByRole('button', {
                name: 'Remove 1 row',
            }),
        );

        await waitFor(() => expect(apiRequest.post).toHaveBeenCalled());
        apiRequest.post.mock.calls.forEach(([url]) =>
            expect(url).not.toMatch(/add-tag|remove-tag/),
        );
    });

    it('asks before anything happens, and cancelling does nothing', async () => {
        renderPage();
        await screen.findByText('Test List');

        fireEvent.click(screen.getByLabelText('Check row 3'));
        fireEvent.click(screen.getByRole('button', { name: 'Remove 1 row' }));
        fireEvent.click(screen.getByRole('button', { name: 'Cancel' }));

        expect(apiRequest.post).not.toHaveBeenCalled();
    });

    it('removes several rows one call at a time', async () => {
        renderPage();
        await screen.findByText('Test List');
        show();

        fireEvent.click(screen.getByLabelText('Check published row 5'));
        fireEvent.click(screen.getByLabelText('Check published row 6'));
        fireEvent.click(screen.getByRole('button', { name: 'Remove 2 rows' }));
        fireEvent.click(
            within(screen.getByRole('dialog')).getByRole('button', {
                name: 'Remove 2 rows',
            }),
        );

        await waitFor(() => expect(apiRequest.post).toHaveBeenCalledTimes(2));
        expect(apiRequest.post.mock.calls.map(([, body]) => body)).toEqual([
            { list_item_id: 3 },
            { list_item_id: 4 },
        ]);
    });

    /*
     * Each section counts only its own rows. A single bar at the foot of
     * the page would tell a moderator reading the held rows that four
     * rows were checked when two of them were somewhere else.
     */
    it('counts each section separately', async () => {
        renderPage();
        await screen.findByText('Test List');
        show();

        fireEvent.click(screen.getByLabelText('Check row 3'));
        fireEvent.click(screen.getByLabelText('Check published row 5'));

        expect(
            screen.getAllByRole('button', { name: 'Remove 1 row' }).length,
        ).toBe(2);
        expect(removeButtons().some(b => b.textContent === 'Remove 2 rows')).toBe(
            false,
        );
    });

    /*
     * Every section reads and writes one selection. A section that
     * rebuilt it from its own rows alone would clear the others, and the
     * bar beside them would drop back to nothing checked.
     */
    it('keeps one section\'s checks when another is ticked', async () => {
        renderPage();
        await screen.findByText('Test List');
        show();

        fireEvent.click(screen.getByLabelText('Check published row 5'));
        fireEvent.click(screen.getByLabelText('Check row 3'));
        fireEvent.click(screen.getByLabelText('Check row 4'));

        expect(
            screen.getAllByRole('button', { name: 'Remove 1 row' }).length,
        ).toBe(3);
    });

    it('checks every published row at once', async () => {
        renderPage();
        await screen.findByText('Test List');
        show();

        fireEvent.click(
            screen.getByLabelText('Check every published row shown'),
        );

        expect(
            screen.getByRole('button', { name: 'Remove 2 rows' }),
        ).toBeInTheDocument();
    });

    it('says plainly that a published row comes off the site', async () => {
        renderPage();
        await screen.findByText('Test List');
        show();

        fireEvent.click(screen.getByLabelText('Check published row 5'));
        fireEvent.click(screen.getByRole('button', { name: 'Remove 1 row' }));

        const dialog = screen.getByRole('dialog');
        expect(
            within(dialog).getByText(confirmTitle(true)),
        ).toBeInTheDocument();
        expect(
            within(dialog).getByText(confirmBody(1, true)),
        ).toBeInTheDocument();
    });

    it('tells a held row apart from a published one in the warning', () => {
        expect(confirmBody(1, true)).toMatch(/Open Supply Hub/);
        expect(confirmBody(1, false)).not.toMatch(/Open Supply Hub/);
        expect(confirmBody(2, false)).toMatch(/^2 rows/);
    });

    it('invites the moderator to use the checkboxes it shows', async () => {
        renderPage();
        await screen.findByText('Test List');
        show();

        expect(screen.getByText(PUBLISHED_HELP)).toBeInTheDocument();
    });

    it('reloads the page from the server once the rows are gone', async () => {
        renderPage();
        await screen.findByText('Test List');
        const before = apiRequest.get.mock.calls.length;

        fireEvent.click(screen.getByLabelText('Check row 3'));
        fireEvent.click(screen.getByRole('button', { name: 'Remove 1 row' }));
        fireEvent.click(
            within(screen.getByRole('dialog')).getByRole('button', {
                name: 'Remove 1 row',
            }),
        );

        await waitFor(() =>
            expect(apiRequest.get.mock.calls.length).toBeGreaterThan(before),
        );
    });

    /*
     * A batch that stops partway has still removed the rows before the
     * failure. Leaving the page as it was would hide that.
     */
    it('reloads the page even when a removal fails', async () => {
        apiRequest.post.mockRejectedValue(new Error('nope'));
        renderPage();
        await screen.findByText('Test List');
        const before = apiRequest.get.mock.calls.length;

        fireEvent.click(screen.getByLabelText('Check row 3'));
        fireEvent.click(screen.getByRole('button', { name: 'Remove 1 row' }));
        fireEvent.click(
            within(screen.getByRole('dialog')).getByRole('button', {
                name: 'Remove 1 row',
            }),
        );

        await waitFor(() =>
            expect(apiRequest.get.mock.calls.length).toBeGreaterThan(before),
        );
    });
});

describe('a list nobody has decided yet', () => {
    beforeEach(() => {
        jest.clearAllMocks();
        apiRequest.get.mockResolvedValue({ data: openPayload });
        apiRequest.post.mockResolvedValue({ data: {} });
    });

    /*
     * Removal there goes through a tag, which is what the contributor is
     * sent. A second, reasonless way to remove a row would be the one
     * path that drops a row and tells them nothing.
     */
    it('offers no reasonless removal', async () => {
        renderPage();
        await screen.findByText('Test List');

        // The only Remove on the page is the one beside a reason picker.
        expect(
            document.querySelector(
                'div[role="button"][aria-label="Reason to send the contributor"]',
            ),
        ).toBeInTheDocument();

        fireEvent.click(screen.getByLabelText('Check row 4'));
        fireEvent.click(screen.getByRole('button', { name: /^Remove/ }));

        expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
        expect(apiRequest.post).not.toHaveBeenCalled();
    });
});

describe('the published section without a selection', () => {
    it('says the rows cannot be changed from here', () => {
        expect(PUBLISHED_HELP_READ_ONLY).toMatch(/cannot be changed/);
        expect(PUBLISHED_HELP).not.toMatch(/cannot be changed/);
    });
});
