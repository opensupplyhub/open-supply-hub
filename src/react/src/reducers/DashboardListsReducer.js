import { createReducer } from 'redux-act';
import update from 'immutability-helper';

import {
    startFetchDashboardListContributors,
    failFetchDashboardListContributors,
    completeFetchDashboardListContributors,
    setDashboardListContributor,
    startFetchDashboardFacilityLists,
    failFetchDashboardFacilityLists,
    completeFetchDashboardFacilityLists,
    resetDashboardFacilityLists,
} from '../actions/dashboardLists';

import { completeSubmitLogOut } from '../actions/auth';

const initialState = Object.freeze({
    contributor: null,
    contributors: Object.freeze({
        data: Object.freeze([]),
        fetching: false,
        error: null,
        /*
         * Whether the contributor list has been asked for at all, as
         * opposed to whether it came back with anything.
         *
         * They are not the same question, and treating them as one was an
         * unbounded request loop: an account with no contributors gets a
         * perfectly good `200 []`, which leaves `data` empty, so a guard
         * reading emptiness asks again, gets `[]` again, and never stops.
         * Emptiness is an answer, not a reason to re-ask.
         */
        fetched: false,
    }),
    facilityListsCount: null,
    facilityLists: Object.freeze({
        data: null,
        fetching: false,
        error: null,
    }),
});

export default createReducer(
    {
        [startFetchDashboardListContributors]: state =>
            update(state, {
                contributors: {
                    fetching: { $set: true },
                    error: { $set: null },
                },
            }),
        [failFetchDashboardListContributors]: (state, payload) =>
            update(state, {
                contributors: {
                    fetching: { $set: false },
                    error: { $set: payload },
                    fetched: { $set: true },
                },
            }),
        [completeFetchDashboardListContributors]: (state, payload) =>
            update(state, {
                contributors: {
                    fetching: { $set: false },
                    error: { $set: null },
                    data: { $set: payload },
                    fetched: { $set: true },
                },
            }),
        [setDashboardListContributor]: (state, payload) =>
            update(state, {
                contributor: { $set: payload },
            }),
        [startFetchDashboardFacilityLists]: state =>
            update(state, {
                facilityLists: {
                    fetching: { $set: true },
                    error: { $set: null },
                },
            }),
        [failFetchDashboardFacilityLists]: (state, payload) =>
            update(state, {
                facilityLists: {
                    fetching: { $set: false },
                    error: { $set: payload },
                },
            }),
        [completeFetchDashboardFacilityLists]: (state, payload) =>
            update(state, {
                facilityListsCount: { $set: payload.count },
                facilityLists: {
                    fetching: { $set: false },
                    error: { $set: null },
                    data: { $set: payload.results },
                },
            }),
        [resetDashboardFacilityLists]: () => initialState,
        [completeSubmitLogOut]: () => initialState,
    },
    initialState,
);
