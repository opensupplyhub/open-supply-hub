import { createAction } from 'redux-act';

import {
    logErrorAndDispatchFailure,
    makeGuidedModerationURL,
    makeGuidedModerationAddTagURL,
    makeGuidedModerationRemoveTagURL,
    createRemoveFacilityListItemURL,
    makeGuidedModerationEmailURL,
    makeGuidedModerationApproveURL,
    makeGuidedModerationRejectURL,
    makeRowReviewQueueURL,
    makeKeepRowWaitingURL,
    makeGuidedModerationRecheckURL,
    makeGuidedModerationDecideRowURL,
} from '../util/util';
import apiRequest from '../util/apiRequest';

export const startFetchGuidedModeration = createAction(
    'START_FETCH_GUIDED_MODERATION',
);
export const failFetchGuidedModeration = createAction(
    'FAIL_FETCH_GUIDED_MODERATION',
);
export const completeFetchGuidedModeration = createAction(
    'COMPLETE_FETCH_GUIDED_MODERATION',
);
export const clearGuidedModeration = createAction('CLEAR_GUIDED_MODERATION');

export const startApplyGuidedModerationTag = createAction(
    'START_APPLY_GUIDED_MODERATION_TAG',
);
export const failApplyGuidedModerationTag = createAction(
    'FAIL_APPLY_GUIDED_MODERATION_TAG',
);
export const completeApplyGuidedModerationTag = createAction(
    'COMPLETE_APPLY_GUIDED_MODERATION_TAG',
);

/*
 * Which list the page is on. The route parameter is the list, so moving
 * from one list to the next re-runs every fetch here without unmounting
 * anything, and whichever answers last would otherwise win: list 7's slow
 * response landing after list 9's would put 7's rows and sections under
 * 9's heading, while every button on the page still posts list 9's id.
 *
 * The page's cleanup bumps this, and it runs before the next list's
 * fetches start, so a request captures the generation it belongs to and
 * drops its own result once that generation is gone. Everything the page
 * sends is guarded, not just the list fetch: a tag completion that lands
 * late would otherwise rewrite the new list's sections from the old
 * list's rows and then start a queue fetch for a list nobody is looking
 * at.
 */
let pageGeneration = 0;

export function abandonGuidedModeration() {
    return dispatch => {
        pageGeneration += 1;
        return dispatch(clearGuidedModeration());
    };
}

export function fetchGuidedModeration(listID) {
    return dispatch => {
        const requestID = pageGeneration;
        dispatch(startFetchGuidedModeration());

        return apiRequest
            .get(makeGuidedModerationURL(listID))
            .then(({ data }) => {
                if (requestID !== pageGeneration) {
                    return null;
                }
                return dispatch(completeFetchGuidedModeration(data));
            })
            .catch(err => {
                if (requestID !== pageGeneration) {
                    return null;
                }
                return dispatch(
                    logErrorAndDispatchFailure(
                        err,
                        'An error prevented fetching this list for moderation',
                        failFetchGuidedModeration,
                    ),
                );
            });
    };
}

export const startFetchRowReviewQueue = createAction(
    'START_FETCH_ROW_REVIEW_QUEUE',
);
export const failFetchRowReviewQueue = createAction(
    'FAIL_FETCH_ROW_REVIEW_QUEUE',
);
export const completeFetchRowReviewQueue = createAction(
    'COMPLETE_FETCH_ROW_REVIEW_QUEUE',
);

export const noteRequestsClosedByRelease = createAction(
    'NOTE_REQUESTS_CLOSED_BY_RELEASE',
);

/*
 * Which queue fetch is the current one. Two can be in flight at once - the
 * one on mount and the one a release triggers - and whichever answers last
 * would otherwise win. A slow mount response landing after a release has
 * closed a request puts that request back on screen with a live "Keep
 * waiting" button, which the server then refuses: the row is no longer
 * waiting, because the moderator just released it.
 */
let latestQueueRequest = 0;

/*
 * The rows of this list whose contributor has asked for a person. Fetched
 * beside the list itself rather than as part of it: a moderator who opens a
 * list with nothing queued should not pay for the query, and the queue
 * changes under them - someone else may answer a request while they read.
 */
