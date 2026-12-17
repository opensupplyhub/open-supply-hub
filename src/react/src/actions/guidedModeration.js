import { createAction } from 'redux-act';

import {
    logErrorAndDispatchFailure,
    makeGuidedModerationURL,
    makeGuidedModerationAddTagURL,
    makeGuidedModerationRemoveTagURL,
    makeGuidedModerationEmailURL,
    makeGuidedModerationApproveURL,
    makeGuidedModerationRejectURL,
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

export const toggleGuidedModerationRow = createAction(
    'TOGGLE_GUIDED_MODERATION_ROW',
);
export const clearGuidedModerationSelection = createAction(
    'CLEAR_GUIDED_MODERATION_SELECTION',
);

export function fetchGuidedModeration(listID) {
    return dispatch => {
        dispatch(startFetchGuidedModeration());

        return apiRequest
            .get(makeGuidedModerationURL(listID))
            .then(({ data }) => dispatch(completeFetchGuidedModeration(data)))
            .catch(err =>
                dispatch(
                    logErrorAndDispatchFailure(
                        err,
                        'An error prevented fetching this list for moderation',
                        failFetchGuidedModeration,
                    ),
                ),
            );
    };
}

/*
 * The response carries both sections as they now stand, so the page re-renders
 * from the server's view of which rows moved rather than working it out
 * itself. The selection is cleared on success because the rows it named have
 * just moved out from under it.
 */
const applyTag = (url, listID, body, errorMessage) => dispatch => {
    dispatch(startApplyGuidedModerationTag());

    return apiRequest
        .post(url(listID), body)
        .then(({ data }) => {
            dispatch(completeApplyGuidedModerationTag(data));
            dispatch(clearGuidedModerationSelection());
        })
        .catch(err =>
            dispatch(
                logErrorAndDispatchFailure(
                    err,
                    errorMessage,
                    failApplyGuidedModerationTag,
                ),
            ),
        );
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
        dispatch(startFetchGuidedModerationEmail({ decision, requestID }));

        return apiRequest
            .get(makeGuidedModerationEmailURL(listID, decision))
            .then(({ data }) =>
                dispatch(
                    completeFetchGuidedModerationEmail({ ...data, requestID }),
                ),
            )
            .catch(err => {
                if (requestID !== latestEmailRequest) {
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
export function decideGuidedModeration(listID, decision, subject, body) {
    return dispatch => {
        dispatch(startDecideGuidedModeration());

        const url =
            decision === 'approve'
                ? makeGuidedModerationApproveURL(listID)
                : makeGuidedModerationRejectURL(listID);

        return apiRequest
            .post(url, { subject, body })
            .then(({ data }) => dispatch(completeDecideGuidedModeration(data)))
            .catch(err =>
                dispatch(
                    logErrorAndDispatchFailure(
                        err,
                        `An error prevented ${
                            decision === 'approve' ? 'approving' : 'rejecting'
                        } this list`,
                        failDecideGuidedModeration,
                    ),
                ),
            );
    };
}
