import { createAction } from 'redux-act';

import {
    logErrorAndDispatchFailure,
    makeAutomationReportURL,
} from '../util/util';
import apiRequest from '../util/apiRequest';

export const startFetchAutomationReport = createAction(
    'START_FETCH_AUTOMATION_REPORT',
);
export const failFetchAutomationReport = createAction(
    'FAIL_FETCH_AUTOMATION_REPORT',
);
export const completeFetchAutomationReport = createAction(
    'COMPLETE_FETCH_AUTOMATION_REPORT',
);
export const setAutomationReportWindow = createAction(
    'SET_AUTOMATION_REPORT_WINDOW',
);
export const clearAutomationReport = createAction('CLEAR_AUTOMATION_REPORT');

/*
 * The window is the only thing a reader controls, and changing it refetches.
 * Guarded by sequence like the other list-automation fetches: a reader
 * clicking 30 then 365 would otherwise see whichever query the database
 * finished first, and the slow one is the wide one - the window the label
 * says is selected would be the one most likely to lose.
 *
 * Leaving the page counts as a change of generation too, which is what
 * `abandonAutomationReport` is for. Without it a fetch still in flight
 * when the page unmounts matches on its way back and restores the report
 * the cleanup had just cleared, so returning to the dashboard shows the
 * old figures under the new window's label until its own fetch answers.
 */
let generation = 0;

export function abandonAutomationReport() {
    return dispatch => {
        generation += 1;
        return dispatch(clearAutomationReport());
    };
}

export function fetchAutomationReport(windowDays) {
    return dispatch => {
        generation += 1;
        const requestID = generation;
        dispatch(startFetchAutomationReport());

        return apiRequest
            .get(makeAutomationReportURL(windowDays))
            .then(({ data }) => {
                if (requestID !== generation) {
                    return null;
                }
                return dispatch(completeFetchAutomationReport(data));
            })
            .catch(err => {
                if (requestID !== generation) {
                    return null;
                }
                return dispatch(
                    logErrorAndDispatchFailure(
                        err,
                        'An error prevented fetching the automation report',
                        failFetchAutomationReport,
                    ),
                );
            });
    };
}
