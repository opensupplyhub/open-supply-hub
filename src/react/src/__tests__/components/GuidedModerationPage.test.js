import React from 'react';
import { MemoryRouter } from 'react-router-dom';
import { screen, fireEvent, waitFor } from '@testing-library/react';
import renderWithProviders from '../../util/testUtils/renderWithProviders';
import { GuidedModeration } from '../../components/ListModeration/GuidedModerationPage';

jest.mock('../../util/listModeration', () => ({
    ...jest.requireActual('../../util/listModeration'),
    fetchListModeration: jest.fn(),
    tagListRows: jest.fn(),
    fetchDecisionEmailPreview: jest.fn(),
    decideList: jest.fn(),
    fetchListModerationConfig: jest.fn(),
}));

const api = jest.requireMock('../../util/listModeration');

const TAGS = [
    {
        code: 'address_po_box',
        label: 'Address is a PO box',
        is_critical: true,
        auto_flag: true,
        locked: false,
        email_text: 'A PO box is not a location.',
        is_active: true,
    },
    {
        code: 'address_too_few',
        label: 'Address is incomplete',
        is_critical: true,
        auto_flag: false,
        locked: false,
        email_text: '',
        is_active: true,
    },
];

const flagged = {
    id: 11,
    row: 2,
    status: 'PARSED',
    values: { country: 'BD', name: 'ABC Garments', address: 'PO Box 41' },
    changed: [],
    tags: [
        {
            id: 501,
            code: 'address_po_box',
            label: 'Address is a PO box',
            is_critical: true,
            locked: false,
            source: 'listbot',
            added_by: '',
            added_at: '2026-12-17T10:00:00Z',
            note: '',
        },
    ],
    notes: [],
    section: 'remove',
    locked: false,
    locked_reason: '',
    pending: null,
    removed: false,
};

const clean = {
    id: 12,
    row: 3,
    status: 'PARSED',
    values: { country: 'VN', name: 'Thanh Cong', address: '36 Tay Thanh' },
    changed: ['country'],
    tags: [],
    notes: [
        {
            code: 'address_too_few',
            label: 'Address is incomplete',
            field: 'address',
            note: 'No city.',
        },
    ],
    section: 'approve',
    locked: false,
    locked_reason: '',
    pending: null,
    removed: false,
};

const payload = (overrides = {}) => ({
    list: {
        id: 7,
        name: 'August suppliers',
        description: '',
        file_name: 'august.csv',
        status: 'PENDING',
        created_at: '2026-12-16T09:00:00Z',
        contributor_id: 3,
        contributor_name: 'Brand A',
        replaces: { id: 5, name: 'July suppliers' },
        item_count: 2,
    },
    state: 'ready',
    review_until: null,
    mode: 'guided',
    decision: '',
    decided_by: '',
    decided_at: null,
    columns: ['country', 'name', 'address'],
    tags: TAGS,
    rows: [flagged, clean],
    counts: { total: 2, remove: 1, approve: 1, pending: 0, removed: 0 },
    log: [],
    ...overrides,
});

const renderPage = () =>
    renderWithProviders(
        <MemoryRouter>
            <GuidedModeration listID="7" />
        </MemoryRouter>,
    );

const TABLE = { name: 'August suppliers' };
const sectionOf = name =>
    screen.getByText(name).closest('[role="row"]').getAttribute('data-section');

