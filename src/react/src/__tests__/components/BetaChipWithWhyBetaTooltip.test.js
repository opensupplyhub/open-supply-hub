import React from 'react';
import { act, fireEvent, screen } from '@testing-library/react';
import renderWithProviders from '../../util/testUtils/renderWithProviders';
import BetaChipWithWhyBetaTooltip from '../../components/ProductionLocation/PartnerSection/WhyBetaTooltip/BetaChipWithWhyBetaTooltip';
import { BETA_CHIP_TEXT } from '../../components/Shared/BetaChip/BetaChip';
import {
    WHY_BETA_TITLE,
    WHY_BETA_BODY,
    WHY_BETA_LINK_TEXT,
    WHY_BETA_LINK_HREF,
    WHY_BETA_ENTER_DELAY_MS,
} from '../../components/ProductionLocation/PartnerSection/WhyBetaTooltip/constants';
import LEAVE_TRIGGER_DELAY_MS from '../../components/Shared/IconComponent/constants';
import { listUploadTroubleshootingEmail } from '../../util/constants';
import {
    GA_LINK_PLACEMENT,
    sendLocationPartnerBetaFeedbackLinkClick,
} from '../../util/analytics/gaCustomEvents';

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

const gaSpotlightContext = {
    partner_group: 'Environment & Climate',
    os_id: 'IN2019083ABCDEF',
    partner_field_name: 'Temperature & humidity',
};

// Long enough for the exit transition of the tooltip to finish.
const EXIT_MS = 1000;

const chip = () => screen.getByTestId('why-beta-chip');
const tooltip = () => screen.queryByTestId('why-beta-tooltip');
// The Material-UI popper around the content carries the pointer handlers.
const popper = () => tooltip().closest('[role="tooltip"]');
const suggestionsLink = () =>
    screen.getByRole('link', { name: WHY_BETA_LINK_TEXT });

const advance = ms => act(() => jest.advanceTimersByTime(ms));

const hoverChip = () => {
    fireEvent.mouseEnter(chip());
    advance(WHY_BETA_ENTER_DELAY_MS);
};