export function fetchRowReviewQueue(listID) {
    return dispatch => {
        latestQueueRequest += 1;
        const requestID = latestQueueRequest;
        const page = pageGeneration;
        const current = () =>
            requestID === latestQueueRequest && page === pageGeneration;
        dispatch(startFetchRowReviewQueue());

        return apiRequest
            .get(makeRowReviewQueueURL(listID))
            .then(({ data }) => {
                if (!current()) {
                    return null;
                }
                return dispatch(completeFetchRowReviewQueue(data));
            })
            .catch(err => {
                if (!current()) {
                    return null;
                }
                return dispatch(
                    logErrorAndDispatchFailure(
                        err,
                        'An error prevented fetching the review requests',
                        failFetchRowReviewQueue,
                    ),
                );
            });
    };
}

/*
 * The response carries both sections as they now stand, so the page re-renders
 * from the server's view of which rows moved rather than working it out
 * itself. The selection is cleared on success because the rows it named have
 * just moved out from under it.
 */
const applyTag = (url, listID, body, errorMessage) => dispatch => {
    const requestID = pageGeneration;
    dispatch(startApplyGuidedModerationTag());

    return apiRequest
        .post(url(listID), body)
        .then(({ data }) => {
            if (requestID !== pageGeneration) {
                return;
            }
            dispatch(completeApplyGuidedModerationTag(data));
            /*
             * Deleting the last critical tag on a held row releases it, and
             * the server closes any open request against it as part of that -
             * so the queue the moderator is looking at has just changed, in
             * answer to something they did somewhere else on the page. Left
             * alone it would go on offering "keep waiting" on a row that is
             * already on OS Hub.
             */
            if ((data.released || []).length > 0) {
                /*
                 * Recorded before the refetch, not left to it. Releasing a
                 * row is the queue's own recommended answer, so a moderator
                 * who takes it has answered somebody - and if that was the
                 * last request, the refetch returns an empty queue and the
                 * whole section would disappear without ever saying their
                 * answer landed.
                 */
                dispatch(noteRequestsClosedByRelease(data.released));
                dispatch(fetchRowReviewQueue(listID));
            }
        })
        .catch(err => {
            if (requestID !== pageGeneration) {
                return null;
            }
            return dispatch(
                logErrorAndDispatchFailure(
                    err,
                    errorMessage,
                    failApplyGuidedModerationTag,
                ),
            );
        });
};

export function addGuidedModerationTag(listID, itemIDs, code, field = '') {
    return applyTag(
        makeGuidedModerationAddTagURL,
        listID,
        { item_ids: itemIDs, code, field },
        'An error prevented adding that error tag',
    );
}

export function removeGuidedModerationTag(listID, itemIDs, code) {
    return applyTag(
        makeGuidedModerationRemoveTagURL,
        listID,
        { item_ids: itemIDs, code },
        'An error prevented removing that error tag',
    );
}

/*
 * Taking rows off a list that has already been decided.
 *
 * On an open list "remove" means tagging a row critical: nothing leaves
 * until the moderator approves, and the tag is what the contributor is
 * told. Once a list has been decided that machinery is spent - the email
 * has gone, and a new tag would move a row between two sections without
 * removing anything. So from here the page calls the list's own remove
 * endpoint, which is what the rest of the dashboard uses: a held row
 * becomes ITEM_REMOVED and any open request against it is withdrawn, and
 * a published row has its matches deactivated, which takes it back off
 * Open Supply Hub.
 *
 * One call per row, in sequence rather than at once. Every call ends by
 * settling the list's status from its rows, and two of those landing
 * together would each settle from a half-finished picture.
 */
export function removeGuidedModerationRows(listID, itemIDs) {
    return dispatch => {
        const requestID = pageGeneration;
        dispatch(startApplyGuidedModerationTag());

        /*
         * Refetched on failure as well as on success. A batch that stops
         * at its third row has still removed the first two, and leaving
         * the page showing the rows as they were before would hide that.
         */
        const refresh = () => {
            if (requestID !== pageGeneration) {
                return null;
            }
            return dispatch(fetchGuidedModeration(listID));
        };

        return itemIDs
            .reduce(
                (chain, itemID) =>
                    chain.then(() =>
                        apiRequest.post(
                            createRemoveFacilityListItemURL(listID),
                            { list_item_id: itemID },
                        ),
                    ),
                Promise.resolve(),
            )
            .then(refresh)
            .catch(err => {
                if (requestID !== pageGeneration) {
                    return null;
                }
                dispatch(
                    logErrorAndDispatchFailure(
                        err,
                        'An error prevented removing those rows',
                        failApplyGuidedModerationTag,
                    ),
                );
                return refresh();
            });
    };
}

