import React from 'react';
import { fireEvent, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';

import renderWithProviders from '../../util/testUtils/renderWithProviders';
import DashboardGuidedModeration from '../../components/Dashboard/DashboardGuidedModeration';
import {
    BulkRemoveBar,
    NOTHING_CHECKED,
    removeLabel,
} from '../../components/Dashboard/BulkRemoveBar';
import apiRequest from '../../util/apiRequest';
import { completeApplyGuidedModerationTag } from '../../actions/guidedModeration';
import { makeGuidedModerationAddTagURL } from '../../util/util';

/*
 * MUI puts the label on both the hidden input and the display div, so a
 * label query finds two. The display div is what a click lands on.
 */
const reasonPicker = () =>
    document.querySelector(
        'div[role="button"][aria-label="Reason to send the contributor"]',
    );

jest.mock('../../util/apiRequest');

const row = (id, tags = []) => ({
    id,
    row_index: id,
    status: 'PARSED',
    columns: { country: 'BD', name: `Facility ${id}`, address: 'Road 7' },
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

const payload = {
    list: {
        id: 7,
        name: 'Test List',
        status: 'PENDING',
        contributor: 'Acme',
        still_releasing: false,
    },
    columns: ['country', 'name', 'address'],
    counts: {
        total: 4,
        to_remove: 1,
        to_approve: 3,
        incomplete_checks: 0,
        waiting: 0,
        shown: 4,
    },
    to_remove: [row(1, [criticalTag])],
    to_approve: [row(2), row(3), row(4)],
    published: null,
    catalog: [
        { code: 'address_po_box', label: 'PO Box address', is_critical: true },
        { code: 'missing_name', label: 'Facility name is missing', is_critical: true },
        { code: 'needs_review', label: 'Needs a second look', is_critical: false },
    ],
};

const renderPage = () =>
    renderWithProviders(
        <MemoryRouter>
            <DashboardGuidedModeration match={{ params: { listID: '7' } }} />
        </MemoryRouter>,
    );

describe('the bulk remove bar on its own', () => {
    const classes = { bar: '', count: '', reason: '' };

    it('counts one row without saying "1 rows"', () => {
        expect(removeLabel(1)).toBe('Remove 1 row');
        expect(removeLabel(3)).toBe('Remove 3 rows');
    });

    it('names no count before a row is checked', () => {
        expect(removeLabel(0)).toBe('Remove');
    });

    it('offers only reasons that would move a row', () => {
        /*
         * A non-critical tag is a note for other moderators. Applying one
         * here would leave the row where it is and read as the button
         * having failed.
         */
        renderWithProviders(
            <BulkRemoveBar
                classes={classes}
                catalog={payload.catalog}
                checkedCount={2}
                onRemove={jest.fn()}
            />,
        );

        fireEvent.click(reasonPicker());

        expect(screen.getByText('PO Box address')).toBeInTheDocument();
        expect(
            screen.queryByText('Needs a second look'),
        ).not.toBeInTheDocument();
    });

    it('says what a checkbox is for before one is checked', () => {
        renderWithProviders(
            <BulkRemoveBar
                classes={classes}
                catalog={payload.catalog}
                checkedCount={0}
                onRemove={jest.fn()}
            />,
        );

        expect(screen.getByText(NOTHING_CHECKED)).toBeInTheDocument();
    });

    it('will not remove without a reason', () => {
        const onRemove = jest.fn();
        renderWithProviders(
            <BulkRemoveBar
                classes={classes}
                catalog={payload.catalog}
                checkedCount={2}
                onRemove={onRemove}
            />,
        );

        fireEvent.click(screen.getByText('Remove 2 rows'));

        expect(onRemove).not.toHaveBeenCalled();
    });
});

describe('removing checked rows from the page', () => {
    beforeEach(() => {
        jest.clearAllMocks();
        apiRequest.get.mockResolvedValue({ data: payload });
        apiRequest.post.mockResolvedValue({ data: payload });
    });

    it('sends every checked row under the one reason', async () => {
        renderPage();
        await screen.findByText('Test List');

        fireEvent.click(screen.getByLabelText('Check row 4'));
        fireEvent.click(screen.getByLabelText('Check row 5'));
        fireEvent.click(reasonPicker());
        fireEvent.click(screen.getByText('Facility name is missing'));
        fireEvent.click(screen.getByText('Remove 2 rows'));

        expect(apiRequest.post).toHaveBeenCalledWith(
            makeGuidedModerationAddTagURL('7'),
            expect.objectContaining({
                item_ids: [2, 3],
                code: 'missing_name',
            }),
        );
    });

    it('checks every row in the section at once', async () => {
        renderPage();
        await screen.findByText('Test List');

        fireEvent.click(
            screen.getByLabelText('Check every row in Rows to approve'),
        );

        expect(screen.getByText('3 checked.')).toBeInTheDocument();
    });

    it('clears the selection with a second click on the header', async () => {
        renderPage();
        await screen.findByText('Test List');

        const all = screen.getByLabelText('Check every row in Rows to approve');
        fireEvent.click(all);
        fireEvent.click(all);

        expect(screen.getByText(NOTHING_CHECKED)).toBeInTheDocument();
    });

    it('does not open the edit dialog when a row is checked', async () => {
        /*
         * The row itself opens the dialog, so without stopping the click
         * every check would also open the row it checked.
         */
        renderPage();
        await screen.findByText('Test List');

        fireEvent.click(screen.getByLabelText('Check row 4'));

        expect(screen.queryByText('Errors on this row')).not.toBeInTheDocument();
    });

    it('offers no checkbox on the rows already being removed', async () => {
        /*
         * They are already where the button would put them; the way back
         * out is clearing the error, which is the Edit dialog's job.
         */
        renderPage();
        await screen.findByText('Test List');

        expect(screen.queryByLabelText('Check row 3')).not.toBeInTheDocument();
        expect(
            screen.queryByLabelText('Check every row in Rows to remove'),
        ).not.toBeInTheDocument();
    });
});

/*
 * The selection is stored by id, but a row can leave the approve section
 * without going through a checkbox. Read straight, the stored set sends
 * ids for rows the button can no longer act on.
 */
describe('a selection that outlives its rows', () => {
    beforeEach(() => {
        jest.clearAllMocks();
        apiRequest.get.mockResolvedValue({ data: payload });
        apiRequest.post.mockResolvedValue({ data: payload });
    });

    it('drops a checked row that has moved to the rows to remove', async () => {
        const { reduxStore } = renderPage();
        await screen.findByText('Test List');

        fireEvent.click(screen.getByLabelText('Check row 4'));
        fireEvent.click(screen.getByLabelText('Check row 5'));
        expect(screen.getByText('2 checked.')).toBeInTheDocument();

        /*
         * Row 3 (file row 5) picks up a critical error from the edit
         * dialog and moves section. Sending its id now would put a
         * second, different reason on it and change the sentence its
         * contributor is sent.
         */
        reduxStore.dispatch(
            completeApplyGuidedModerationTag({
                ...payload,
                to_remove: [...payload.to_remove, row(3, [criticalTag])],
                to_approve: [row(2), row(4)],
            }),
        );

        expect(screen.getByText('1 checked.')).toBeInTheDocument();

        fireEvent.click(reasonPicker());
        fireEvent.click(screen.getByText('Facility name is missing'));
        fireEvent.click(screen.getByText('Remove 1 row'));

        expect(apiRequest.post).toHaveBeenCalledWith(
            makeGuidedModerationAddTagURL('7'),
            expect.objectContaining({ item_ids: [2] }),
        );
    });

    it('keeps the selection when the server refuses', async () => {
        /*
         * The rows are still in the section, so the moderator can try
         * again rather than tick every box a second time.
         */
        renderPage();
        await screen.findByText('Test List');

        fireEvent.click(screen.getByLabelText('Check row 4'));
        fireEvent.click(reasonPicker());
        fireEvent.click(screen.getByText('Facility name is missing'));
        fireEvent.click(screen.getByText('Remove 1 row'));

        expect(screen.getByText('1 checked.')).toBeInTheDocument();
    });
});
