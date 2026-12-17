import React from 'react';
import { fireEvent, screen } from '@testing-library/react';

import renderWithProviders from '../../util/testUtils/renderWithProviders';
import EditRowTagsDialog from '../../components/Dashboard/EditRowTagsDialog';

const tag = (code, label, is_critical = false) => ({
    id: 1,
    code,
    label,
    is_critical,
    field: '',
    note: '',
    source: 'AUTOMATED',
});

const row = (tags = []) => ({
    id: 1,
    row_index: 1,
    status: 'PARSED',
    columns: { country: 'BD', name: 'Facility 1', address: 'PO Box 1' },
    automated_check_incomplete: false,
    tags,
});

const catalog = [
    { code: 'address_po_box', label: 'PO Box address', is_critical: true },
    { code: 'pii', label: 'Personal information', is_critical: false },
];

const renderDialog = (overrides = {}) =>
    renderWithProviders(
        <EditRowTagsDialog
            row={row()}
            columns={['country', 'name', 'address']}
            catalog={catalog}
            editable
            applying={false}
            applyError={null}
            onAdd={jest.fn()}
            onRemove={jest.fn()}
            onClose={jest.fn()}
            {...overrides}
        />,
    );

const openThePicker = () =>
    fireEvent.click(
        document.querySelector('div[role="button"][aria-label="Error to add"]'),
    );

describe('EditRowTagsDialog', () => {
    it('shows nothing until a row is open', () => {
        renderDialog({ row: null });

        expect(screen.queryByText('Errors on this row')).not.toBeInTheDocument();
    });

    it('numbers the row as the uploaded file does', () => {
        // row_index 1 is the second data row, which is row 3 of the file.
        renderDialog();

        expect(screen.getByText('Row 3')).toBeInTheDocument();
    });

    it('shows what the contributor submitted', () => {
        renderDialog();

        expect(screen.getByText('Facility 1')).toBeInTheDocument();
        expect(screen.getByText('PO Box 1')).toBeInTheDocument();
    });

    it('marks a blank column rather than leaving a gap', () => {
        // An empty cell and a missing column look identical side by side,
        // and only one of them is the contributor's doing.
        renderDialog({ row: { ...row(), columns: { country: 'BD' } } });

        expect(screen.getAllByText('(blank)')).toHaveLength(2);
    });

    it('says the checks did not finish, without denying what they found', () => {
        /*
         * A row can carry errors and still be unfinished: the rules report
         * as they go and the judgment pass is what may never come back. The
         * warning used to say nothing had judged the row, which contradicted
         * the tags listed directly beneath it.
         */
        renderDialog({
            row: {
                ...row([tag('address_po_box', 'PO Box address', true)]),
                automated_check_incomplete: true,
            },
        });

        expect(
            screen.getByText(/found before they stopped, so it is real/),
        ).toBeInTheDocument();
        expect(screen.getByText('PO Box address')).toBeInTheDocument();
        expect(screen.queryByText(/nothing has judged it/)).toBeNull();
    });

    it('lists the errors on the row', () => {
        renderDialog({
            row: row([tag('address_po_box', 'PO Box address', true)]),
        });

        expect(screen.getByText('PO Box address')).toBeInTheDocument();
    });

    it('names the field an error was found in', () => {
        renderDialog({
            row: row([
                { ...tag('pii', 'Personal information'), field: 'address' },
            ]),
        });

        expect(
            screen.getByText('Personal information (address)'),
        ).toBeInTheDocument();
    });

    it('names each remove button for the error it removes', () => {
        // Three buttons reading "Remove" tell a screen reader nothing
        // about which error each one takes off the row.
        renderDialog({
            row: row([
                tag('address_po_box', 'PO Box address', true),
                tag('pii', 'Personal information'),
            ]),
        });

        expect(
            screen.getByLabelText('Remove PO Box address'),
        ).toBeInTheDocument();
        expect(
            screen.getByLabelText('Remove Personal information'),
        ).toBeInTheDocument();
    });

    it('sends the code of the error being removed', () => {
        const onRemove = jest.fn();
        renderDialog({
            row: row([tag('address_po_box', 'PO Box address', true)]),
            onRemove,
        });

        fireEvent.click(screen.getByLabelText('Remove PO Box address'));

        expect(onRemove).toHaveBeenCalledWith('address_po_box');
    });

    it('says so when the row carries no errors', () => {
        renderDialog();

        expect(screen.getByText('No errors on this row.')).toBeInTheDocument();
    });

    it('says how the errors decide which section the row is in', () => {
        renderDialog();

        expect(
            screen.getByText(/moves to the rows to approve/),
        ).toBeInTheDocument();
    });

    it('will not add an error until one is chosen', () => {
        renderDialog();

        expect(screen.getByText('Add').closest('button')).toBeDisabled();
    });

    it('sends the chosen error to be added', async () => {
        const onAdd = jest.fn();
        renderDialog({ onAdd });

        openThePicker();
        fireEvent.click(await screen.findByText('PO Box address (critical)'));
        fireEvent.click(screen.getByText('Add'));

        expect(onAdd).toHaveBeenCalledWith('address_po_box');
    });

    it('marks which errors are serious enough to hold a row', async () => {
        // Adding one moves the row to "to remove"; the moderator should
        // know that before choosing, not after the row jumps.
        renderDialog();

        openThePicker();

        expect(
            await screen.findByText('PO Box address (critical)'),
        ).toBeInTheDocument();
        expect(screen.getByText('Personal information')).toBeInTheDocument();
    });

    it('does not offer an error the row already carries', async () => {
        // The server collapses a repeat add, so offering it promises an
        // effect that cannot happen.
        renderDialog({
            row: row([tag('address_po_box', 'PO Box address', true)]),
        });

        openThePicker();

        expect(
            await screen.findByText('Personal information'),
        ).toBeInTheDocument();
        expect(
            screen.queryByText('PO Box address (critical)'),
        ).not.toBeInTheDocument();
    });

    it('holds off while a change is in flight', () => {
        renderDialog({
            row: row([tag('address_po_box', 'PO Box address', true)]),
            applying: true,
        });

        expect(
            screen.getByLabelText('Remove PO Box address'),
        ).toBeDisabled();
        expect(screen.getByText('Add').closest('button')).toBeDisabled();
    });

    it('shows a change the server refused', () => {
        renderDialog({ applyError: ['That code is not in the catalog.'] });

        expect(
            screen.getByText('That code is not in the catalog.'),
        ).toBeInTheDocument();
    });

    it('offers no change on a row that has gone out', () => {
        renderDialog({
            row: row([tag('address_po_box', 'PO Box address', true)]),
            editable: false,
        });

        expect(screen.getByText('PO Box address')).toBeInTheDocument();
        expect(
            screen.queryByLabelText('Remove PO Box address'),
        ).not.toBeInTheDocument();
        expect(screen.queryByText('Add an error')).not.toBeInTheDocument();
        expect(
            screen.getByText(/can no longer be changed/),
        ).toBeInTheDocument();
    });

    it('closes when the moderator is done', () => {
        const onClose = jest.fn();
        renderDialog({ onClose });

        fireEvent.click(screen.getByText('Done'));

        expect(onClose).toHaveBeenCalled();
    });
});