describe('BetaChipWithWhyBetaTooltip component (OSDEV-3940)', () => {
    beforeEach(() => {
        jest.useFakeTimers();
        sendLocationPartnerBetaFeedbackLinkClick.mockClear();
    });

    afterEach(() => {
        jest.useRealTimers();
    });

    test('renders only the chip until it is hovered', () => {
        renderWithProviders(<BetaChipWithWhyBetaTooltip />);

        expect(screen.getByText(BETA_CHIP_TEXT)).toBeInTheDocument();
        expect(tooltip()).not.toBeInTheDocument();
    });

    test('hover opens the tooltip with the title, body and suggestions link', () => {
        renderWithProviders(<BetaChipWithWhyBetaTooltip />);

        hoverChip();

        expect(
            screen.getByRole('heading', { name: WHY_BETA_TITLE, level: 4 }),
        ).toBeInTheDocument();
        expect(screen.getByText(WHY_BETA_BODY)).toBeInTheDocument();
        const link = screen.getByRole('link', { name: WHY_BETA_LINK_TEXT });
        expect(link).toHaveAttribute('href', WHY_BETA_LINK_HREF);
        expect(chip()).toHaveAttribute('aria-describedby', expect.any(String));
    });

    test('a pointer that only crosses the chip does not open it', () => {
        renderWithProviders(<BetaChipWithWhyBetaTooltip />);

        fireEvent.mouseEnter(chip());
        advance(WHY_BETA_ENTER_DELAY_MS - 1);
        fireEvent.mouseLeave(chip());
        // Past the enter delay but before the leave delay could close a
        // tooltip that had opened: it must never have opened at all.
        advance(WHY_BETA_ENTER_DELAY_MS);

        expect(tooltip()).not.toBeInTheDocument();
        expect(chip()).not.toHaveAttribute('aria-describedby');
    });

    test('leaving the chip closes the tooltip', () => {
        renderWithProviders(<BetaChipWithWhyBetaTooltip />);

        hoverChip();
        expect(tooltip()).toBeInTheDocument();

        fireEvent.mouseLeave(chip());
        advance(LEAVE_TRIGGER_DELAY_MS + EXIT_MS);

        expect(tooltip()).not.toBeInTheDocument();
        expect(chip()).not.toHaveAttribute('aria-describedby');
    });

    test('moving the pointer from the chip into the tooltip keeps it open', () => {
        renderWithProviders(<BetaChipWithWhyBetaTooltip />);

        hoverChip();
        fireEvent.mouseLeave(chip());
        fireEvent.mouseEnter(popper());
        advance(LEAVE_TRIGGER_DELAY_MS + EXIT_MS);

        expect(tooltip()).toBeInTheDocument();

        fireEvent.mouseLeave(popper());
        advance(LEAVE_TRIGGER_DELAY_MS + EXIT_MS);

        expect(tooltip()).not.toBeInTheDocument();
    });

    test('moving the pointer from the tooltip back onto the chip keeps it open', () => {
        renderWithProviders(<BetaChipWithWhyBetaTooltip />);

        hoverChip();
        fireEvent.mouseLeave(chip());
        fireEvent.mouseEnter(popper());
        fireEvent.mouseLeave(popper());
        fireEvent.mouseEnter(chip());
        // Neither the leave delay nor the enter delay may close it in
        // between: the chip is already open, so there is no re-grow.
        expect(chip()).toHaveAttribute('aria-describedby', expect.any(String));
        advance(LEAVE_TRIGGER_DELAY_MS + EXIT_MS);

        expect(tooltip()).toBeInTheDocument();
        expect(chip()).toHaveAttribute('aria-describedby', expect.any(String));
    });

    test('the suggestions link opens an email to the shared support address', () => {
        expect(WHY_BETA_LINK_HREF).toBe(
            `mailto:${listUploadTroubleshootingEmail}?subject=Spotlight%20beta%20data%20feedback`,
        );
    });

    test("a click on the suggestions link sends the beta feedback GA event with the field's label", () => {
        renderWithProviders(
            <BetaChipWithWhyBetaTooltip
                gaSpotlightContext={gaSpotlightContext}
            />,
        );

        hoverChip();
        fireEvent.click(screen.getByRole('link', { name: WHY_BETA_LINK_TEXT }));

        expect(sendLocationPartnerBetaFeedbackLinkClick).toHaveBeenCalledWith({
            partnerGroup: 'Environment & Climate',
            linkPlacement: GA_LINK_PLACEMENT.BETA_CHIP_TOOLTIP,
            destinationUrl: WHY_BETA_LINK_HREF,
            osId: 'IN2019083ABCDEF',
            partnerFieldName: 'Temperature & humidity',
            // The viewer id hook is mocked to null in setupTests.js.
            viewerUserId: null,
        });
        expect(GA_LINK_PLACEMENT.BETA_CHIP_TOOLTIP).toBe('beta_chip_tooltip');
    });

    test('sends no GA event without a Spotlight context', () => {
        renderWithProviders(<BetaChipWithWhyBetaTooltip />);

        hoverChip();
        fireEvent.click(screen.getByRole('link', { name: WHY_BETA_LINK_TEXT }));

        expect(sendLocationPartnerBetaFeedbackLinkClick).not.toHaveBeenCalled();
    });

    test('focus opens the tooltip at once and Escape closes it', () => {
        renderWithProviders(<BetaChipWithWhyBetaTooltip />);

        expect(chip()).toHaveAttribute('tabindex', '0');
        expect(chip()).toHaveAttribute('role', 'button');
        expect(chip()).toHaveAttribute('aria-expanded', 'false');

        fireEvent.focus(chip());
        expect(tooltip()).toBeInTheDocument();
        expect(chip()).toHaveAttribute('aria-expanded', 'true');
        expect(chip()).toHaveAttribute(
            'aria-controls',
            chip().getAttribute('aria-describedby'),
        );

        fireEvent.keyDown(document, { key: 'Escape' });
        advance(EXIT_MS);
        expect(tooltip()).not.toBeInTheDocument();
        expect(chip()).toHaveAttribute('aria-expanded', 'false');

        // Enter reopens it after an Escape while the chip keeps focus.
        fireEvent.keyDown(chip(), { key: 'Enter' });
        expect(tooltip()).toBeInTheDocument();
    });

    test('Enter moves focus to the link, tabbing away closes, Escape returns focus to the chip', () => {
        renderWithProviders(
            <div>
                <button type="button">Elsewhere</button>
                <BetaChipWithWhyBetaTooltip />
            </div>,
        );

        chip().focus();
        expect(tooltip()).toBeInTheDocument();

        fireEvent.keyDown(chip(), { key: 'Enter' });
        advance(0);
        expect(document.activeElement).toBe(suggestionsLink());

        // The blur the focus move caused must not close the tooltip.
        fireEvent.blur(chip(), { relatedTarget: suggestionsLink() });
        advance(LEAVE_TRIGGER_DELAY_MS + EXIT_MS);
        expect(tooltip()).toBeInTheDocument();

        // Escape from the link closes and hands focus back to the chip
        // without reopening it.
        fireEvent.keyDown(suggestionsLink(), { key: 'Escape' });
        expect(document.activeElement).toBe(chip());
        advance(EXIT_MS);
        expect(tooltip()).not.toBeInTheDocument();

        // Tabbing out of the link closes.
        fireEvent.keyDown(chip(), { key: ' ' });
        advance(0);
        expect(document.activeElement).toBe(suggestionsLink());
        const elsewhere = screen.getByRole('button', { name: 'Elsewhere' });
        fireEvent.blur(suggestionsLink(), { relatedTarget: elsewhere });
        advance(EXIT_MS);
        expect(tooltip()).not.toBeInTheDocument();
    });

    test('a press on the link after the chip was clicked does not close it', () => {
        renderWithProviders(<BetaChipWithWhyBetaTooltip />);

        chip().focus();
        fireEvent.click(chip());
        expect(tooltip()).toBeInTheDocument();

        // Pressing the link blurs the chip; in Safari that blur carries no
        // relatedTarget. The press itself must keep the tooltip open until
        // the click lands.
        fireEvent.mouseDown(suggestionsLink());
        fireEvent.blur(chip(), { relatedTarget: null });
        advance(LEAVE_TRIGGER_DELAY_MS + EXIT_MS);
        expect(tooltip()).toBeInTheDocument();

        fireEvent.mouseUp(suggestionsLink());
        fireEvent.click(suggestionsLink());
        expect(tooltip()).toBeInTheDocument();
    });

    test('a tap on the chip opens the tooltip and a press elsewhere closes it', () => {
        renderWithProviders(
            <div>
                <p>Elsewhere</p>
                <BetaChipWithWhyBetaTooltip />
            </div>,
        );

        fireEvent.click(chip());
        expect(tooltip()).toBeInTheDocument();

        // A press inside the tooltip (on its link) leaves it open.
        fireEvent.touchStart(
            screen.getByRole('link', { name: WHY_BETA_LINK_TEXT }),
        );
        advance(EXIT_MS);
        expect(tooltip()).toBeInTheDocument();

        fireEvent.touchStart(screen.getByText('Elsewhere'));
        advance(EXIT_MS);
        expect(tooltip()).not.toBeInTheDocument();
    });
});
