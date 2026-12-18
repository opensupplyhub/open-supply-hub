import React from 'react';
import { MemoryRouter, Route } from 'react-router-dom';
import { screen, fireEvent, waitFor, within } from '@testing-library/react';
import renderWithProviders from '../../util/testUtils/renderWithProviders';
import DashboardListModeration from '../../components/ListModeration/DashboardListModeration';

jest.mock('../../util/listModeration', () => ({
    ...jest.requireActual('../../util/listModeration'),
    fetchListModerationLists: jest.fn(),
    fetchListModerationQueue: jest.fn(),
    fetchListModerationReport: jest.fn(),
    tagListRows: jest.fn(),
    keepRowPending: jest.fn(),
}));

const api = jest.requireMock('../../util/listModeration');

const LISTS = [
    {
        id: 7,
        name: 'August suppliers',
        contributor_name: 'Brand A',
        created_at: '2026-12-16T09:00:00Z',
        status: 'PENDING',
        review_open: false,
        mode: null,
        rows: 20,
        tagged: 3,
        pending: 0,
        sent: 0,
    },
    {
        id: 8,
        name: 'Autumn mills',
        contributor_name: 'Brand B',
        created_at: '2026-12-15T09:00:00Z',
        status: 'APPROVED',
        review_open: false,
        mode: 'auto',
        rows: 50,
        tagged: 4,
        pending: 4,
        sent: 1,
    },
];

const tag = {
    id: 1,
    code: 'address_po_box',
    label: 'Address is a PO box',
    is_critical: true,
    locked: false,
    source: 'listbot',
};
const queueRow = (id, pending) => ({
    id,
    list_id: 8,
    list_name: 'Autumn mills',
    contributor_name: 'Brand B',
    row: id,
    values: { name: `Mill ${id}`, address: 'PO Box 1', country: 'VN' },
    tags: [tag],
    pending,
});
const SENT = queueRow(31, {
    asked_at: '2026-12-17T10:00:00Z',
    ask_note: 'It is our real address.',
    reviewed_at: null,
});
const UNSENT = queueRow(32, { asked_at: null, reviewed_at: null });

const renderPage = () =>
    renderWithProviders(
        <MemoryRouter initialEntries={['/dashboard/list-moderation']}>
            <Route
                path="/dashboard/list-moderation"
                component={DashboardListModeration}
            />
            <Route path="/lists/:listID/moderation">
                <div>guided page</div>
            </Route>
        </MemoryRouter>,
    );

describe('DashboardListModeration', () => {
    beforeEach(() => {
        jest.clearAllMocks();
        api.fetchListModerationLists.mockImplementation(() =>
            Promise.resolve({ lists: LISTS, total: 300, limit: 200 }),
        );
        api.fetchListModerationQueue.mockImplementation(scope =>
            Promise.resolve({
                rows: scope === 'pending' ? [SENT, UNSENT] : [SENT],
                scope,
            }),
        );
        api.fetchListModerationReport.mockImplementation(() =>
            Promise.resolve({ totals: {}, lists: [], tags: [] }),
        );
    });

    test('opens on every list, with where each one stands', async () => {
        renderPage();
        const first = await screen.findByTestId('list-7');
        expect(within(first).getByText('Awaiting moderation')).toBeInTheDocument();
        expect(
            within(screen.getByTestId('list-8')).getByText(
                'Approved automatically',
            ),
        ).toBeInTheDocument();
        expect(
            screen.getByText(/Showing the newest 200 of 300/),
        ).toBeInTheDocument();
        expect(
            await screen.findByRole('button', {
                name: 'Rows across lists (1)',
            }),
        ).toBeInTheDocument();
    });

    test('filters by status and searches on the server', async () => {
        renderPage();
        await screen.findByTestId('list-7');
        fireEvent.click(screen.getByRole('button', { name: 'Approved' }));
        expect(screen.queryByTestId('list-7')).toBeNull();
        expect(screen.getByTestId('list-8')).toBeInTheDocument();
        fireEvent.change(screen.getByLabelText('Search lists'), {
            target: { value: 'autumn' },
        });
        await waitFor(() =>
            expect(api.fetchListModerationLists).toHaveBeenLastCalledWith(
                'autumn',
            ),
        );
    });

    test('clicking a list opens its guided moderation page', async () => {
        renderPage();
        fireEvent.click(await screen.findByTestId('list-8'));
        expect(await screen.findByText('guided page')).toBeInTheDocument();
    });

    test('pulls rows from every list together, sent or all pending', async () => {
        api.tagListRows.mockImplementation(() => Promise.resolve({}));
        renderPage();
        fireEvent.click(
            await screen.findByRole('button', {
                name: 'Rows across lists (1)',
            }),
        );
        expect(await screen.findByText('Mill 31')).toBeInTheDocument();
        expect(screen.getByText(/It is our real address/)).toBeInTheDocument();
        expect(
            screen.getByRole('button', { name: 'Keep the tag on row 31' }),
        ).toBeInTheDocument();
        fireEvent.click(
            screen.getByRole('button', { name: 'All pending rows' }),
        );
        expect(await screen.findByText('Mill 32')).toBeInTheDocument();
        expect(api.fetchListModerationQueue).toHaveBeenLastCalledWith(
            'pending',
        );
        expect(
            screen.getByText(/Waiting for the contributor to fix it/),
        ).toBeInTheDocument();
        expect(
            screen.queryByRole('button', { name: 'Keep the tag on row 32' }),
        ).toBeNull();
        fireEvent.click(
            screen.getByRole('button', { name: 'Delete the tag on row 32' }),
        );
        await waitFor(() =>
            expect(api.tagListRows).toHaveBeenCalledWith(8, {
                itemIDs: [32],
                tag: 'address_po_box',
                action: 'remove',
            }),
        );
    });
});
