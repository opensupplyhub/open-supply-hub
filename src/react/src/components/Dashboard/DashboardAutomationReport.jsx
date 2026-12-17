import React, { useEffect, useState } from 'react';
import { withStyles } from '@material-ui/core/styles';
import { connect } from 'react-redux';
import { arrayOf, bool, func, number, object, shape, string } from 'prop-types';
import CircularProgress from '@material-ui/core/CircularProgress';
import Paper from '@material-ui/core/Paper';
import Typography from '@material-ui/core/Typography';

import AutomationReportCodeTable from './AutomationReportCodeTable';
import { makeDashboardAutomationReportStyles } from '../../util/styles';
import {
    fetchAutomationReport,
    setAutomationReportWindow,
    abandonAutomationReport,
} from '../../actions/automationReport';

/*
 * What the automated checks have been doing.
 *
 * The page the v2 spec asks for before letting checks publish data without
 * a person, and the page to read afterwards. Its job is as much to stop a
 * wrong reading as to show the numbers: every figure here is easy to divide
 * by another one and call it accuracy, and none of them support that. So
 * the caveats are laid out beside the numbers rather than folded away
 * behind a "details" control - a reader who has to click to find out what a
 * number does not mean will decide before they click.
 */
const TITLE = 'What the automated checks are doing';

const WINDOWS = Object.freeze([
    { days: 30, label: 'Last 30 days' },
    { days: 90, label: 'Last 90 days' },
    { days: 365, label: 'Last year' },
]);

const DECIDING_INTRO =
    'Of the lists uploaded in this window, how many went out without ' +
    'anyone looking at them.';

const WAITING_INTRO =
    'A contributor waiting weeks for an answer is a failure of this ' +
    'system even when every verdict in it was correct.';

const CODES_INTRO =
    'Where people disagreed with the checks, by error code. An error ' +
    'code moderators keep deleting is one that should not be holding ' +
    'rows back.';

/*
 * Nothing emails a contributor when their row is held, so the ordinary case
 * is a row waiting with no request against it and nobody aware. Saying this
 * next to a zero stops the zero being read as "nobody is stuck".
 */
const NOBODY_IS_TOLD =
    'Nothing tells a contributor their rows are being held, so a row can ' +
    'wait without anyone asking about it. A low number of requests is ' +
    'not evidence that few people are stuck.';

const STRANDED =
    'Held rows on lists that were rejected or withdrawn. Nothing releases ' +
    'these - keeping them off Open Supply Hub is what the rejection was ' +
    'for - so they are not a queue anyone can work through. They are ' +
    'counted apart so they do not inflate the backlog above.';

/*
 * The server sends an ISO timestamp. Shown as the reader's local time,
 * falling back to the raw string rather than to nothing: a stale-data
 * warning that cannot say how stale is worse than an ugly one.
 */
export const readableTime = stamp => {
    const parsed = new Date(stamp);
    return Number.isNaN(parsed.getTime())
        ? String(stamp)
        : parsed.toLocaleString();
};

/*
 * `null` means the question has no answer yet rather than an answer of
 * zero - no row is held, so no row has been held longest. Printing 0 would
 * say something false about the quietest case there is.
 */
export const dayCount = days => {
    if (days === null || days === undefined) {
        return 'nothing waiting';
    }
    if (days === 0) {
        return 'today';
    }
    return `${days} day${days === 1 ? '' : 's'}`;
};

/*
 * The caveats are written once, for this page and for the command line, and
 * mark field names with backticks. Those are markup for the terminal, not
 * punctuation the server means a reader to see - printed verbatim on a web
 * page they read as a rendering fault, in the one section that most needs
 * to be taken at face value. Only the backticks go; the wording is the
 * server's and is left alone, so a caveat added there still reaches here
 * unedited.
 */
