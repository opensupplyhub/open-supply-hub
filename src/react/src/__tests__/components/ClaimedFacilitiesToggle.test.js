import React from 'react';
import { render, fireEvent } from '@testing-library/react';
import { Provider } from 'react-redux';
import { MemoryRouter } from 'react-router-dom';
import configureStore from 'redux-mock-store';
import thunk from 'redux-thunk';

import ClaimedFacilitiesToggle from '../../components/ClaimedFacilitiesToggle';
import * as facilitiesActions from '../../actions/facilities';
import { updateSearchClaimStatusFilter } from '../../actions/filters';

const mockStore = configureStore([thunk]);

const makeStore = (claimStatus, fetching = false, isInfiniteLoading = false) =>
    mockStore({
        filters: { claimStatus },
        facilities: { facilities: { fetching, isInfiniteLoading } },
    });

const renderToggle = store =>
    render(
        <Provider store={store}>
            <MemoryRouter>
                <ClaimedFacilitiesToggle />
            </MemoryRouter>
        </Provider>,
    );

describe('ClaimedFacilitiesToggle', () => {
    let fetchSpy;

    beforeEach(() => {
        fetchSpy = jest
            .spyOn(facilitiesActions, 'fetchFacilities')
            .mockImplementation(() => ({ type: 'FETCH_FACILITIES_STUB' }));
    });

    afterEach(() => {
        fetchSpy.mockRestore();
    });

    it('is off when no claimed filter is set', () => {
        const { getByTestId, getByText } = renderToggle(makeStore(''));
        expect(getByText('Show only claimed facilities')).toBeInTheDocument();
        expect(getByTestId('claimed-facilities-toggle').checked).toBe(false);
    });

    it('is on when claim_status=claimed is set', () => {
        const { getByTestId } = renderToggle(makeStore('claimed'));
        expect(getByTestId('claimed-facilities-toggle').checked).toBe(true);
    });

    it('turning it on sets claim_status=claimed and reruns the search', () => {
        const store = makeStore('');
        const { getByTestId } = renderToggle(store);

        fireEvent.click(getByTestId('claimed-facilities-toggle'));

        expect(store.getActions()).toEqual([
            updateSearchClaimStatusFilter('claimed'),
            { type: 'FETCH_FACILITIES_STUB' },
        ]);
        expect(fetchSpy).toHaveBeenCalledTimes(1);
    });

    it('turning it off clears the claimed filter and reruns the search', () => {
        const store = makeStore('claimed');
        const { getByTestId } = renderToggle(store);

        fireEvent.click(getByTestId('claimed-facilities-toggle'));

        expect(store.getActions()).toEqual([
            updateSearchClaimStatusFilter(''),
            { type: 'FETCH_FACILITIES_STUB' },
        ]);
    });

    it('in a band, says what is shown when on', () => {
        const store = makeStore('claimed');
        const { getByText } = render(
            <Provider store={store}>
                <MemoryRouter>
                    <ClaimedFacilitiesToggle band />
                </MemoryRouter>
            </Provider>,
        );
        expect(getByText('Showing only claimed facilities')).toBeInTheDocument();
    });

    it('in a band, offers the filter when off', () => {
        const store = makeStore('');
        const { getByText } = render(
            <Provider store={store}>
                <MemoryRouter>
                    <ClaimedFacilitiesToggle band />
                </MemoryRouter>
            </Provider>,
        );
        expect(getByText('Show only claimed facilities')).toBeInTheDocument();
    });

    it('is disabled while results are loading', () => {
        const { getByTestId } = renderToggle(makeStore('', true));
        expect(getByTestId('claimed-facilities-toggle').disabled).toBe(true);
    });

    it('is disabled while the next page of results is loading', () => {
        const { getByTestId } = renderToggle(makeStore('', false, true));
        expect(getByTestId('claimed-facilities-toggle').disabled).toBe(true);
    });

    it('does not open a facility page when one result is left', () => {
        renderToggle(makeStore(''));
        fireEvent.click(
            document.querySelector('[data-testid="claimed-facilities-toggle"]'),
        );
        const [{ pushNewRoute }] = fetchSpy.mock.calls[0];
        expect(pushNewRoute.name).toBe('noop');
    });
});
