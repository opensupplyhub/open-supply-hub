import React from 'react';
import { fireEvent, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';

import renderWithProviders from '../../util/testUtils/renderWithProviders';
import GuidedModerationSection from '../../components/Dashboard/GuidedModerationSection';
import DashboardGuidedModeration from '../../components/Dashboard/DashboardGuidedModeration';
import apiRequest from '../../util/apiRequest';
import reducer from '../../reducers/GuidedModerationReducer';
import {
    completeFetchGuidedModeration,
    completeApplyGuidedModerationTag,
    clearGuidedModeration,
    startFetchGuidedModeration,
    failFetchGuidedModeration,
} from '../../actions/guidedModeration';
import {
    makeGuidedModerationURL,
    makeGuidedModerationAddTagURL,
    makeGuidedModerationRemoveTagURL,
    makeGuidedModerationLink,
} from '../../util/util';

const row = (id, tags = []) => ({
    id,
    row_index: id,
    name: `Facility ${id}`,
    address: '1 Test Street',
    country_code: 'BD',
    status: 'PARSED',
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

// Worth telling a contributor about, but not enough to hold a row back.
const suggestionTag = {
    id: 2,
    code: 'name_all_caps',
    label: 'Name in capitals',
    is_critical: false,
    field: 'name',
    note: '',
    source: 'AUTOMATED',
};

const payload = {
    list: { id: 7, name: 'Test List', status: 'PENDING', contributor: 'Acme' },
    columns: ['country', 'name', 'address'],
    counts: { total: 2, to_remove: 1, to_approve: 1, incomplete_checks: 0 },
    to_remove: [row(1, [criticalTag])],
    to_approve: [row(2)],
    catalog: [
        {
            code: 'address_po_box',
            label: 'PO Box address',
            is_critical: true,
            description: '',
        },
    ],
};

describe('guided moderation URLs', () => {
    it('point at the list they moderate', () => {
        expect(makeGuidedModerationURL(7)).toBe(
            '/api/facility-lists/7/guided-moderation/',
        );
        expect(makeGuidedModerationAddTagURL(7)).toBe(
            '/api/facility-lists/7/guided-moderation/add-tag/',
        );
        expect(makeGuidedModerationRemoveTagURL(7)).toBe(
            '/api/facility-lists/7/guided-moderation/remove-tag/',
        );
        expect(makeGuidedModerationLink(7)).toBe(
            '/dashboard/guided-moderation/7',
        );
    });
});

describe('GuidedModerationReducer', () => {
    const initial = reducer(undefined, { type: '@@INIT' });

    it('starts with both sections empty', () => {
        expect(initial.toRemove).toEqual([]);
        expect(initial.toApprove).toEqual([]);
        expect(initial.fetching).toBe(false);
    });

    it('stores both sections from a fetch', () => {
        const state = reducer(initial, completeFetchGuidedModeration(payload));

        expect(state.toRemove).toHaveLength(1);
        expect(state.toApprove).toHaveLength(1);
        expect(state.list.name).toBe('Test List');
        expect(state.columns).toEqual(['country', 'name', 'address']);
        expect(state.catalog).toHaveLength(1);
        expect(state.fetching).toBe(false);
    });

    it('records a fetch failure', () => {
        const fetching = reducer(initial, startFetchGuidedModeration());
        expect(fetching.fetching).toBe(true);

        const failed = reducer(fetching, failFetchGuidedModeration(['nope']));
        expect(failed.fetching).toBe(false);
        expect(failed.error).toEqual(['nope']);
    });

    /*
     * A tag action returns only the sections, not the catalog or header, so
     * the reducer must keep what it already has rather than blanking the page.
     */
    it('keeps the catalog and header when only sections come back', () => {
        const fetched = reducer(
            initial,
            completeFetchGuidedModeration(payload),
        );

        const applied = reducer(
            fetched,
            completeApplyGuidedModerationTag({
                changed: [2],
                unchanged: [],
                counts: { total: 2, to_remove: 2, to_approve: 0 },
                to_remove: [row(1, [criticalTag]), row(2, [criticalTag])],
                to_approve: [],
            }),
        );

        expect(applied.toRemove).toHaveLength(2);
        expect(applied.toApprove).toHaveLength(0);
        expect(applied.catalog).toHaveLength(1);
        expect(applied.columns).toEqual(['country', 'name', 'address']);
        expect(applied.list.name).toBe('Test List');
    });

    it('clears everything when the page unmounts', () => {
        const fetched = reducer(
            initial,
            completeFetchGuidedModeration(payload),
        );

        expect(reducer(fetched, clearGuidedModeration())).toEqual(initial);
    });
});

describe('GuidedModerationSection component', () => {
    const renderSection = (props = {}) =>
        renderWithProviders(
            <MemoryRouter>
                <GuidedModerationSection
                    title="Rows to remove"
                    description="Rows held back."
                    rows={[row(1, [criticalTag])]}
                    columns={['country', 'name', 'address']}
                    onEditRow={jest.fn()}
                    onSort={jest.fn()}
                    {...props}
                />
            </MemoryRouter>,
        );

    it('lets a moderator approve or remove a held row', () => {
        const onDecideRow = jest.fn();
        renderSection({ onDecideRow });

        fireEvent.click(screen.getByRole('button', { name: /^Approve row/ }));
        fireEvent.click(screen.getByRole('button', { name: /^Remove row/ }));

        expect(onDecideRow.mock.calls.map(call => call[1])).toEqual([
            'approved',
            'removed',
        ]);
    });

    it('offers no row decision where none can be taken', () => {
        renderSection();

        expect(
            screen.queryByRole('button', { name: /^Approve row/ }),
        ).not.toBeInTheDocument();
    });

    it('marks a tag whose value the contributor edited', () => {
        renderSection({
            rows: [
                row(1, [
                    {
                        ...criticalTag,
                        contributor_edited: true,
                        note: 'changed "a" to "b"',
                    },
                ]),
            ],
        });

        expect(screen.getByText('contributor edited')).toBeVisible();
    });

    it('shows the row count in the heading', () => {
        renderSection();

        expect(screen.getByText('Rows to remove (1)')).toBeInTheDocument();
    });

    it('renders the columns the contributor submitted', () => {
        renderSection();

        expect(screen.getByText('PO Box 1')).toBeInTheDocument();
        expect(screen.getByText('Facility 1')).toBeInTheDocument();
    });

    it('shows on the row that there is something to open', () => {
        /*
         * Nothing else in the table is clickable, so a row that only
         * changed the cursor on hover read as a plain table - which is how
         * the first moderator to use it read it.
         */
        renderSection();

        const edit = screen.getByLabelText(/^Edit the errors on row 3/);
        expect(edit).toHaveTextContent('Edit');
        expect(edit.querySelector('svg')).not.toBeNull();
        expect(screen.getByText('Edit', { selector: 'th' })).toBeVisible();
    });

    it('says an unfinished row with a critical error still comes off', () => {
        /*
         * It is drawn out of "to remove" and read above it, so what
         * approving does to it is said on the row and nowhere else.
         */
        renderSection({
            rows: [
                {
                    ...row(1, [criticalTag]),
                    automated_check_incomplete: true,
                },
            ],
        });

        expect(
            screen.getByText(/still removes this row/),
        ).toBeInTheDocument();
    });

    it('says an unfinished row with a lesser error may have more', () => {
        renderSection({
            rows: [
                {
                    ...row(1, [suggestionTag]),
                    automated_check_incomplete: true,
                },
            ],
        });

        expect(
            screen.getByText(/What is listed was found before they stopped/),
        ).toBeInTheDocument();
    });

    it('says an unfinished row with no errors found nothing yet', () => {
        renderSection({
            rows: [{ ...row(1), automated_check_incomplete: true }],
        });

        expect(
            screen.getByText(/found nothing before they stopped/),
        ).toBeInTheDocument();
    });

    it('puts the edit button at the end of the row', () => {
        // After the errors, which are what the moderator reads before
        // deciding whether to open it.
        renderSection();

        const headers = Array.from(document.querySelectorAll('thead th'));
        expect(headers[headers.length - 1]).toHaveTextContent('Edit');

        const cells = Array.from(document.querySelectorAll('tbody tr td'));
        expect(cells[cells.length - 1]).toContainElement(
            screen.getByLabelText(/^Edit the errors on row 3/),
        );
    });

    it('offers no add icon on a row that cannot be changed', () => {
        // The row still opens; what it does not promise is a change.
        renderSection({ rows: [row(1, [criticalTag])], selectableRowIds: [] });

        const view = screen.getByLabelText(/^Row 3 has already gone out/);
        expect(view).toHaveTextContent('View');
        expect(view.querySelector('svg')).toBeNull();
    });

    it('names the error tags on a row', () => {
        renderSection();

        expect(
            screen.getByText('PO Box address (address)'),
        ).toBeInTheDocument();
    });

    it('numbers rows as the uploaded file does, not from zero', () => {
        // row_index 1 is the second data row, which is row 3 of the file
        // once the header is counted - the same offset the rest of the
        // dashboard and the ingest contract use.
        renderSection();

        expect(screen.getByText('3')).toBeInTheDocument();
        expect(
            screen.getByLabelText('Edit the errors on row 3'),
        ).toBeInTheDocument();
    });

    it('says so when a section is empty', () => {
        renderSection({ rows: [] });

        expect(screen.getByText('No rows.')).toBeInTheDocument();
        expect(screen.getByText('Rows to remove (0)')).toBeInTheDocument();
    });

    it('reports a row whose automated checks did not finish', () => {
        renderSection({
            rows: [{ ...row(1), automated_check_incomplete: true }],
        });

        expect(
            screen.getByText(/Automated checks did not finish/),
        ).toBeInTheDocument();
    });

    it('calls back with the row id when a row is opened', () => {
        const onEditRow = jest.fn();
        renderSection({ onEditRow });

        fireEvent.click(screen.getByLabelText('Edit the errors on row 3'));

        expect(onEditRow).toHaveBeenCalledWith(1);
    });

    it('opens a row when the row itself is clicked', () => {
        // The button is the control a keyboard reaches; clicking anywhere
        // on the row is the convenience on top of it.
        const onEditRow = jest.fn();
        renderSection({ onEditRow });

        fireEvent.click(screen.getByText('Facility 1'));

        expect(onEditRow).toHaveBeenCalledWith(1);
    });

    it('offers a read-only view of a row that has gone out', () => {
        const onEditRow = jest.fn();
        renderSection({ onEditRow, selectableRowIds: [] });

        expect(
            screen.getByLabelText(/^Row 3 has already gone out/),
        ).toBeInTheDocument();
    });
});

jest.mock('../../util/apiRequest');

describe('DashboardGuidedModeration page', () => {
    const renderPage = () =>
        renderWithProviders(
            <MemoryRouter>
                <DashboardGuidedModeration match={{ params: { listID: '7' } }} />
            </MemoryRouter>,
        );

    beforeEach(() => {
        jest.clearAllMocks();
        apiRequest.get.mockResolvedValue({ data: payload });
        apiRequest.post.mockResolvedValue({
            data: {
                changed: [2],
                unchanged: [],
                counts: { total: 2, to_remove: 2, to_approve: 0 },
                to_remove: [row(1, [criticalTag]), row(2, [criticalTag])],
                to_approve: [],
            },
        });
    });

    it('fetches the list it was routed to', async () => {
        renderPage();

        await screen.findByText('Test List');

        expect(apiRequest.get).toHaveBeenCalledWith(
            '/api/facility-lists/7/guided-moderation/',
        );
    });

    it('opens the list split into the two sections', async () => {
        renderPage();

        expect(await screen.findByText('Rows to remove (1)')).toBeInTheDocument();
        expect(screen.getByText('Rows to approve (1)')).toBeInTheDocument();
        expect(
            screen.getByText(
                /2 rows from Acme\. 0 where the checks did not finish, 1 to remove, 1 to approve\./,
            ),
        ).toBeInTheDocument();
    });

    it('opens a row to show the errors on it', async () => {
        renderPage();
        await screen.findByText('Test List');

        fireEvent.click(screen.getByLabelText(/^Edit the errors on row 3/));

        expect(screen.getByText('Errors on this row')).toBeInTheDocument();
        expect(screen.getByText('Row 3')).toBeInTheDocument();
    });

    it('offers the catalog on the row, not at the top of the page', async () => {
        renderPage();
        await screen.findByText('Test List');

        // Nothing to pick from until a row is open: the picker belongs to
        // the row being changed, not to the page.
        expect(screen.queryByText('Add an error')).not.toBeInTheDocument();

        fireEvent.click(screen.getByLabelText(/^Edit the errors on row 3/));

        expect(screen.getByText('Add an error')).toBeInTheDocument();
    });

    it('labels the tag picker on the element a person reaches', async () => {
        // MUI puts inputProps on a hidden input; the display div is what a
        // screen reader and a click actually land on.
        renderPage();
        await screen.findByText('Test List');
        fireEvent.click(screen.getByLabelText(/^Edit the errors on row 3/));

        expect(
            document.querySelector(
                'div[role="button"][aria-label="Error to add"]',
            ),
        ).not.toBeNull();
    });

    it('will not add an error until one is chosen', async () => {
        renderPage();
        await screen.findByText('Test List');
        fireEvent.click(screen.getByLabelText(/^Edit the errors on row 3/));

        expect(screen.getByText('Add').closest('button')).toBeDisabled();
    });

    it('says how a row moves between the sections', async () => {
        // A moderator looking at two sections expects a control that moves
        // a row, and there is not one: the errors decide.
        renderPage();
        await screen.findByText('Test List');

        expect(screen.getByText(/Open a row to see and change/)).toBeInTheDocument();
    });

    it('gives the rows nothing finished judging their own section', async () => {
        apiRequest.get.mockResolvedValue({
            data: {
                ...payload,
                counts: { ...payload.counts, incomplete_checks: 1 },
                to_approve: [
                    { ...row(2), automated_check_incomplete: true },
                    row(5),
                ],
            },
        });
        renderPage();
        await screen.findByText('Test List');

        expect(screen.getByText('Checks did not finish (1)')).toBeVisible();
        expect(screen.getByText('Rows to approve (1)')).toBeVisible();
        expect(screen.getByText('Rows to remove (1)')).toBeVisible();
    });

    it('reads the unfinished rows before anything else', async () => {
        // They are the only group the checks cannot speak for, so they are
        // read before the sections that state what is true.
        apiRequest.get.mockResolvedValue({
            data: {
                ...payload,
                to_approve: [{ ...row(2), automated_check_incomplete: true }],
            },
        });
        renderPage();
        await screen.findByText('Test List');

        const order = Array.from(document.querySelectorAll('*'));
        expect(order.indexOf(screen.getByText(/^Checks did not finish/)),
        ).toBeLessThan(order.indexOf(screen.getByText(/^Rows to remove/)));
    });

    it('draws a critical row out of "to remove" when it is unfinished', async () => {
        /*
         * Checks that did not finish take precedence: whatever else is true
         * of the row was said by a pass that never ended.
         */
        apiRequest.get.mockResolvedValue({
            data: {
                ...payload,
                to_remove: [
                    {
                        ...row(1, [criticalTag]),
                        automated_check_incomplete: true,
                    },
                ],
                to_approve: [row(2)],
            },
        });
        renderPage();
        await screen.findByText('Test List');

        expect(screen.getByText('Checks did not finish (1)')).toBeVisible();
        expect(screen.getByText('Rows to remove (0)')).toBeVisible();
    });

    it('counts the unfinished rows that approving still removes', async () => {
        /*
         * "Rows to remove" no longer lists everything that comes off, so a
         * moderator reading its count must be told what is missing from it.
         */
        apiRequest.get.mockResolvedValue({
            data: {
                ...payload,
                to_remove: [
                    {
                        ...row(1, [criticalTag]),
                        automated_check_incomplete: true,
                    },
                ],
                to_approve: [row(2)],
            },
        });
        renderPage();
        await screen.findByText('Test List');

        expect(
            screen.getByText(/1 row\(s\) under "Checks did not finish"/),
        ).toBeVisible();
    });

    it('says nothing about unfinished checks when every row was judged', async () => {
        renderPage();
        await screen.findByText('Test List');

        expect(
            screen.queryByText(/^Checks did not finish/),
        ).not.toBeInTheDocument();
    });

    it('puts the decision above the rows it decides on', async () => {
        // Approve is the step that loads the rows, so a moderator who never
        // scrolls past the table never finds it.
        renderPage();
        await screen.findByText('Test List');

        const decide = screen.getByText(/When the two sections are right/);
        const rows = screen.getByText('Rows to remove (1)');
        // Everything the page renders, in order; the decision comes first.
        const order = Array.from(document.querySelectorAll('*'));
        expect(order.indexOf(decide)).toBeLessThan(order.indexOf(rows));
    });

    it('reports a failure to load rather than rendering an empty page', async () => {
        apiRequest.get.mockRejectedValue(new Error('boom'));
        renderPage();

        await screen.findByText(/error/i);

        expect(screen.queryByText('Rows to remove (1)')).not.toBeInTheDocument();
    });

    it('shows the two sections as one list when asked', async () => {
        renderPage();
        await screen.findByText('Test List');

        fireEvent.click(screen.getByLabelText('Show as one list'));

        expect(screen.getByText('All rows (2)')).toBeInTheDocument();
        expect(screen.queryByText('Rows to remove (1)')).not.toBeInTheDocument();
        expect(
            screen.queryByText('Rows to approve (1)'),
        ).not.toBeInTheDocument();
        // Which side a row is on is still visible in the combined list.
        expect(screen.getByText('To remove')).toBeInTheDocument();
        expect(screen.getByText('To approve')).toBeInTheDocument();
    });

    it('goes back to the two sections when the toggle is turned off', async () => {
        renderPage();
        await screen.findByText('Test List');

        const toggle = screen.getByLabelText('Show as one list');
        fireEvent.click(toggle);
        fireEvent.click(toggle);

        expect(screen.getByText('Rows to remove (1)')).toBeInTheDocument();
        expect(screen.getByText('Rows to approve (1)')).toBeInTheDocument();
        expect(screen.queryByText('All rows (2)')).not.toBeInTheDocument();
    });

    it('offers a sort control on every submitted column', async () => {
        renderPage();
        await screen.findByText('Test List');

        ['Row', 'Errors', 'country', 'name', 'address'].forEach(header => {
            expect(screen.getAllByText(header).length).toBeGreaterThan(0);
        });
        // Section only belongs to the combined view.
        expect(screen.queryByText('Section')).not.toBeInTheDocument();
    });

    it('reverses the order when a column header is clicked twice', async () => {
        apiRequest.get.mockResolvedValue({
            data: {
                ...payload,
                counts: { ...payload.counts, total: 4, to_remove: 3 },
                to_remove: [
                    row(1, [criticalTag]),
                    row(3, [criticalTag]),
                    row(2, [criticalTag]),
                ],
            },
        });
        renderPage();
        await screen.findByText('Test List');

        // Split view, so no Section cell: the file row number leads each
        // body row and the Edit button closes it.
        const rowNumbers = () =>
            Array.from(document.querySelectorAll('tbody tr')).map(
                tr => tr.children[0].textContent,
            );

        expect(rowNumbers()).toEqual(['3', '4', '5', '4']);

        // The page opens sorted by row, so the first click reverses it and
        // both sections follow the one sort the page holds.
        fireEvent.click(screen.getAllByText('Row')[0]);
        expect(rowNumbers()).toEqual(['5', '4', '3', '4']);

        fireEvent.click(screen.getAllByText('Row')[0]);
        expect(rowNumbers()).toEqual(['3', '4', '5', '4']);
    });

    it('drops a sort on Section when the combined view is left', async () => {
        // Leaving the combined view takes the Section column away, so a sort
        // on it would strand the page with no header to click.
        renderPage();
        await screen.findByText('Test List');

        const toggle = screen.getByLabelText('Show as one list');
        fireEvent.click(toggle);
        fireEvent.click(screen.getByText('Section'));
        fireEvent.click(toggle);

        const active = document.querySelectorAll(
            '[class*="MuiTableSortLabel-active"]',
        );
        expect(active.length).toBeGreaterThan(0);
        active.forEach(el => expect(el.textContent).toBe('Row'));
    });
});
