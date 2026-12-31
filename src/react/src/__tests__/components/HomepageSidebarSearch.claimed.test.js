import configureStore from 'redux-mock-store';
import thunk from 'redux-thunk';

import { mapDispatchToProps } from '../../components/HomepageSidebarSearch';
import { updateSearchClaimStatusFilter } from '../../actions/filters';

const mockStore = configureStore([thunk]);

describe('HomepageSidebarSearch with the claimed filter on', () => {
    it('starts a new search without claim_status and turns the filter off', () => {
        const store = mockStore({
            filters: { claimStatus: 'claimed', countries: [{ value: 'BD', label: 'BD' }] },
            embeddedMap: { embed: false },
        });
        const replace = jest.fn();
        const { searchForFacilities } = mapDispatchToProps(store.dispatch, {
            history: { replace },
        });

        searchForFacilities();

        expect(store.getActions()).toContainEqual(updateSearchClaimStatusFilter(''));
        expect(replace).toHaveBeenCalledTimes(1);
        const [url] = replace.mock.calls[0];
        expect(url).toContain('countries=BD');
        expect(url).not.toContain('claim_status');
    });
});
