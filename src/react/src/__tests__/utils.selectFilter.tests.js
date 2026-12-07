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

// Reading a one-letter token as "this letter is a word anywhere in the name"
// is far too loose on real data: company names are full of incidental single
// letters from "S.A.", "A.Ş.", "S.R.L." and the like. A leading run of
// one-letter tokens is therefore read as an initialism and has to be where the
// name starts.
describe('an initialism has to be where the name starts', () => {
    it('matches when the letters lead the name', () => {
        expect(filterSelectOption(SPACED, 'X&Y')).toBe(true);
    });

    it('matches when a further word follows the letters', () => {
        expect(
            filterSelectOption(
                option('X & Y Fabrics Co., Ltd'),
                'X&Y Fabrics',
            ),
        ).toBe(true);
    });

    it('does not match letters that only appear later in the name', () => {
        expect(
            filterSelectOption(option('Ridgeway Textiles S. A.'), 'S&A'),
        ).toBe(false);
    });

    it('does not match a legal-form suffix left as single letters', () => {
        expect(
            filterSelectOption(option('Pellow Trading Co. S.R.L.'), 'S&R'),
        ).toBe(false);
    });

    // The run is anchored, not the whole token list. Keying off "every token is
    // one letter" would mean adding a word loosened the match instead of
    // narrowing it.
    it('does not loosen when a word is added after the letters', () => {
        expect(
            filterSelectOption(option('Pellow Trading Co., Ltd'), 'X&Y Ltd'),
        ).toBe(false);
    });

    it('still narrows to the right name when a word is added', () => {
        expect(
            filterSelectOption(option('X & Y Fabrics Co., Ltd'), 'X&Y Ltd'),
        ).toBe(true);
    });

    it('keeps a one-letter token after a word matching a whole word only', () => {
        expect(
            filterSelectOption(option('Pellow S Trading Company'), 'trading s'),
        ).toBe(true);
        // "trading s" is not a substring here either, so this is the token
        // pass answering: "s" is not a word of the name.
        expect(
            filterSelectOption(option('Pellow Supplies Trading'), 'trading s'),
        ).toBe(false);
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
    // Both of these match today and stop matching once the word is closed up,
    // so they fail without the change rather than passing either way. An
    // example built on a leading one-letter run would not: the initialism rule
    // already rejects that before the folding is ever reached.
    it('no longer matches on a word split by an undecomposable letter', () => {
        // "Gıda" normalized to "g da", leaving "da" as a word of its own that
        // answered a query the name has nothing else to do with.
        expect(
            filterSelectOption(
                option(
                    'Gamma Giyim Ev Tekstili Gıda ve Tarım Ürünleri. San. ve Tic. A.ş.',
                ),
                'da san',
            ),
        ).toBe(false);
    });

    it('no longer matches on a word split by an apostrophe', () => {
        // "B'LAO" normalized to "b lao", and "la" is a prefix of "lao".
        expect(
            filterSelectOption(option("B'LAO SPORT COMPANY LIMITED"), 'la la'),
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
//
// Note what these do *not* cover: every query below is a plain substring of
// the name, so it is the substring pass answering, not the token pass. The
// token pass still folds with NFD, so it reads "Szkło" as the two words "szk"
// and "o" and cannot match these names out of order — "centre tronderby"
// finds nothing. Making the token pass understand these letters is OSDEV-4035.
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
