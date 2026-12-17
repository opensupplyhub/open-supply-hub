import { createAction } from 'redux-act';

import {
    logErrorAndDispatchFailure,
    makeGuidedModerationURL,
    makeGuidedModerationAddTagURL,
    makeGuidedModerationRemoveTagURL,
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
