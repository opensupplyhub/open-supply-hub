import COLOURS from '../../../../util/COLOURS';

const whyBetaTooltipStyles = theme => {
    const spacing = theme.spacing.unit ?? 8;
    return Object.freeze({
        // The chip itself stays the presentational Shared/BetaChip; this
        // wrapper is the hover, focus and tap target around it. A help
        // cursor is the only cue that it holds more (OSDEV-3940 decision).
        trigger: Object.freeze({
            display: 'inline-flex',
            cursor: 'help',
            borderRadius: 9999,
        }),
        // Read by screen readers, never seen: the live region that
        // announces the card's text when the chip is activated.
        srOnly: Object.freeze({
            position: 'absolute',
            width: '1px',
            height: '1px',
            padding: 0,
            margin: '-1px',
            overflow: 'hidden',
            clip: 'rect(0, 0, 0, 0)',
            whiteSpace: 'nowrap',
            border: 0,
        }),
        popper: Object.freeze({
            opacity: 1,
        }),
        // The look of the "Why beta?" card this tooltip replaces.
        tooltip: Object.freeze({
            backgroundColor: COLOURS.BETA_CARD_BG,
            color: COLOURS.WHITE,
            borderRadius: '8px',
            padding: `${spacing * 3}px`,
            maxWidth: '520px',
            fontSize: '1rem',
        }),
        title: Object.freeze({
            color: COLOURS.WHITE,
            fontSize: '1rem',
            fontWeight: 700,
            marginBottom: spacing,
        }),
        body: Object.freeze({
            color: COLOURS.WHITE,
            fontSize: '1rem',
            lineHeight: 1.5,
            marginBottom: spacing * 1.5,
        }),
        link: Object.freeze({
            color: COLOURS.BETA_CARD_LINK,
            fontSize: '1rem',
            textDecoration: 'underline',
            '&:hover': Object.freeze({
                color: COLOURS.WHITE,
            }),
        }),
    });
};

export default whyBetaTooltipStyles;
