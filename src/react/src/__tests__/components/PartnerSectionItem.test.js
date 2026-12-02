import React from 'react';
import { act, fireEvent, within } from '@testing-library/react';
import renderWithProviders from '../../util/testUtils/renderWithProviders';
import PartnerSectionItem from '../../components/ProductionLocation/PartnerSection/PartnerSectionItem/PartnerSectionItem';
import { sendLocationPartnerBetaFeedbackLinkClick } from '../../util/analytics/gaCustomEvents';
import { WHY_BETA_ENTER_DELAY_MS } from '../../components/ProductionLocation/PartnerSection/WhyBetaTooltip/constants';

jest.mock('../../util/analytics/gaCustomEvents', () => ({
    ...jest.requireActual('../../util/analytics/gaCustomEvents'),
    sendLocationPartnerBetaFeedbackLinkClick: jest.fn(),
}));

// popper.js positions the tooltip from layout jsdom does not have; stub
// it as DialogTooltip.test.js does.
jest.mock('popper.js', () => ({
    __esModule: true,
    default: function PopperStub() {
        this.destroy = () => {};
        this.update = () => {};
        this.scheduleUpdate = () => {};
        this.enableEventListeners = () => {};
        this.disableEventListeners = () => {};
        this.setOptions = () => {};
    },
}));

beforeAll(() => {
    global.Node = global.Node || {};
});

const makeGroup = (overrides = {}) => ({
    uuid: 'group-1',
    name: 'Test Group',
    icon_file: null,
    helper_text: '<p>Helper</p>',
    description: '',
    partnerFields: [{ fieldName: 'field-1', label: 'Field 1' }],
    ...overrides,
});

const defaultState = {
    facilities: { singleFacility: { data: null } },
    sectionNavigation: {
        scrollTargetId: null,
        openSectionIds: {},
    },
};

const renderComponent = (props = {}, stateOverrides = {}) =>
    renderWithProviders(
        <PartnerSectionItem
            group={makeGroup()}
            partnerFields={[]}
            {...props}
        />,
        {
            preloadedState: { ...defaultState, ...stateOverrides },
        },
    );

