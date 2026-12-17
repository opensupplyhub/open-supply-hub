import React from 'react';
import { fireEvent, screen } from '@testing-library/react';

import renderWithProviders from '../../util/testUtils/renderWithProviders';
import DashboardAutomationReport, {
    dayCount,
    readableTime,
    withoutBackticks,
} from '../../components/Dashboard/DashboardAutomationReport';
import AutomationReportCodeTable, {
    touchedByAHuman,
    describeCode,
} from '../../components/Dashboard/AutomationReportCodeTable';
import apiRequest from '../../util/apiRequest';

jest.mock('../../util/apiRequest');

const codeRow = (code, overrides = {}) => ({
    code,
    label: code.replace(/_/g, ' '),
    is_critical: true,
    is_active: true,
    applied_now: 0,
    moderator_deleted: 0,
    moderator_added: 0,
    challenged: 0,
    challenge_upheld: 0,
    challenge_refused: 0,
    ...overrides,
});

const report = (overrides = {}) => ({
    generated_at: '2026-12-17T10:00:00Z',
    window_days: 30,
    decisions: {
        lists_uploaded: 10,
        approved_automatically: 3,
        approved_by_a_moderator: 4,
        approved_by_neither: 0,
        rejected_by_a_moderator: 1,
        still_undecided: 2,
    },
    waiting: {
        rows_held: 14,
        lists_with_rows_held: 3,
        longest_hold_days: 9,
        requests_waiting: 1,
        longest_request_wait_days: 2,
        rows_held_on_closed_lists: 0,
        lists_closed_holding_rows: 0,
    },
    codes: [codeRow('address_po_box', { applied_now: 5 })],
    caveats: ['There is no denominator for an accuracy rate.'],
    ...overrides,
});

const renderPage = (preloadedState = {}) =>
    renderWithProviders(<DashboardAutomationReport />, { preloadedState });

const findText = matcher => screen.findByText(matcher);

describe('dayCount', () => {
    it('says nothing is waiting rather than zero days', () => {
        /*
         * No row held means no row has been held longest. Printing "0 days"
         * would answer a question nobody is in a position to ask, and reads
         * as a very fresh backlog rather than as none.
         */
        expect(dayCount(null)).toBe('nothing waiting');
        expect(dayCount(undefined)).toBe('nothing waiting');
    });

    it('counts a hold that started today as today', () => {
        expect(dayCount(0)).toBe('today');
        expect(dayCount(1)).toBe('1 day');
        expect(dayCount(9)).toBe('9 days');
    });
});

describe('readableTime', () => {
    it('falls back to the raw stamp rather than to nothing', () => {
        // The stale warning is only useful if it can say how stale.
        expect(readableTime('not a date')).toBe('not a date');
        expect(readableTime('2026-12-17T10:00:00Z')).not.toBe('Invalid Date');
    });
});

describe('withoutBackticks', () => {
    it('drops terminal markup from words meant for a reader', () => {
        // The caveats are written once, for this page and the command
        // line. The wording is the server's and must survive; only the
        // backticks, which are markup for a terminal, are dropped.
        expect(withoutBackticks('`rows_held` counts live rows.')).toBe(
            'rows_held counts live rows.',
        );
    });
});

describe('code rows', () => {
    it('knows which codes somebody acted on', () => {
        expect(touchedByAHuman(codeRow('a'))).toBe(false);
        expect(touchedByAHuman(codeRow('a', { moderator_deleted: 1 }))).toBe(
            true,
        );
        expect(touchedByAHuman(codeRow('a', { challenged: 1 }))).toBe(true);
    });

    it('says what a code does in one word', () => {
        expect(describeCode(codeRow('a'))).toBe('holds the row');
        expect(describeCode(codeRow('a', { is_critical: false }))).toBe(
            'suggestion',
        );
        expect(describeCode(codeRow('a', { is_active: false }))).toBe(
            'retired',
        );
    });
});

describe('AutomationReportCodeTable', () => {
    const codes = [
        codeRow('address_po_box', { moderator_deleted: 4, challenged: 2 }),
        codeRow('name_too_short'),
        codeRow('country_missing'),
    ];

    const renderTable = (props = {}) =>
        renderWithProviders(
            <AutomationReportCodeTable
                codes={codes}
                showEveryCode={false}
                onToggleEveryCode={jest.fn()}
                {...props}
            />,
        );

    it('shows only the codes somebody acted on', () => {
        renderTable();

        expect(screen.getByText('address po box')).toBeVisible();
        expect(screen.queryByText('name too short')).toBeNull();
    });

    it('offers the rest, counted', () => {
        renderTable();

        expect(screen.getByText(/Show all 3 codes/)).toHaveTextContent(
            'the 2 nobody acted on',
        );
    });

    it('offers nothing when every code was acted on', () => {
        // Otherwise the control reads "including the 0 nobody acted on"
        // and changes nothing when pressed.
        renderTable({
            codes: [codeRow('address_po_box', { moderator_deleted: 1 })],
        });

        expect(screen.queryByText(/Show all/)).toBeNull();
    });

    it('shows every code when asked', () => {
        renderTable({ showEveryCode: true });

        expect(screen.getByText('name too short')).toBeVisible();
        expect(screen.getByText('country missing')).toBeVisible();
    });

    it('warns that the human columns are not a total', () => {
        /*
         * A moderator answering a request by deleting the tag lands in both
         * columns: one disagreement, two mechanisms. Adding them would
         * double exactly the codes being disputed most.
         */
        renderTable();

        expect(
            screen.getByText(/not added together here/),
        ).toBeVisible();
    });

    it('says what standing now is, so it is not used as a denominator', () => {
        renderTable();

        expect(
            screen.getByText(/not what a deletion count should be divided by/),
        ).toBeVisible();
    });
});

