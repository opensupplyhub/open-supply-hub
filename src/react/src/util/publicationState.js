/*
 * How a list's publication state reads to a person.
 *
 * The server answers "what has actually reached Open Supply Hub from this
 * list", which is a different question from `status`. For a v1 list the
 * two agree. For a v2 list they come apart: the list is APPROVED and most
 * of its rows are live while some are still held, and a reader shown only
 * the status has no way to tell a finished list from one that is half out.
 *
 * Every place that labels a list reads this one helper, so there is one
 * wording to change rather than several to find - and if the server ever
 * grows a real status column, only its own `publication_state` moves and
 * nothing here does.
 */

export const PUBLICATION_STATE = Object.freeze({
    WORKING: 'working',
    PARTIALLY_PUBLISHED: 'partially_published',
    /*
     * Decided, rows are held, and not one of them got through. Its own
     * state because "Partially published" claimed some of the list was
     * live, and on a list where every row was flagged none of it is -
     * which is what a badly prepared upload produces, not a rare case.
     */
    NOTHING_LIVE_YET: 'nothing_live_yet',
    PUBLISHED: 'published',
    WITHDRAWN: 'withdrawn',
    NOT_PUBLISHED: 'not_published',
});

const LABELS = Object.freeze({
    [PUBLICATION_STATE.WORKING]: 'Waiting for review',
    [PUBLICATION_STATE.PARTIALLY_PUBLISHED]: 'Partially published',
    [PUBLICATION_STATE.NOTHING_LIVE_YET]: 'Nothing published yet',
    [PUBLICATION_STATE.PUBLISHED]: 'Published',
    [PUBLICATION_STATE.WITHDRAWN]: 'Withdrawn',
    [PUBLICATION_STATE.NOT_PUBLISHED]: 'Not published',
});

/*
 * Only the two half-done states are explained. The others say what they
 * mean, and a tooltip on every row would be noise that trains people to
 * ignore the ones that matter.
 */
const PARTIAL_EXPLANATION =
    'Some rows of this list are on Open Supply Hub and the rest are ' +
    'waiting to be fixed before they can go out.';

const NOTHING_LIVE_EXPLANATION =
    'None of this list is on Open Supply Hub yet. Every row is waiting ' +
    'to be fixed before it can go out.';

export const isPartiallyPublished = state =>
    state === PUBLICATION_STATE.PARTIALLY_PUBLISHED;

/*
 * The two states that mean "rows are still waiting". Both want their count
 * beside the label, and both are the contributor's move rather than a
 * moderator's.
 */
export const isWaitingOnRows = state =>
    isPartiallyPublished(state) || state === PUBLICATION_STATE.NOTHING_LIVE_YET;

/*
 * `null` rather than a fallback string for a list the server said nothing
 * about - an older response, or a source with no list. A label invented
 * here would be a claim about publication that nothing checked.
 */
export const publicationStateLabel = state => LABELS[state] || null;

/*
 * The label with its count, which is the form worth showing: "Partially
 * published" alone leaves the obvious question unanswered, and the number
 * waiting is what tells a contributor whether this is nearly done or
 * barely started.
 */
/*
 * One wording for "and this many are still waiting", because two pages
 * say it about the same list: the contributor's own list table, from the
 * list's status, and their profile page, from its publication state. A
 * plural rule written twice is a plural rule that ends up differing.
 */
export const withWaitingCount = (label, waitingCount) => {
    if (!label || !waitingCount) {
        return label;
    }
    const rows = waitingCount === 1 ? 'row' : 'rows';
    return `${label} - ${waitingCount} ${rows} waiting`;
};

export const publicationStateSummary = (state, waitingCount) => {
    const label = publicationStateLabel(state);
    if (!label || !isWaitingOnRows(state)) {
        return label;
    }
    return withWaitingCount(label, waitingCount);
};

export const publicationStateExplanation = state => {
    if (isPartiallyPublished(state)) {
        return PARTIAL_EXPLANATION;
    }
    if (state === PUBLICATION_STATE.NOTHING_LIVE_YET) {
        return NOTHING_LIVE_EXPLANATION;
    }
    return null;
};