export const startFetchGuidedModerationEmail = createAction(
    'START_FETCH_GUIDED_MODERATION_EMAIL',
);
export const failFetchGuidedModerationEmail = createAction(
    'FAIL_FETCH_GUIDED_MODERATION_EMAIL',
);
export const completeFetchGuidedModerationEmail = createAction(
    'COMPLETE_FETCH_GUIDED_MODERATION_EMAIL',
);
export const editGuidedModerationEmail = createAction(
    'EDIT_GUIDED_MODERATION_EMAIL',
);
export const closeGuidedModerationEmail = createAction(
    'CLOSE_GUIDED_MODERATION_EMAIL',
);

export const startDecideGuidedModeration = createAction(
    'START_DECIDE_GUIDED_MODERATION',
);
export const failDecideGuidedModeration = createAction(
    'FAIL_DECIDE_GUIDED_MODERATION',
);
export const completeDecideGuidedModeration = createAction(
    'COMPLETE_DECIDE_GUIDED_MODERATION',
);

/*
 * Which draft request is the current one. A moderator who asks for the
 * approval email, cancels, and asks for the rejection email has two requests
 * in flight, and the slower one must not land: the draft carries the decision
 * that is confirmed from it, so a late approval draft arriving over an open
 * rejection review would approve a list the moderator chose to reject.
 */
let latestEmailRequest = 0;

/*
 * Step 7: the moderator reads the generated email before anything happens.
 * Asking for it opens the review, and the decision is only sent from there -
 * there is no path from the Approve button straight to the decision.
 */
export function fetchGuidedModerationEmail(listID, decision) {
    return dispatch => {
        latestEmailRequest += 1;
        const requestID = latestEmailRequest;
        const page = pageGeneration;
        dispatch(startFetchGuidedModerationEmail({ decision, requestID }));

        return apiRequest
            .get(makeGuidedModerationEmailURL(listID, decision))
            .then(({ data }) => {
                if (page !== pageGeneration) {
                    return null;
                }
                return dispatch(
                    completeFetchGuidedModerationEmail({ ...data, requestID }),
                );
            })
            .catch(err => {
                if (
                    requestID !== latestEmailRequest ||
                    page !== pageGeneration
                ) {
                    return null;
                }
                return dispatch(
                    logErrorAndDispatchFailure(
                        err,
                        'An error prevented drafting the contributor email',
                        failFetchGuidedModerationEmail,
                    ),
                );
            });
    };
}

/*
 * The moderator's own wording is sent, never the generated draft: the whole
 * point of the review step is that a person read what goes out.
 */
export function decideGuidedModeration(
    listID,
    decision,
    subject,
    body,
    revision,
) {
    return dispatch => {
        const requestID = pageGeneration;
        dispatch(startDecideGuidedModeration());

        const url =
            decision === 'approve'
                ? makeGuidedModerationApproveURL(listID)
                : makeGuidedModerationRejectURL(listID);

        return apiRequest
            .post(url, { subject, body, revision })
            .then(({ data }) => {
                if (requestID !== pageGeneration) {
                    return null;
                }
                return dispatch(completeDecideGuidedModeration(data));
            })
            .catch(err => {
                if (requestID !== pageGeneration) {
                    return null;
                }
                return dispatch(
                    logErrorAndDispatchFailure(
                        err,
                        `An error prevented ${
                            decision === 'approve' ? 'approving' : 'rejecting'
                        } this list`,
                        failDecideGuidedModeration,
                    ),
                );
            });
    };
}

export const openKeepRowWaiting = createAction('OPEN_KEEP_ROW_WAITING');
export const editKeepRowWaiting = createAction('EDIT_KEEP_ROW_WAITING');
export const closeKeepRowWaiting = createAction('CLOSE_KEEP_ROW_WAITING');

