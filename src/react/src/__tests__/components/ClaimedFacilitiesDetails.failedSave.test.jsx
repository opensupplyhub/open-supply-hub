import React from 'react';
import { fireEvent, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { toast } from 'react-toastify';
import renderWithProviders from '../../util/testUtils/renderWithProviders';
import ClaimedFacilitiesDetails from '../../components/ClaimedFacilitiesDetails/ClaimedFacilitiesDetails';
import apiRequest from '../../util/apiRequest';

// The component connected to the real store, reducer and save action,
// so a save that the API rejects is followed end to end (OSDEV-3914).
jest.mock('../../util/apiRequest', () => ({
    get: jest.fn(),
    post: jest.fn(),
    put: jest.fn(),
}));

jest.mock('react-toastify', () => ({ toast: jest.fn() }));

// The real inputs draw react-select, which does not render in jsdom.
jest.mock('../../components/InputSection', () => props => (
    <div data-testid={`input-${props.label}`}>{props.label}</div>
));

jest.mock('../../components/ClaimedFacilitiesDetailsSidebar', () => () => (
    <div data-testid="claimed-sidebar" />
));

const baseClaimData = {
    facility_name_native_language: 'Название',
    facility_name_english: 'Mock Facility',
    sector: ['Apparel'],
    facility_phone_number: '+1-555-0000',
    facility_phone_number_publicly_visible: true,
    facility_website: 'https://example.com',
    facility_website_publicly_visible: true,
    facility_description: 'Mock description',
    facility_address: '123 Test St',
    facility_parent_company: { id: 42, name: 'Parent Co' },
    parent_company_name: 'Parent Co',
    facility_minimum_order_quantity: '500 pcs',
    facility_average_lead_time: '15 days',
    facility_workers_count: '100-200',
    facility_female_workers_percentage: '55',
    facility_affiliations: ['Sustainable Apparel Coalition'],
    facility_certifications: ['BCI'],
    facility_production_types: ['Cutting'],
    facility_product_types: ['Shirts'],
    point_of_contact_publicly_visible: true,
    point_of_contact_person_name: 'POC Name',
    point_of_contact_email: 'poc@example.com',
    office_info_publicly_visible: true,
    office_official_name: 'HQ Office',
    office_address: '456 Office Rd',
    office_country_code: 'US',
    office_phone_number: '+1-555-1111',
    countries: [['US', 'United States']],
    affiliation_choices: [],
    certification_choices: [],
    production_type_choices: [],
    opening_date: '2020',
    estimated_annual_throughput: '123456',
    energy_coal: '10',
    energy_natural_gas: '20',
    energy_diesel: '30',
    energy_kerosene: '40',
    energy_biomass: '50',
    energy_charcoal: '60',
    energy_animal_waste: '70',
    energy_electricity: '80',
    energy_other: '90',
    facility: {
        id: 'fac-1',
        type: 'Feature',
        geometry: {},
        properties: {
            name: 'Test Facility',
        },
    },
    id: 1,
};

const SAVE_ERRORS_TITLE = /The following errors prevented updating/;
const PARENT_COMPANY_LABEL = 'Parent Company / Supplier Group';

const renderPage = async () => {
    renderWithProviders(
        <MemoryRouter>
            <ClaimedFacilitiesDetails match={{ params: { claimID: '123' } }} />
        </MemoryRouter>,
        {
            preloadedState: {
                auth: {
                    user: { user: { isAnon: false } },
                },
            },
        },
    );
    await screen.findByText(PARENT_COMPANY_LABEL);
};

const save = () => fireEvent.click(screen.getByRole('button', { name: 'Save' }));

describe('ClaimedFacilitiesDetails, saving', () => {
    beforeEach(() => {
        jest.clearAllMocks();
        jest.spyOn(window.console, 'warn').mockImplementation(() => {});
        apiRequest.get.mockResolvedValue({ data: baseClaimData });
    });

    afterEach(() => {
        window.console.warn.mockRestore();
    });

    test('a rejected save keeps the form, lists the error and shows no success toast', async () => {
        apiRequest.put.mockRejectedValue({
            response: {
                status: 400,
                data: {
                    facility_parent_company: [
                        'No contributor was found for that parent company.',
                    ],
                },
            },
        });
        await renderPage();

        save();

        expect(await screen.findByText(SAVE_ERRORS_TITLE)).toBeInTheDocument();
        expect(
            screen.getByText(
                'facility_parent_company: No contributor was found for that parent company.',
            ),
        ).toBeInTheDocument();
        expect(screen.getByText(PARENT_COMPANY_LABEL)).toBeInTheDocument();
        expect(toast).not.toHaveBeenCalled();
    });

    test('a save the API cannot find keeps the form too', async () => {
        apiRequest.put.mockRejectedValue({ response: { status: 404 } });
        await renderPage();

        save();

        expect(await screen.findByText(SAVE_ERRORS_TITLE)).toBeInTheDocument();
        expect(screen.getByText(PARENT_COMPANY_LABEL)).toBeInTheDocument();
        expect(toast).not.toHaveBeenCalled();
    });

    test('a successful save shows the success toast once', async () => {
        apiRequest.put.mockResolvedValue({ data: baseClaimData });
        await renderPage();

        save();

        await waitFor(() => expect(toast).toHaveBeenCalledTimes(1));
        expect(toast).toHaveBeenCalledWith('Claimed facility profile was saved');
        expect(screen.queryByText(SAVE_ERRORS_TITLE)).toBeNull();
    });
});
