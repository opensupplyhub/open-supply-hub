import COLOURS from '../../../../util/COLOURS';

const tablePropertyStyles = () =>
    Object.freeze({
        container: {
            marginBottom: '16px',
        },
        title: {
            fontWeight: '700',
            marginBottom: '8px',
            fontSize: '14px',
        },
        scroller: {
            overflowX: 'auto',
            marginBottom: '8px',
            WebkitOverflowScrolling: 'touch',
        },
        table: {
            borderCollapse: 'collapse',
            width: '100%',
            fontSize: 'inherit',
            lineHeight: 1.3,
        },
        corner: {
            padding: 0,
        },
        columnHeader: {
            textAlign: 'right',
            fontWeight: 600,
            color: COLOURS.DARK_SLATE_GREY,
            // No top padding: the card already pads the value away from
            // its title, and the header text sits right-aligned, so any
            // more reads as an empty band under the title.
            padding: '0 8px 4px',
            whiteSpace: 'nowrap',
            borderBottom: `1px solid ${COLOURS.GREY}`,
        },
        rowLabel: {
            textAlign: 'left',
            fontWeight: 600,
            color: COLOURS.DARK_SLATE_GREY,
            padding: '4px 8px 4px 0',
            verticalAlign: 'top',
            borderBottom: `1px solid ${COLOURS.LIGHT_BORDER_GREY}`,
        },
        cell: {
            textAlign: 'right',
            padding: '4px 8px',
            whiteSpace: 'nowrap',
            verticalAlign: 'top',
            fontVariantNumeric: 'tabular-nums',
            borderBottom: `1px solid ${COLOURS.LIGHT_BORDER_GREY}`,
        },
    });

export default tablePropertyStyles;
