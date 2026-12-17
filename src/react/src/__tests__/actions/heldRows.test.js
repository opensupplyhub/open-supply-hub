import apiRequest from '../../util/apiRequest';
import reducer from '../../reducers/HeldRowsReducer';
import {
    fetchHeldRows,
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
