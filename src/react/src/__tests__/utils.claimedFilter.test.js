import {
    createQueryStringFromSearchFilters,
    createFiltersFromQueryString,
} from '../util/util';
import filtersReducer from '../reducers/FiltersReducer';
import { updateClaimedFilter, resetAllFilters } from '../actions/filters';

describe('claimed facilities filter', () => {
    it('adds claimed=true to the old API querystring', () => {
        expect(createQueryStringFromSearchFilters({ claimed: 'true' })).toBe(
            'claimed=true',
        );
    });

    it('adds claimed=false to the old API querystring', () => {
        expect(createQueryStringFromSearchFilters({ claimed: 'false' })).toBe(
            'claimed=false',
        );
    });

    it('leaves claimed out of the querystring when no option is chosen', () => {
        expect(createQueryStringFromSearchFilters({ claimed: '' })).toBe('');
        expect(createQueryStringFromSearchFilters({})).toBe('');
    });

    it('reads claimed back from a shared URL', () => {
        expect(createFiltersFromQueryString('?claimed=true').claimed).toBe(
            'true',
        );
    });

    it('ignores unknown claimed values in a URL', () => {
        expect(createFiltersFromQueryString('?claimed=maybe').claimed).toBe('');
        // The toggle only turns claimed-only on; claimed=false stays an
        // API-only option.
        expect(createFiltersFromQueryString('?claimed=false').claimed).toBe('');
        expect(createFiltersFromQueryString('').claimed).toBe('');
    });

    it('round-trips through the querystring with other filters', () => {
        const filters = createFiltersFromQueryString(
            '?claimed=true&countries=BD',
        );
        expect(createQueryStringFromSearchFilters(filters)).toBe(
            'countries=BD&claimed=true&sort_by=contributors_desc',
        );
    });

    it('stores and resets the selection in the filters reducer', () => {
        const initial = filtersReducer(undefined, { type: '@@INIT' });
        expect(initial.claimed).toBe('');

        const selected = filtersReducer(initial, updateClaimedFilter('true'));
        expect(selected.claimed).toBe('true');

        const reset = filtersReducer(selected, resetAllFilters(false));
        expect(reset.claimed).toBe('');
    });
});
