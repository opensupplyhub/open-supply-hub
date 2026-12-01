import React from 'react';
import { render, screen } from '@testing-library/react';
import VerificationOptionLabel, {
    formatVerificationOptionLabel,
    verificationAriaLiveMessages,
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

describe('verificationAriaLiveMessages', () => {
    const untagged = { value: 'utility-bill', label: 'Utility bill' };
    const tagged = {
        value: 'linkedin-address',
        label: 'Company LinkedIn page',
        tag: 'Can delay review',
    };
    const options = [untagged, tagged];
    const focus = (focused, extra = {}) =>
        verificationAriaLiveMessages.onFocus({
            context: 'menu',
            focused,
            options,
            label: focused.label,
            ...extra,
        });

    test('reads the tag out with a tagged option', () => {
        expect(focus(tagged)).toBe(
            'option Company LinkedIn page, Can delay review, focused, 2 of 2.',
        );
    });

    test('keeps the usual wording for an option without a tag', () => {
        expect(focus(untagged)).toBe('option Utility bill focused, 1 of 2.');
    });

    test('says when the option is the selected one or is disabled', () => {
        expect(focus(tagged, { isSelected: true, isDisabled: true })).toBe(
            'option Company LinkedIn page, Can delay review, selected disabled, 2 of 2.',
        );
    });

    test('never changes the label that is stored', () => {
        focus(tagged);

        expect(tagged.label).toBe('Company LinkedIn page');
    });
});
