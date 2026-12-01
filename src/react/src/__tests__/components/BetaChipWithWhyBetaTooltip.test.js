import React from 'react';
import { act, createEvent, fireEvent, screen } from '@testing-library/react';
import renderWithProviders from '../../util/testUtils/renderWithProviders';
import BetaChipWithWhyBetaTooltip from '../../components/ProductionLocation/PartnerSection/WhyBetaTooltip/BetaChipWithWhyBetaTooltip';
import IconComponent from '../../components/Shared/IconComponent/IconComponent';
import { BETA_CHIP_TEXT } from '../../components/Shared/BetaChip/BetaChip';
import {
    WHY_BETA_TITLE,
    WHY_BETA_BODY,
    WHY_BETA_LINK_TEXT,
    WHY_BETA_LINK_HREF,
    WHY_BETA_ENTER_DELAY_MS,
    TAP_SLOP_PX,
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

// A touch event carrying one finger at (x, y); jsdom's constructor
// does not take `touches`. Returns false when a handler cancelled it.
const touch = (type, element, x, y) => {
    const event = createEvent[type](element);
    const point = [{ clientX: x, clientY: y }];
    Object.defineProperty(event, 'touches', { value: point });
    Object.defineProperty(event, 'changedTouches', { value: point });
    return fireEvent(element, event);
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

    test('the chip is a disclosure button: Enter toggles it, focus stays, the text is announced', () => {
        renderWithProviders(<BetaChipWithWhyBetaTooltip />);
        const announcement = () => screen.getByTestId('why-beta-announcement');

        expect(chip()).toHaveAttribute('tabindex', '0');
        expect(chip()).toHaveAttribute('role', 'button');
        expect(chip()).toHaveAttribute('aria-expanded', 'false');
        expect(announcement()).toHaveAttribute('aria-live', 'polite');
        expect(announcement()).toHaveTextContent('');

        chip().focus();
        expect(tooltip()).not.toBeInTheDocument();
        expect(chip()).toHaveAttribute('aria-expanded', 'false');

        fireEvent.keyDown(chip(), { key: 'Enter' });
        expect(tooltip()).toBeInTheDocument();
        expect(chip()).toHaveAttribute('aria-expanded', 'true');
        // Focus stays on the chip, and the card's text is announced.
        expect(document.activeElement).toBe(chip());
        expect(announcement()).toHaveTextContent(
            `${WHY_BETA_TITLE} ${WHY_BETA_BODY}`,
        );
        // The tooltip relationship is aria-describedby (set by
        // Material-UI), not aria-controls.
        expect(chip()).toHaveAttribute('aria-describedby', expect.any(String));
        expect(chip()).not.toHaveAttribute('aria-controls');

        // A second press collapses it, as the button's state promises,
        // and the announcement is cleared for the next time.
        fireEvent.keyDown(chip(), { key: 'Enter' });
        expect(chip()).toHaveAttribute('aria-expanded', 'false');
        expect(document.activeElement).toBe(chip());
        expect(announcement()).toHaveTextContent('');
        advance(EXIT_MS);
        expect(tooltip()).not.toBeInTheDocument();

        // Escape closes too, and a click toggles like Enter.
        fireEvent.keyDown(chip(), { key: ' ' });
        expect(chip()).toHaveAttribute('aria-expanded', 'true');
        fireEvent.keyDown(document, { key: 'Escape' });
        expect(chip()).toHaveAttribute('aria-expanded', 'false');
        expect(document.activeElement).toBe(chip());
        fireEvent.click(chip());
        expect(chip()).toHaveAttribute('aria-expanded', 'true');
        fireEvent.click(chip());
        expect(chip()).toHaveAttribute('aria-expanded', 'false');

        // A hover open says nothing: only activation is announced.
        hoverChip();
        expect(tooltip()).toBeInTheDocument();
        expect(announcement()).toHaveTextContent('');
    });
    test('Tab from the open chip moves into the link; Escape and Shift+Tab return to the chip, Tab moves on past it', () => {
        renderWithProviders(
            <div>
                <button type="button">Elsewhere</button>
                <BetaChipWithWhyBetaTooltip />
            </div>,
        );
        const openFromKeyboard = () => {
            chip().focus();
            fireEvent.keyDown(chip(), { key: 'Enter' });
            expect(document.activeElement).toBe(chip());
        };

        // Tab from the open chip goes into the card rather than past it
        // (fireEvent returns false when the default move was prevented).
        openFromKeyboard();
        expect(fireEvent.keyDown(chip(), { key: 'Tab' })).toBe(false);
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

        // Tab from the link closes and puts focus on the chip, leaving
        // the key's default move to run from there, so the browser
        // carries focus on to whatever follows the chip rather than off
        // the end of the document.
        openFromKeyboard();
        fireEvent.keyDown(chip(), { key: 'Tab' });
        expect(document.activeElement).toBe(suggestionsLink());
        expect(fireEvent.keyDown(suggestionsLink(), { key: 'Tab' })).toBe(
            true,
        );
        expect(document.activeElement).toBe(chip());
        advance(EXIT_MS);
        expect(tooltip()).not.toBeInTheDocument();

        // Shift+Tab closes and stays on the chip: its default is
        // prevented, or it would move on backwards from there.
        openFromKeyboard();
        fireEvent.keyDown(chip(), { key: 'Tab' });
        expect(
            fireEvent.keyDown(suggestionsLink(), { key: 'Tab', shiftKey: true }),
        ).toBe(false);
        expect(document.activeElement).toBe(chip());
        advance(EXIT_MS);
        expect(tooltip()).not.toBeInTheDocument();

        // Shift+Tab from the chip itself is left alone (it closes through
        // the blur), and Tab from a closed chip moves on as usual.
        openFromKeyboard();
        expect(
            fireEvent.keyDown(chip(), { key: 'Tab', shiftKey: true }),
        ).toBe(true);
        fireEvent.keyDown(document, { key: 'Escape' });
        expect(fireEvent.keyDown(chip(), { key: 'Tab' })).toBe(true);

        // Focus leaving the link any other way closes it too.
        openFromKeyboard();
        fireEvent.keyDown(chip(), { key: 'Tab' });
        const elsewhere = screen.getByRole('button', { name: 'Elsewhere' });
        fireEvent.blur(suggestionsLink(), { relatedTarget: elsewhere });
        advance(EXIT_MS);
        expect(tooltip()).not.toBeInTheDocument();
    });
    test('tabbing off the chip closes the tooltip', () => {
        renderWithProviders(
            <div>
                <BetaChipWithWhyBetaTooltip />
                <button type="button">Next</button>
            </div>,
        );

        chip().focus();
        fireEvent.click(chip());
        expect(tooltip()).toBeInTheDocument();

        fireEvent.blur(chip(), {
            relatedTarget: screen.getByRole('button', { name: 'Next' }),
        });
        advance(LEAVE_TRIGGER_DELAY_MS + EXIT_MS);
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

    test('a cancelled touch inside the tooltip no longer holds it open', () => {
        renderWithProviders(<BetaChipWithWhyBetaTooltip />);

        chip().focus();
        fireEvent.click(chip());

        // The browser took the touch over (a scroll): touchcancel, never
        // touchend. The press is over, so a blur afterwards closes.
        fireEvent.touchStart(suggestionsLink());
        fireEvent.touchCancel(suggestionsLink());
        fireEvent.blur(chip(), { relatedTarget: null });
        advance(LEAVE_TRIGGER_DELAY_MS + EXIT_MS);
        expect(tooltip()).not.toBeInTheDocument();
    });

    test("a press on the tooltip's padding, outside the text, keeps it open", () => {
        renderWithProviders(<BetaChipWithWhyBetaTooltip />);

        chip().focus();
        fireEvent.click(chip());
        // The padded card is the Material-UI element around the content.
        const card = tooltip().parentElement;
        expect(card).not.toBe(popper());

        fireEvent.mouseDown(card);
        fireEvent.blur(chip(), { relatedTarget: null });
        advance(LEAVE_TRIGGER_DELAY_MS + EXIT_MS);
        expect(tooltip()).toBeInTheDocument();
        fireEvent.mouseUp(card);

        fireEvent.touchStart(card);
        advance(EXIT_MS);
        expect(tooltip()).toBeInTheDocument();
    });

    test('a tap on the chip opens the tooltip and a press elsewhere closes it', () => {
        renderWithProviders(
            <div>
                <p>Elsewhere</p>
                <BetaChipWithWhyBetaTooltip />
            </div>,
        );

        // A tap is handled from its touch events, since iOS Safari does
        // not promise a click on a span. The touchend is cancelled so the
        // click the browser would synthesise does not toggle it again or
        // land on the link.
        touch('touchStart', chip(), 100, 100);
        expect(touch('touchEnd', chip(), 100, 100)).toBe(false);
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
        expect(chip()).not.toHaveAttribute('aria-describedby');

        // A finger that drifts a little is still a tap.
        touch('touchStart', chip(), 100, 100);
        touch('touchMove', chip(), 100 + TAP_SLOP_PX - 1, 100);
        touch('touchEnd', chip(), 100 + TAP_SLOP_PX - 1, 100);
        expect(chip()).toHaveAttribute('aria-describedby', expect.any(String));

        // A second tap closes it.
        touch('touchStart', chip(), 100, 100);
        touch('touchEnd', chip(), 100, 100);
        expect(chip()).not.toHaveAttribute('aria-describedby');

        // A touch that moves further is a scroll, not a tap.
        touch('touchStart', chip(), 100, 100);
        touch('touchMove', chip(), 100, 100 + TAP_SLOP_PX + 1);
        touch('touchEnd', chip(), 100, 100 + TAP_SLOP_PX + 1);
        expect(chip()).not.toHaveAttribute('aria-describedby');
    });

    test('a close by any means returns focus to the chip when focus was in the tooltip', () => {
        renderWithProviders(<BetaChipWithWhyBetaTooltip />);

        chip().focus();
        fireEvent.keyDown(chip(), { key: 'Enter' });
        fireEvent.keyDown(chip(), { key: 'Tab' });
        expect(document.activeElement).toBe(suggestionsLink());

        // The pointer crosses the chip and leaves: the hover close.
        fireEvent.mouseEnter(chip());
        fireEvent.mouseLeave(chip());
        advance(LEAVE_TRIGGER_DELAY_MS);
        expect(document.activeElement).toBe(chip());
        advance(EXIT_MS);
        expect(tooltip()).not.toBeInTheDocument();
    });

    test('a hover-only tooltip opening elsewhere leaves it open', () => {
        renderWithProviders(
            <div>
                <BetaChipWithWhyBetaTooltip />
                <IconComponent title="About this section" data-testid="info" />
            </div>,
        );

        chip().focus();
        fireEvent.keyDown(chip(), { key: 'Enter' });
        fireEvent.keyDown(chip(), { key: 'Tab' });
        expect(document.activeElement).toBe(suggestionsLink());

        // The section info icon takes no part in the one-open rule.
        fireEvent.mouseEnter(screen.getByTestId('info'));
        expect(screen.getByText('About this section')).toBeInTheDocument();
        advance(EXIT_MS);
        expect(tooltip()).toBeInTheDocument();
        expect(document.activeElement).toBe(suggestionsLink());
    });

    test('only one tooltip is open at a time', () => {
        renderWithProviders(
            <div>
                <BetaChipWithWhyBetaTooltip />
                <BetaChipWithWhyBetaTooltip />
            </div>,
        );
        const [first, second] = screen.getAllByTestId('why-beta-chip');

        // Opened from the keyboard, the first chip gets no mouseleave when
        // the pointer goes to the second.
        first.focus();
        fireEvent.keyDown(first, { key: 'Enter' });
        expect(first).toHaveAttribute('aria-describedby', expect.any(String));

        fireEvent.mouseEnter(second);
        advance(WHY_BETA_ENTER_DELAY_MS);
        expect(second).toHaveAttribute('aria-describedby', expect.any(String));
        expect(first).not.toHaveAttribute('aria-describedby');
        advance(EXIT_MS);
        expect(screen.getAllByTestId('why-beta-tooltip')).toHaveLength(1);
    });
});
