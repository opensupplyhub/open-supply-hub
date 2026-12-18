import React from 'react';
import { fireEvent, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';

import renderWithProviders from '../../util/testUtils/renderWithProviders';
import HeldRows, { HeldRow } from '../../components/HeldRows';
import AskAboutRowDialog from '../../components/AskAboutRowDialog';
import apiRequest from '../../util/apiRequest';

jest.mock('../../util/apiRequest');

const poBoxError = {
    code: 'address_po_box',
    field: 'address',
    what_to_do: 'Give the street address rather than a PO box.',
};

const heldRow = (id, overrides = {}) => ({
    id,
    row_number: id + 2,
    name: `Facility ${id}`,
    address: 'PO Box 1',
    country_code: 'BD',
    errors: [poBoxError],
    needs_a_moderator: false,
    checks_did_not_finish: false,
    review_request: null,
    ...overrides,
});

const heldPayload = {
    list: { id: 7, name: 'Test List', status: 'APPROVED' },
    held_rows: [heldRow(1)],
};

const signedIn = {
    auth: { user: { user: { isAnon: false, is_superuser: false } } },
};

const renderPage = (preloadedState = {}) =>
    renderWithProviders(
        <MemoryRouter>
            <HeldRows match={{ params: { listID: '7' } }} />
        </MemoryRouter>,
        { preloadedState: { ...signedIn, ...preloadedState } },
    );

describe('HeldRow', () => {
    const renderRow = (row, onAsk = jest.fn()) =>
        renderWithProviders(<HeldRow row={row} onAsk={onAsk} />);

    it('says what to do in the contributor\u2019s own terms', () => {
        renderRow(heldRow(1));

        expect(
            screen.getByText(/Give the street address rather than a PO box\./),
        ).toBeVisible();
        // The field is its own element, so it is matched on its own.
        expect(screen.getByText(/address:/)).toBeVisible();
    });

    it('says a stalled check is not the contributor\u2019s fault', () => {
        // A row held because the checks did not finish carries no tag, and
        // nothing on it is theirs to fix.
        renderRow(
            heldRow(1, { errors: [], checks_did_not_finish: true,
                needs_a_moderator: true }),
        );

        expect(screen.getByText(/This is not something you did/)).toBeVisible();
    });

    it('says a person is needed when nothing is listed to fix', () => {
        // An error whose contributor wording nobody wrote is withheld, so
        // the row would otherwise read as held by nothing at all.
        renderRow(heldRow(1, { errors: [], needs_a_moderator: true }));

        expect(
            screen.getByText(/There is nothing listed here for you to change/),
        ).toBeVisible();
    });

    it('offers to ask a person', () => {
        const onAsk = jest.fn();
        renderRow(heldRow(1), onAsk);

        fireEvent.click(screen.getByText('Ask a person to look at this'));

        expect(onAsk).toHaveBeenCalled();
    });

    it('stops offering to ask while a request is open', () => {
        renderRow(
            heldRow(1, {
                review_request: {
                    id: 1,
                    message: 'It is a building name.',
                    outcome: null,
                    response: null,
                },
            }),
        );

        expect(screen.getByText(/asking does not put it up/)).toBeVisible();
        expect(
            screen.queryByText('Ask a person to look at this'),
        ).not.toBeInTheDocument();
    });

    it('shows the moderator\u2019s answer when they said no', () => {
        /*
         * The reason a moderator wrote was written for the contributor to
         * read. Without it they see a row that is still held and no sign
         * anyone ever looked.
         */
        renderRow(
            heldRow(1, {
                review_request: {
                    id: 1,
                    message: 'It is a building name.',
                    outcome: 'KEPT',
                    response: 'The deed shows a PO box.',
                },
            }),
        );

        expect(screen.getByText('The deed shows a PO box.')).toBeVisible();
        expect(screen.getByText('Ask again about this row')).toBeVisible();
    });

    it('still says something when a KEPT answer has no words', () => {
        renderRow(
            heldRow(1, {
                review_request: { id: 1, outcome: 'KEPT', response: '' },
            }),
        );

        expect(
            screen.getByText(/A moderator looked at this row/),
        ).toBeVisible();
    });
});

describe('AskAboutRowDialog', () => {
    const renderDialog = (props = {}) =>
        renderWithProviders(
            <AskAboutRowDialog
                row={heldRow(1)}
                message=""
                sending={false}
                error={null}
                onEdit={jest.fn()}
                onClose={jest.fn()}
                onConfirm={jest.fn()}
                {...props}
            />,
        );

    it('says plainly that asking does not publish the row', () => {
        // "Ask a person to look at this" reads like an appeal that might
        // put the row up. It will not.
        renderDialog();

        expect(
            screen.getByText(/does not put the row on Open Supply Hub/),
        ).toBeVisible();
    });

    it('points out that fixing the row is usually faster', () => {
        renderDialog();

        expect(screen.getByText(/usually faster/)).toBeVisible();
    });

    it('will not send an empty message', () => {
        renderDialog({ message: '   ' });

        expect(screen.getByText('Send').closest('button')).toBeDisabled();
    });

    it('sends what the contributor wrote', () => {
        const onConfirm = jest.fn();
        renderDialog({ message: 'It is a building name.', onConfirm });

        fireEvent.click(screen.getByText('Send'));

        expect(onConfirm).toHaveBeenCalledWith(1, 'It is a building name.');
    });

    it('stops the message at the length the server will take', () => {
        // Over the cap the server answers 400, which reaches the page as a
        // generic failure that says nothing about length or how much to
        // cut. Cheaper to say so in the box while it is being written.
        renderDialog({ message: 'Still writing' });

        const box = screen.getByLabelText(
            'What should a moderator know about this row?',
        );

        expect(box).toHaveAttribute('maxlength', '2000');
        expect(screen.getByText('13 of 2000 characters')).toBeVisible();
    });

    it('stops the message being edited while it is being sent', () => {
        // Send captured the message as it stood. Anything typed after
        // that is not in the request, and the reducer clears the box on
        // success without saying so - the contributor's extra evidence
        // would simply disappear.
        renderDialog({ message: 'It is a building name.', sending: true });

        expect(
            screen.getByLabelText(
                'What should a moderator know about this row?',
            ),
        ).toBeDisabled();
    });

    it('lets the message be edited again after a failure', () => {
        renderDialog({
            message: 'It is a building name.',
            sending: false,
            error: ['An error prevented asking about that row'],
        });

        expect(
            screen.getByLabelText(
                'What should a moderator know about this row?',
            ),
        ).not.toBeDisabled();
    });
});

describe('HeldRows page', () => {
    beforeEach(() => {
        jest.clearAllMocks();
        apiRequest.get.mockResolvedValue({ data: heldPayload });
        apiRequest.post.mockResolvedValue({
            data: {
                created: true,
                review_request: { id: 9, outcome: null, response: null },
            },
        });
    });

    it('says the rows were not deleted and are still theirs to fix', async () => {
        /*
         * The whole difference v2 makes to a contributor. Today a bad row
         * is deleted and the only way back is to upload the list again.
         */
        renderPage();

        await screen.findByText(/have not been deleted/);
        expect(
            screen.getByText(/does not have to be approved again/),
        ).toBeVisible();
    });

    it('does not promise that a fix goes up by itself', async () => {
        // A fix made here is not checked again by anything, so it goes to
        // a moderator rather than straight up. Saying it goes up "on its
        // own" would leave the contributor waiting for something that is
        // not going to happen.
        renderPage();

        await screen.findByText(/have not been deleted/);
        expect(screen.queryByText(/goes up on its own/)).not.toBeInTheDocument();
        expect(
            screen.getByText(/checks your change before the row goes up/),
        ).toBeVisible();
    });

    it('offers to fix a row whose columns it was given', () => {
        const onFix = jest.fn();
        const row = heldRow(7, { columns: { address: 'PO Box 41, Dhaka' } });
        renderWithProviders(
            <HeldRow row={row} onAsk={jest.fn()} onFix={onFix} />,
        );

        fireEvent.click(screen.getByRole('button', { name: 'Fix this row' }));

        expect(onFix).toHaveBeenCalledWith(row);
    });

    it('has no fix button on a row with nothing to edit', () => {
        renderWithProviders(
            <HeldRow row={heldRow(7)} onAsk={jest.fn()} onFix={jest.fn()} />,
        );

        expect(
            screen.queryByRole('button', { name: 'Fix this row' }),
        ).not.toBeInTheDocument();
    });

    it('asks the server to sign in first', () => {
        renderPage({
            auth: { user: { user: { isAnon: true } } },
        });

        expect(screen.getByText(/Sign in to see the rows/)).toBeVisible();
        expect(apiRequest.get).not.toHaveBeenCalled();
    });

    it('says so when nothing is waiting', async () => {
        apiRequest.get.mockResolvedValue({
            data: { ...heldPayload, held_rows: [] },
        });
        renderPage();

        await screen.findByText(/Nothing from this list is waiting/);
    });

    it('sends the question and marks the row as asked about', async () => {
        renderPage();
        await screen.findByText(/Row 3: Facility 1/);

        fireEvent.click(screen.getByText('Ask a person to look at this'));
        fireEvent.change(
            await screen.findByLabelText(
                'What should a moderator know about this row?',
            ),
            { target: { value: 'It is a building name.' } },
        );
        fireEvent.click(screen.getByText('Send'));

        await waitFor(() =>
            expect(apiRequest.post).toHaveBeenCalledWith(
                '/api/facility-lists/7/held-rows/request-review/',
                { item_id: 1, message: 'It is a building name.' },
            ),
        );
        // Still held, and now showing that a person has been asked.
        await screen.findByText(/asking does not put it up/);
        expect(screen.getByText(/Row 3: Facility 1/)).toBeVisible();
    });

    it('shows a failed fetch rather than an empty page', async () => {
        apiRequest.get.mockRejectedValue(new Error('boom'));
        renderPage();

        // Waiting for the error itself, not for the intro to be absent:
        // the intro is also absent while the page is still loading and
        // while a failure is being treated as an empty list, which are
        // the two behaviours this test exists to reject.
        await screen.findByText(
            /An error prevented fetching the rows that are waiting/,
        );
        expect(
            screen.queryByText(/have not been deleted/),
        ).not.toBeInTheDocument();
        expect(
            screen.queryByText(/Nothing from this list is waiting/),
        ).not.toBeInTheDocument();
    });
});

describe('HeldRows page, rows a moderator removed', () => {
    it('shows each removed row with the reason given', async () => {
        apiRequest.get.mockResolvedValue({
            data: {
                ...heldPayload,
                removed_rows: [
                    {
                        id: 9,
                        row_number: 11,
                        name: 'Facility 9',
                        address: 'Bandung',
                        reason: 'Address may be incomplete (address)',
                    },
                ],
            },
        });

        renderPage();

        expect(
            await screen.findByText('Removed by a moderator (1)'),
        ).toBeVisible();
        expect(
            screen.getByText('Address may be incomplete (address)'),
        ).toBeVisible();
    });

    it('shows no such section when nothing was removed', async () => {
        apiRequest.get.mockResolvedValue({ data: heldPayload });

        renderPage();

        await screen.findByText(/Facility 1/);
        expect(
            screen.queryByText(/Removed by a moderator/),
        ).not.toBeInTheDocument();
    });
});
