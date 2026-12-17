import { createReducer } from 'redux-act';
import update from 'immutability-helper';

import {
    startFetchGuidedModeration,
    failFetchGuidedModeration,
    completeFetchGuidedModeration,
    clearGuidedModeration,
    startApplyGuidedModerationTag,
    failApplyGuidedModerationTag,
    completeApplyGuidedModerationTag,
    toggleGuidedModerationRow,
    clearGuidedModerationSelection,
} from '../actions/guidedModeration';

const initialState = Object.freeze({
    fetching: false,
    error: null,
    applying: false,
    applyError: null,
    list: null,
    columns: Object.freeze([]),
    counts: Object.freeze({}),
    toRemove: Object.freeze([]),
    toApprove: Object.freeze([]),
    catalog: Object.freeze([]),
    /*
     * Selected row ids, so a moderator can tag several rows in one action.
     * Kept here rather than in the component because applying a tag clears
     * it, and the action that applies the tag is the one that knows it
     * succeeded.
     */
    selected: Object.freeze([]),
});

/*
 * Both sections arrive together, from the fetch and from every tag action
 * alike, so the page never has to work out which rows moved.
 */
const setSections = (state, data) =>
    update(state, {
        fetching: { $set: false },
        applying: { $set: false },
        error: { $set: null },
        applyError: { $set: null },
        list: { $set: data.list === undefined ? state.list : data.list },
        columns: {
            $set: data.columns === undefined ? state.columns : data.columns,
        },
        catalog: {
            $set: data.catalog === undefined ? state.catalog : data.catalog,
        },
        /*
         * Merged, not replaced: a tag action returns only the three section
         * counts, while the fetch also returns `incomplete_checks`. Replacing
         * would drop the "not fully checked" warning the moment a moderator
         * tagged anything, although those rows had not changed.
         */
        counts: { $merge: data.counts || {} },
        toRemove: { $set: data.to_remove || [] },
        toApprove: { $set: data.to_approve || [] },
    });

export default createReducer(
    {
        [startFetchGuidedModeration]: state =>
            update(state, {
                fetching: { $set: true },
                error: { $set: null },
            }),
        [failFetchGuidedModeration]: (state, error) =>
            update(state, {
                fetching: { $set: false },
                error: { $set: error },
            }),
        [completeFetchGuidedModeration]: setSections,
        [startApplyGuidedModerationTag]: state =>
            update(state, {
                applying: { $set: true },
                applyError: { $set: null },
            }),
        [failApplyGuidedModerationTag]: (state, error) =>
            update(state, {
                applying: { $set: false },
                applyError: { $set: error },
            }),
        [completeApplyGuidedModerationTag]: setSections,
        [toggleGuidedModerationRow]: (state, itemID) =>
            update(state, {
                selected: {
                    $set: state.selected.includes(itemID)
                        ? state.selected.filter(id => id !== itemID)
                        : state.selected.concat([itemID]),
                },
            }),
        [clearGuidedModerationSelection]: state =>
            update(state, { selected: { $set: [] } }),
        [clearGuidedModeration]: () => initialState,
    },
    initialState,
);