describe('DashboardAutomationReport', () => {
    beforeEach(() => {
        jest.clearAllMocks();
        apiRequest.get.mockResolvedValue({ data: report() });
    });

    it('asks for the window it is showing', async () => {
        renderPage();

        await findText('Decided without a person');
        expect(apiRequest.get).toHaveBeenCalledWith(
            '/api/list-automation/report/?window_days=30',
        );
    });

    it('reports what went out without anyone looking', async () => {
        renderPage();

        await findText('Decided without a person');

        // Asserted through the label rather than by hunting the number:
        // several of these counts are small and collide.
        expect(
            screen.getByText('approved automatically').parentElement,
        ).toHaveTextContent('3');
        expect(
            screen.getByText('approved by a moderator').parentElement,
        ).toHaveTextContent('4');
    });

    it('says a low request count is not evidence nobody is stuck', async () => {
        // Nothing emails a contributor when their row is held, so the
        // ordinary case is a row waiting with nobody aware of it.
        renderPage();

        await findText(/not evidence that few people are stuck/);
    });

    it('keeps rows nothing can release out of the backlog', async () => {
        apiRequest.get.mockResolvedValue({
            data: report({
                waiting: {
                    ...report().waiting,
                    rows_held_on_closed_lists: 4,
                    lists_closed_holding_rows: 1,
                },
            }),
        });
        renderPage();

        await findText(/4 row\(s\) on 1 closed list\(s\)/);
        expect(screen.getByText(/not a queue anyone can work/)).toBeVisible();
    });

    it('stays quiet about closed lists when there are none', async () => {
        renderPage();

        await findText('Who is waiting');
        expect(screen.queryByText(/closed list\(s\)/)).toBeNull();
    });

    it('names lists the system cannot attribute, when there are any', async () => {
        apiRequest.get.mockResolvedValue({
            data: report({
                decisions: { ...report().decisions, approved_by_neither: 2 },
            }),
        });
        renderPage();

        await findText(/approved by neither the automation nor a moderator/);
    });

    it('carries the caveats the server sent rather than its own', async () => {
        apiRequest.get.mockResolvedValue({
            data: report({ caveats: ['A limit added later.'] }),
        });
        renderPage();

        await findText('A limit added later.');
    });

    it('says the figures are not yet the window selected', async () => {
        /*
         * The new window is highlighted the moment it is clicked, while the
         * previous report stays on screen until the wider query lands.
         * Without this the page shows one period selected above another
         * period's numbers, and nothing says so.
         */
        renderPage();
        await findText('Decided without a person');

        let answerTheYear;
        apiRequest.get.mockReturnValueOnce(
            new Promise(resolve => {
                answerTheYear = resolve;
            }),
        );
        fireEvent.click(screen.getByText('Last year'));

        await findText(/Everything below is the last 30 days/);

        answerTheYear({ data: report({ window_days: 365 }) });
        await screen.findByText('Decided without a person');
    });

    it('refetches when the window changes', async () => {
        renderPage();
        await findText('Decided without a person');

        fireEvent.click(screen.getByText('Last year'));

        expect(apiRequest.get).toHaveBeenLastCalledWith(
            '/api/list-automation/report/?window_days=365',
        );
    });

    it('keeps the last reading when a refresh fails, and says so', async () => {
        /*
         * Figures that are merely old beat no figures at all - but only
         * while nobody can mistake them for current ones. The page always
         * refetches on mount, so the state to reach here is a report
         * already held and a refresh that failed.
         */
        renderPage({
            automationReport: {
                fetching: false,
                error: null,
                windowDays: 30,
                report: report(),
            },
        });
        await findText('Who is waiting');

        apiRequest.get.mockRejectedValue(new Error('down'));
        fireEvent.click(screen.getByText('Last year'));

        await findText(/these are the figures from the last reading/);
        expect(screen.getByText('rows held')).toBeVisible();
    });

    it('names the window a failed refresh left on screen', async () => {
        // The button for the chosen window highlights immediately. If its
        // request fails, the figures below are still the previous window's
        // and nothing else on the page says so, which is a worse misread
        // than stale numbers: "Last year" selected over 30-day counts.
        renderPage({
            automationReport: {
                fetching: false,
                error: null,
                windowDays: 30,
                report: report(),
            },
        });
        await findText('Who is waiting');

        apiRequest.get.mockRejectedValue(new Error('down'));
        fireEvent.click(screen.getByText('Last year'));

        await findText(/the last 30 days, not the window selected above/);
        expect(screen.queryByText(/Still loading/)).toBeNull();
    });

    it('shows the error alone when there is nothing to fall back on', async () => {
        apiRequest.get.mockRejectedValue(new Error('down'));
        renderPage();

        await findText(/An error prevented fetching the automation report/);
        expect(screen.queryByText('Who is waiting')).toBeNull();
    });
});
