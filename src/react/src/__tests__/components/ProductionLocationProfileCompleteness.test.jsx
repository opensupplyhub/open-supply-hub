import React from 'react';
import { MemoryRouter } from 'react-router-dom';
import { fireEvent, waitFor } from '@testing-library/react';

import ProductionLocationDetailsContent from '../../components/ProductionLocation/ProductionLocationDetailsContent/ProductionLocationDetailsContent';
import renderWithProviders from '../../util/testUtils/renderWithProviders';
import apiRequest from '../../util/apiRequest';
import { getStrengthenSteps } from '../../components/ProductionLocation/ProfileCompleteness/utils';

jest.mock('../../util/apiRequest', () => ({
    get: jest.fn(),
}));
jest.mock(
    '../../components/ProductionLocation/ProductionLocationDetailsMap/ProductionLocationDetailsMap',
    () => () => <div data-testid="details-map" />,
);
jest.mock(
    '../../components/ProductionLocation/ProductionLocationDetailsGeneralFields/ProductionLocationDetailsGeneralFields',
    () => () => <div data-testid="general-fields">General Information</div>,
);
jest.mock(
    '../../components/ProductionLocation/ClaimSection/ClaimDataContainer/ClaimDataContainer',
    () => () => null,
);
jest.mock(
    '../../components/ProductionLocation/PartnerSection/PartnerDataContainer/PartnerDataContainer',
    () => () => null,
);

const OS_ID = 'IN20190866W0EJK';

const componentValues = {
    claimed_status: 1,
    recency_score: 0.84,
    contribution_count_score: 0.68,
    contribution_mix_score: 0.67,
    completeness_score: 0.667,
    claimed_only_score: 0.15,
    assessments_audits_score: 1,
    certifications_score: 0,
};

const makeComponents = values =>
    Object.keys(values).map(key => ({
        key,
        label: `label ${key}`,
        value: values[key],
    }));

const makeResponse = (overrides = {}) => ({
    os_id: OS_ID,
    value: 0.627,
    level: 2,
    level_name: 'Enhanced',
    max_level: 3,
    components: makeComponents(componentValues),
    scorer_version: 'v111126',
    run_date: '2026-11-11',
    ...overrides,
});

const switchState = isOn => ({
    featureFlags: {
        fetching: false,
        flags: { show_profile_completeness: isOn },
    },
});

const renderContent = ({ preloadedState = switchState(true), props = {} } = {}) =>
    renderWithProviders(
        <MemoryRouter>
            <ProductionLocationDetailsContent
                data={{ properties: { os_id: OS_ID, claim_info: null } }}
                {...props}
            />
        </MemoryRouter>,
        { preloadedState },
    );

