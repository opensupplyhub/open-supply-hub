import {
    createQueryStringFromSearchFilters,
    createFiltersFromQueryString,
} from '../util/util';
import filtersReducer from '../reducers/FiltersReducer';
import { updateSearchClaimStatusFilter, resetAllFilters } from '../actions/filters';

// The search page sends claim_status=claimed to /api/facilities/: the same
// name and value as the v1 API's claim_status filter (OSDEV-2877).
describe('claim status filter', () => {
    it('adds claim_status=claimed to the old API querystring', () => {
        expect(
            createQueryStringFromSearchFilters({ claimStatus: 'claimed' }),
        ).toBe('claim_status=claimed');
    });

    it('leaves claim_status out of the querystring when the toggle is off', () => {
        expect(createQueryStringFromSearchFilters({ claimStatus: '' })).toBe('');
        expect(createQueryStringFromSearchFilters({})).toBe('');
    });

    it('reads claim_status=claimed back from a shared URL', () => {
        expect(
            createFiltersFromQueryString('?claim_status=claimed').claimStatus,
        ).toBe('claimed');
    });

    it('ignores other claim_status values in a URL', () => {
        // The toggle only turns "claimed only" on; unclaimed stays an
        // API-only value.
        [
            '?claim_status=unclaimed',
            '?claim_status=maybe',
            '?claimed=true',
            '',
        ].forEach(qs => {
            expect(createFiltersFromQueryString(qs).claimStatus).toBe('');
        });
    });

    it('round-trips through the querystring with other filters', () => {
        const filters = createFiltersFromQueryString(
            '?claim_status=claimed&countries=BD',
        );
        expect(createQueryStringFromSearchFilters(filters)).toBe(
            'countries=BD&claim_status=claimed&sort_by=contributors_desc',
        );
    });

    it('stores and resets the selection in the filters reducer', () => {
        const initial = filtersReducer(undefined, { type: '@@INIT' });
        expect(initial.claimStatus).toBe('');

        const selected = filtersReducer(
            initial,
            updateSearchClaimStatusFilter('claimed'),
        );
        expect(selected.claimStatus).toBe('claimed');

        const reset = filtersReducer(selected, resetAllFilters(false));
        expect(reset.claimStatus).toBe('');
    });
});
