import React from 'react';
import { fireEvent, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { toast } from 'react-toastify';
import renderWithProviders from '../../util/testUtils/renderWithProviders';
import ClaimedFacilitiesDetails from '../../components/ClaimedFacilitiesDetails/ClaimedFacilitiesDetails';
import apiRequest from '../../util/apiRequest';
import baseClaimData from '../../util/testUtils/claimedFacilityFixtures';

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

    test.each([
        [null, null],
        ['', null],
        [40, 40],
        ['55 ', '55'],
        ['40', '40'],
    ])(
        'a stored or typed percentage of %p is sent as %p',
        async (held, sent) => {
            apiRequest.get.mockResolvedValue({
                data: {
                    ...baseClaimData,
                    facility_female_workers_percentage: held,
                },
            });
            apiRequest.put.mockResolvedValue({ data: baseClaimData });
            await renderPage();

            save();

            await waitFor(() => expect(apiRequest.put).toHaveBeenCalledTimes(1));
            const [, payload] = apiRequest.put.mock.calls[0];
            expect(payload.facility_female_workers_percentage).toBe(sent);
        },
    );

    test('a successful save shows the success toast once', async () => {
        apiRequest.put.mockResolvedValue({ data: baseClaimData });
        await renderPage();

        save();

        await waitFor(() => expect(toast).toHaveBeenCalledTimes(1));
        expect(toast).toHaveBeenCalledWith('Claimed facility profile was saved');
        expect(screen.queryByText(SAVE_ERRORS_TITLE)).toBeNull();
    });
});
