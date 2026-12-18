import { createReducer } from 'redux-act';
import update from 'immutability-helper';

import {
    startFetchGuidedModeration,
    failFetchGuidedModeration,
    completeFetchGuidedModeration,
    startDecideUnjudgedRow,
    failDecideUnjudgedRow,
    completeDecideUnjudgedRow,
    startRequestRowRecheck,
    failRequestRowRecheck,
    completeRequestRowRecheck,
    clearGuidedModeration,
    startApplyGuidedModerationTag,
    failApplyGuidedModerationTag,
    completeApplyGuidedModerationTag,
    startFetchGuidedModerationEmail,
    failFetchGuidedModerationEmail,
    completeFetchGuidedModerationEmail,
    editGuidedModerationEmail,
    closeGuidedModerationEmail,
    startDecideGuidedModeration,
    failDecideGuidedModeration,
    completeDecideGuidedModeration,
    startFetchRowReviewQueue,
    failFetchRowReviewQueue,
    completeFetchRowReviewQueue,
    openKeepRowWaiting,
    editKeepRowWaiting,
    closeKeepRowWaiting,
    startKeepRowWaiting,
    failKeepRowWaiting,
    completeKeepRowWaiting,
    noteRequestsClosedByRelease,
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
    /*
     * The rows that already went out, on a list still releasing: a bounded
     * sample and the true count. Null while a moderator is still deciding,
     * because nothing has gone out yet and the section would be an empty
     * box.
     */
    published: null,
    catalog: Object.freeze([]),
    /*
     * The last request to run the checks again over the rows with no
     * verdict, as the server last described it, or null on a list nobody
     * has asked about. `asking` is this page's own in-flight state, kept
     * apart from the record's own `status`: one is "your click has not
     * come back", the other is "the checks have not come back".
     */
    recheck: null,
    asking: false,
    askError: null,
    /*
     * A moderator deciding one row the checks never judged. Named
     * apart from `deciding`, which is the whole-list Approve/Reject:
     * the two are different decisions about different things and the
     * dialog can be open while the list decision is in flight.
     */
    rowDeciding: false,
    rowDecideError: null,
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
        /*
         * What the draft describes, as the server computed it. Sent back
         * with the decision so a list that moved while the moderator was
         * reading is refused rather than decided with wording that no
         * longer fits it.
         */
        revision: null,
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
    /*
     * Contributors asking for a person to look at a held row.
     *
     * `answering` is the request being answered, not just its id: the dialog
     * names the row and shows what the contributor wrote, and reading that
     * out of `requests` by id would break the moment someone else answers a
     * request and the list is refetched under the open dialog.
     */
    reviewQueue: Object.freeze({
        fetching: false,
        error: null,
        requests: Object.freeze([]),
        count: 0,
        answering: null,
        response: '',
        saving: false,
        saveError: null,
        /*
         * How many requests this moderator has answered here. The queue
         * hides itself when nothing is waiting, and answering the last
         * request would otherwise make the whole section vanish - leaving
         * them with no sign their answer went anywhere.
         */
        answered: 0,
    }),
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
        /*
         * Only the fetch carries it, so a tag action does not blank out
         * what the page is saying about a recheck that is still waiting.
         */
        recheck: {
            $set: data.recheck === undefined ? state.recheck : data.recheck,
        },
        toRemove: { $set: data.to_remove || [] },
        toApprove: { $set: data.to_approve || [] },
        /*
         * Every response that carries the two sections carries this, so a
         * tag action keeps it in step: releasing a row moves it out of the
         * held rows and into these.
         */
        published: { $set: data.published || null },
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
                              revision: data.revision || null,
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
        [startFetchRowReviewQueue]: state =>
            update(state, {
                reviewQueue: {
                    fetching: { $set: true },
                    error: { $set: null },
                },
            }),
        [failFetchRowReviewQueue]: (state, error) =>
            update(state, {
                reviewQueue: {
                    fetching: { $set: false },
                    error: { $set: error },
                },
            }),
        [completeFetchRowReviewQueue]: (state, data) =>
            update(state, {
                reviewQueue: {
                    fetching: { $set: false },
                    error: { $set: null },
                    requests: { $set: data.review_requests || [] },
                    count: { $set: data.count || 0 },
                },
            }),
        [openKeepRowWaiting]: (state, reviewRequest) =>
            update(state, {
                reviewQueue: {
                    answering: { $set: reviewRequest },
                    response: { $set: '' },
                    saveError: { $set: null },
                },
            }),
        [editKeepRowWaiting]: (state, value) =>
            update(state, { reviewQueue: { response: { $set: value } } }),
        [closeKeepRowWaiting]: state =>
            update(state, {
                reviewQueue: {
                    answering: { $set: null },
                    response: { $set: '' },
                    saveError: { $set: null },
                },
            }),
        [startKeepRowWaiting]: state =>
            update(state, {
                reviewQueue: {
                    saving: { $set: true },
                    saveError: { $set: null },
                },
            }),
        [failKeepRowWaiting]: (state, error) =>
            update(state, {
                reviewQueue: {
                    saving: { $set: false },
                    saveError: { $set: error },
                },
            }),
        /*
         * The answered request leaves the queue here rather than by waiting
         * for a refetch: it is the one thing the moderator knows for certain
         * has gone, and leaving it on screen invites answering it twice.
         *
         * The count is deliberately the local one, not the server's
         * `open_requests`. The server knows about requests raised while the
         * moderator was reading, but the table does not show them yet, so
         * adopting that number prints a heading and a table that contradict
         * each other with no way to see the difference. `fetchRowReviewQueue`
         * is dispatched straight after this and brings both into line from
         * one source.
         */
        [completeKeepRowWaiting]: (state, data) => {
            const left = state.reviewQueue.requests.filter(
                request => request.item_id !== data.item_id,
            );
            return update(state, {
                reviewQueue: {
                    saving: { $set: false },
                    saveError: { $set: null },
                    answering: { $set: null },
                    response: { $set: '' },
                    requests: { $set: left },
                    count: { $set: left.length },
                    answered: { $set: state.reviewQueue.answered + 1 },
                },
            });
        },
        /*
         * A moderator who deletes the last critical tag on a held row has
         * answered its contributor - the server releases the row and closes
         * the request as part of the same action. Counted here so that
         * answering the last one this way still leaves the section saying so,
         * exactly as the "keep waiting" path does.
         */
        [noteRequestsClosedByRelease]: (state, releasedItemIDs) => {
            const released = new Set(releasedItemIDs || []);
            const left = state.reviewQueue.requests.filter(
                request => !released.has(request.item_id),
            );
            const closed = state.reviewQueue.requests.length - left.length;
            return update(state, {
                reviewQueue: {
                    requests: { $set: left },
                    count: { $set: left.length },
                    answered: { $set: state.reviewQueue.answered + closed },
                },
            });
        },
        [startRequestRowRecheck]: state =>
            update(state, {
                asking: { $set: true },
                askError: { $set: null },
            }),
        [failRequestRowRecheck]: (state, error) =>
            update(state, {
                asking: { $set: false },
                askError: { $set: error },
            }),
        /*
         * The reply is the record itself, so the button is replaced by what
         * it did without waiting for a refetch.
         */
        [completeRequestRowRecheck]: (state, data) =>
            update(state, {
                asking: { $set: false },
                askError: { $set: null },
                recheck: { $set: data },
            }),
        [startDecideUnjudgedRow]: state =>
            update(state, {
                rowDeciding: { $set: true },
                rowDecideError: { $set: null },
            }),
        [failDecideUnjudgedRow]: (state, error) =>
            update(state, {
                rowDeciding: { $set: false },
                rowDecideError: { $set: error },
            }),
        /*
         * The reply carries the redrawn sections, so the decided row moves
         * on the server's say-so rather than the page guessing which way
         * it went.
         */
        [completeDecideUnjudgedRow]: (state, data) =>
            setSections(
                update(state, {
                    rowDeciding: { $set: false },
                    rowDecideError: { $set: null },
                }),
                data,
            ),
        [clearGuidedModeration]: () => initialState,
    },
    initialState,
);
