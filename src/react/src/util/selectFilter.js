/**
 * Option matching for the filter dropdowns (see StyledSelect).
 *
 * react-select's default filter is a single substring test over
 * `${label} ${value}`, so punctuation and spacing in a stored name have to be
 * reproduced exactly: a contributor stored as "X & Y" is only reachable by
 * typing the spaces around the ampersand, and the unspaced spelling the brand
 * itself uses matches nothing. See OSDEV-4026.
 *
 * The matcher below calls that filter and adds a token pass on top, so the two
 * are a union: an option the dropdown finds today is still found, and the token
 * pass can only add options. That mirrors the guarantee made for the free-text
 * facility search in OSDEV-3790.
 *
 * The substring half is react-select's own `createFilter()` rather than a
 * reimplementation of it, because reimplementing it broke that guarantee once
 * already. react-select folds accents with a lookup table, not with NFD, and
 * that table covers letters whose diacritic is a stroke or a slash \u2014 "\u00f8", "\u0142",
 * "\u0111". NFD cannot decompose those: each is a single indivisible code point
 * rather than a base letter with a mark added. An NFD-based copy left them
 * intact, `normalize()` below then treated them as punctuation and split the
 * word around them, and names carrying one stopped being reachable by their
 * plain ASCII spelling even though the dropdown finds them today. Calling the
 * real filter makes the guarantee structural rather than something to
 * re-verify by hand.
 *
 * Reading a one-letter token as "this letter is a word somewhere in the name"
 * turns out to be far too loose on real data, because company names are full
 * of incidental single letters: "S.A.", "A.Ş.", "S.R.L.", "sp. z o.o." all
 * leave one behind. Across every two-letter query of the form "X&Y", that
 * reading returned 2,772 options where the dropdown returns 75 today, with
 * "S&S" alone answering 331.
 *
 * So a leading run of one-letter tokens is treated as an initialism and has to
 * be where the name *starts*, in the order typed. That is a rough rule rather
 * than a principled one — it assumes the initialism leads the name, so a
 * contributor stored as "The X & Y Group" would not be found by "X&Y" — but it
 * cuts those 2,772 options to 161 without costing anything measurable: a real
 * initialism sitting mid-name is almost always stored unspaced, and
 * react-select's own substring pass answers it. Anchoring on the leading run
 * rather than on "every token is one letter" matters, or adding a word would
 * loosen the match instead of narrowing it: "S&S Ltd" would go back to
 * answering with 20 unrelated names.
 *
 * Punctuation plays two roles in a name and is handled two ways. Between words
 * it is a separator the user should not have to reproduce, which is the
 * "X & Y" case above. Inside a word it is part of the word: an apostrophe
 * separates nothing, so a name like "Brier's" has to stay a single word or the
 * "briers" a user types reaches nothing. Only the second kind is removed
 * before splitting; everything else separates.
 *
 * What this deliberately does not do is expand an abbreviation. A two-letter
 * query does not find the spelled-out name it stands for, because the fix is
 * about how a stored name is spelled, not about knowing which short forms
 * refer to it. That needs a list of alternate names per contributor.
 */

import { createFilter } from 'react-select';

// Letters the token pass cannot reach through NFD, because the diacritic is a
// stroke, a slash or a bar rather than a separate mark, plus the Turkish
// dotless "\u0131", which is its own letter rather than an "i" with something
// added. Without these the token pass would treat the letter as punctuation
// and split the word around it, leaving it blind to names the substring pass
// can still find. It only has to be good enough to add matches, since the
// substring pass is react-select's own filter.
const INDIVISIBLE_LETTERS = {
    ı: 'i',
    İ: 'i',
    ø: 'o',
    ł: 'l',
    đ: 'd',
    ħ: 'h',
    ŧ: 't',
    ƀ: 'b',
    ß: 'ss',
    æ: 'ae',
    œ: 'oe',
    ð: 'd',
    þ: 'th',
};

const INDIVISIBLE_PATTERN = new RegExp(
    `[${Object.keys(INDIVISIBLE_LETTERS).join('')}]`,
    'g',
);

const foldDiacritics = value =>
    value
        .replace(INDIVISIBLE_PATTERN, letter => INDIVISIBLE_LETTERS[letter])
        // An apostrophe sits inside a word rather than between two words, so
        // it is removed instead of separating: a name like "Brier's" has to
        // stay one word, or the "briers" a user types reaches nothing. The
        // typographic form is covered too, which is how most names store it.
        .replace(/['\u2018\u2019\u02bc]/g, '')
        .normalize('NFD')
        .replace(/[\u0300-\u036f]/g, '');

// Every other punctuation mark becomes a separator rather than being deleted:
// collapsing it away entirely would reduce a two-letter query like "X&Y" to
// "xy", which is a substring of unrelated names such as "Cashmere" or
// "ALMATECH MANUFACTURING".
const normalize = value =>
    foldDiacritics(String(value || '').toLowerCase())
        .replace(/[^a-z0-9]+/g, ' ')
        .trim();

const words = value => normalize(value).split(' ').filter(Boolean);

const tokenize = rawInput => {
    const tokens = words(rawInput);

    // "X and Y" is how an ampersand gets typed out. Dropping the word is only
    // safe when something else is left to match on, so a contributor actually
    // named "And" something stays reachable.
    if (tokens.length >= 3) {
        const withoutAnd = tokens.filter(token => token !== 'and');
        if (withoutAnd.length) {
            return withoutAnd;
        }
    }

    return tokens;
};

// How many tokens at the front of the query are a single character. Those are
// the ones read as an initialism.
const leadingInitials = tokens => {
    let count = 0;

    while (count < tokens.length && tokens[count].length === 1) {
        count += 1;
    }

    return count;
};

const matchesTokens = (label, tokens) => {
    const labelWords = words(label);
    const initials = leadingInitials(tokens);

    // An initialism has to be where the name starts, in the order it was
    // typed. Letting its letters match a single-letter word anywhere in the
    // name is what makes a query like "S&S" answer with every company whose
    // name happens to end in "S.A." — see the note at the top of the file.
    const anchored = tokens
        .slice(0, initials)
        .every((token, index) => labelWords[index] === token);

    if (!anchored) {
        return false;
    }

    return tokens.slice(initials).every(token =>
        // A single character still matches a whole word only. Treating it as a
        // prefix would make a two-letter query match every name with a word
        // starting in each of its letters.
        token.length === 1
            ? labelWords.includes(token)
            : labelWords.some(labelWord => labelWord.startsWith(token)),
    );
};

// react-select's default filter, with its own defaults: a substring test over
// `${label} ${value}`, trimmed, case-insensitive and accent-folded. Searching a
// contributor by its id keeps working because `value` is part of what it
// stringifies.
const matchesSubstring = createFilter();

// react-select runs the filter over every option on each keystroke, so the
// query would otherwise be re-tokenized once per option. Only the most recent
// one is worth holding on to.
let lastRawInput;
let lastTokens;

const tokensFor = rawInput => {
    if (rawInput !== lastRawInput) {
        lastRawInput = rawInput;
        lastTokens = tokenize(rawInput);
    }

    return lastTokens;
};

/**
 * A react-select `filterOption`. `option` is `{ label, value, data }`.
 */
export const filterSelectOption = (option, rawInput) => {
    if (!rawInput || !rawInput.trim()) {
        return true;
    }

    if (matchesSubstring(option, rawInput)) {
        return true;
    }

    const tokens = tokensFor(rawInput);

    return tokens.length > 0 && matchesTokens(option.label || '', tokens);
};

export default filterSelectOption;