describe('GuidedModeration', () => {
    beforeEach(() => {
        jest.clearAllMocks();
        api.fetchListModeration.mockImplementation(() =>
            Promise.resolve(payload()),
        );
    });

    test('opens the list as one table split into the two sections', async () => {
        renderPage();
        await screen.findByRole('table', TABLE);
        expect(sectionOf('ABC Garments')).toBe('remove');
        expect(sectionOf('Thanh Cong')).toBe('approve');
        expect(screen.getByTestId('pinned-band')).toHaveTextContent(
            'To remove1',
        );
        expect(screen.getAllByText('To approve')).toHaveLength(2);
        expect(screen.getByText(/replaces an older one/)).toBeInTheDocument();
        expect(screen.getByText('July suppliers')).toBeInTheDocument();
        expect(
            screen.getByRole('button', { name: 'Approve list' }),
        ).toBeEnabled();
        expect(
            screen.getByText(/Approve loads 1 row to OS Hub and takes out 1/),
        ).toBeInTheDocument();
    });

    test('shows the whole list with no bands on request', async () => {
        renderPage();
        await screen.findByRole('table', TABLE);
        fireEvent.click(screen.getByRole('button', { name: 'One list' }));
        expect(screen.getByText('ABC Garments')).toBeInTheDocument();
        expect(screen.getByText('Thanh Cong')).toBeInTheDocument();
        expect(screen.queryByTestId('pinned-band')).toBeNull();
    });

    test('shows the key columns first and every column on request', async () => {
        api.fetchListModeration.mockImplementation(() =>
            Promise.resolve(
                payload({ columns: ['country', 'name', 'address', 'sector'] }),
            ),
        );
        renderPage();
        await screen.findByRole('table', TABLE);
        expect(screen.queryByRole('columnheader', { name: /Sector/ })).toBeNull();
        fireEvent.click(
            screen.getByRole('button', { name: 'All submitted columns' }),
        );
        expect(
            screen.getByRole('columnheader', { name: /Sector/ }),
        ).toBeInTheDocument();
    });

    test('deleting a row’s tag moves it to "To approve"', async () => {
        api.tagListRows.mockImplementation(() =>
            Promise.resolve({
                rows: [{ ...flagged, tags: [], section: 'approve' }],
                counts: {
                    total: 2,
                    remove: 0,
                    approve: 2,
                    pending: 0,
                    removed: 0,
                },
                released: [],
                log: [
                    {
                        at: '2026-12-17T11:00:00Z',
                        by: 'mod@example.com',
                        action: 'deleted',
                        code: 'address_po_box',
                        label: 'Address is a PO box',
                        row: 2,
                        name: 'ABC Garments',
                    },
                ],
            }),
        );
        renderPage();
        await screen.findByRole('table', TABLE);
        // The chip opens the tag's summary, which has the button.
        fireEvent.click(
            screen.getByRole('button', {
                name: 'Show tag address_po_box on row 2',
            }),
        );
        expect(screen.getByRole('dialog')).toHaveTextContent('Critical tag');
        fireEvent.click(
            screen.getByRole('button', {
                name: 'Delete tag address_po_box from row 2',
            }),
        );
        await waitFor(() => expect(sectionOf('ABC Garments')).toBe('approve'));
        expect(api.tagListRows).toHaveBeenCalledWith('7', {
            itemIDs: [11],
            tag: 'address_po_box',
            action: 'remove',
        });
        expect(
            screen.getByText(
                'No critical errors.',
            ),
        ).toBeInTheDocument();
        fireEvent.click(
            screen.getByRole('button', { name: 'Override log (1)' }),
        );
        expect(await screen.findByText(/mod@example.com/)).toBeInTheDocument();
    });

    test('a ListBot note becomes a tag in one click', async () => {
        api.tagListRows.mockImplementation(() =>
            Promise.resolve({ rows: [], counts: null, released: [] }),
        );
        renderPage();
        await screen.findByRole('table', TABLE);
        fireEvent.click(
            screen.getByRole('button', {
                name: 'Show note address_too_few on row 3',
            }),
        );
        fireEvent.click(
            screen.getByRole('button', {
                name: 'Add noted tag address_too_few to row 3',
            }),
        );
        await waitFor(() =>
            expect(api.tagListRows).toHaveBeenCalledWith('7', {
                itemIDs: [12],
                tag: 'address_too_few',
                action: 'add',
                field: 'address',
            }),
        );
    });

    test('adds a tag to one row from the picker', async () => {
        api.tagListRows.mockImplementation(() =>
            Promise.resolve({ rows: [], counts: null, released: [] }),
        );
        renderPage();
        await screen.findByRole('table', TABLE);
        fireEvent.click(
            screen.getByRole('button', {
                name: 'Add a tag to address of row 2',
            }),
        );
        // The row already carries the PO box tag, so it is not offered.
        // A tag already on the row is listed but cannot be added twice.
        expect(
            screen.getByRole('button', { name: 'Add tag address_po_box' }),
        ).toBeDisabled();
        fireEvent.click(
            await screen.findByRole('button', {
                name: 'Add tag address_too_few',
            }),
        );
        await waitFor(() =>
            expect(api.tagListRows).toHaveBeenCalledWith('7', {
                itemIDs: [11],
                tag: 'address_too_few',
                action: 'add',
                field: 'address',
            }),
        );
    });

    test('adds the chosen tag to the ticked rows', async () => {
        api.tagListRows.mockImplementation(() =>
            Promise.resolve({ rows: [], counts: null, released: [] }),
        );
        renderPage();
        await screen.findByRole('table', TABLE);
        fireEvent.click(screen.getByLabelText('Tick row 3'));
        expect(screen.getByText('1 row ticked')).toBeInTheDocument();
        fireEvent.click(
            screen.getByRole('button', { name: 'Add a tag to all of them' }),
        );
        fireEvent.click(
            await screen.findByRole('button', {
                name: 'Add tag address_po_box',
            }),
        );
        await waitFor(() =>
            expect(api.tagListRows).toHaveBeenCalledWith('7', {
                itemIDs: [12],
                tag: 'address_po_box',
                action: 'add',
                field: '',
            }),
        );
        await waitFor(() =>
            expect(screen.queryByText('1 row ticked')).toBeNull(),
        );
    });

    test('clears the critical tags of the ticked rows', async () => {
        api.tagListRows.mockImplementation(() =>
            Promise.resolve({ rows: [], counts: null, released: [] }),
        );
        renderPage();
        await screen.findByRole('table', TABLE);
        fireEvent.click(screen.getByLabelText('Tick row 2'));
        fireEvent.click(
            screen.getByRole('button', { name: 'Approve the rows' }),
        );
        await waitFor(() =>
            expect(api.tagListRows).toHaveBeenCalledWith('7', {
                itemIDs: [11],
                tag: 'address_po_box',
                action: 'remove',
            }),
        );
        expect(api.tagListRows).toHaveBeenCalledTimes(1);
    });

    test('removes a row by hand and puts it back', async () => {
        const gone = {
            ...clean,
            removed: true,
            tags: [
                {
                    id: 900,
                    code: 'removed_by_moderator',
                    label: 'Removed by a moderator',
                    is_critical: true,
                    locked: false,
                    source: 'moderator',
                    added_by: 'mod@example.com',
                },
            ],
        };
        api.tagListRows.mockImplementation(() =>
            Promise.resolve({
                rows: [gone],
                counts: {
                    total: 2,
                    remove: 1,
                    approve: 0,
                    pending: 0,
                    removed: 1,
                },
                released: [],
                log: [],
            }),
        );
        renderPage();
        await screen.findByRole('table', TABLE);
        fireEvent.click(screen.getByRole('button', { name: 'Remove row 3' }));
        await waitFor(() => expect(sectionOf('Thanh Cong')).toBe('removed'));
        expect(api.tagListRows).toHaveBeenCalledWith('7', {
            itemIDs: [12],
            tag: 'removed_by_moderator',
            action: 'add',
        });
        expect(screen.getByText('Removed by a moderator')).toBeInTheDocument();
        expect(screen.queryByText('removed_by_moderator')).toBeNull();
        expect(
            screen.getByText(/Approve loads 0 rows to OS Hub and takes out 2/),
        ).toBeInTheDocument();
        fireEvent.click(screen.getByRole('button', { name: 'Approve row 3' }));
        await waitFor(() =>
            expect(api.tagListRows).toHaveBeenLastCalledWith('7', {
                itemIDs: [12],
                tag: 'removed_by_moderator',
                action: 'remove',
            }),
        );
    });

    test('sorts by a column when its header is clicked', async () => {
        api.fetchListModeration.mockImplementation(() =>
            Promise.resolve(
                payload({
                    rows: [
                        { ...clean, id: 21, row: 2, values: { name: 'Zeta' } },
                        { ...clean, id: 22, row: 3, values: { name: 'Acme' } },
                    ],
                    counts: {
                        total: 2,
                        remove: 0,
                        approve: 2,
                        pending: 0,
                        removed: 0,
                    },
                }),
            ),
        );
        renderPage();
        await screen.findByRole('table', TABLE);
        const names = () =>
            screen.getAllByText(/Zeta|Acme/).map(cell => cell.textContent);
        expect(names()).toEqual(['Zeta', 'Acme']);
        fireEvent.click(screen.getByRole('columnheader', { name: /Name/ }));
        expect(names()).toEqual(['Acme', 'Zeta']);
    });

    test('approve shows the email for editing and sends what was confirmed', async () => {
        api.fetchDecisionEmailPreview.mockImplementation(() =>
            Promise.resolve({
                subject: 'Your list was approved',
                body: 'Row 2: PO box.',
                to: 'brand@example.com',
            }),
        );
        api.decideList.mockImplementation(() =>
            Promise.resolve(
                payload({
                    state: 'decided',
                    decision: 'approved',
                    decided_by: 'mod@example.com',
                    decided_at: '2026-12-17T12:00:00Z',
                }),
            ),
        );
        renderPage();
        await screen.findByRole('table', TABLE);
        fireEvent.click(screen.getByRole('button', { name: 'Approve list' }));
        const body = await screen.findByLabelText('Email');
        expect(body.value).toBe('Row 2: PO box.');
        fireEvent.change(body, { target: { value: 'Edited.' } });
        fireEvent.click(
            screen.getByRole('button', {
                name: 'Reset to the generated draft',
            }),
        );
        expect(body.value).toBe('Row 2: PO box.');
        fireEvent.change(body, { target: { value: 'Edited.' } });
        fireEvent.click(
            screen.getByRole('button', { name: 'Approve and send' }),
        );
        await waitFor(() =>
            expect(api.decideList).toHaveBeenCalledWith('7', {
                decision: 'approve',
                subject: 'Your list was approved',
                body: 'Edited.',
                reason: '',
            }),
        );
        expect(
            await screen.findByText(/was approved by mod@example.com/),
        ).toBeInTheDocument();
        expect(
            screen.queryByRole('button', { name: 'Approve list' }),
        ).toBeNull();
    });

    test('holds everything while the contributor is still reviewing', async () => {
        api.fetchListModeration.mockImplementation(() =>
            Promise.resolve(
                payload({
                    state: 'review_open',
                    review_until: '2026-12-24T10:00:00Z',
                }),
            ),
        );
        renderPage();
        expect(
            await screen.findByText(/still reviewing this list/),
        ).toBeInTheDocument();
        expect(
            screen.queryByRole('button', { name: 'Approve list' }),
        ).toBeNull();
        // The summary still opens on a decided list, with nothing to do.
        fireEvent.click(
            screen.getByRole('button', {
                name: 'Show tag address_po_box on row 2',
            }),
        );
        expect(
            screen.queryByRole('button', {
                name: 'Delete tag address_po_box from row 2',
            }),
        ).toBeNull();
        expect(screen.queryByRole('button', { name: 'Remove row 2' })).toBeNull();
    });

    test('says so when the list cannot be loaded', async () => {
        api.fetchListModeration.mockImplementation(() =>
            Promise.reject(
                Object.assign(new Error('404'), {
                    response: { data: { detail: 'Not found.' } },
                }),
            ),
        );
        renderPage();
        expect(await screen.findByRole('alert')).toHaveTextContent(
            'Not found.',
        );
    });
});
