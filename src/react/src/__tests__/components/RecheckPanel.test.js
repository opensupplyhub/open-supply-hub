/**
 * Asking for the rows with no verdict to be checked again.
 *
 * The button only exists where those rows are, and only while nothing is
 * already out with the checks. What a moderator is waiting on - nobody has
 * picked it up, it is running, it came back, it kept failing - is four
 * different sentences, because to someone waiting they are four different
 * situations.
 */
import React from 'react';
import { fireEvent, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';

import renderWithProviders from '../../util/testUtils/renderWithProviders';
import DashboardGuidedModeration from '../../components/Dashboard/DashboardGuidedModeration';
import apiRequest from '../../util/apiRequest';
import reducer from '../../reducers/GuidedModerationReducer';
import {
    completeRequestRowRecheck,
    completeFetchGuidedModeration,
    failRequestRowRecheck,
    startRequestRowRecheck,
} from '../../actions/guidedModeration';
import { makeGuidedModerationRecheckURL } from '../../util/util';

jest.mock('../../util/apiRequest');

const row = (id, { incomplete = false, tags = [] } = {}) => ({
    id,
    row_index: id,
    name: `Facility ${id}`,
    address: '1 Test Street',
    country_code: 'BD',
    status: 'PARSED',
    columns: { country: 'BD', name: `Facility ${id}`, address: '1 Test St' },
    automated_check_incomplete: incomplete,
    tags,
});

const recheck = (overrides = {}) => ({
    status: 'PENDING',
    is_open: true,
    rows: 2,
    requested_at: '2026-12-17T10:00:00Z',
    attempts: 0,
    max_attempts: 5,
    last_error: '',
    ...overrides,
});

const payload = (overrides = {}) => ({
    list: { id: 7, name: 'Test List', status: 'PENDING', contributor: 'Acme' },
    columns: ['country', 'name', 'address'],
    counts: { total: 2, to_remove: 0, to_approve: 2, incomplete_checks: 1 },
    to_remove: [],
    to_approve: [row(1, { incomplete: true }), row(2)],
    catalog: [],
    recheck: null,
    ...overrides,
});

describe('the recheck URL', () => {
    it('points at the list whose rows are to be checked again', () => {
        expect(makeGuidedModerationRecheckURL(7)).toBe(
            '/api/facility-lists/7/guided-moderation/recheck/',
        );
    });
});

describe('RecheckPanel', () => {
    const renderPage = () =>
        renderWithProviders(
            <MemoryRouter>
                <DashboardGuidedModeration match={{ params: { listID: '7' } }} />
            </MemoryRouter>,
        );

    beforeEach(() => {
        jest.clearAllMocks();
        apiRequest.get.mockResolvedValue({ data: payload() });
        apiRequest.post.mockResolvedValue({ data: recheck() });
    });

    it('offers to re-run the checks where the unjudged rows are', async () => {
        renderPage();
        await screen.findByText('Test List');

        expect(
            screen.getByRole('button', {
                name: /Re-run the checks on these rows/,
            }),
        ).toBeInTheDocument();
    });

    it('says nothing about re-running when every row was judged', async () => {
        apiRequest.get.mockResolvedValue({
            data: payload({
                to_approve: [row(1), row(2)],
                counts: {
                    total: 2,
                    to_remove: 0,
                    to_approve: 2,
                    incomplete_checks: 0,
                },
            }),
        });
        renderPage();
        await screen.findByText('Test List');

        expect(
            screen.queryByRole('button', {
                name: /Re-run the checks on these rows/,
            }),
        ).not.toBeInTheDocument();
    });

    it('asks for the rows and takes the button away', async () => {
        renderPage();
        await screen.findByText('Test List');

        fireEvent.click(
            screen.getByRole('button', {
                name: /Re-run the checks on these rows/,
            }),
        );

        await waitFor(() =>
            expect(apiRequest.post).toHaveBeenCalledWith(
                '/api/facility-lists/7/guided-moderation/recheck/',
            ),
        );
        await waitFor(() =>
            expect(
                screen.queryByRole('button', {
                    name: /Re-run the checks on these rows/,
                }),
            ).not.toBeInTheDocument(),
        );
    });

    it('says a run nobody has picked up is not running yet', async () => {
        apiRequest.get.mockResolvedValue({
            data: payload({ recheck: recheck() }),
        });
        renderPage();
        await screen.findByText('Test List');

        expect(
            screen.getByText(/have not picked it up yet/),
        ).toBeInTheDocument();
        expect(screen.getByText(/2 row\(s\) asked about/)).toBeInTheDocument();
    });

    it('says a run that is out is with the checks', async () => {
        apiRequest.get.mockResolvedValue({
            data: payload({ recheck: recheck({ status: 'DISPATCHED' }) }),
        });
        renderPage();
        await screen.findByText('Test List');

        expect(
            screen.getByText(/With the automated checks now/),
        ).toBeInTheDocument();
    });

    it('offers the button again once a run has come back', async () => {
        apiRequest.get.mockResolvedValue({
            data: payload({
                recheck: recheck({ status: 'DONE', is_open: false }),
            }),
        });
        renderPage();
        await screen.findByText('Test List');

        expect(screen.getByText(/The checks came back/)).toBeInTheDocument();
        expect(
            screen.getByRole('button', {
                name: /Re-run the checks on these rows/,
            }),
        ).toBeInTheDocument();
    });

    it('shows why a run was given up on, and what the last attempt said', async () => {
        apiRequest.get.mockResolvedValue({
            data: payload({
                recheck: recheck({
                    status: 'FAILED',
                    is_open: false,
                    attempts: 5,
                    last_error: 'no capacity',
                }),
            }),
        });
        renderPage();
        await screen.findByText('Test List');

        expect(screen.getByText(/kept failing/)).toBeInTheDocument();
        expect(screen.getByText(/no capacity/)).toBeInTheDocument();
    });

    it('shows the server refusing to start a run', async () => {
        apiRequest.post.mockRejectedValue({
            response: { data: { detail: 'This list has been rejected.' } },
        });
        renderPage();
        await screen.findByText('Test List');

        fireEvent.click(
            screen.getByRole('button', {
                name: /Re-run the checks on these rows/,
            }),
        );

        await waitFor(() =>
            expect(
                screen.getByText(/error prevented asking/),
            ).toBeInTheDocument(),
        );
    });
});

describe('the guided moderation reducer, on a recheck', () => {
    const state = () =>
        reducer(undefined, completeFetchGuidedModeration(payload()));

    it('starts with no recheck on a list nobody has asked about', () => {
        expect(state().recheck).toBeNull();
    });

    it('keeps what the server said about the last one', () => {
        const next = reducer(
            undefined,
            completeFetchGuidedModeration(payload({ recheck: recheck() })),
        );

        expect(next.recheck.rows).toBe(2);
        expect(next.recheck.is_open).toBe(true);
    });

    it('does not blank the recheck when a tag action comes back', () => {
        /*
         * A tag action returns the sections and the counts, not the
         * recheck. Replacing with what is absent would take the "with the
         * checks now" line off the page the moment a moderator tagged
         * anything, although nothing about the run had changed.
         */
        const asked = reducer(
            undefined,
            completeFetchGuidedModeration(payload({ recheck: recheck() })),
        );

        const next = reducer(
            asked,
            completeFetchGuidedModeration({
                counts: { to_remove: 1, to_approve: 1 },
                to_remove: [row(1)],
                to_approve: [row(2)],
            }),
        );

        expect(next.recheck).not.toBeNull();
    });

    it('replaces the record with what the ask returned', () => {
        const next = reducer(
            state(),
            completeRequestRowRecheck(recheck({ rows: 3 })),
        );

        expect(next.recheck.rows).toBe(3);
        expect(next.asking).toBe(false);
    });

    it('marks the ask in flight and then clears it', () => {
        const asking = reducer(state(), startRequestRowRecheck());
        expect(asking.asking).toBe(true);

        const failed = reducer(asking, failRequestRowRecheck(['Nope.']));
        expect(failed.asking).toBe(false);
        expect(failed.askError).toEqual(['Nope.']);
    });
});
