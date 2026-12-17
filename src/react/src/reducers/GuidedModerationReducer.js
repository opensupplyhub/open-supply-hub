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
    startFetchGuidedModerationEmail,
    failFetchGuidedModerationEmail,
    completeFetchGuidedModerationEmail,
    editGuidedModerationEmail,
    closeGuidedModerationEmail,
    startDecideGuidedModeration,
    failDecideGuidedModeration,
    completeDecideGuidedModeration,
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
    /*
     * The email review. `decision` says which button opened it, and is what
     * the confirm sends - so a moderator cannot read the approval email and
     * have the rejection carried out.
     *
     * `generated` is kept beside the editable `subject`/`body` so the page can
     * show what the sender wrote and offer it back after an edit.
     */
    email: Object.freeze({
        open: false,
        decision: null,
        // Which draft request this review is waiting for; null once it is
        // closed, so a draft that arrives afterwards is ignored.
        requestID: null,
        fetching: false,
        error: null,
        subject: '',
        body: '',
        generated: null,
        groups: Object.freeze([]),
        rowsNotApproved: 0,
        codesWithoutWording: Object.freeze([]),
    }),
    deciding: false,
    decideError: null,
    /*
     * Set once the decision has been carried out. The page stops offering the
     * buttons from here on: the rows have gone on and the contributor has the
     * email, so a second decision is refused by the server anyway.
     */
    decision: null,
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
        [startFetchGuidedModerationEmail]: (state, { decision, requestID }) =>
            update(state, {
                email: {
                    $merge: {
                        open: true,
                        decision,
                        requestID,
                        fetching: true,
                        error: null,
                    },
                },
                decideError: { $set: null },
            }),
        [failFetchGuidedModerationEmail]: (state, error) =>
            update(state, {
                email: { $merge: { fetching: false, error } },
            }),
        /*
         * Only the draft that is still being waited for is taken. One that
         * arrives after the review was cancelled, or after the moderator
         * asked for the other decision's draft, carries a decision that is
         * no longer the one on screen - and the decision is what the confirm
         * button sends.
         */
        [completeFetchGuidedModerationEmail]: (state, data) =>
            data.requestID !== state.email.requestID
                ? state
                : update(state, {
                      email: {
                          $merge: {
                              fetching: false,
                              error: null,
                              decision: data.decision,
                              subject: data.subject,
                              body: data.body,
                              generated: {
                                  subject: data.subject,
                                  body: data.body,
                              },
                              groups: data.groups || [],
                              rowsNotApproved: data.rows_not_approved || 0,
                              codesWithoutWording:
                                  data.codes_without_wording || [],
                          },
                      },
                  }),
        [editGuidedModerationEmail]: (state, { field, value }) =>
            update(state, { email: { [field]: { $set: value } } }),
        [closeGuidedModerationEmail]: state =>
            update(state, {
                email: { $set: initialState.email },
                decideError: { $set: null },
            }),
        [startDecideGuidedModeration]: state =>
            update(state, {
                deciding: { $set: true },
                decideError: { $set: null },
            }),
        [failDecideGuidedModeration]: (state, error) =>
            update(state, {
                deciding: { $set: false },
                decideError: { $set: error },
            }),
        /*
         * The review closes and the decision is recorded. The sections are
         * left as they were: they describe the list the moderator decided on,
         * and re-reading them from the server now would show the rows after
         * removal, as though the page had decided something else.
         */
        [completeDecideGuidedModeration]: (state, data) =>
            update(state, {
                deciding: { $set: false },
                decideError: { $set: null },
                email: { $set: initialState.email },
                decision: { $set: data },
                /*
                 * Merged, not replaced: the decision returns the list's id,
                 * name and new status, while the fetch also returned the
                 * contributor. Replacing would turn the summary line into
                 * "from an unknown contributor" the moment a decision
                 * succeeded.
                 */
                list: {
                    $set: { ...(state.list || {}), ...(data.list || {}) },
                },
            }),
        [clearGuidedModeration]: () => initialState,
    },
    initialState,
);
