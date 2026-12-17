import {
    PUBLICATION_STATE,
    isPartiallyPublished,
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
