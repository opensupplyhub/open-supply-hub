/* eslint-env jest */
const { filterSelectOption } = require('../util/selectFilter');

// react-select calls filterOption with { label, value, data }.
const option = (label, value = 1) => ({ label, value, data: {} });

const HM = option('H & M', 6231);

// The contributor the union could not find (OSDEV-4026). Every spelling of
// the brand's own name has to reach it, not only the stored spacing.
describe("the H&M contributor is reachable by the brand's own spelling", () => {
    ['H&M', 'h&m', 'H & M', 'h & m', 'H and M', 'h and m'].forEach(query => {
        it(`matches "${query}"`, () => {
            expect(filterSelectOption(HM, query)).toBe(true);
        });
    });

    it('matches on the contributor id', () => {
        expect(filterSelectOption(HM, '6231')).toBe(true);
    });
});

describe('punctuation in a stored name does not have to be reproduced', () => {
    it('finds "Marks & Spencer" from "Marks and Spencer"', () => {
        expect(
            filterSelectOption(option('Marks & Spencer'), 'Marks and Spencer'),
        ).toBe(true);
    });

    it('finds "Levi Strauss & Co." from "levi strauss"', () => {
        expect(
            filterSelectOption(option('Levi Strauss & Co.'), 'levi strauss'),
        ).toBe(true);
    });

    it('finds "ALDI Einkauf SE & Co. ohG" from "aldi einkauf"', () => {
        expect(
            filterSelectOption(
                option('ALDI Einkauf SE & Co. ohG'),
                'aldi einkauf',
            ),
        ).toBe(true);
    });
});

// Collapsing punctuation away rather than turning it into a separator would
// reduce "H&M" to "hm" and match all of these.
describe('a two-letter brand query does not match inside words', () => {
    [
        'Blue Sky Cashmere',
        'ALMATECH MANUFACTURING CORP.',
        'Cashmere House, Inc.',
    ].forEach(label => {
        it(`does not match "${label}"`, () => {
            expect(filterSelectOption(option(label), 'H&M')).toBe(false);
        });
    });

    it('does not match an unrelated ampersand name', () => {
        expect(filterSelectOption(option('ABOUT YOU SE & Co. KG'), 'H&M')).toBe(
            false,
        );
    });
});

// The matcher is a union with react-select's default filter, so it can only
// add options. Anything reachable before stays reachable.
describe('existing substring behaviour is preserved', () => {
    it('still matches a raw substring that the token pass rejects', () => {
        // "hm" is a substring of "Cashmere" but is not one of its words.
        expect(filterSelectOption(option('Blue Sky Cashmere'), 'hm')).toBe(
            true,
        );
    });

    it('still matches an ordinary prefix query', () => {
        expect(filterSelectOption(option('Nike, Inc.'), 'nike')).toBe(true);
    });

    it('ignores accents, as react-select does', () => {
        expect(
            filterSelectOption(option('Compañía Textil WG'), 'compania'),
        ).toBe(true);
    });

    it('returns every option for an empty query', () => {
        expect(filterSelectOption(option('anything'), '')).toBe(true);
        expect(filterSelectOption(option('anything'), '   ')).toBe(true);
    });

    it('does not match an unrelated query', () => {
        expect(filterSelectOption(HM, 'adidas')).toBe(false);
    });
});

describe('"and" is only dropped when something else remains', () => {
    it('keeps a contributor actually named "and" reachable', () => {
        expect(filterSelectOption(option('And Company'), 'and')).toBe(true);
    });
});
