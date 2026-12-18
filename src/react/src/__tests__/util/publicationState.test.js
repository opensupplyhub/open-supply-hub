import {
    withWaitingCount,
    PUBLICATION_STATE,
    isPartiallyPublished,
    isWaitingOnRows,
    publicationStateLabel,
    publicationStateSummary,
    publicationStateExplanation,
} from '../../util/publicationState';

/*
 * One helper behind every place a list is labelled, so there is one
 * wording to change rather than several to find - and if the server ever
 * grows a real status column, only its own `publication_state` moves.
 */
describe('publicationStateLabel', () => {
    it('labels each state the server can send', () => {
        Object.values(PUBLICATION_STATE).forEach(state => {
            expect(publicationStateLabel(state)).toEqual(expect.any(String));
        });
    });

    it('invents nothing for a state it does not know', () => {
        /*
         * An older response, or a source with no list. A label made up
         * here would be a claim about publication that nothing checked.
         */
        expect(publicationStateLabel(undefined)).toBeNull();
        expect(publicationStateLabel(null)).toBeNull();
        expect(publicationStateLabel('something_new')).toBeNull();
    });

    it('does not call a partly published list published', () => {
        expect(
            publicationStateLabel(PUBLICATION_STATE.PARTIALLY_PUBLISHED),
        ).not.toEqual(publicationStateLabel(PUBLICATION_STATE.PUBLISHED));
    });
});

describe('isPartiallyPublished', () => {
    it('is true only for the partial state', () => {
        expect(
            isPartiallyPublished(PUBLICATION_STATE.PARTIALLY_PUBLISHED),
        ).toBe(true);
        expect(isPartiallyPublished(PUBLICATION_STATE.PUBLISHED)).toBe(false);
        expect(isPartiallyPublished(PUBLICATION_STATE.WITHDRAWN)).toBe(false);
        expect(isPartiallyPublished(undefined)).toBe(false);
    });
});

describe('isWaitingOnRows', () => {
    it('covers both states where rows are still held', () => {
        expect(isWaitingOnRows(PUBLICATION_STATE.PARTIALLY_PUBLISHED)).toBe(
            true,
        );
        expect(isWaitingOnRows(PUBLICATION_STATE.NOTHING_LIVE_YET)).toBe(true);
        expect(isWaitingOnRows(PUBLICATION_STATE.PUBLISHED)).toBe(false);
        expect(isWaitingOnRows(PUBLICATION_STATE.WORKING)).toBe(false);
        expect(isWaitingOnRows(undefined)).toBe(false);
    });
});

describe('a list where nothing got through', () => {
    /*
     * The state this was added for: a badly prepared upload flags every
     * row, so the list is decided with nothing on Open Supply Hub. It read
     * as "Partially published - 3 rows waiting", which claimed some of it
     * was live when none of it was.
     */
    it('is not called partially published', () => {
        expect(
            publicationStateLabel(PUBLICATION_STATE.NOTHING_LIVE_YET),
        ).not.toEqual(
            publicationStateLabel(PUBLICATION_STATE.PARTIALLY_PUBLISHED),
        );
        expect(isPartiallyPublished(PUBLICATION_STATE.NOTHING_LIVE_YET)).toBe(
            false,
        );
    });

    it('carries its waiting count and its own explanation', () => {
        expect(
            publicationStateSummary(PUBLICATION_STATE.NOTHING_LIVE_YET, 3),
        ).toBe('Nothing published yet - 3 rows waiting');
        expect(
            publicationStateExplanation(PUBLICATION_STATE.NOTHING_LIVE_YET),
        ).toEqual(expect.any(String));
    });
});

describe('publicationStateSummary', () => {
    it('carries the waiting count, which is what tells you how far along', () => {
        expect(
            publicationStateSummary(
                PUBLICATION_STATE.PARTIALLY_PUBLISHED,
                9,
            ),
        ).toBe('Partially published - 9 rows waiting');
    });

    it('says row, not rows, for one', () => {
        expect(
            publicationStateSummary(
                PUBLICATION_STATE.PARTIALLY_PUBLISHED,
                1,
            ),
        ).toBe('Partially published - 1 row waiting');
    });

    it('omits a count it was not given', () => {
        /*
         * The summary serializer sends no status counts, so the label has
         * to stand on its own there rather than read "0 rows waiting".
         */
        expect(
            publicationStateSummary(PUBLICATION_STATE.PARTIALLY_PUBLISHED),
        ).toBe('Partially published');
        expect(
            publicationStateSummary(
                PUBLICATION_STATE.PARTIALLY_PUBLISHED,
                0,
            ),
        ).toBe('Partially published');
    });

    it('does not count rows on a state where waiting means nothing', () => {
        expect(
            publicationStateSummary(PUBLICATION_STATE.NOT_PUBLISHED, 9),
        ).toBe('Not published');
    });

    it('stays null for an unknown state', () => {
        expect(publicationStateSummary(undefined, 9)).toBeNull();
    });
});

describe('publicationStateExplanation', () => {
    it('explains only the state that needs explaining', () => {
        /*
         * A tooltip on every row would be noise that trains people to
         * ignore the one that matters.
         */
        expect(
            publicationStateExplanation(
                PUBLICATION_STATE.PARTIALLY_PUBLISHED,
            ),
        ).toEqual(expect.any(String));
        expect(
            publicationStateExplanation(PUBLICATION_STATE.PUBLISHED),
        ).toBeNull();
        expect(publicationStateExplanation(undefined)).toBeNull();
    });
});

/*
 * The contributor's own list table says this about a list's status and
 * their profile page says it about its publication state, so the plural
 * rule lives in one place.
 */
describe('the waiting count', () => {
    it('says "row" for one and "rows" for more', () => {
        expect(withWaitingCount('In progress', 1)).toBe(
            'In progress - 1 row waiting',
        );
        expect(withWaitingCount('In progress', 4)).toBe(
            'In progress - 4 rows waiting',
        );
    });

    it('leaves the label alone when nothing is waiting', () => {
        expect(withWaitingCount('In progress', 0)).toBe('In progress');
        expect(withWaitingCount('In progress', undefined)).toBe('In progress');
    });
});