export const startKeepRowWaiting = createAction('START_KEEP_ROW_WAITING');
export const failKeepRowWaiting = createAction('FAIL_KEEP_ROW_WAITING');
export const completeKeepRowWaiting = createAction('COMPLETE_KEEP_ROW_WAITING');

/*
 * Answering by leaving the row where it is. There is deliberately no action
 * for the other answer: a moderator who agrees deletes the error tag through
 * guided moderation, and the row is released as a consequence of that. A
 * second way to publish a row would be a second source of truth about
 * whether it may go out.
 */
export function keepRowWaiting(listID, itemID, requestRowID, response) {
    return dispatch => {
        const requestID = pageGeneration;
        dispatch(startKeepRowWaiting());

        return apiRequest
            .post(makeKeepRowWaitingURL(listID), {
                item_id: itemID,
                request_id: requestRowID,
                response,
            })
            .then(({ data }) => {
                if (requestID !== pageGeneration) {
                    return null;
                }
                return dispatch(completeKeepRowWaiting(data));
            })
            .catch(err => {
                if (requestID !== pageGeneration) {
                    return null;
                }
                return dispatch(
                    logErrorAndDispatchFailure(
                        err,
                        'An error prevented answering that request',
                        failKeepRowWaiting,
                    ),
                );
            });
    };
}

export const startRequestRowRecheck = createAction('START_REQUEST_ROW_RECHECK');
export const failRequestRowRecheck = createAction('FAIL_REQUEST_ROW_RECHECK');
export const completeRequestRowRecheck = createAction(
    'COMPLETE_REQUEST_ROW_RECHECK',
);

/*
 * Asking for the rows that came back without a verdict to be checked again.
 *
 * No body: which rows those are is the server's to decide under the same
 * lock the ingest takes. A page that named them would be naming a set that
 * has moved since it last loaded - a moderator tags a row, a contributor
 * fixes one - and the result would then be applied to the wrong rows.
 *
 * The reply is the recheck as it now stands, which the page shows in place
 * of the button. Pressing twice is asking once; the server returns the
 * request already waiting rather than starting a second run over the same
 * rows.
 */
export function requestRowRecheck(listID) {
    return dispatch => {
        const requestID = pageGeneration;
        dispatch(startRequestRowRecheck());

        return apiRequest
            .post(makeGuidedModerationRecheckURL(listID))
            .then(({ data }) => {
                if (requestID !== pageGeneration) {
                    return null;
                }
                return dispatch(completeRequestRowRecheck(data));
            })
            .catch(err => {
                if (requestID !== pageGeneration) {
                    return null;
                }
                return dispatch(
                    logErrorAndDispatchFailure(
                        err,
                        'An error prevented asking for these rows to be ' +
                            'checked again',
                        failRequestRowRecheck,
                    ),
                );
            });
    };
}

export const startDecideUnjudgedRow = createAction('START_DECIDE_UNJUDGED_ROW');
export const failDecideUnjudgedRow = createAction('FAIL_DECIDE_UNJUDGED_ROW');
export const completeDecideUnjudgedRow = createAction(
    'COMPLETE_DECIDE_UNJUDGED_ROW',
);

/*
 * A moderator giving the verdict the automated checks never gave.
 *
 * The only way out for a row held on an unfinished check: it carries no
 * critical tag, so there is no tag to clear, and the only other escape is
 * a recheck coming back - which, if the pipeline keeps failing, it never
 * does.
 *
 * The reply carries the redrawn sections, like a tag change does, because
 * the decided row moves between them and the page should re-render from
 * the server's view rather than guess which way it went.
 */
export function decideUnjudgedRow(listID, itemID, decision, note = '') {
    return dispatch => {
        const requestID = pageGeneration;
        dispatch(startDecideUnjudgedRow());

        return apiRequest
            .post(makeGuidedModerationDecideRowURL(listID), {
                item_id: itemID,
                decision,
                note,
            })
            .then(({ data }) => {
                if (requestID !== pageGeneration) {
                    return null;
                }
                return dispatch(completeDecideUnjudgedRow(data));
            })
            .catch(err => {
                if (requestID !== pageGeneration) {
                    return null;
                }
                return dispatch(
                    logErrorAndDispatchFailure(
                        err,
                        'An error prevented recording that decision',
                        failDecideUnjudgedRow,
                    ),
                );
            });
    };
}
