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

export const startAskAboutRow = createAction('START_ASK_ABOUT_ROW');
export const failAskAboutRow = createAction('FAIL_ASK_ABOUT_ROW');
export const completeAskAboutRow = createAction('COMPLETE_ASK_ABOUT_ROW');

/*
 * One page, one store slice, but the list it is for is a route parameter:
 * moving between two lists re-runs the fetch without unmounting anything,
 * and whichever answers last would otherwise win. A slow response for the
 * list just left would then render its rows under the new list's name, and
 * asking about one of them would post an item id that list does not have.
 */
let latestHeldRowsRequest = 0;

export function fetchHeldRows(listID) {
    return dispatch => {
        latestHeldRowsRequest += 1;
        const requestID = latestHeldRowsRequest;
        dispatch(startFetchHeldRows());

        return apiRequest
            .get(makeHeldRowsURL(listID))
            .then(({ data }) => {
                if (requestID !== latestHeldRowsRequest) {
                    return null;
                }
                return dispatch(completeFetchHeldRows(data));
            })
            .catch(err => {
                if (requestID !== latestHeldRowsRequest) {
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
        dispatch(startAskAboutRow());

        return apiRequest
            .post(makeRequestRowReviewURL(listID), {
                item_id: itemID,
                message,
            })
            .then(({ data }) =>
                dispatch(completeAskAboutRow({ ...data, itemID })),
            )
            .catch(err =>
                dispatch(
                    logErrorAndDispatchFailure(
                        err,
                        'An error prevented asking about that row',
                        failAskAboutRow,
                    ),
                ),
            );
    };
}
