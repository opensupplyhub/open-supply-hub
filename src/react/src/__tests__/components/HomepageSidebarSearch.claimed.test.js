import configureStore from 'redux-mock-store';
import thunk from 'redux-thunk';

import { mapDispatchToProps } from '../../components/HomepageSidebarSearch';
import { updateClaimedFilter } from '../../actions/filters';

const mockStore = configureStore([thunk]);

describe('HomepageSidebarSearch with the claimed filter on', () => {
    it('starts a new search without claimed=true and turns the filter off', () => {
        const store = mockStore({
            filters: { claimed: 'true', countries: [{ value: 'BD', label: 'BD' }] },
            embeddedMap: { embed: false },
        });
        const replace = jest.fn();
        const { searchForFacilities } = mapDispatchToProps(store.dispatch, {
            history: { replace },
        });

        searchForFacilities();

        expect(store.getActions()).toContainEqual(updateClaimedFilter(''));
        expect(replace).toHaveBeenCalledTimes(1);
        const [url] = replace.mock.calls[0];
        expect(url).toContain('countries=BD');
        expect(url).not.toContain('claimed');
    });
});
