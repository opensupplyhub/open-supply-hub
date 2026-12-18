import { createReducer } from 'redux-act';
import update from 'immutability-helper';

import {
    startFetchHeldRows,
    failFetchHeldRows,
    completeFetchHeldRows,
    clearHeldRows,
    openRowReviewRequest,
    editRowReviewRequest,
    closeRowReviewRequest,
    replaceHeldRow,
    startAskAboutRow,
    failAskAboutRow,
    completeAskAboutRow,
} from '../actions/heldRows';

const initialState = Object.freeze({
    fetching: false,
    error: null,
    list: null,
    rows: Object.freeze([]),
    // Rows a moderator took out, each with the reason they gave.
    removedRows: Object.freeze([]),
    /*
     * The row being asked about, kept whole rather than by id. The dialog
     * names the row and lists what is holding it, and reading that back out
     * of `rows` by id would break the moment the list is refetched under an
     * open dialog.
     */
    asking: null,
    message: '',
    sending: false,
    sendError: null,
});

export default createReducer(
    {
        [startFetchHeldRows]: state =>
            update(state, {
                fetching: { $set: true },
                error: { $set: null },
            }),
        [failFetchHeldRows]: (state, error) =>
            update(state, {
                fetching: { $set: false },
                error: { $set: error },
            }),
        [completeFetchHeldRows]: (state, data) =>
            update(state, {
                fetching: { $set: false },
                error: { $set: null },
                list: { $set: data.list || null },
                rows: { $set: data.held_rows || [] },
                removedRows: { $set: data.removed_rows || [] },
            }),
        [openRowReviewRequest]: (state, row) =>
            update(state, {
                asking: { $set: row },
                /*
                 * Prefilled with nothing, even when re-asking. The server
                 * appends a second message to an open request rather than
                 * replacing it, so showing the old text would invite the
                 * contributor to edit something that is already sent and
                 * then send it again as a duplicate.
                 */
                message: { $set: '' },
                sendError: { $set: null },
            }),
        [editRowReviewRequest]: (state, value) =>
            update(state, { message: { $set: value } }),
        [closeRowReviewRequest]: state =>
            update(state, {
                asking: { $set: null },
                message: { $set: '' },
                sendError: { $set: null },
            }),
        [startAskAboutRow]: state =>
            update(state, {
                sending: { $set: true },
                sendError: { $set: null },
            }),
        [failAskAboutRow]: (state, error) =>
            update(state, {
                sending: { $set: false },
                sendError: { $set: error },
            }),
        /*
         * The row stays in the list and stays held - asking is not an appeal
         * that suspends the verdict. Only its request changes, so that the
         * page can show "a moderator has been asked" in place of the button.
         */
        [completeAskAboutRow]: (state, data) =>
            update(state, {
                sending: { $set: false },
                sendError: { $set: null },
                asking: { $set: null },
                message: { $set: '' },
                rows: {
                    $set: state.rows.map(row =>
                        row.id === data.itemID
                            ? { ...row, review_request: data.review_request }
                            : row,
                    ),
                },
            }),
        /*
         * An edited row is still held: saving sends it to a moderator, it
         * does not release it. So it is swapped in place, not removed.
         */
        [replaceHeldRow]: (state, fixed) =>
            update(state, {
                rows: {
                    $set: state.rows.map(row =>
                        row.id === fixed.id ? fixed : row,
                    ),
                },
            }),
        [clearHeldRows]: () => initialState,
    },
    initialState,
);
