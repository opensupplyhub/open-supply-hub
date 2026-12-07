/* eslint-env jest */
const { filterSelectOption } = require('../util/selectFilter');

// react-select calls filterOption with { label, value, data }.
const option = (label, value = 1) => ({ label, value, data: {} });

// The shape reported in OSDEV-4026: a two-letter name stored with spaces
// around the ampersand, which the brand itself writes without them.
const SPACED = option('X & Y', 4242);

describe('a spaced-ampersand name is reachable however it is typed', () => {
    ['X&Y', 'x&y', 'X & Y', 'x & y', 'X and Y', 'x and y'].forEach(query => {
        it(`matches "${query}"`, () => {
            expect(filterSelectOption(SPACED, query)).toBe(true);
        });
    });

    it('matches on the contributor id', () => {
        expect(filterSelectOption(SPACED, '4242')).toBe(true);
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
// reduce each query below to a two-letter string that really does occur inside
// the name next to it, so all of these would match.
describe('a two-letter query does not match inside words', () => {
    [
        ['S&K', 'Blue Sky Cashmere'],
        ['C&H', 'ALMATECH MANUFACTURING CORP.'],
        ['E&H', 'Cashmere House, Inc.'],
    ].forEach(([query, label]) => {
        it(`"${query}" does not match "${label}"`, () => {
            expect(filterSelectOption(option(label), query)).toBe(false);
        });
    });

    it('does not match an unrelated ampersand name', () => {
        expect(filterSelectOption(option('ABOUT YOU SE & Co. KG'), 'X&Y')).toBe(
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
        expect(filterSelectOption(SPACED, 'adidas')).toBe(false);
    });
});

describe('"and" is only dropped when something else remains', () => {
    it('keeps a contributor actually named "and" reachable', () => {
        expect(filterSelectOption(option('And Company'), 'and')).toBe(true);
    });
});

describe('punctuation inside a word is closed up, not split', () => {
    // An apostrophe separates nothing: "Brier's" is one word, and a user who
    // leaves the apostrophe out is still typing that word.
    [
        ["Brier's Outfitters", 'briers outfitters'],
        ["Marlow's Apparel Network", 'marlows apparel'],
        ["Quill's UK", 'quills uk'],
        ["Vance Int'l Enterprises Ltd", 'vance intl'],
        ['Hallam Int’l Trading Co., Ltd.', 'hallam intl trading'],
    ].forEach(([label, query]) => {
        it(`finds "${label}" from "${query}"`, () => {
            expect(filterSelectOption(option(label), query)).toBe(true);
        });
    });

    it('still finds the name when the apostrophe is typed', () => {
        expect(
            filterSelectOption(option("Brier's Outfitters"), "brier's"),
        ).toBe(true);
    });
});

// Closing punctuation up removes stray single letters that a split used to
// leave behind, and with them the matches those letters answered for.
describe('closing up punctuation does not invent matches', () => {
    it('no longer matches a two-letter query on a split-off letter', () => {
        // Before the dotless "ı" was folded, "Tarım" normalized to "tar m",
        // leaving a one-letter word "m" that answered a query for "A&M".
        expect(
            filterSelectOption(
                option('Orhan Giyim ve Tarım Ürünleri San. ve Tic. A.ş.'),
                'A&M',
            ),
        ).toBe(false);
    });

    it('keeps the spaced-ampersand spellings working', () => {
        ['X&Y', 'x&y', 'X & Y', 'X and Y'].forEach(query => {
            expect(filterSelectOption(SPACED, query)).toBe(true);
        });
    });

    it('keeps the id search working', () => {
        expect(filterSelectOption(SPACED, '4242')).toBe(true);
    });
});

// react-select folds accents with a lookup table, and that table covers
// letters whose diacritic is a stroke or a slash. NFD cannot decompose those,
// so a hand-rolled NFD copy of the substring test silently stopped finding
// names that carry one. The substring pass is react-select's own filter for
// this reason; these pin the behaviour so a future copy cannot regress it.
describe('letters that NFD cannot decompose are still matched', () => {
    [
        ['Trønderby Register Centre', 'tronderby'],
        ['Trønderby Register Centre', 'tronderby register'],
        ['Szkło-Werk', 'szklo'],
        ['Oddział Wschód Sp. z o.o.', 'oddzial'],
        ['Đại Phú Garment', 'dai phu'],
    ].forEach(([label, query]) => {
        it(`finds "${label}" from "${query}"`, () => {
            expect(filterSelectOption(option(label), query)).toBe(true);
        });
    });
});
