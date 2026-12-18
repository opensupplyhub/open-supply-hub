import React from 'react';
import { fireEvent, screen } from '@testing-library/react';

import renderWithProviders from '../../util/testUtils/renderWithProviders';
import RemoveRowDialog, {
    reasonFromTags,
} from '../../components/Dashboard/RemoveRowDialog';

const row = {
    id: 4,
    row_index: 8,
    tags: [
        {
            code: 'address_too_few',
            label: 'Address may be incomplete',
            field: 'address',
            note: 'Only a city is given.',
        },
    ],
};

describe('RemoveRowDialog', () => {
    it('builds the reason from what is tagged on the row', () => {
        expect(reasonFromTags(row.tags)).toBe(
            'Address may be incomplete (address): Only a city is given.',
        );
    });

    it('starts with that reason and sends it on confirm', () => {
        const onConfirm = jest.fn();
        renderWithProviders(
            <RemoveRowDialog
                row={row}
                onClose={jest.fn()}
                onConfirm={onConfirm}
            />,
        );

        expect(screen.getByText('Remove row 10')).toBeVisible();
        expect(screen.getByLabelText('Reason').value).toBe(
            'Address may be incomplete (address): Only a city is given.',
        );

        fireEvent.click(screen.getByRole('button', { name: 'Remove row' }));

        expect(onConfirm).toHaveBeenCalledWith(
            'Address may be incomplete (address): Only a city is given.',
        );
    });

    it('lets the moderator reword the reason', () => {
        const onConfirm = jest.fn();
        renderWithProviders(
            <RemoveRowDialog
                row={row}
                onClose={jest.fn()}
                onConfirm={onConfirm}
            />,
        );

        fireEvent.change(screen.getByLabelText('Reason'), {
            target: { value: 'Not a production site.' },
        });
        fireEvent.click(screen.getByRole('button', { name: 'Remove row' }));

        expect(onConfirm).toHaveBeenCalledWith('Not a production site.');
    });
});
