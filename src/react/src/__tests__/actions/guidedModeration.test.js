import apiRequest from '../../util/apiRequest';
import {
    abandonGuidedModeration,
    addGuidedModerationTag,
    completeApplyGuidedModerationTag,
    completeDecideGuidedModeration,
    completeFetchGuidedModeration,
    completeFetchRowReviewQueue,
    completeKeepRowWaiting,
    decideGuidedModeration,
    fetchGuidedModeration,
    fetchRowReviewQueue,
    keepRowWaiting,
} from '../../actions/guidedModeration';

jest.mock('../../util/apiRequest');

const listPayload = {
    list: { id: 7, name: 'Test List', status: 'PENDING' },
    to_remove: [],
    to_approve: [],
    catalog: [],
};

const queuePayload = { requests: [] };

const pending = () => {
    let answer;
    const promise = new Promise(resolve => {
        answer = resolve;
    });
    return [promise, answer];
};

const typeOf = action => (action && action.type) || null;

const sawType = (dispatch, creator) =>
    dispatch.mock.calls
        .map(([action]) => action)
        .some(action => typeOf(action) === creator.getType());

/*
 * Every request this page sends is tied to the list the page was on when
 * it started. The route parameter is the list, so moving to another list
 * re-runs them all without unmounting anything; a slow answer for the list
 * just left must not land on the list now on screen.
 */
describe('leaving a guided moderation page', () => {
    beforeEach(() => {
        jest.clearAllMocks();
    });

    it('drops a list fetch that was still in flight', async () => {
        const [promise, answer] = pending();
        apiRequest.get.mockReturnValueOnce(promise);

        const dispatch = jest.fn();
        const inFlight = fetchGuidedModeration('7')(dispatch);
        abandonGuidedModeration()(dispatch);
        answer({ data: listPayload });
        await inFlight;

        expect(sawType(dispatch, completeFetchGuidedModeration)).toBe(false);
    });

    it('drops a queue fetch that was still in flight', async () => {
        const [promise, answer] = pending();
        apiRequest.get.mockReturnValueOnce(promise);

        const dispatch = jest.fn();
        const inFlight = fetchRowReviewQueue('7')(dispatch);
        abandonGuidedModeration()(dispatch);
        answer({ data: queuePayload });
        await inFlight;

        expect(sawType(dispatch, completeFetchRowReviewQueue)).toBe(false);
    });

    it('drops a tag change that was still in flight', async () => {
        // The response carries both sections as the server now has them.
        // Applying it late would rewrite the new list's sections from the
        // old list's rows, and a release in it would start a queue fetch
        // for a list nobody is looking at.
        const [promise, answer] = pending();
        apiRequest.post.mockReturnValueOnce(promise);

        const dispatch = jest.fn();
        const inFlight = addGuidedModerationTag('7', [1], 'pii')(dispatch);
        abandonGuidedModeration()(dispatch);
        answer({ data: { ...listPayload, released: [1] } });
        await inFlight;

        expect(sawType(dispatch, completeApplyGuidedModerationTag)).toBe(
            false,
        );
    });

    it('drops a decision that was still in flight', async () => {
        const [promise, answer] = pending();
        apiRequest.post.mockReturnValueOnce(promise);

        const dispatch = jest.fn();
        const inFlight = decideGuidedModeration(
            '7',
            'approve',
            'Subject',
            'Body',
        )(dispatch);
        abandonGuidedModeration()(dispatch);
        answer({ data: { list: listPayload.list, removed: [] } });
        await inFlight;

        expect(sawType(dispatch, completeDecideGuidedModeration)).toBe(false);
    });

    it('drops an answer to a review request that was still in flight', async () => {
        const [promise, answer] = pending();
        apiRequest.post.mockReturnValueOnce(promise);

        const dispatch = jest.fn();
        const inFlight = keepRowWaiting('7', 1, 'Still a PO box')(dispatch);
        abandonGuidedModeration()(dispatch);
        answer({ data: { request: { id: 1 } } });
        await inFlight;

        expect(sawType(dispatch, completeKeepRowWaiting)).toBe(false);
    });

    it('lets the next list through', async () => {
        apiRequest.get.mockResolvedValueOnce({ data: listPayload });

        const dispatch = jest.fn();
        abandonGuidedModeration()(dispatch);
        await fetchGuidedModeration('9')(dispatch);

        expect(sawType(dispatch, completeFetchGuidedModeration)).toBe(true);
    });
});