describe('PartnerSectionItem component', () => {
    test('renders the group name', () => {
        const { getByText } = renderComponent();
        expect(getByText('Test Group')).toBeInTheDocument();
    });

    test('shows ExpandMore icon when section is closed', () => {
        const { getByTestId, queryByTestId } = renderComponent();
        expect(getByTestId('partner-section-expand-more')).toBeInTheDocument();
        expect(
            queryByTestId('partner-section-expand-less'),
        ).not.toBeInTheDocument();
    });

    test('shows ExpandLess icon when section is open', () => {
        const { getByTestId, queryByTestId } = renderComponent(
            { group: makeGroup({ uuid: 'open-1' }) },
            {
                sectionNavigation: {
                    scrollTargetId: null,
                    openSectionIds: { 'open-1': true },
                },
            },
        );
        expect(getByTestId('partner-section-expand-less')).toBeInTheDocument();
        expect(
            queryByTestId('partner-section-expand-more'),
        ).not.toBeInTheDocument();
    });

    test('toggles section when header is clicked', () => {
        const { getByRole, getByTestId, queryByTestId } = renderComponent();

        expect(getByTestId('partner-section-expand-more')).toBeInTheDocument();
        expect(
            queryByTestId('partner-section-expand-less'),
        ).not.toBeInTheDocument();
        fireEvent.click(getByRole('button'));
        expect(getByTestId('partner-section-expand-less')).toBeInTheDocument();
        expect(
            queryByTestId('partner-section-expand-more'),
        ).not.toBeInTheDocument();
    });

    test('renders description when provided', () => {
        const { getByText } = renderComponent(
            { group: makeGroup({ uuid: 'desc-1', description: '<b>Note</b>' }) },
            {
                sectionNavigation: {
                    scrollTargetId: null,
                    openSectionIds: { 'desc-1': true },
                },
            },
        );
        expect(getByText('Note')).toBeInTheDocument();
    });

    describe('Why beta tooltip on the chip (OSDEV-3778, OSDEV-3940)', () => {
        const openState = uuid => ({
            sectionNavigation: {
                scrollTargetId: null,
                openSectionIds: { [uuid]: true },
            },
        });

        const makeEntry = (label, overrides = {}) => ({
            id: 1,
            value: { raw_value: 'x' },
            contributor_name: 'HeatWatch',
            contributor_id: 7,
            created_at: '2026-08-25T00:00:00Z',
            updated_at: '2026-08-25T00:00:00Z',
            is_verified: false,
            // The label set in the Django admin, unlike the
            // title-cased field name preparePartnerFields derives.
            label,
            beta: true,
            ...overrides,
        });

        beforeEach(() => {
            jest.useFakeTimers();
            sendLocationPartnerBetaFeedbackLinkClick.mockClear();
        });

        afterEach(() => {
            jest.useRealTimers();
        });

        const hover = chip => {
            fireEvent.mouseEnter(chip);
            act(() => jest.advanceTimersByTime(WHY_BETA_ENTER_DELAY_MS));
        };

        test('shows the chip beside the beta field only, and no card in the section', () => {
            const { getAllByTestId, queryByRole, queryByTestId } = renderComponent(
                {
                    group: makeGroup({
                        uuid: 'beta-1',
                        partnerFields: [
                            {
                                fieldName: 'plain',
                                label: 'Plain',
                                beta: false,
                                formatValue: value => value.raw_value,
                            },
                            {
                                fieldName: 'provisional',
                                label: 'Provisional',
                                beta: true,
                                formatValue: value => value.raw_value,
                            },
                        ],
                    }),
                },
                {
                    ...openState('beta-1'),
                    facilities: {
                        singleFacility: {
                            data: {
                                properties: {
                                    os_id: 'IN2019083ABCDEF',
                                    partner_fields: {
                                        plain: [makeEntry('Plain', { beta: false })],
                                        provisional: [makeEntry('Provisional')],
                                    },
                                },
                            },
                        },
                    },
                },
            );

            expect(getAllByTestId('why-beta-chip')).toHaveLength(1);
            expect(queryByTestId('why-beta-tooltip')).not.toBeInTheDocument();
            expect(
                queryByRole('heading', { name: 'Why beta?', level: 4 }),
            ).not.toBeInTheDocument();
        });

        test('hovering the chip opens the explanation, and its link reports that field alone', () => {
            const { getAllByTestId, getByRole } = renderComponent(
                {
                    group: makeGroup({
                        uuid: 'beta-2',
                        name: 'Environment & Climate',
                        partnerFields: [
                            {
                                fieldName: 'heatwatch',
                                label: 'Heatwatch',
                                beta: true,
                                formatValue: value => value.raw_value,
                            },
                            {
                                fieldName: 'flood',
                                label: 'Flood',
                                beta: true,
                                formatValue: value => value.raw_value,
                            },
                        ],
                    }),
                },
                {
                    ...openState('beta-2'),
                    facilities: {
                        singleFacility: {
                            data: {
                                properties: {
                                    os_id: 'IN2019083ABCDEF',
                                    partner_fields: {
                                        heatwatch: [makeEntry('Temperature & humidity')],
                                        flood: [makeEntry('Flood risk')],
                                    },
                                },
                            },
                        },
                    },
                },
            );

            const chips = getAllByTestId('why-beta-chip');
            expect(chips).toHaveLength(2);

            // Each chip's tooltip is the element its aria-describedby names.
            const tooltipFor = chip =>
                document.getElementById(chip.getAttribute('aria-describedby'));

            hover(chips[0]);
            expect(
                getByRole('heading', { name: 'Why beta?', level: 4 }),
            ).toBeInTheDocument();
            fireEvent.click(
                within(tooltipFor(chips[0])).getByRole('link', {
                    name: 'Send us your suggestions',
                }),
            );

            expect(sendLocationPartnerBetaFeedbackLinkClick).toHaveBeenCalledWith(
                expect.objectContaining({
                    partnerGroup: 'Environment & Climate',
                    osId: 'IN2019083ABCDEF',
                    partnerFieldName: 'Temperature & humidity',
                }),
            );

            sendLocationPartnerBetaFeedbackLinkClick.mockClear();
            fireEvent.mouseLeave(chips[0]);
            act(() => jest.runOnlyPendingTimers());
            // Closed: the chip no longer points at a tooltip. (That the
            // popper then leaves the DOM is covered by the wrapper's own
            // tests; here the exit transition does not settle under fake
            // timers once another case has rendered first.)
            expect(chips[0]).not.toHaveAttribute('aria-describedby');

            hover(chips[1]);
            expect(chips[0]).not.toHaveAttribute('aria-describedby');
            fireEvent.click(
                within(tooltipFor(chips[1])).getByRole('link', {
                    name: 'Send us your suggestions',
                }),
            );

            expect(sendLocationPartnerBetaFeedbackLinkClick).toHaveBeenCalledWith(
                expect.objectContaining({ partnerFieldName: 'Flood risk' }),
            );
        });

        test('renders no chip and no explanation when no field in the group is beta', () => {
            const { queryByRole, queryByTestId } = renderComponent(
                {
                    group: makeGroup({
                        uuid: 'plain-1',
                        partnerFields: [
                            { fieldName: 'plain', label: 'Plain', beta: false },
                            { fieldName: 'other', label: 'Other' },
                        ],
                    }),
                },
                openState('plain-1'),
            );

            expect(queryByTestId('why-beta-chip')).not.toBeInTheDocument();
            expect(
                queryByRole('heading', { name: 'Why beta?', level: 4 }),
            ).not.toBeInTheDocument();
        });
    });
});
