import apiRequest from '../../util/apiRequest';
import reducer from '../../reducers/HeldRowsReducer';
import {
    fetchHeldRows,
    abandonHeldRows,
    askAboutRow,
    completeFetchHeldRows,
    completeAskAboutRow,
    openRowReviewRequest,
    editRowReviewRequest,
    closeRowReviewRequest,
    failAskAboutRow,
} from '../../actions/heldRows';
import {
    makeHeldRowsURL,
    makeRequestRowReviewURL,
    makeHeldRowsLink,
} from '../../util/util';

jest.mock('../../util/apiRequest');

const heldRow = (id, overrides = {}) => ({
    id,
    row_number: id + 2,
    name: `Facility ${id}`,
    address: 'PO Box 1',
    country_code: 'BD',
    errors: [
        {
            code: 'address_po_box',
            field: 'address',
            what_to_do: 'Give the street address rather than a PO box.',
        },
    ],
    needs_a_moderator: false,
    checks_did_not_finish: false,
    review_request: null,
    ...overrides,
});

const heldPayload = {
    list: { id: 7, name: 'Test List', status: 'APPROVED' },
    held_rows: [heldRow(1)],
};

describe('held row URLs', () => {
    it('sit under the list they belong to', () => {
        expect(makeHeldRowsURL(7)).toBe('/api/facility-lists/7/held-rows/');
        expect(makeRequestRowReviewURL(7)).toBe(
            '/api/facility-lists/7/held-rows/request-review/',
        );
        expect(makeHeldRowsLink(7)).toBe('/lists/7/held-rows');
    });
});

describe('HeldRowsReducer', () => {
    const loaded = reducer(undefined, completeFetchHeldRows(heldPayload));

    it('holds the rows the server sent', () => {
        expect(loaded.rows).toHaveLength(1);
        expect(loaded.list.name).toBe('Test List');
    });

    it('leaves the row held after asking', () => {
        /*
         * Asking is not an appeal that suspends the verdict. Only the
         * request changes - the row stays exactly where it was.
         */
        const after = reducer(
            loaded,
            completeAskAboutRow({
                itemID: 1,
                created: true,
                review_request: { id: 9, outcome: null, response: null },
            }),
        );

        expect(after.rows).toHaveLength(1);
        expect(after.rows[0].review_request.id).toBe(9);
        expect(after.asking).toBeNull();
    });

    it('starts a re-ask with an empty box', () => {
        /*
         * The server appends a second message to an open request rather
         * than replacing it, so prefilling the old text would invite the
         * contributor to send it again as a duplicate.
         */
        const open = reducer(
            { ...loaded, message: 'left over' },
            openRowReviewRequest(heldRow(1)),
        );

        expect(open.message).toBe('');
        expect(open.asking.id).toBe(1);
    });

    it('keeps the dialog open when sending fails', () => {
        const open = reducer(loaded, openRowReviewRequest(heldRow(1)));
        const edited = reducer(open, editRowReviewRequest('Because.'));
        const failed = reducer(edited, failAskAboutRow(['Nope.']));

        expect(failed.asking).not.toBeNull();
        expect(failed.message).toBe('Because.');
        expect(failed.sendError).toEqual(['Nope.']);
    });

    it('throws the draft away when cancelled', () => {
        const open = reducer(loaded, openRowReviewRequest(heldRow(1)));
        const edited = reducer(open, editRowReviewRequest('Half written'));
        const closed = reducer(edited, closeRowReviewRequest());

        expect(closed.asking).toBeNull();
        expect(closed.message).toBe('');
        expect(closed.rows).toHaveLength(1);
    });
});

describe('fetchHeldRows', () => {
    it('ignores a response for a list the contributor has left', async () => {
        // The list is a route parameter, so moving between two of them
        // re-runs the fetch without unmounting anything. Letting the slower
        // answer win would put one list's rows under the other's name, and
        // asking about one would post an id that list does not have.
        jest.clearAllMocks();
        let answerTheFirst;
        apiRequest.get
            .mockReturnValueOnce(
                new Promise(resolve => {
                    answerTheFirst = resolve;
                }),
            )
            .mockResolvedValueOnce({
                data: { ...heldPayload, list: { id: 9, name: 'Second List' } },
            });

        const dispatch = jest.fn();
        const first = fetchHeldRows('7')(dispatch);
        const second = fetchHeldRows('9')(dispatch);

        await second;
        answerTheFirst({ data: heldPayload });
        await first;

        const loaded = dispatch.mock.calls
            .map(([action]) => action)
            .filter(action => action.type === completeFetchHeldRows.getType());

        expect(loaded).toHaveLength(1);
        expect(loaded[0].payload.list.name).toBe('Second List');
    });
});

describe('leaving the held rows page', () => {
    const completions = dispatch =>
        dispatch.mock.calls
            .map(([action]) => action)
            .filter(
                action =>
                    action.type === completeFetchHeldRows.getType() ||
                    action.type === completeAskAboutRow.getType(),
            );

    it('drops a fetch that was still in flight', async () => {
        // Without this the slice is cleared on cleanup and then filled
        // again by the request that outlived the page. The loading guard
        // reads `list === null`, so the next list the contributor opens
        // renders the previous list's rows until its own fetch answers.
        jest.clearAllMocks();
        let answer;
        apiRequest.get.mockReturnValueOnce(
            new Promise(resolve => {
                answer = resolve;
            }),
        );

        const dispatch = jest.fn();
        const inFlight = fetchHeldRows('7')(dispatch);
        abandonHeldRows()(dispatch);
        answer({ data: heldPayload });
        await inFlight;

        expect(completions(dispatch)).toHaveLength(0);
    });

    it('drops an ask that was still in flight', async () => {
        // A's success would clear the draft the contributor has since
        // written in B's dialog; A's failure would put A's error over it.
        jest.clearAllMocks();
        let answer;
        apiRequest.post.mockReturnValueOnce(
            new Promise(resolve => {
                answer = resolve;
            }),
        );

        const dispatch = jest.fn();
        const inFlight = askAboutRow('7', 1, 'Please look at this')(dispatch);
        abandonHeldRows()(dispatch);
        answer({ data: { created: true, request: { id: 1 } } });
        await inFlight;

        expect(completions(dispatch)).toHaveLength(0);
    });

    it('drops a failed ask that was still in flight', async () => {
        jest.clearAllMocks();
        let refuse;
        apiRequest.post.mockReturnValueOnce(
            // eslint-disable-next-line no-promise-executor-return
            new Promise((resolve, reject) => {
                refuse = reject;
            }),
        );

        const dispatch = jest.fn();
        const inFlight = askAboutRow('7', 1, 'Please look at this')(dispatch);
        abandonHeldRows()(dispatch);
        refuse(new Error('network'));
        await inFlight;

        const failures = dispatch.mock.calls
            .map(([action]) => action)
            .filter(action => typeof action !== 'function');

        expect(
            failures.some(
                action => action.type === failAskAboutRow.getType(),
            ),
        ).toBe(false);
    });

    it('lets the next fetch through', async () => {
        jest.clearAllMocks();
        apiRequest.get.mockResolvedValueOnce({ data: heldPayload });

        const dispatch = jest.fn();
        abandonHeldRows()(dispatch);
        await fetchHeldRows('7')(dispatch);

        expect(completions(dispatch)).toHaveLength(1);
    });
});
