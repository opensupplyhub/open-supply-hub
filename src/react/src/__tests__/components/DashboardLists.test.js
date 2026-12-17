import { shouldFetchContributors } from '../../components/DashboardLists';

/*
 * The rule behind an unbounded request storm.
 *
 * A failed contributors fetch leaves `data` empty and flips `fetching`
 * back to false, and the slice is a dependency of the effect that does
 * the fetching - so without the error check the effect re-runs on the
 * failure, finds the same empty data, and fetches again. Forever, as fast
 * as the request round trips, re-rendering the page every cycle.
 *
 * It only bit when the request failed, which is why it looked
 * intermittent: a healthy API never loops, and an API that is restarting
 * or refusing loops until it recovers.
 */
const slice = ({ data = [], fetching = false, error = null } = {}) => ({
    data,
    fetching,
    error,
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
            shouldFetchContributors(slice({ data: [{ value: 1 }] })),
        ).toBe(false);
    });

    it('does not ask again after a failure', () => {
        /*
         * The whole point. `data` is still empty and `fetching` is back to
         * false, which is exactly the state that first triggered a fetch -
         * only the recorded error tells the two apart.
         */
        expect(
            shouldFetchContributors(slice({ error: ['the API is down'] })),
        ).toBe(false);
    });

    it('does not ask after a failure that returned no contributors', () => {
        expect(
            shouldFetchContributors(
                slice({ data: [], fetching: false, error: ['boom'] }),
            ),
        ).toBe(false);
    });
});
