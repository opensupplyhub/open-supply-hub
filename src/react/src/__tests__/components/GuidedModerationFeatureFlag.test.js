import React from 'react';
import { MemoryRouter } from 'react-router-dom';

import renderWithProviders from '../../util/testUtils/renderWithProviders';
import FacilityListItems from '../../components/FacilityListItems';
import HeldRows from '../../components/HeldRows';
import FeatureFlag from '../../components/FeatureFlag';
import { ENABLE_GUIDED_MODERATION } from '../../util/constants';
import apiRequest from '../../util/apiRequest';

jest.mock('../../util/apiRequest');

/*
 * Guided moderation ships behind `enable_guided_moderation`, and the
 * switch has to reach the UI as well as the API: a link to a page that
 * answers 404 is worse than no link. These tests cover the two entry
 * points a person actually clicks, plus the flag's own fetching state,
 * which is the case that is easy to get wrong -- <FeatureFlag> renders
 * nothing at all while the flags are still in flight.
 */

const list = {
    id: 7,
    name: 'Test List',
    description: '',
    file_name: 'list.csv',
    is_public: true,
    item_count: 10,
    items_url: '/api/facility-lists/7/items/',
    statuses: ['PARSED', 'ITEM_PENDING'],
    status_counts: {
        UPLOADED: 0,
        PARSED: 4,
        GEOCODED: 0,
        GEOCODED_NO_RESULTS: 0,
        MATCHED: 0,
        POTENTIAL_MATCH: 0,
        CONFIRMED_MATCH: 0,
        ERROR: 0,
        ERROR_PARSING: 0,
        ERROR_GEOCODING: 0,
        ERROR_MATCHING: 0,
        DUPLICATE: 0,
        DELETED: 0,
        ITEM_REMOVED: 0,
        ITEM_PENDING: 6,
    },
    contributor_id: 3,
    match_responsibility: 'moderator',
    status: 'APPROVED',
    parsing_errors: [],
};

const listState = (flags, fetching = false) => ({
    featureFlags: { fetching, flags },
    auth: {
        user: {
            user: { isAnon: false, is_superuser: false, contributor_id: 3 },
        },
    },
    facilityListDetails: {
        list: { data: list, fetching: false, error: null },
        items: { data: [], fetching: false, error: null },
        downloadCSV: { fetching: false, error: null },
        confirmOrRejectItem: { fetching: false, error: null },
    },
});

const renderListPage = (flags, fetching = false) =>
    renderWithProviders(
        <MemoryRouter>
            <FacilityListItems
                match={{ params: { listID: '7' } }}
                history={{ location: { search: '' }, push: jest.fn() }}
            />
        </MemoryRouter>,
        { preloadedState: listState(flags, fetching) },
    );

describe('the guided moderation feature flag', () => {
    beforeEach(() => {
        apiRequest.get.mockResolvedValue({ data: list });
        apiRequest.post.mockResolvedValue({ data: {} });
    });

    afterEach(() => {
        jest.clearAllMocks();
    });

    describe('on a contributor list with rows waiting', () => {
        test('offers the held rows when the flag is on', async () => {
            const { findByText } = renderListPage({
                [ENABLE_GUIDED_MODERATION]: true,
            });

            expect(await findByText(/Fix 6 rows not on OS Hub yet/i)).toBeInTheDocument();
        });

        test('offers nothing when the flag is off', async () => {
            const { findByText, queryByText } = renderListPage({});

            // Wait for the page itself before asserting an absence, so
            // this cannot pass merely because nothing had rendered yet.
            expect(await findByText('Test List')).toBeInTheDocument();
            expect(queryByText(/not on OS Hub yet/i)).not.toBeInTheDocument();
        });

        test('offers nothing while the flags are still loading', async () => {
            const { findByText, queryByText } = renderListPage({}, true);

            expect(await findByText('Test List')).toBeInTheDocument();
            expect(queryByText(/not on OS Hub yet/i)).not.toBeInTheDocument();
        });
    });

    describe('the held rows page itself', () => {
        const heldRoute = flags =>
            renderWithProviders(
                <MemoryRouter>
                    <FeatureFlag
                        flag={ENABLE_GUIDED_MODERATION}
                        alternative={<div>Not found</div>}
                    >
                        <HeldRows match={{ params: { listID: '7' } }} />
                    </FeatureFlag>
                </MemoryRouter>,
                {
                    preloadedState: {
                        featureFlags: { fetching: false, flags },
                        auth: {
                            user: {
                                user: { isAnon: false, is_superuser: false },
                            },
                        },
                    },
                },
            );

        test('is not routable when the flag is off', async () => {
            apiRequest.get.mockResolvedValue({
                data: { list: { id: 7, name: 'Test List' }, held_rows: [] },
            });

            const { findByText, queryByText } = heldRoute({});

            expect(await findByText('Not found')).toBeInTheDocument();
            expect(queryByText(/waiting/i)).not.toBeInTheDocument();
            // The page must not even fetch: a route that is switched off
            // should cost nothing.
            expect(apiRequest.get).not.toHaveBeenCalled();
        });

        test('is routable when the flag is on', async () => {
            apiRequest.get.mockResolvedValue({
                data: { list: { id: 7, name: 'Test List' }, held_rows: [] },
            });

            const { queryByText } = heldRoute({
                [ENABLE_GUIDED_MODERATION]: true,
            });

            expect(queryByText('Not found')).not.toBeInTheDocument();
        });
    });
});
