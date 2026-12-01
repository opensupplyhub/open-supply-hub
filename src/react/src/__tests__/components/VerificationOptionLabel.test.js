import React from 'react';
import { render, screen } from '@testing-library/react';
import VerificationOptionLabel, {
    formatVerificationOptionLabel,
} from '../../components/InitialClaimFlow/Shared/VerificationOptionLabel/VerificationOptionLabel';

describe('VerificationOptionLabel', () => {
    test('shows the tag beside the label', () => {
        render(
            <VerificationOptionLabel
                label="Company website"
                tag="Can delay review"
            />,
        );

        expect(screen.getByText('Company website')).toBeInTheDocument();
        expect(screen.getByText('Can delay review')).toBeInTheDocument();
    });
});

describe('formatVerificationOptionLabel', () => {
    const option = {
        value: 'linkedin-page',
        label: 'Your LinkedIn page showing your name, title and company',
        tag: 'Can delay review',
    };

    test('shows the tag in the open list', () => {
        render(formatVerificationOptionLabel(option, { context: 'menu' }));

        expect(screen.getByText(option.label)).toBeInTheDocument();
        expect(screen.getByText('Can delay review')).toBeInTheDocument();
    });

    test('shows the label alone for an option without a tag', () => {
        const untagged = { value: 'utility-bill', label: 'Utility bill' };

        expect(
            formatVerificationOptionLabel(untagged, { context: 'menu' }),
        ).toBe(untagged.label);
    });

    test('shows the label alone for the chosen value', () => {
        expect(formatVerificationOptionLabel(option, { context: 'value' })).toBe(
            option.label,
        );
    });
});
