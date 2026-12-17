import { shouldFetchContributors } from '../../components/DashboardLists';

/*
 * The rule behind an unbounded request storm.
 *
 * The rule has to read whether the contributors were *asked for*, never
 * whether they came back with anything. Those are different questions,
 * and conflating them is an unbounded request loop in two ways.
 *
 * An account with no contributors gets a perfectly good `200 []`, which
 * leaves `data` empty - so a guard reading emptiness asks again, gets
 * `[]` again, and never stops. A failed fetch leaves `data` empty too,
 * and flips `fetching` back to false. The slice is a dependency of the
 * effect that does the fetching, so either way the effect re-runs on the
 * answer, finds the state that first triggered it, and fetches again.
 */
const slice = ({
    data = [],
    fetching = false,
    error = null,
    fetched = false,
} = {}) => ({
    data,
    fetching,
    error,
    fetched,
});

describe('shouldFetchContributors', () => {
    it('asks when nothing has been fetched yet', () => {
        expect(shouldFetchContributors(slice())).toBe(true);
    });

    it('does not ask while a fetch is in flight', () => {
        expect(shouldFetchContributors(slice({ fetching: true }))).toBe(
            false,
        );
    });

    it('does not ask again once contributors are loaded', () => {
        expect(
            shouldFetchContributors(
                slice({ data: [{ value: 1 }], fetched: true }),
            ),
        ).toBe(false);
    });

    it('does not ask again when the account has no contributors', () => {
        /*
         * The loop that was actually biting. An account with none gets a
         * perfectly good `200 []`: `data` stays empty, nothing errored,
         * and a guard reading emptiness asks again - thousands of times,
         * re-rendering the page on each. Emptiness is an answer.
         */
        expect(
            shouldFetchContributors(slice({ data: [], fetched: true })),
        ).toBe(false);
    });

    it('does not ask again after a failure', () => {
        /*
         * The whole point. `data` is still empty and `fetching` is back to
         * false, which is exactly the state that first triggered a fetch -
         * only the recorded error tells the two apart.
         */
        expect(
            shouldFetchContributors(
                slice({ error: ['the API is down'], fetched: true }),
            ),
        ).toBe(false);
    });

    it('does not ask after a failure that returned no contributors', () => {
        expect(
            shouldFetchContributors(
                slice({
                    data: [],
                    fetching: false,
                    error: ['boom'],
                    fetched: true,
                }),
            ),
        ).toBe(false);
    });
});
