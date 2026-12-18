import { createAction } from 'redux-act';

import {
    logErrorAndDispatchFailure,
    makeHeldRowsURL,
    makeRequestRowReviewURL,
} from '../util/util';
import apiRequest from '../util/apiRequest';

export const startFetchHeldRows = createAction('START_FETCH_HELD_ROWS');
export const failFetchHeldRows = createAction('FAIL_FETCH_HELD_ROWS');
export const completeFetchHeldRows = createAction('COMPLETE_FETCH_HELD_ROWS');
export const clearHeldRows = createAction('CLEAR_HELD_ROWS');

export const openRowReviewRequest = createAction('OPEN_ROW_REVIEW_REQUEST');
export const editRowReviewRequest = createAction('EDIT_ROW_REVIEW_REQUEST');
export const closeRowReviewRequest = createAction('CLOSE_ROW_REVIEW_REQUEST');

// A held row came back from the server after its contributor edited it.
export const replaceHeldRow = createAction('REPLACE_HELD_ROW');

export const startAskAboutRow = createAction('START_ASK_ABOUT_ROW');
export const failAskAboutRow = createAction('FAIL_ASK_ABOUT_ROW');
export const completeAskAboutRow = createAction('COMPLETE_ASK_ABOUT_ROW');

/*
 * One page, one store slice, but the list it is for is a route parameter:
 * moving between two lists re-runs the fetch without unmounting anything,
 * and whichever answers last would otherwise win. A slow response for the
 * list just left would then render its rows under the new list's name, and
 * asking about one of them would post an item id that list does not have.
 *
 * Leaving the page counts as a change of generation too, which is what
 * `abandonHeldRows` is for. Without that, a fetch still in flight when the
 * page unmounts matches on its way back and restores the rows the cleanup
 * had just cleared -- and the loading guard reads `list === null`, so the
 * next list would render the previous one's rows until its own fetch
 * answered. Every request below captures the generation it started in and
 * drops its own result once that generation is gone, successes and
 * failures alike: a stale failure would put its error on a page that is
 * not the one that failed.
 */
let generation = 0;

export function abandonHeldRows() {
    return dispatch => {
        generation += 1;
        return dispatch(clearHeldRows());
    };
}

export function fetchHeldRows(listID) {
    return dispatch => {
        generation += 1;
        const requestID = generation;
        dispatch(startFetchHeldRows());

        return apiRequest
            .get(makeHeldRowsURL(listID))
            .then(({ data }) => {
                if (requestID !== generation) {
                    return null;
                }
                return dispatch(completeFetchHeldRows(data));
            })
            .catch(err => {
                if (requestID !== generation) {
                    return null;
                }
                return dispatch(
                    logErrorAndDispatchFailure(
                        err,
                        'An error prevented fetching the rows that are waiting',
                        failFetchHeldRows,
                    ),
                );
            });
    };
}

/*
 * Asking does not release the row, and the response says so rather than the
 * page assuming it: the server returns the request it recorded, and the row
 * stays exactly where it was. A contributor who re-asks while one is still
 * open gets `created: false` and their message appended to the existing
 * request, which is why the response carries the request back.
 */
export function askAboutRow(listID, itemID, message) {
    return dispatch => {
        const requestID = generation;
        dispatch(startAskAboutRow());

        return apiRequest
            .post(makeRequestRowReviewURL(listID), {
                item_id: itemID,
                message,
            })
            .then(({ data }) => {
                // The dialog this answers is gone: the contributor has
                // moved to another list, and may already be typing a new
                // message. Completing here would clear that draft, and
                // failing here would put this row's error over it.
                if (requestID !== generation) {
                    return null;
                }
                return dispatch(completeAskAboutRow({ ...data, itemID }));
            })
            .catch(err => {
                if (requestID !== generation) {
                    return null;
                }
                return dispatch(
                    logErrorAndDispatchFailure(
                        err,
                        'An error prevented asking about that row',
                        failAskAboutRow,
                    ),
                );
            });
    };
}