describe('ProductionLocation profile completeness', () => {
    beforeEach(() => {
        apiRequest.get.mockReset();
    });

    test('makes no request and renders nothing while the switch is off', () => {
        const { queryByTestId } = renderContent({
            preloadedState: switchState(false),
        });

        expect(apiRequest.get).not.toHaveBeenCalled();
        expect(
            queryByTestId('profile-completeness-indicator'),
        ).not.toBeInTheDocument();
        expect(
            queryByTestId('profile-completeness-calculation'),
        ).not.toBeInTheDocument();
    });

    test('makes no request on an embedded profile', () => {
        renderContent({ props: { embed: true } });

        expect(apiRequest.get).not.toHaveBeenCalled();
    });

    test('renders nothing when the endpoint answers 404', async () => {
        apiRequest.get.mockRejectedValue({ response: { status: 404 } });

        const { queryByTestId } = renderContent();

        await waitFor(() =>
            expect(apiRequest.get).toHaveBeenCalledWith(
                `/api/profile-completeness/${OS_ID}/`,
            ),
        );
        expect(
            queryByTestId('profile-completeness-indicator'),
        ).not.toBeInTheDocument();
    });

    test('shows one filled bar per level under the claim status', async () => {
        apiRequest.get.mockResolvedValue({ data: makeResponse() });

        const { findByTestId, getAllByTestId, getByTestId } = renderContent();

        const indicator = await findByTestId('profile-completeness-indicator');
        expect(indicator).toHaveTextContent('Profile completeness');
        expect(indicator).toHaveAttribute(
            'aria-label',
            expect.stringContaining('Enhanced (level 2 of 3)'),
        );
        expect(getByTestId('profile-completeness-level-name')).toHaveTextContent(
            'Enhanced',
        );
        expect(getAllByTestId('profile-completeness-bar-filled')).toHaveLength(
            2,
        );
        expect(getAllByTestId('profile-completeness-bar-empty')).toHaveLength(
            1,
        );
        expect(getByTestId('claim-banner').nextElementSibling).toBe(indicator);
    });

    test('opens the breakdown from the indicator', async () => {
        apiRequest.get.mockResolvedValue({ data: makeResponse() });

        const { findByTestId, getByTestId, getByText } = renderContent();

        const section = getByTestId.bind(
            null,
            'profile-completeness-calculation',
        );
        fireEvent.click(await findByTestId('profile-completeness-indicator'));

        expect(
            section().querySelector('[aria-expanded="true"]'),
        ).not.toBeNull();
        expect(getByTestId('profile-completeness-score')).toHaveTextContent(
            '0.627',
        );
        expect(getByText('label recency_score')).toBeInTheDocument();
        expect(section()).toHaveTextContent('Scorer v111126');
    });

    test('labels the indicator and both sections as beta', async () => {
        apiRequest.get.mockResolvedValue({ data: makeResponse() });

        const { findByTestId, getByTestId } = renderContent();

        expect(
            await findByTestId('profile-completeness-beta'),
        ).toHaveTextContent('Beta');
        expect(
            getByTestId('profile-completeness-indicator'),
        ).toHaveAttribute('aria-label', expect.stringContaining('(beta)'));
        expect(
            getByTestId('profile-completeness-calculation'),
        ).toHaveTextContent('Profile completeness is in beta.');
        expect(
            getByTestId('profile-completeness-strengthen'),
        ).toHaveTextContent('Beta');
    });

    test('lists next steps for what the profile is missing', async () => {
        apiRequest.get.mockResolvedValue({ data: makeResponse() });

        const { findByTestId } = renderContent();

        const strengthen = await findByTestId(
            'profile-completeness-strengthen',
        );
        expect(strengthen).toHaveTextContent('3 suggested next steps');
        expect(strengthen).toHaveTextContent('Add core profile fields');
        expect(strengthen).toHaveTextContent(
            'Add more detail to the claimed profile',
        );
        expect(strengthen).toHaveTextContent(
            'Add certification records, if any apply',
        );
        expect(strengthen).not.toHaveTextContent('Claim this profile');
    });
});

describe('getStrengthenSteps', () => {
    test('leads with claiming for an unclaimed, thin profile', () => {
        const steps = getStrengthenSteps(
            makeComponents({
                claimed_status: 0,
                recency_score: 0.5,
                contribution_count_score: 0.3,
                contribution_mix_score: 0.3,
                completeness_score: 0.5,
                claimed_only_score: 0,
                assessments_audits_score: 0,
                certifications_score: 0,
            }),
        );

        expect(steps.map(step => step.key)).toEqual([
            'claim',
            'fields',
            'contributors',
        ]);
    });

    test('returns nothing when every component is full', () => {
        const steps = getStrengthenSteps(
            makeComponents({
                claimed_status: 1,
                recency_score: 1,
                contribution_count_score: 1,
                contribution_mix_score: 1,
                completeness_score: 1,
                claimed_only_score: 1,
                assessments_audits_score: 1,
                certifications_score: 1,
            }),
        );

        expect(steps).toEqual([]);
    });
});