export const withoutBackticks = text => String(text).replace(/`/g, '');

const StatBase = ({ classes, value, label }) => (
    <div className={classes.stat}>
        <div className={classes.statValue}>{value}</div>
        <div className={classes.statLabel}>{label}</div>
    </div>
);

StatBase.propTypes = {
    classes: object.isRequired,
    value: string.isRequired,
    label: string.isRequired,
};

export const Stat = withStyles(makeDashboardAutomationReportStyles)(StatBase);

const DashboardAutomationReport = ({
    classes,
    fetching,
    error,
    windowDays,
    report,
    fetchReport,
    chooseWindow,
    clearReport,
}) => {
    const [showEveryCode, setShowEveryCode] = useState(false);

    useEffect(() => {
        fetchReport(windowDays);
    }, [windowDays, fetchReport]);

    /*
     * Cleared on unmount only. Hanging this off the fetch effect instead
     * would reset the slice every time the window changed - and the window
     * lives in that slice, so it would snap back to the default and fetch
     * again, which is a loop rather than a stale read.
     */
    useEffect(() => clearReport, [clearReport]);

    const heading = (
        <Typography variant="headline" className={classes.title}>
            {TITLE}
        </Typography>
    );

    if (fetching && report === null) {
        return (
            <div>
                {heading}
                <CircularProgress />
            </div>
        );
    }

    if (error && report === null) {
        return (
            <div>
                {heading}
                <Typography className={classes.error}>
                    {Array.isArray(error) ? error.join(' ') : String(error)}
                </Typography>
            </div>
        );
    }

    if (report === null) {
        return <div>{heading}</div>;
    }

    const { decisions, waiting, codes, caveats } = report;

    /*
     * The window the figures below actually describe. Choosing a new one
     * highlights its button straight away, while the old report stays on
     * screen until the new one lands - so for the length of the fetch the
     * label and the numbers are about different periods. Nothing else on
     * the page would give that away, and the whole point of this page is
     * not to be misread, so it is said rather than left to be noticed.
     */
    const shownWindow = report.window_days;
    const windowIsStale =
        shownWindow !== undefined && shownWindow !== windowDays;

    return (
        <div>
            {heading}

            <div className={classes.windows}>
                {WINDOWS.map(({ days, label }) => (
                    <button
                        key={days}
                        type="button"
                        aria-pressed={days === windowDays}
                        className={
                            days === windowDays
                                ? classes.windowChosen
                                : classes.window
                        }
                        onClick={() => chooseWindow(days)}
                    >
                        {label}
                    </button>
                ))}
            </div>

            {/*
             * A failed refresh leaves the previous report on screen, so the
             * page has to say which it is showing. Numbers that are merely
             * old are more use than none, but only if nobody mistakes them
             * for current ones.
             *
             * The window has to be named in the failure case too, not only
             * while loading. Selecting "Last year" and having that request
             * fail leaves 30-day figures under a highlighted "Last year"
             * button, and an error notice that talks only about age says
             * nothing about the period - which is the more misleading of
             * the two.
             */}
            {error && (
                <Typography className={classes.stale}>
                    {`This could not be refreshed, so these are the figures from the last reading, taken ${readableTime(
                        report.generated_at,
                    )}.`}
                    {windowIsStale
                        ? ` They are the last ${shownWindow} days, not the window selected above.`
                        : ''}
                </Typography>
            )}

            {windowIsStale && !error && (
                <Typography className={classes.stale}>
                    {`Still loading. Everything below is the last ${shownWindow} days, not the window selected above.`}
                </Typography>
            )}

            <Paper className={classes.section}>
                <Typography variant="title" className={classes.heading}>
                    Decided without a person
                </Typography>
                <Typography variant="body1" className={classes.intro}>
                    {DECIDING_INTRO}
                </Typography>
                <div className={classes.stats}>
                    <Stat
                        value={String(decisions.approved_automatically)}
                        label="approved automatically"
                    />
                    <Stat
                        value={String(decisions.approved_by_a_moderator)}
                        label="approved by a moderator"
                    />
                    <Stat
                        value={String(decisions.rejected_by_a_moderator)}
                        label="rejected by a moderator"
                    />
                    <Stat
                        value={String(decisions.still_undecided)}
                        label="still undecided"
                    />
                    <Stat
                        value={String(decisions.lists_uploaded)}
                        label="lists uploaded"
                    />
                </div>
                {/*
                 * Approved, but by neither the automation nor a moderator
                 * the system recorded: set in the admin, or by a fixture.
                 * Shown only when it happened, because naming it on every
                 * report would read as a category of work rather than as
                 * the anomaly it is.
                 */}
                {decisions.approved_by_neither > 0 && (
                    <Typography variant="body1" className={classes.note}>
                        {`${decisions.approved_by_neither} list(s) were approved by neither the automation nor a moderator this system recorded - set directly in the admin, or by a fixture. They are counted here but belong to neither column above.`}
                    </Typography>
                )}
            </Paper>

            <Paper className={classes.section}>
                <Typography variant="title" className={classes.heading}>
                    Who is waiting
                </Typography>
                <Typography variant="body1" className={classes.intro}>
                    {WAITING_INTRO}
                </Typography>
                <div className={classes.stats}>
                    <Stat value={String(waiting.rows_held)} label="rows held" />
                    <Stat
                        value={String(waiting.lists_with_rows_held)}
                        label="lists holding them"
                    />
                    <Stat
                        value={dayCount(waiting.longest_hold_days)}
                        label="longest hold"
                    />
                    <Stat
                        value={String(waiting.requests_waiting)}
                        label="requests unanswered"
                    />
                    <Stat
                        value={dayCount(waiting.longest_request_wait_days)}
                        label="longest unanswered"
                    />
                </div>
                <Typography variant="body1" className={classes.note}>
                    {NOBODY_IS_TOLD}
                </Typography>
                {waiting.rows_held_on_closed_lists > 0 && (
                    <Typography variant="body1" className={classes.note}>
                        {`${waiting.rows_held_on_closed_lists} row(s) on ${waiting.lists_closed_holding_rows} closed list(s). ${STRANDED}`}
                    </Typography>
                )}
            </Paper>

            <Paper className={classes.section}>
                <Typography variant="title" className={classes.heading}>
                    Where people disagreed
                </Typography>
                <Typography variant="body1" className={classes.intro}>
                    {CODES_INTRO}
                </Typography>
                <AutomationReportCodeTable
                    codes={codes}
                    showEveryCode={showEveryCode}
                    onToggleEveryCode={() => setShowEveryCode(!showEveryCode)}
                />
            </Paper>

            <Paper className={classes.section}>
                <Typography variant="title" className={classes.heading}>
                    What this cannot tell you
                </Typography>
                {/*
                 * Served with the numbers rather than written here, so that
                 * a limit added to the report reaches this page without
                 * anyone remembering to copy it across.
                 */}
                {caveats.map(caveat => (
                    <Typography
                        key={caveat}
                        variant="body1"
                        className={classes.caveat}
                    >
                        {withoutBackticks(caveat)}
                    </Typography>
                ))}
            </Paper>
        </div>
    );
};

DashboardAutomationReport.defaultProps = {
    error: null,
    report: null,
};

DashboardAutomationReport.propTypes = {
    classes: object.isRequired,
    fetching: bool.isRequired,
    error: arrayOf(string),
    windowDays: number.isRequired,
    report: shape({
        generated_at: string,
        decisions: shape({ lists_uploaded: number }),
        waiting: shape({ rows_held: number }),
        codes: arrayOf(shape({ code: string })),
        caveats: arrayOf(string),
    }),
    fetchReport: func.isRequired,
    chooseWindow: func.isRequired,
    clearReport: func.isRequired,
};

function mapStateToProps({
    automationReport: { fetching, error, windowDays, report },
}) {
    return { fetching, error, windowDays, report };
}

function mapDispatchToProps(dispatch) {
    return {
        fetchReport: windowDays => dispatch(fetchAutomationReport(windowDays)),
        chooseWindow: windowDays =>
            dispatch(setAutomationReportWindow(windowDays)),
        clearReport: () => dispatch(abandonAutomationReport()),
    };
}

export default connect(
    mapStateToProps,
    mapDispatchToProps,
)(withStyles(makeDashboardAutomationReportStyles)(DashboardAutomationReport));
