import COLOURS from '../../../util/COLOURS';
import claimDataContainerStyles from '../ClaimSection/ClaimDataContainer/styles';

/*
One flat blue for completeness at every level: never the green reserved for
claimed status, and never a red/amber/green scale, which would read as a
grade.
*/
const ACCENT = COLOURS.MATERIAL_BLUE;
const ACCENT_TINT = COLOURS.EXTRA_LIGHT_BLUE;
const TRACK = COLOURS.ACCENT_GREY;

const BAR_HEIGHTS = Object.freeze([7, 11, 15]);

export default theme => {
    const sectionStyles = claimDataContainerStyles(theme);
    const spacing = theme.spacing.unit ?? 8;
    return Object.freeze({
        container: sectionStyles.container,
        header: sectionStyles.header,
        headerOpen: sectionStyles.headerOpen,
        headerLeft: Object.freeze({
            ...sectionStyles.headerLeft,
            flexWrap: 'wrap',
        }),
        headerRight: sectionStyles.headerRight,
        title: sectionStyles.title,
        toggleLabel: sectionStyles.toggleLabel,
        chevron: sectionStyles.chevron,
        panel: Object.freeze({
            padding: '20px',
        }),
        sections: Object.freeze({
            display: 'flex',
            flexDirection: 'column',
            gap: `${spacing * 2}px`,
        }),
        /*
        The Beta chip's wrapper would otherwise take the line height of its
        text (taller than the chip), which sits the chip low in its row.
        */
        headerBeta: Object.freeze({
            display: 'inline-flex',
            alignItems: 'center',
        }),
        levelsInfoTrigger: Object.freeze({
            display: 'inline-flex',
            alignItems: 'center',
        }),
        // Same size and colour as the Operational Details info icon.
        levelsInfoIcon: Object.freeze({
            fontSize: '1.25rem',
            color: theme.palette.text.secondary,
            cursor: 'pointer',
        }),
        levelsInfoList: Object.freeze({
            margin: `${spacing}px 0 0`,
            paddingLeft: spacing * 2,
            '& li + li': {
                marginTop: spacing * 0.5,
            },
        }),
        headerMeta: Object.freeze({
            fontSize: '0.875rem',
            color: theme.palette.text.secondary,
        }),
        indicator: Object.freeze({
            display: 'inline-flex',
            alignItems: 'center',
            gap: `${spacing}px`,
        }),
        indicatorLabel: Object.freeze({
            fontSize: '0.875rem',
            fontWeight: 600,
            color: theme.palette.text.secondary,
        }),
        levelName: Object.freeze({
            fontSize: '0.75rem',
            fontWeight: 700,
            color: ACCENT,
            backgroundColor: ACCENT_TINT,
            borderRadius: '4px',
            padding: '1px 7px',
            whiteSpace: 'nowrap',
        }),
        bars: Object.freeze({
            display: 'inline-flex',
            alignItems: 'flex-end',
            gap: '2px',
            flex: 'none',
        }),
        bar: Object.freeze({
            display: 'block',
            width: '4px',
            borderRadius: '1px',
            backgroundColor: TRACK,
        }),
        barFilled: Object.freeze({
            backgroundColor: ACCENT,
        }),
        ...BAR_HEIGHTS.reduce(
            (acc, height, index) => ({
                ...acc,
                [`barHeight${index + 1}`]: Object.freeze({
                    height: `${height}px`,
                }),
            }),
            {},
        ),

        breakdown: Object.freeze({
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(240px, 1fr))',
            gap: '10px 30px',
            margin: 0,
            padding: 0,
            listStyle: 'none',
        }),
        component: Object.freeze({
            display: 'grid',
            gridTemplateColumns: '1fr auto',
            gap: '2px 12px',
            alignItems: 'baseline',
            padding: '5px 0',
        }),
        // Matches the sidebar's grey copy ("Ways you can improve data…").
        componentName: Object.freeze({
            fontSize: '1rem',
            color: theme.palette.text.secondary,
        }),
        componentInfoIcon: Object.freeze({
            fontSize: '1rem',
            marginLeft: '4px',
            verticalAlign: 'text-bottom',
            color: theme.palette.text.secondary,
        }),
        componentValue: Object.freeze({
            fontSize: '0.875rem',
            fontWeight: 600,
            fontVariantNumeric: 'tabular-nums',
        }),
        componentTrack: Object.freeze({
            gridColumn: '1 / -1',
            height: '6px',
            borderRadius: '3px',
            backgroundColor: TRACK,
            overflow: 'hidden',
        }),
        componentFill: Object.freeze({
            height: '100%',
            borderRadius: '3px',
            backgroundColor: ACCENT,
        }),
        // The score leads the level description on one line, sharing its
        // baseline, rather than standing alone as a heading.
        totalLine: Object.freeze({
            display: 'flex',
            alignItems: 'baseline',
            gap: `${spacing * 1.5}px`,
            marginBottom: spacing * 2,
            paddingBottom: spacing * 2,
            borderBottom: `1px solid ${COLOURS.ACCENT_GREY}`,
        }),
        levelDescription: Object.freeze({
            flex: 1,
            minWidth: 0,
            margin: 0,
            fontSize: '1rem',
            color: theme.palette.text.primary,
        }),
        totalValue: Object.freeze({
            flex: 'none',
            fontSize: '1.25rem',
            fontWeight: 700,
            lineHeight: 1.2,
            fontVariantNumeric: 'tabular-nums',
        }),
        // Matches the sidebar's grey copy ("Ways you can improve data…").
        note: Object.freeze({
            fontSize: '1rem',
            color: theme.palette.text.secondary,
            margin: 0,
        }),
        // Matches the sidebar's "Suggest Correction" action label.
        calculationNote: Object.freeze({
            marginBottom: spacing * 1.5,
        }),
        subheading: Object.freeze({
            margin: `0 0 ${spacing * 1.5}px`,
            fontSize: '1.15rem',
            fontWeight: 500,
            color: theme.palette.text.primary,
        }),
        strengthen: Object.freeze({
            marginTop: spacing * 3,
            paddingTop: spacing * 3,
            borderTop: `1px solid ${COLOURS.ACCENT_GREY}`,
        }),

        steps: Object.freeze({
            display: 'grid',
            gridTemplateColumns: 'repeat(3, minmax(0, 1fr))',
            gap: `${spacing * 2}px`,
            margin: `${spacing * 1.5}px 0 0`,
            padding: 0,
            listStyle: 'none',
            [theme.breakpoints.down('sm')]: {
                gridTemplateColumns: '1fr',
            },
        }),
        step: Object.freeze({
            display: 'flex',
            flexDirection: 'column',
            gap: `${spacing}px`,
            padding: `${spacing * 2}px`,
            border: `1px solid ${COLOURS.ACCENT_GREY}`,
            borderRadius: '4px',
        }),
        stepActorIcon: Object.freeze({
            fontSize: '1rem',
        }),
        stepActor: Object.freeze({
            display: 'inline-flex',
            alignItems: 'center',
            gap: '4px',
            alignSelf: 'flex-start',
            marginTop: 'auto',
            fontSize: '0.75rem',
            fontWeight: 600,
            borderRadius: '4px',
            padding: '2px 8px',
            whiteSpace: 'nowrap',
        }),
        stepActor_facility: Object.freeze({
            color: ACCENT,
            backgroundColor: ACCENT_TINT,
        }),
        stepActor_network: Object.freeze({
            color: COLOURS.DARK_SLATE_GREY,
            backgroundColor: COLOURS.ACCENT_GREY,
        }),
        stepText: Object.freeze({
            fontSize: '1rem',
            fontWeight: 600,
        }),
        // Matches the sidebar's grey copy ("Ways you can improve data…").
        stepDetail: Object.freeze({
            fontSize: '1rem',
            color: theme.palette.text.secondary,
        }),
    });
};
