import React from 'react';
import { render, screen } from '@testing-library/react';
// react-select brings emotion with it; these are its own dependencies, pulled
// in here only to give it a style cache under jsdom, not added to this
// project's.
/* eslint-disable import/no-extraneous-dependencies */
import { CacheProvider } from '@emotion/react';
import createCache from '@emotion/cache';
/* eslint-enable import/no-extraneous-dependencies */
import ReactSelect from 'react-select';

import { filterSelectOption } from '../../util/selectFilter';

// The matcher is covered as a pure function in utils.selectFilter.tests.js.
// What is covered here is the thing that file cannot reach: that react-select
// really does narrow its menu this way once the function is handed to it as
// `filterOption`, which is how StyledSelect passes it.
const OPTIONS = [
    { label: 'X & Y', value: 4242 },
    { label: 'Dalton and Reeve', value: 4243 },
    { label: "Brier's Outfitters", value: 4244 },
    { label: 'Trønderby Register Centre', value: 4245 },
    { label: 'Blue Sky Cashmere', value: 4246 },
    { label: 'ALMATECH MANUFACTURING CORP.', value: 4247 },
];

// setupTests.js builds its own JSDOM and copies a handful of globals across,
// but not getComputedStyle, which react-select calls unqualified. Shimmed here
// rather than in setupTests so the other suites keep the environment they have.
beforeAll(() => {
    global.getComputedStyle =
        global.getComputedStyle || window.getComputedStyle.bind(window);
});

// The query is handed over as `inputValue` with the menu held open, which is
// the state react-select is in once a user has typed. It applies filterOption
// across `options` itself and renders what survives, so what comes back is the
// list the dropdown would really show.
//
// react-select v4 styles itself through emotion, which needs a cache of its
// own under jsdom.
const renderSelect = query =>
    render(
        <CacheProvider value={createCache({ key: 'select-filter-test' })}>
            <ReactSelect
                inputId="contributor"
                options={OPTIONS}
                filterOption={filterSelectOption}
                inputValue={query}
                menuIsOpen
                onInputChange={() => {}}
                isMulti
            />
        </CacheProvider>,
    );

// Each rendered option carries an id react-select generates for it.
const optionsShownFor = query => {
    const { container } = renderSelect(query);

    return Array.from(container.querySelectorAll('[id*="-option-"]'))
        .map(node => node.textContent)
        .filter(Boolean);
};

describe('the dropdown narrows as react-select renders it', () => {
    it('offers a spaced-ampersand name for its unspaced spelling', () => {
        const shown = optionsShownFor('X&Y');

        expect(shown).toContain('X & Y');
        expect(shown[0]).toBe('X & Y');
    });

    it('offers nothing matched only inside a longer word', () => {
        const shown = optionsShownFor('S&K');

        expect(shown).not.toContain('Blue Sky Cashmere');
        expect(shown).not.toContain('ALMATECH MANUFACTURING CORP.');
    });

    it('reaches a name written with "and" from an ampersand', () => {
        expect(optionsShownFor('Dalton & Reeve')).toContain('Dalton and Reeve');
    });

    it('reaches a name whose apostrophe the user left out', () => {
        expect(optionsShownFor('briers outfitters')).toContain(
            "Brier's Outfitters",
        );
    });

    it('still reaches a name react-select folds for us', () => {
        expect(optionsShownFor('tronderby')).toContain(
            'Trønderby Register Centre',
        );
    });

    it('still reaches an option by its value', () => {
        expect(optionsShownFor('4242')).toEqual(['X & Y']);
    });

    it('tells the user when genuinely nothing matches', () => {
        expect(optionsShownFor('zzzznotacontributor')).toHaveLength(0);
        expect(screen.getByText('No options')).toBeInTheDocument();
    });
});
