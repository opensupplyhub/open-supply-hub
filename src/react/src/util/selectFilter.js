/**
 * Option matching for the filter dropdowns (see StyledSelect).
 *
 * react-select's default filter is a single substring test over
 * `${label} ${value}`, so punctuation and spacing in a stored name have to be
 * reproduced exactly: a contributor stored as "X & Y" is only reachable by
 * typing the spaces around the ampersand, and the unspaced spelling the brand
 * itself uses matches nothing. See OSDEV-4026.
 *
 * The matcher below keeps that substring test and adds a token pass on top, so
 * the two are a union: an option the dropdown finds today is still found, and
 * the token pass can only add options. That mirrors the guarantee made for the
 * free-text facility search in OSDEV-3790.
 */

const foldDiacritics = value =>
    value.normalize('NFD').replace(/[\u0300-\u036f]/g, '');

// Punctuation becomes a separator rather than being deleted: collapsing it
// away entirely would reduce a two-letter query like "X&Y" to "xy", which is a
// substring of unrelated names such as "Cashmere" or "ALMATECH MANUFACTURING".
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

const matchesTokens = (label, tokens) => {
    const labelWords = words(label);

    return tokens.every(token =>
        // A single character matches a whole word only. Treating it as a
        // prefix would make a two-letter query match every name with a word
        // starting in each of its letters.
        token.length === 1
            ? labelWords.includes(token)
            : labelWords.some(labelWord => labelWord.startsWith(token)),
    );
};

const matchesSubstring = (candidate, rawInput) =>
    foldDiacritics(candidate.toLowerCase()).indexOf(
        foldDiacritics(rawInput.toLowerCase().trim()),
    ) > -1;

/**
 * A react-select `filterOption`. `option` is `{ label, value, data }`.
 */
export const filterSelectOption = (option, rawInput) => {
    if (!rawInput || !rawInput.trim()) {
        return true;
    }

    const label = option.label || '';
    // `value` stays in the substring candidate so searching a contributor by
    // its id keeps working.
    if (matchesSubstring(`${label} ${option.value || ''}`, rawInput)) {
        return true;
    }

    const tokens = tokenize(rawInput);

    return tokens.length > 0 && matchesTokens(label, tokens);
};

export default filterSelectOption;
