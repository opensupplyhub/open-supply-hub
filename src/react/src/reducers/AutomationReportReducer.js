import { createReducer } from 'redux-act';
import update from 'immutability-helper';

import {
    startFetchAutomationReport,
    failFetchAutomationReport,
    completeFetchAutomationReport,
    setAutomationReportWindow,
    clearAutomationReport,
} from '../actions/automationReport';

export const DEFAULT_WINDOW_DAYS = 30;

const initialState = Object.freeze({
    fetching: false,
    error: null,
    windowDays: DEFAULT_WINDOW_DAYS,
    report: null,
});

export default createReducer(
    {
        [setAutomationReportWindow]: (state, windowDays) =>
            update(state, { windowDays: { $set: windowDays } }),
        [startFetchAutomationReport]: state =>
            update(state, {
                fetching: { $set: true },
                error: { $set: null },
            }),
        /*
         * The report is left in place on failure. It is stamped with the
         * window and the time it was generated, so a stale one is readable
         * as stale; blanking the page would replace numbers that are merely
         * old with no numbers at all, which is worse for the one question
         * this page exists to answer.
         */
        [failFetchAutomationReport]: (state, error) =>
            update(state, {
                fetching: { $set: false },
                error: { $set: error },
            }),
        [completeFetchAutomationReport]: (state, report) =>
            update(state, {
                fetching: { $set: false },
                error: { $set: null },
                report: { $set: report },
            }),
        [clearAutomationReport]: () => initialState,
    },
    initialState,
);
