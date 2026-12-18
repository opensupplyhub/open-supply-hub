import { OARColor, HEADER_HEIGHT } from './constants';
import COLOURS from './COLOURS';
import { multiValueBackgroundHandler } from './util';

export const formValidationErrorMessageStyle = Object.freeze({
    color: 'red',
    fontSize: '16px',
    fontWeight: '500',
    paddingLeft: '1.5rem',
    paddingBottom: '1rem',
});

export const listTableCellStyles = Object.freeze({
    rowIndexStyles: Object.freeze({
        fontSize: '16px',
        padding: '10px 24px',
    }),
    countryNameStyles: Object.freeze({
        fontSize: '16px',
        padding: '10px 24px',
    }),
    nameCellStyles: Object.freeze({
        fontSize: '16px',
        padding: '10px 24px',
    }),
    errorTextStyles: Object.freeze({
        color: 'red',
        whiteSpace: 'pre-wrap',
    }),
    addressCellStyles: Object.freeze({
        fontSize: '16px',
        padding: '10px 24px',
        wordBreak: 'break-word',
    }),
    statusCellStyles: Object.freeze({
        fontSize: '16px',
        padding: '10px 24px',
        width: '300px',
    }),
    compareCellStyles: Object.freeze({
        fontSize: '16px',
        padding: '10px 24px',
        borderColor: '#f3f3f3',
    }),
    headerCellStyles: Object.freeze({
        fontSize: '16px',
        padding: '10px 24px',
        color: 'black',
    }),
    noMergeCellStyles: Object.freeze({
        fontSize: '16px',
        padding: '10px 24px',
        borderColor: '#f3f3f3',
    }),
    badgeCellStyles: Object.freeze({
        padding: '15px 0',
        textAlign: 'right',
    }),
});

export const confirmRejectMatchRowStyles = Object.freeze({
    cellStyles: Object.freeze({
        marginTop: '3px',
        marginBottom: '3px',
        display: 'flex',
        flexDirection: 'column',
    }),
    cellOverflowStyles: Object.freeze({
        textOverflow: 'ellipsis',
        overflow: 'hidden',
    }),
    cellRowStyles: Object.freeze({
        minHeight: '55px',
        display: 'flex',
        alignItems: 'top',
        maxWidth: '400px',
        whiteSpace: 'nowrap',
        overflow: 'hidden',
        textOverflow: 'hidden',
    }),
    cellSubtitleStyles: Object.freeze({
        display: 'flex',
        alignItems: 'center',
        maxWidth: '400px',
    }),
    errorCellRowStyles: Object.freeze({
        display: 'flex',
        alignItems: 'center',
        color: 'red',
    }),
    cellHiddenHRStyles: Object.freeze({
        color: '#fff',
        borderTop: 'transparent',
    }),
    cellHRStyles: Object.freeze({}),
    cellActionStyles: Object.freeze({
        display: 'flex',
        width: '200px',
        marginRight: '10px',
        alignItems: 'center',
        justifyContent: 'space-between',
    }),
});

export const filterSidebarStyles = Object.freeze({
    controlPanelContentStyles: Object.freeze({
        height: 'inherit',
        overflow: 'auto',
    }),
});

export const makeFilterStyles = theme =>
    Object.freeze({
        inputLabelStyle: Object.freeze({
            fontFamily: theme.typography.fontFamily,
            fontSize: '18px',
            fontWeight: 700,
            color: '#000',
            padding: '0.5rem 0',
            display: 'flex',
            alignContent: 'center',
        }),
        selectStyle: Object.freeze({
            fontFamily: theme.typography.fontFamily,
        }),
        searchInput: Object.freeze({
            backgroundColor: '#fff',
            paddingLeft: 0,
            borderRadius: 0,
            paddingRight: 0,
        }),
        notchedOutline: Object.freeze({
            borderRadius: 0,
        }),
        searchAdornment: Object.freeze({
            padding: 0,
        }),
    });

export const togglePasswordFieldStyles = () =>
    Object.freeze({
        label: Object.freeze({
            marginBottom: '8px',
            opacity: 1,
            color: '#000000',
            fontSize: '14px',
            fontWeight: 900,
            letterSpacing: '0.5px',
            lineHeight: '14px',
            textTransform: 'uppercase',
        }),
        wrapper: Object.freeze({
            marginTop: '8px',
            boxSizing: 'border-box',
            border: '1px solid #D6D8DD',
            position: 'relative',
        }),
        input: Object.freeze({
            padding: '8px 56px 11px 16px',
            fontSize: '16px',
        }),
        inputFocused: Object.freeze({
            border: '1px solid #3d2f8c',
            boxShadow: '0px 0px 8px -1px rgba(12, 70, 225,0.5)',
        }),
        adornment: Object.freeze({
            maxHeight: '2.375em',
            position: 'absolute',
            top: 0,
            right: 0,
        }),
        adornmentPositionEnd: {
            margin: 0,
        },
        button: Object.freeze({
            padding: '8px',
        }),
    });

export const claimAFacilityFormStyles = Object.freeze({
    textFieldStyles: Object.freeze({
        width: '95%',
        padding: '10px 0 10px',
    }),
    inputGroupStyles: Object.freeze({
        width: '100%',
        padding: '5px 0 5px',
    }),
    asideStyles: Object.freeze({
        padding: '5px 20px 5px 0',
    }),
});

export const FILTER_MULTI_VALUE_REMOVE_COLORS = Object.freeze({
    dangerLight: '#FFBDAD',
    danger: '#DE350B',
    label: 'hsl(0, 0%, 20%)',
});

export const filterMultiValueLabelStyle = Object.freeze({
    borderRadius: '2px',
    color: FILTER_MULTI_VALUE_REMOVE_COLORS.label,
    fontFamily: 'Darker Grotesque, sans-serif',
    fontSize: '14px',
    fontWeight: 700,
    lineHeight: '16px',
    overflow: 'hidden',
    padding: '3px',
    paddingLeft: '6px',
    textOverflow: 'ellipsis',
    whiteSpace: 'nowrap',
});

export const filterMultiValueRemoveStyle = Object.freeze({
    alignItems: 'center',
    borderRadius: '2px',
    cursor: 'pointer',
    display: 'flex',
    paddingLeft: '4px',
    paddingRight: '4px',
    ':hover': Object.freeze({
        backgroundColor: FILTER_MULTI_VALUE_REMOVE_COLORS.dangerLight,
        color: FILTER_MULTI_VALUE_REMOVE_COLORS.danger,
    }),
});

export const makeFilterMultiValueChipStyles = (origin = null) =>
    Object.freeze({
        chip: Object.freeze({
            display: 'flex',
            alignItems: 'center',
            margin: '2px',
            minWidth: 0,
            maxWidth: '100%',
            background: multiValueBackgroundHandler('', origin),
            borderRadius: '100px',
            paddingLeft: '5px',
            paddingRight: '5px',
        }),
        chipLabel: filterMultiValueLabelStyle,
        chipRemove: Object.freeze({
            ...filterMultiValueRemoveStyle,
            border: 'none',
            background: 'transparent',
            color: FILTER_MULTI_VALUE_REMOVE_COLORS.label,
            flexShrink: 0,
            '&:hover': filterMultiValueRemoveStyle[':hover'],
        }),
    });

export const makeSelectFilterStyles = (windowWidth, origin, color = OARColor) =>
    Object.freeze({
        multiValue: Object.freeze((provided, state) => {
            const backgroundColor = multiValueBackgroundHandler(
                state.data.value,
                origin,
            );
            return {
                ...provided,
                background: backgroundColor,
                borderRadius: '100px',
                fontFamily: 'Darker Grotesque',
                fontWeight: 700,
                fontSize: '14px',
                lineHeight: '16px',
                paddingLeft: '5px',
                paddingRight: '5px',
            };
        }),
        multiValueLabel: Object.freeze(provided => ({
            ...provided,
            ...filterMultiValueLabelStyle,
        })),
        multiValueRemove: Object.freeze(provided => ({
            ...provided,
            ...filterMultiValueRemoveStyle,
        })),
        control: Object.freeze((provided, state) => {
            const isInUse = state.isFocused || state.menuIsOpen;
            return {
                ...provided,
                borderRadius: 0,
                '*': {
                    boxShadow: 'none !important',
                },
                boxShadow: 'none',
                borderColor: isInUse ? color : provided.borderColor,
                '&:hover': {
                    borderColor: isInUse ? color : provided.borderColor,
                },
            };
        }),
        clearIndicator: Object.freeze(provided => ({
            ...provided,
            padding:
                windowWidth > 699 && windowWidth < 900 ? 0 : provided.padding,
        })),
    });

export const makeNestedSelectFilterStyles = Object.freeze({
    group: provided =>
        Object.freeze({
            ...provided,
            padding: '0',
        }),
    groupHeading: (provided, state) =>
        Object.freeze({
            ...provided,
            color: 'black',
            display: 'flex',
            alignItems: 'center',
            gap: '5px',
            margin: '0',
            padding: '5px 12px',
            '&:hover': {
                backgroundColor: state.theme.colors.primary25,
            },
        }),
    option: (provided, state) =>
        Object.freeze({
            ...provided,
            padding: '1px 12px 1px 55px',
            backgroundColor: state.isFocused
                ? 'transparent'
                : provided.backgroundColor,
            '&:hover': {
                backgroundColor: state.theme.colors.primary25,
            },
        }),
});

export const makeCustomGroupHeadingStyles = Object.freeze({
    groupHeadingIconButton: Object.freeze({
        display: 'flex',
        padding: 0,
    }),
    groupHeadingButtonBase: Object.freeze({
        display: 'flex',
        justifyContent: 'flex-start',
        textAlign: 'left',
        width: '100%',
        fontWeight: 700,
        fontSize: '16px',
        cursor: 'default',
    }),
});

export const makeCustomDropdownIndicatorStyles = Object.freeze({
    dropdownIndicator: Object.freeze({
        display: 'flex',
        marginRight: '0.5em',
    }),
});

export const makeContributeProductionLocationStyles = theme =>
    Object.freeze({
        mainContainerStyles: Object.freeze({
            background: theme.palette.background.grey,
            padding: '48px 5% 120px 5%',
        }),
        titleStyles: Object.freeze({
            fontWeight: theme.typography.fontWeightExtraBold,
            fontSize: '56px',
            lineHeight: '60px',
        }),
        tabsContainerStyles: Object.freeze({
            flexGrow: 1,
            marginTop: '48px',
        }),
        tabsIndicatorStyles: Object.freeze({
            backgroundColor: theme.palette.primary.main,
            height: '4px',
        }),
        tabRootStyles: Object.freeze({
            textTransform: 'initial',
            fontSize: '18px',
            fontWeight: theme.typography.fontWeightSemiBold,
            width: '100%',
            maxWidth: '300px',
            borderBottom: `1px solid ${COLOURS.NEAR_BLACK}`,
            paddingBottom: '16px',
            '&$tabSelectedStyles': {
                fontWeight: theme.typography.fontWeightExtraBold,
            },
        }),
        tabLabelContainerStyles: Object.freeze({
            padding: '0 24px',
        }),
        tabSelectedStyles: Object.freeze({}),
    });

export const makeSearchByOsIdTabStyles = theme =>
    Object.freeze({
        helperTextContainerStyles: Object.freeze({
            display: 'flex',
            alignItems: 'center',
            gap: '4px',
        }),
        infoIconStyles: Object.freeze({
            fontSize: '16px',
            verticalAlign: 'middle',
        }),
        helperTextStyles: Object.freeze({
            fontSize: '16px',
            fontWeight: theme.typography.fontWeightSemiBold,
            color: COLOURS.DARK_GREY,
        }),
        instructionTextStyles: Object.freeze({
            fontSize: '18px',
            fontWeight: theme.typography.fontWeightSemiBold,
            margin: '24px 0 32px 0',
        }),
        searchContainerStyles: Object.freeze({
            display: 'flex',
            flexDirection: 'column',
            padding: '40px 110px',
            borderRadius: '0',
            boxShadow: 'none',
        }),
        mainTitleStyles: Object.freeze({
            fontSize: '36px',
            fontWeight: theme.typography.fontWeightSemiBoldPlus,
        }),
        subTitleStyles: Object.freeze({
            fontSize: '21px',
            fontWeight: theme.typography.fontWeightSemiBold,
            margin: '8px 0 24px 0',
        }),
        textFieldStyles: Object.freeze({
            maxWidth: '528px',
        }),
        searchInputStyles: Object.freeze({
            fontSize: '18px',
            fontWeight: theme.typography.fontWeightSemiBold,
            lineHeight: '22px',
            padding: '16px',
        }),
        notchedOutlineStyles: Object.freeze({
            borderRadius: 0,
        }),
        buttonLabel: Object.freeze({
            fontSize: '18px',
            lineHeight: '20px',
            fontWeight: theme.typography.fontWeightExtraBold,
        }),
        buttonStyles: Object.freeze({
            width: '200px',
            borderRadius: '0',
            textTransform: 'none',
            backgroundColor: theme.palette.action.main,
            marginTop: '26px',
            color: theme.palette.common.black,
            '&:hover': {
                backgroundColor: theme.palette.action.dark,
            },
        }),
    });

export const makeSearchByOsIdResultStyles = theme =>
    Object.freeze({
        circularProgressContainerStyles: Object.freeze({
            display: 'flex',
            justifyContent: 'center',
            alignItems: 'center',
            height: `calc(100vh - ${HEADER_HEIGHT}px)`,
        }),
        mainContainerStyles: Object.freeze({
            backgroundColor: theme.palette.background.grey,
            padding: '48px 5% 120px 5%',
        }),
        mainTitleStyles: Object.freeze({
            fontWeight: theme.typography.fontWeightExtraBold,
            fontSize: '56px',
            lineHeight: '60px',
            margin: '40px 0 48px 0',
        }),
        resultContainerStyles: Object.freeze({
            display: 'flex',
            flexDirection: 'column',
            padding: '40px 110px',
            borderRadius: '0',
            boxShadow: 'none',
        }),
        resultTitleStyles: Object.freeze({
            fontSize: '36px',
            fontWeight: theme.typography.fontWeightSemiBoldPlus,
            lineHeight: '44px',
            marginBottom: '24px',
        }),
    });

export const makeSearchByOsIdNotFoundResultStyles = theme =>
    Object.freeze({
        resultTitleStyles: Object.freeze({
            fontSize: '36px',
            fontWeight: theme.typography.fontWeightSemiBoldPlus,
            lineHeight: '44px',
        }),
        resultDescriptionStyles: Object.freeze({
            fontSize: '18px',
            lineHeight: '21px',
            fontWeight: theme.typography.fontWeightSemiBold,
            marginTop: '8px',
        }),
    });

const arrowGenerator = (color, selector) => ({
    [`&[x-placement*="bottom"] ${selector}`]: Object.freeze({
        top: 0,
        left: 0,
        marginTop: '-0.95em',
        width: '3em',
        height: '1em',
        '&::before': Object.freeze({
            borderWidth: '0 1em 1em 1em',
            borderColor: `transparent transparent ${color} transparent`,
        }),
    }),
    [`&[x-placement*="top"] ${selector}`]: Object.freeze({
        bottom: 0,
        left: 0,
        marginBottom: '-0.95em',
        width: '3em',
        height: '1em',
        '&::before': Object.freeze({
            borderWidth: '1em 1em 0 1em',
            borderColor: `${color} transparent transparent transparent`,
        }),
    }),
    [`&[x-placement*="right"] ${selector}`]: Object.freeze({
        left: 0,
        marginLeft: '-0.95em',
        height: '3em',
        width: '1em',
        '&::before': Object.freeze({
            borderWidth: '1em 1em 1em 0',
            borderColor: `transparent ${color} transparent transparent`,
        }),
    }),
    [`&[x-placement*="left"] ${selector}`]: Object.freeze({
        right: 0,
        marginRight: '-0.95em',
        height: '3em',
        width: '1em',
        '&::before': Object.freeze({
            borderWidth: '1em 0 1em 1em',
            borderColor: `transparent transparent transparent ${color}`,
        }),
    }),
});

export const makeDialogTooltipStyles = () =>
    Object.freeze({
        arrow: Object.freeze({
            position: 'absolute',
            fontSize: 6,
            width: '3em',
            height: '3em',
            '&::before': Object.freeze({
                content: '""',
                margin: 'auto',
                display: 'block',
                width: 0,
                height: 0,
                borderStyle: 'solid',
            }),
        }),
        popperStyles: Object.freeze(
            arrowGenerator(COLOURS.DARK_SLATE_GREY, '$arrow'),
        ),
        tooltipStyles: Object.freeze({
            fontSize: '14px',
            backgroundColor: COLOURS.DARK_SLATE_GREY,
        }),
        placementLeft: Object.freeze({
            margin: '0 8px',
        }),
        placementRight: Object.freeze({
            margin: '0 8px',
        }),
        placementTop: Object.freeze({
            margin: '8px 0',
        }),
        placementBottom: Object.freeze({
            margin: '8px 0',
        }),
    });

export const makeProductionLocationCloseButtonStyles = theme =>
    Object.freeze({
        root: Object.freeze({
            borderBottom: `1px solid ${theme.palette.divider}`,
            margin: 0,
            padding: theme.spacing.unit * 2,
        }),
        mobileCloseButton: Object.freeze({
            color: 'white',
        }),
        desktopCloseButton: Object.freeze({
            position: 'absolute',
            right: 0,
            top: 0,
            color: theme.palette.grey[500],
        }),
    });

export const makeProductionLocationDialogStyles = theme =>
    Object.freeze({
        modalContainerWrapper: Object.freeze({
            padding: '20px 60px',
            [theme.breakpoints.down('md')]: {
                padding: 0,
            },
        }),
        label: Object.freeze({
            fontSize: '14px',
            textTransform: 'uppercase',
            fontWeight: theme.typography.fontWeightExtraBold,
        }),
        titleContentStyle: Object.freeze({
            fontSize: '32px',
            textAlign: 'center',
            fontWeight: theme.typography.fontWeightBold,
            lineHeight: 1,
        }),
        titleInnerContentStyle: Object.freeze({
            fontSize: '32px',
            margin: 0,
            lineHeight: '1.1',
            fontWeight: theme.typography.fontWeightBold,
        }),
        primaryText: Object.freeze({
            marginBottom: '20px',
            minHeight: '32px',
            wordBreak: 'break-word',
        }),
        osIDText: Object.freeze({
            display: 'inline-block',
            marginRight: '15px',
            lineHeight: '2.3',
        }),
        leftContainerColumn: Object.freeze({
            paddingRight: '10px',
        }),
        rightContainerColumn: Object.freeze({
            paddingRight: '10px',
        }),
        separator: Object.freeze({
            margin: '20px 0',
            color: COLOURS.GREY,
        }),
        dialogContentStyles: Object.freeze({
            textAlign: 'center',
            fontSize: '16px',
            fontWeight: theme.typography.fontWeightSemiBold,
        }),
        buttonContentStyle: Object.freeze({
            justifyContent: 'space-between',
            alignItems: 'center',
            padding: '0 15px',
            [theme.breakpoints.down('md')]: {
                justifyContent: 'initial',
                flexDirection: 'column',
            },
        }),
        osIdStatusBadge: Object.freeze({
            fontWeight: theme.typography.fontWeightBold,
        }),
        osIdStatusBadge_pending: Object.freeze({
            backgroundColor: COLOURS.ACCENT_GREY,
        }),
        osIdStatusBadge_rejected: Object.freeze({
            backgroundColor: COLOURS.LIGHT_RED,
        }),
        osIdStatusBadge_approved: Object.freeze({
            backgroundColor: COLOURS.MINT_GREEN,
        }),
        osIdStatusBadgeIcon: Object.freeze({
            color: COLOURS.DARK_GREY,
            marginRight: '5px',
        }),
        button: Object.freeze({
            textTransform: 'capitalize',
            fontWeight: theme.typography.fontWeightBold,
            paddingLeft: '25px',
            paddingRight: '25px',
            boxShadow: 'none',
            [theme.breakpoints.down('md')]: {
                width: '100%',
                marginBottom: '16px',
            },
        }),
        claimTooltipWrapper: Object.freeze({
            display: 'block',
            cursor: 'not-allowed',
            [theme.breakpoints.down('md')]: {
                width: '100%',
            },
        }),
        claimButton: Object.freeze({
            backgroundColor: COLOURS.NAVIGATION,
            borderRadius: 0,
            '&:hover': {
                backgroundColor: theme.palette.action.dark,
            },
        }),
        claimButton_disabled: Object.freeze({
            paddingTop: '6px',
            paddingBottom: '6px',
        }),
        claimButton_infoIcon: Object.freeze({
            color: COLOURS.DARK_GREY,
            marginLeft: '5px',
        }),
    });

export const makeBackToSearchButtonStyles = theme =>
    Object.freeze({
        backButtonRootStyles: Object.freeze({
            textTransform: 'none',
            fontSize: '18px',
            fontWeight: theme.typography.fontWeightSemiBoldPlus,
        }),
        backButtonLabelStyles: Object.freeze({
            display: 'flex',
            alignItems: 'center',
            gap: '8px',
        }),
    });

export const makePreviousOsIdTooltipStyles = theme =>
    Object.freeze({
        arrowPopperStyles: arrowGenerator(
            COLOURS.DARK_SLATE_GREY,
            '$arrowStyles',
        ),
        arrowStyles: Object.freeze({
            position: 'absolute',
            fontSize: 6,
            width: '22px',
            height: '12px',
            '&::before': {
                content: '""',
                margin: 'auto',
                display: 'block',
                width: 0,
                height: 0,
                borderStyle: 'solid',
            },
        }),
        tooltipStyles: Object.freeze({
            backgroundColor: COLOURS.DARK_SLATE_GREY,
            color: COLOURS.WHITE,
            maxWidth: '149px',
            boxShadow: '0px 4px 4px 0px #00000040',
        }),
        placementLeftStyles: Object.freeze({
            margin: '0 8px',
        }),
        placementRightStyles: Object.freeze({
            margin: '0 8px',
        }),
        placementTopStyles: Object.freeze({
            margin: '8px 0',
        }),
        placementBottomStyles: Object.freeze({
            margin: '8px 0',
        }),
        tooltipTitleStyles: Object.freeze({
            fontSize: '14px',
            fontWeight: theme.typography.fontWeightMedium,
        }),
        infoOutlinedIconStyles: Object.freeze({
            fontSize: '16px',
            verticalAlign: 'middle',
        }),
    });

export const makeSearchByOsIdResultActionsStyles = theme =>
    Object.freeze({
        actionsStyles: Object.freeze({
            display: 'flex',
            gap: '24px',
            marginTop: '24px',
        }),
        buttonLabelStyles: Object.freeze({
            fontSize: '18px',
            lineHeight: '20px',
            fontWeight: theme.typography.fontWeightExtraBold,
            letterSpacing: '-0.05px',
        }),
        buttonBaseStyles: Object.freeze({
            width: '265px',
            height: '49px',
            borderRadius: '0',
            textTransform: 'none',
        }),
        defaultButtonStyles: Object.freeze({
            color: theme.palette.common.black,
            borderColor: COLOURS.NEAR_BLACK,
        }),
        secondaryButtonStyles: Object.freeze({
            backgroundColor: theme.palette.action.main,
            color: theme.palette.common.black,
            '&:hover': {
                backgroundColor: theme.palette.action.dark,
            },
        }),
    });

export const makeDatePickerStyles = theme => ({
    datePickerContainer: {
        display: 'flex',
        alignItems: 'center',
        gap: '5px',
    },
    datePickerLabel: {
        fontSize: '18px',
        fontWeight: theme.typography.fontWeightSemiBoldPlus,
    },
    dateInputStyles: Object.freeze({
        fontSize: '16px',
        lineHeight: '20px',
        padding: '8px',
    }),
    notchedOutlineStyles: Object.freeze({
        borderRadius: 0,
    }),
});

export const makeDownloadExcelButtonStyles = theme =>
    Object.freeze({
        button: Object.freeze({
            width: '200px',
            marginBottom: '44px',
            padding: '14px 13px',
            color: theme.palette.common.black,
            fontSize: '18px',
            fontWeight: 900,
            lineHeight: '20px',
            '&:hover': {
                backgroundColor: theme.palette.action.dark,
            },
            backgroundColor: theme.palette.action.main,
        }),
        buttonContent: Object.freeze({
            display: 'flex',
            alignItems: 'center',
            textTransform: 'none',
        }),
        buttonText: Object.freeze({
            marginLeft: '0.2rem',
        }),
    });

export const makeDashboardContributionRecordStyles = theme =>
    Object.freeze({
        errorStyle: Object.freeze({ color: 'red' }),
        backdrop_open: Object.freeze({ zIndex: '100' }),
        backdrop_closed: Object.freeze({ zIndex: '-1' }),
        loaderStyles: Object.freeze({
            display: 'block',
            margin: 'auto',
        }),
        emptyBlockStyles: Object.freeze({
            height: '100px',
            display: 'flex',
            justifyContent: 'center',
            alignItems: 'center',
        }),
        emptyTextStyle: Object.freeze({ color: theme.palette.text.hint }),
        buttonStyles: Object.freeze({
            margin: '20px',
            padding: '15px 20px',
            minWidth: '250px',
            fontWeight: 'bold',
            boxShadow: 'none',
        }),
        container: Object.freeze({
            marginBottom: '25px',
            width: '100%',
            padding: '20px',
            backgroundColor: COLOURS.LIGHT_GREY,
            boxShadow: 'none',
            border: `1px solid ${COLOURS.GREY}`,
            borderRadius: 0,
        }),
        moderationEventStatus: Object.freeze({
            color: COLOURS.NEAR_BLACK,
            boxShadow: 'none',
            zIndex: '1',
        }),
        moderationEventStatus_pending: Object.freeze({
            backgroundColor: COLOURS.PALE_LIGHT_YELLOW,
        }),
        moderationEventStatus_approved: Object.freeze({
            backgroundColor: COLOURS.MINT_GREEN,
        }),
        moderationEventStatus_rejected: Object.freeze({
            backgroundColor: COLOURS.LIGHT_RED,
        }),
        title: Object.freeze({
            paddingBottom: '20px',
        }),
        actionTypeTitle: Object.freeze({
            marginLeft: '20px',
            marginBottom: '20px',
            backgroundColor: COLOURS.MINT_GREEN,
            borderRadius: 5,
            padding: '5px 10px',
            display: 'inline-block',
            fontSize: '16px',
            fontWeight: theme.typography.fontWeightSemiBold,
            textAlign: 'center',
        }),
        listItemStyle: Object.freeze({
            display: 'flex',
            flexDirection: 'row',
            justifyContent: 'space-between',
        }),
        listItemStyle_confirmed: Object.freeze({
            backgroundColor: COLOURS.MINT_GREEN,
        }),
        listItemTextStyle: Object.freeze({
            padding: 0,
        }),
        dividerStyle: Object.freeze({
            height: '3px',
            backgroundColor: COLOURS.DARK_GREY,
        }),
        innerDividerStyle: Object.freeze({
            backgroundColor: COLOURS.DARK_GREY,
        }),
        prettyPrint: Object.freeze({
            width: '100%',
            maxHeight: '300px',
            overflow: 'auto',
        }),
        potentialMatchesBlock: Object.freeze({
            width: '100%',
            marginBottom: '25px',
        }),
        potentialMatchesInternalBlock: Object.freeze({
            width: '100%',
            overflow: 'auto',
            maxHeight: '450px',
        }),
        buttonContentStyle: Object.freeze({
            justifyContent: 'center',
            alignItems: 'center',
            padding: '0 15px',
            [theme.breakpoints.down('md')]: {
                justifyContent: 'initial',
                flexDirection: 'column',
            },
        }),
        confirmButtonStyles: Object.freeze({
            backgroundColor: COLOURS.MINT_GREEN,
            padding: '15px 25px',
            fontWeight: theme.typography.fontWeightBold,
            '&:hover': { backgroundColor: COLOURS.OLIVA_GREEN },
        }),
        claimButtonStyles: Object.freeze({
            backgroundColor: theme.palette.action.main,
            '&:hover': { backgroundColor: theme.palette.action.dark },
        }),
        claimTooltipWrapper: Object.freeze({
            cursor: 'not-allowed',
        }),
    });

export const makeDashboardModerationQueueStyles = theme =>
    Object.freeze({
        mainContainer: Object.freeze({
            marginBottom: '60px',
            width: '100%',
        }),
        dashboardFilters: Object.freeze({
            padding: '20px',
        }),
        datePickersContainer: Object.freeze({
            width: '100%',
            marginTop: '5px',
        }),
        errorText: Object.freeze({
            marginTop: '5px',
        }),
        numberResults: Object.freeze({
            fontWeight: theme.typography.fontWeightBold,
            padding: '20px',
        }),
    });

export const makeDashboardModerationQueueListTableStyles = Object.freeze({
    tableContainerStyles: Object.freeze({
        overflowX: 'auto',
    }),
    rowStyles: Object.freeze({
        cursor: 'pointer',
    }),
    loaderStyles: Object.freeze({
        display: 'block',
        margin: 'auto',
    }),
    pendingStatusStyles: Object.freeze({
        backgroundColor: COLOURS.PALE_LIGHT_YELLOW,
    }),
    approvedStatusStyles: Object.freeze({
        backgroundColor: COLOURS.MINT_GREEN,
    }),
    rejectedStatusStyles: Object.freeze({
        backgroundColor: COLOURS.LIGHT_RED,
    }),
});

export const makeDashboardModerationQueueTableHeaderStyles = theme =>
    Object.freeze({
        headerCellStyles: Object.freeze({
            fontSize: '14px',
            fontWeight: theme.typography.fontWeightSemiBoldPlus,
        }),
    });

export const makeSearchByNameAddressTabStyles = theme =>
    Object.freeze({
        errorPlaceholder: Object.freeze({
            color: COLOURS.RED,
        }),
        instructionStyles: Object.freeze({
            fontSize: '18px',
            fontWeight: theme.typography.fontWeightSemiBold,
            margin: '24px 0 32px 0',
        }),
        searchWrapStyles: Object.freeze({
            display: 'flex',
            flexDirection: 'column',
            padding: '40px 110px',
            borderRadius: '0',
            boxShadow: 'none',
        }),
        titleStyles: Object.freeze({
            fontSize: '36px',
            fontWeight: theme.typography.fontWeightSemiBoldPlus,
        }),
        formFieldTitleStyles: Object.freeze({
            fontSize: '21px',
            fontWeight: theme.typography.fontWeightSemiBold,
            margin: '24px 0 8px 0',
        }),
        textInputStyles: Object.freeze({
            maxWidth: '528px',
        }),
        selectStyles: Object.freeze({
            fontSize: '18px',
            lineHeight: '22px',
            maxWidth: '528px',
            fontWeight: theme.typography.fontWeightSemiBold,
        }),
        searchInputStyles: Object.freeze({
            fontSize: '18px',
            fontWeight: theme.typography.fontWeightSemiBold,
            lineHeight: '22px',
            padding: '16px',
        }),
        errorStyle: Object.freeze({
            color: COLOURS.RED,
        }),
        notchedOutlineStyles: Object.freeze({
            borderRadius: 0,
        }),
        helperTextStyles: Object.freeze({
            margin: '8px 0 0 0',
        }),
        buttonLabel: Object.freeze({
            fontSize: '18px',
            lineHeight: '20px',
            fontWeight: theme.typography.fontWeightExtraBold,
        }),
        errorWrapStyles: Object.freeze({
            marginTop: '8px',
        }),
        searchButtonStyles: Object.freeze({
            width: '200px',
            height: '49px',
            borderRadius: 0,
            textTransform: 'none',
            backgroundColor: theme.palette.action.main,
            marginTop: '24px',
            color: theme.palette.common.black,
            '&:hover': {
                backgroundColor: theme.palette.action.dark,
            },
        }),
    });

export const makeSearchByNameAndAddressResultStyles = () =>
    Object.freeze({
        circularProgressContainerStyles: Object.freeze({
            display: 'flex',
            justifyContent: 'center',
            alignItems: 'center',
            height: `calc(100vh - ${HEADER_HEIGHT}px)`,
        }),
        backToSearchButtonContainerStyles: Object.freeze({
            padding: '48px 5% 0 5%',
        }),
    });

export const makeSearchByNameAndAddressSuccessResultStyles = theme =>
    Object.freeze({
        searchResultsContainerStyles: Object.freeze({
            padding: '24px 5% 0 5%',
        }),
        titleStyles: Object.freeze({
            fontWeight: theme.typography.fontWeightExtraBold,
            fontSize: '56px',
            lineHeight: '60px',
            marginBottom: '16px',
        }),
        descriptionStyles: Object.freeze({
            fontSize: '18px',
            lineHeight: '21px',
            marginBottom: '32px',
            maxWidth: '656px',
        }),
        subTitleStyles: Object.freeze({
            fontWeight: theme.typography.fontWeightSemiBoldPlus,
            fontSize: '36px',
            lineHeight: '44px',
            margin: '32px 0 24px 0',
        }),
        resultsInfoContainerStyles: Object.freeze({
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            marginBottom: '24px',
        }),
        resultsInfoStyles: Object.freeze({
            fontSize: '16px',
            lineHeight: '20px',
            fontWeight: theme.typography.fontWeightBold,
        }),
        resultsSortStyles: Object.freeze({
            fontSize: '16px',
            lineHeight: '20px',
        }),
        resultContainer: Object.freeze({
            display: 'flex',
            justifyContent: 'space-between',
            gap: '10px',
            padding: '12px',
            borderBottom: `1px solid ${COLOURS.ACCENT_GREY}`,
            '&:hover': {
                backgroundColor: COLOURS.LIGHT_GREY,
            },
            '&:last-child': {
                marginBottom: '32px',
            },
        }),
        buttonBaseStyles: Object.freeze({
            height: '48px',
            textTransform: 'none',
            backgroundColor: theme.palette.action.main,
            color: theme.palette.common.black,
            '&:hover': {
                backgroundColor: theme.palette.action.dark,
            },
        }),
        selectButtonStyles: Object.freeze({
            minWidth: '100px',
        }),
        selectButtonLabelStyles: Object.freeze({
            fontSize: '16px',
            lineHeight: '20px',
            fontWeight: theme.typography.fontWeightExtraBold,
        }),
        notFoundButtonOuterContainerStyles: Object.freeze({
            position: 'sticky',
            bottom: '-108px',
            height: '188px',
        }),
        notFoundButtonContainerStyles: Object.freeze({
            display: 'flex',
            alignItems: 'center',
            boxShadow: '0px -2px 12px 0px #00000014',
            position: 'sticky',
            bottom: 0,
            padding: '0 5%',
            height: '80px',
            backgroundColor: '#fff',
        }),
        notFoundButtonContainerScrolledStyles: Object.freeze({
            boxShadow: 'none',
        }),
        notFoundButtonStyles: Object.freeze({
            width: '275px',
        }),
        notFoundButtonLabelStyles: Object.freeze({
            fontSize: '18px',
            lineHeight: '22px',
            fontWeight: theme.typography.fontWeightExtraBold,
        }),
    });

export const makeSearchByNameAndAddressNotFoundResultStyles = theme =>
    Object.freeze({
        contentWrapperStyles: Object.freeze({
            maxWidth: '601px',
            margin: '94px auto 166px',
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
        }),
        titleStyles: Object.freeze({
            fontWeight: theme.typography.fontWeightExtraBold,
            fontSize: '56px',
            lineHeight: '60px',
            marginBottom: '16px',
            textAlign: 'center',
        }),
        descriptionStyles: Object.freeze({
            fontSize: '18px',
            lineHeight: '21px',
            marginBottom: '32px',
            textAlign: 'center',
        }),
        controlsContainerStyles: Object.freeze({
            display: 'flex',
            gap: '24px',
        }),
        buttonBaseStyles: Object.freeze({
            textTransform: 'none',
            border: 'none',
            height: '49px',
            width: '256px',
        }),
        buttonLabelStyles: Object.freeze({
            fontSize: '18px',
            lineHeight: '22px',
            fontWeight: theme.typography.fontWeightExtraBold,
        }),
        addLocationButtonStyles: Object.freeze({
            backgroundColor: theme.palette.action.main,
            '&:hover': {
                backgroundColor: theme.palette.action.dark,
            },
        }),
    });

export const makeConfirmNotFoundLocationDialogStyles = theme =>
    Object.freeze({
        dialogPaperStyles: Object.freeze({
            borderRadius: 0,
            padding: '24px 80px 42px',
        }),
        closeButtonStyles: {
            position: 'absolute',
            right: '16px',
            top: '16px',
            color: '#000',
        },
        dialogTitleStyles: Object.freeze({
            fontSize: '32px',
            lineHeight: '32px',
            fontWeight: theme.typography.fontWeightSemiBoldPlus,
            textAlign: 'center',
            padding: 0,
        }),
        dialogActionsStyles: Object.freeze({
            display: 'flex',
            justifyContent: 'center',
            gap: '16px',
        }),
        buttonBaseStyles: Object.freeze({
            textTransform: 'none',
            border: 'none',
            height: '48px',
            width: '309px',
        }),
        buttonLabelStyles: Object.freeze({
            fontSize: '18px',
            lineHeight: '22px',
            fontWeight: theme.typography.fontWeightExtraBold,
        }),
        addLocationButtonStyles: Object.freeze({
            backgroundColor: theme.palette.action.main,
            '&:hover': {
                backgroundColor: theme.palette.action.dark,
            },
        }),
    });

export const makeContributionWarningDialogStyles = theme =>
    Object.freeze({
        dialogPaperStyles: Object.freeze({
            borderRadius: 0,
            padding: '24px 80px 42px',
        }),
        closeButtonStyles: {
            position: 'absolute',
            right: '16px',
            top: '16px',
            color: '#000',
        },
        dialogTitleStyles: Object.freeze({
            fontSize: '32px',
            lineHeight: '32px',
            fontWeight: theme.typography.fontWeightSemiBoldPlus,
            textAlign: 'center',
            padding: 0,
        }),
        dialogBodyStyles: Object.freeze({
            fontSize: '16px',
            textAlign: 'center',
            padding: '16px 0 0',
        }),
        dialogActionsStyles: Object.freeze({
            display: 'flex',
            justifyContent: 'center',
            gap: '16px',
            paddingTop: '24px',
        }),
        buttonBaseStyles: Object.freeze({
            textTransform: 'none',
            border: 'none',
            height: '48px',
            width: '309px',
        }),
        buttonLabelStyles: Object.freeze({
            fontSize: '18px',
            lineHeight: '22px',
            fontWeight: theme.typography.fontWeightExtraBold,
        }),
        submitAnywayButtonStyles: Object.freeze({
            backgroundColor: theme.palette.action.main,
            '&:hover': {
                backgroundColor: theme.palette.action.dark,
            },
        }),
        warningItemStyles: Object.freeze({
            '&:not(:first-child)': {
                marginTop: '24px',
                paddingTop: '24px',
                borderTop: '1px solid #e0e0e0',
            },
        }),
        warningItemTitleStyles: Object.freeze({
            fontSize: '16px',
            textAlign: 'center',
            fontWeight: theme.typography.fontWeightSemiBoldPlus,
        }),
    });

export const makeProductionLocationDetailsStyles = theme => ({
    locationNameStyles: Object.freeze({
        fontSize: '36px',
        lineHeight: '44px',
        fontWeight: theme.typography.fontWeightBold,
    }),
    locationCurrentOsIdStyles: Object.freeze({
        fontSize: '16px',
        lineHeight: '20px',
        fontWeight: theme.typography.fontWeightBold,
        marginTop: '8px',
    }),
    locationHistoricalOsIdStyles: Object.freeze({
        display: 'flex',
        alignItems: 'center',
        gap: '5px',
        fontSize: '14px',
        lineHeight: '20px',
        fontWeight: theme.typography.fontWeightBold,
        color: COLOURS.DARK_GREY,
        marginTop: '8px',
    }),
    locationAddressContainerStyles: Object.freeze({
        display: 'flex',
        flexDirection: 'column',
        marginTop: '12px',
    }),
    locationAddressStyles: Object.freeze({
        fontSize: '16px',
        lineHeight: '20px',
        fontWeight: theme.typography.fontWeightSemiBold,
    }),
});

export const productionLocationInfoStyles = theme =>
    Object.freeze({
        helperText: Object.freeze({
            marginLeft: '0',
        }),
        errorStyle: Object.freeze({
            color: COLOURS.RED,
        }),
        rowContainerStyles: Object.freeze({
            display: 'flex',
            flexDirection: 'row',
            width: '100%',
            alignItems: 'center',
        }),
        buttonsContainerStyles: Object.freeze({
            display: 'flex',
            flexDirection: 'row',
            width: '100%',
            justifyContent: 'center',
            gap: '24px',
            padding: '48px 0',
        }),
        switchButton: Object.freeze({
            marginTop: '10px',
        }),
        selectStyles: Object.freeze({
            maxWidth: '528px',
        }),
        textInputStyles: Object.freeze({
            maxWidth: '528px',
            borderRadius: '0',
        }),
        instructionStyles: Object.freeze({
            fontSize: '18px',
            fontWeight: theme.typography.fontWeightSemiBold,
            margin: '24px 0 32px 0',
            maxWidth: '730px',
        }),
        inputSectionWrapStyles: Object.freeze({
            padding: '40px 0',
        }),
        wrapStyles: Object.freeze({
            display: 'inline-flex',
            flexDirection: 'column',
        }),
        sectionWrapStyles: Object.freeze({
            padding: '24px 0 32px 0',
        }),
        infoWrapStyles: Object.freeze({
            display: 'flex',
            flexDirection: 'column',
            padding: '0 110px',
            borderRadius: '0',
            boxShadow: 'none',
        }),
        errorWrapStyles: Object.freeze({
            marginTop: '8px',
        }),
        mainContainerStyles: Object.freeze({
            background: theme.palette.background.grey,
            padding: '48px 5% 120px 5%',
        }),
        headerStyles: Object.freeze({
            fontWeight: theme.typography.fontWeightExtraBold,
            fontSize: '56px',
            lineHeight: '60px',
        }),
        titleStyles: Object.freeze({
            fontSize: '36px',
            fontWeight: theme.typography.fontWeightSemiBoldPlus,
        }),
        subTitleStyles: Object.freeze({
            fontSize: '18px',
            fontWeight: theme.typography.fontWeightSemiBold,
            margin: '0 0 20px 0',
        }),
        separator: Object.freeze({
            margin: '1px 0',
            color: COLOURS.GREY,
        }),
        goBackButtonStyles: Object.freeze({
            width: '200px',
            height: '49px',
            borderRadius: 0,
            textTransform: 'none',
            fontSize: '18px',
            fontWeight: theme.typography.fontWeightExtraBold,
            border: '1px solid #0D1128',
        }),
        submitButtonWrapperStyles: Object.freeze({
            display: 'inline-block',
        }),
        submitButtonStyles: Object.freeze({
            width: '200px',
            height: '49px',
            borderRadius: 0,
            textTransform: 'none',
            backgroundColor: theme.palette.action.main,
            color: theme.palette.common.black,
            '&:hover': {
                backgroundColor: theme.palette.action.dark,
            },
            fontSize: '18px',
            fontWeight: theme.typography.fontWeightExtraBold,
            boxShadow: 'none',
        }),
        notchedOutlineStyles: Object.freeze({
            borderRadius: '0',
        }),
        circularProgressStyles: Object.freeze({
            display: 'flex',
            justifyContent: 'center',
            alignItems: 'center',
            height: `calc(100vh - ${HEADER_HEIGHT}px)`,
        }),
    });

export const inputErrorText = theme =>
    Object.freeze({
        errorTextWrapStyles: Object.freeze({
            display: 'flex',
            alignItems: 'center',
            color: COLOURS.RED,
        }),
        iconInfoStyles: Object.freeze({
            fontSize: '16px',
            verticalAlign: 'middle',
            marginRight: '5px',
        }),
        inputErrorTextStyles: Object.freeze({
            fontSize: '14px',
            fontWeight: theme.typography.fontWeightSemiBold,
            color: COLOURS.RED,
        }),
    });

export const makeAddLocationStyles = theme =>
    Object.freeze({
        buttonStyle: Object.freeze({
            textTransform: 'none',
            borderRadius: 0,
            margin: '20px',
            padding: '15px 25px 15px 25px',
            display: 'center',
            fontWeight: theme.typography.fontWeightExtraBold,
            fontSize: '16px',
            backgroundColor: theme.palette.action.main,
            color: theme.palette.getContrastText(theme.palette.action.main),
            '&:hover': {
                backgroundColor: theme.palette.action.dark,
            },
        }),
        container: Object.freeze({
            backgroundColor: COLOURS.LIGHT_GREY,
        }),
        title: Object.freeze({
            paddingLeft: '5%',
            paddingRight: '5%',
            paddingTop: '48px',
            color: COLOURS.NEAR_BLACK,
            fontWeight: theme.typography.fontWeightExtraBold,
        }),
        description: Object.freeze({
            paddingLeft: '5%',
            paddingRight: '5%',
            paddingTop: '24px',
            marginBottom: '32px',
            fontWeight: theme.typography.fontWeightSemiBold,
        }),
        dataOptions: Object.freeze({
            display: 'flex',
            paddingLeft: '5%',
            paddingRight: '5%',
            gap: '50px',
            paddingBottom: '5%',
            flexDirection: 'row',
            [theme.breakpoints.down('sm')]: {
                flexDirection: 'column',
                display: 'center',
            },
        }),
        card: Object.freeze({
            backgroundColor: COLOURS.WHITE,
            boxShadow: 'none',
            padding: '60px 25px 25px 25px',
            width: '50%',
            position: 'relative',
            textAlign: 'center',
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            justifyContent: 'center',
            overflow: 'hidden',
            [theme.breakpoints.down('sm')]: {
                width: 'auto',
            },
        }),
        cardTitle: Object.freeze({
            fontSize: '32px',
            margin: '0 auto',
            maxWidth: '80%',
            textAlign: 'center',
            paddingTop: '15px',
            paddingBottom: '15px',
            fontWeight: theme.typography.fontWeightRegular,
            lineHeight: '1.0',
        }),
        cardSub: Object.freeze({
            fontSize: '16px',
            margin: '0 auto',
            maxWidth: '50%',
            textAlign: 'center',
            paddingBottom: '5px',
            fontWeight: theme.typography.fontWeightSemiBold,
        }),
        cardRectangleView: Object.freeze({
            position: 'absolute',
            top: 0,
            right: 0,
        }),
        cardSliceView: Object.freeze({
            position: 'absolute',
            bottom: -5,
            right: 0,
        }),
        cardSliceDuoView: Object.freeze({
            position: 'absolute',
            top: 0,
            right: '25%',
        }),
        cardIcon: Object.freeze({
            color: COLOURS.NEAR_BLACK,
            textAlign: 'center',
            alignItems: 'center',
        }),
        highlight: Object.freeze({
            color: COLOURS.NEAR_BLACK,
            fontWeight: theme.typography.fontWeightSemiBold,
        }),
        messyData: Object.freeze({
            backgroundColor: COLOURS.LIGHT_PURPLE,
            marginTop: '50px',
            display: 'flex',
            alignItems: 'center',
            flexDirection: 'row',
            padding: '30px',
            position: 'relative',
            maxHeight: '56px',
            [theme.breakpoints.down('md')]: {
                flexDirection: 'column',
                maxHeight: '25%',
            },
        }),
        messyContent: Object.freeze({
            display: 'flex',
            flexDirection: 'column',
            marginLeft: '20px',
            textAlign: 'left',
            flex: 1,
        }),
        messyTitle: Object.freeze({
            color: COLOURS.NEAR_BLACK,
            maxWidth: '75%',
            fontWeight: theme.typography.fontWeightSemiBold,
            fontSize: '24px',
            [theme.breakpoints.down('md')]: {
                fontSize: '16px',
                textAlign: 'center',
                maxWidth: '100%',
            },
        }),
        messySub: Object.freeze({
            color: COLOURS.NEAR_BLACK,
            marginBottom: '10px',
            maxWidth: '65%',
            fontWeight: theme.typography.fontWeightSemiBold,
            fontSize: '16px',
            [theme.breakpoints.down('md')]: {
                fontSize: '12px',
                textAlign: 'center',
                maxWidth: '100%',
            },
        }),
        messyIcon: Object.freeze({
            color: COLOURS.NEAR_BLACK,
        }),
        secondaryButton: Object.freeze({
            backgroundColor: COLOURS.WHITE,
            color: COLOURS.NEAR_BLACK,
            fontWeight: theme.typography.fontWeightExtraBold,
            fontSize: '16px',
            border: 'none',
            padding: '1rem 1.5rem',
            cursor: 'pointer',
            position: 'absolute',
            right: '20px',
            top: '50%',
            transform: 'translateY(-50%)',
            [theme.breakpoints.down('md')]: {
                fontSize: '12px',
                position: 'relative',
                right: '0px',
                top: '20px',
            },
        }),
    });

export const inputSectionStyles = theme =>
    Object.freeze({
        inputSectionFieldStyles: Object.freeze({
            width: '100%',
        }),
        switchSectionStyles: Object.freeze({
            fontSize: '15px',
            fontWeight: theme.typography.fontWeightRegular,
            display: 'flex',
            alignItems: 'center',
            color: COLOURS.DARK_GREY,
        }),
        inputSectionLabelStyles: Object.freeze({
            fontSize: '18px',
            fontWeight: theme.typography.fontWeightRegular,
            padding: '10px 0',
            color: '#000',
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
        }),
        inputSectionStyles: Object.freeze({
            display: 'flex',
            flexDirection: 'column',
            padding: '10px 0',
        }),
        inputSectionStylesWithPadding: Object.freeze({
            display: 'flex',
            flexDirection: 'column',
            width: '50%',
            padding: '10px 0 10px',
        }),
        asideStyles: Object.freeze({
            padding: '5px 20px 20px 0',
        }),
    });

export const claimedFacilitiesDetailsStyles = () =>
    Object.freeze({
        headingStyles: Object.freeze({
            padding: '10px 0',
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            color: COLOURS.NEAR_BLACK,
            fontWeight: '400',
            lineHeight: '1.20588em',
        }),
        containerStyles: Object.freeze({
            display: 'flex',
            width: '100%',
            justifyContent: 'space-between',
            marginBottom: '100px',
        }),
        widthStyle: Object.freeze({ width: '60%' }),
        switchSectionStyles: Object.freeze({
            fontSize: '15px',
            fontWeight: '400',
            display: 'flex',
            alignItems: 'center',
            color: COLOURS.DARK_GREY,
        }),
        boldFontStyle: Object.freeze({
            fontWeight: 'bold',
        }),
        textFieldStyles: Object.freeze({
            width: '50%',
            padding: '10px 0 10px',
        }),
        inputGroupStyles: Object.freeze({
            width: '100%',
            paddingTop: '50px',
        }),
        asideStyles: Object.freeze({
            padding: '5px 20px 5px 0',
        }),
        boldTitleStyle: Object.freeze({
            paddingBottom: '10px',
            color: COLOURS.NEAR_BLACK,
            fontSize: '2.125rem',
            fontWeight: 'bold',
            lineHeight: '1.20588em',
        }),
    });

export const claimFacilitiesListStyle = Object.freeze({
    searchButton: Object.freeze({
        margin: '16px 0',
    }),
    bodyStyle: Object.freeze({
        padding: '10px 0',
        fontSize: '21px',
        fontWeight: '400',
        lineHeight: '1.20588em',
    }),
});

export const makeRejectModerationEventDialogStyles = () =>
    Object.freeze({
        dialogPaperStyles: Object.freeze({
            overflowX: 'hidden',
        }),
        editorContainerStyles: Object.freeze({
            height: '320px',
            marginTop: '10px',
            display: 'flex',
            flexDirection: 'column',
        }),
        editorStyles: Object.freeze({
            display: 'flex',
            flexDirection: 'column',
            flex: 1,
            minHeight: 0,
            '& .ql-container': Object.freeze({
                flex: 1,
                minHeight: 0,
                overflowY: 'auto',
            }),
        }),
        dialogActionsStyles: Object.freeze({
            display: 'flex',
            justifyContent: 'space-evenly',
            paddingBottom: '10px',
        }),
        buttonBaseStyles: Object.freeze({
            width: '150px',
        }),
    });

export const textFieldErrorStyles = () =>
    Object.freeze({
        helperText: Object.freeze({ marginLeft: '0' }),
        errorStyle: Object.freeze({ color: 'red' }),
        textInputStyles: Object.freeze({
            width: '100%',
            borderRadius: '4px',
        }),
        titleStyles: Object.freeze({
            fontSize: '18px',
            fontWeight: '400',
            padding: '10px 0px',
            color: 'rgb(0, 0, 0)',
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
        }),
    });

export const makeStyledTooltipStyles = () =>
    Object.freeze({
        tooltip: {
            color: 'rgba(0, 0, 0, 0.8)',
            fontSize: '0.875rem',
            backgroundColor: 'white',
            border: 'solid rgba(0, 0, 0, 0.25)',
            borderRadius: '10px',
            padding: '10px',
            lineHeight: '1',
        },
    });

export const downloadLimitInfoStyles = () =>
    Object.freeze({
        informativeWrapper: Object.freeze({
            marginTop: '15px',
        }),
        informativeText: Object.freeze({
            fontSize: '16px',
            color: COLOURS.JET_BLACK,
            lineHeight: '21px',
            '& p': {
                margin: 0,
            },
        }),
        informativeTextBold: Object.freeze({
            fontWeight: 700,
        }),
        informativeTextSmall: Object.freeze({
            fontSize: '14px',
        }),
    });

export const filterSidebarHeaderStyles = theme =>
    Object.freeze({
        header: Object.freeze({
            padding: '24px 24px 8px 24px',
            fontFamily: theme.typography.fontFamily,
            [theme.breakpoints.up('sm')]: {
                padding: '12px 24px',
            },
            [theme.breakpoints.up('md')]: {
                padding: '24px 24px 8px 24px',
            },
        }),
        headerText: Object.freeze({
            fontWeight: 900,
            fontSize: '44px',
            margin: 0,
            lineHeight: '48px',
            fontFamily: theme.typography.fontFamily,
        }),
        numberResults: Object.freeze({
            fontWeight: 800,
        }),
    });

export const makeHeldRowsStyles = theme =>
    Object.freeze({
        intro: Object.freeze({ marginBottom: '24px' }),
        /*
         * Full width, or each card sizes to its own longest line and the
         * rows render as a ragged staircase of different widths.
         */
        row: Object.freeze({
            padding: '16px',
            marginBottom: '16px',
            width: '100%',
            boxSizing: 'border-box',
        }),
        rowHeading: Object.freeze({ marginBottom: '8px' }),
        error: Object.freeze({
            color: COLOURS.RED,
            marginBottom: '16px',
        }),
        fix: Object.freeze({ marginBottom: '8px' }),
        field: Object.freeze({
            fontWeight: theme.typography.fontWeightSemiBold,
        }),
        note: Object.freeze({ fontStyle: 'italic', marginTop: '8px' }),
        answer: Object.freeze({
            marginTop: '12px',
            padding: '12px',
            background: COLOURS.HOVER_GREY,
            borderLeft: `3px solid ${COLOURS.LIGHT_BORDER}`,
            whiteSpace: 'pre-wrap',
        }),
        actions: Object.freeze({ marginTop: '12px' }),
    });

export const makeAskAboutRowDialogStyles = Object.freeze({
    held: Object.freeze({ margin: '12px 0' }),
    field: Object.freeze({ marginTop: '12px' }),
    note: Object.freeze({ marginTop: '12px', fontStyle: 'italic' }),
    error: Object.freeze({ color: COLOURS.RED, marginTop: '8px' }),
});

export const makeDashboardAutomationReportStyles = theme =>
    Object.freeze({
        section: Object.freeze({
            padding: '16px',
            marginBottom: '24px',
            width: '100%',
            boxSizing: 'border-box',
        }),
        title: Object.freeze({ marginBottom: '16px' }),
        heading: Object.freeze({ marginBottom: '8px' }),
        intro: Object.freeze({ marginBottom: '16px' }),
        note: Object.freeze({ fontStyle: 'italic', marginTop: '12px' }),
        stale: Object.freeze({
            color: COLOURS.AMBER_800,
            marginBottom: '16px',
        }),
        error: Object.freeze({
            color: COLOURS.RED,
            marginBottom: '16px',
        }),
        stats: Object.freeze({
            display: 'flex',
            flexWrap: 'wrap',
            gap: '24px',
        }),
        stat: Object.freeze({ minWidth: '140px' }),
        statValue: Object.freeze({
            fontSize: '28px',
            fontWeight: theme.typography.fontWeightSemiBold,
        }),
        statLabel: Object.freeze({ color: COLOURS.DARK_GREY }),
        windows: Object.freeze({
            display: 'flex',
            gap: '12px',
            marginBottom: '16px',
        }),
        window: Object.freeze({
            background: 'none',
            // The same border MUI gives an outlined button, so the
            // unchosen windows read as a set with the rest of the page.
            border: '1px solid rgba(0, 0, 0, 0.23)',
            borderRadius: '4px',
            padding: '6px 12px',
            cursor: 'pointer',
            font: 'inherit',
        }),
        windowChosen: Object.freeze({
            background: COLOURS.NEAR_BLACK,
            border: `1px solid ${COLOURS.NEAR_BLACK}`,
            borderRadius: '4px',
            color: COLOURS.WHITE,
            padding: '6px 12px',
            cursor: 'pointer',
            font: 'inherit',
        }),
        caveat: Object.freeze({ marginBottom: '8px' }),
    });

export const makeAutomationReportCodeTableStyles = Object.freeze({
    note: Object.freeze({
        fontStyle: 'italic',
        marginBottom: '12px',
    }),
    retired: Object.freeze({ color: COLOURS.MEDIUM_GREY }),
    numeric: Object.freeze({ textAlign: 'right' }),
    toggle: Object.freeze({
        background: 'none',
        border: 'none',
        padding: 0,
        color: COLOURS.MATERIAL_BLUE,
        cursor: 'pointer',
        font: 'inherit',
        textDecoration: 'underline',
    }),
});

export const makeRowReviewQueueStyles = Object.freeze({
    section: Object.freeze({ marginBottom: '32px' }),
    // The same sizes as the tables below it, which it shares a page with.
    table: Object.freeze({
        '& td': Object.freeze({ fontSize: '0.9375rem' }),
        '& th': Object.freeze({ fontSize: '0.875rem' }),
    }),
    heading: Object.freeze({ marginBottom: '8px' }),
    empty: Object.freeze({ padding: '16px', fontStyle: 'italic' }),
    message: Object.freeze({
        whiteSpace: 'pre-wrap',
        maxWidth: '420px',
        display: 'block',
    }),
    error: Object.freeze({ color: COLOURS.RED, marginBottom: '8px' }),
    waited: Object.freeze({ whiteSpace: 'nowrap' }),
});

export const makeKeepRowWaitingDialogStyles = Object.freeze({
    said: Object.freeze({
        whiteSpace: 'pre-wrap',
        margin: '12px 0',
        padding: '12px',
        background: COLOURS.HOVER_GREY,
        borderLeft: `3px solid ${COLOURS.LIGHT_BORDER}`,
    }),
    field: Object.freeze({ marginTop: '12px' }),
    error: Object.freeze({ color: COLOURS.RED, marginTop: '8px' }),
    note: Object.freeze({ marginTop: '12px', fontStyle: 'italic' }),
});

/*
 * The bulk action sits directly above the rows it acts on, laid out in a
 * line so the count, the reason and the button read as one sentence.
 */
export const makeBulkRemoveBarStyles = Object.freeze({
    bar: Object.freeze({
        display: 'flex',
        flexWrap: 'wrap',
        alignItems: 'center',
        gap: '12px',
        marginBottom: '8px',
    }),
    count: Object.freeze({ fontSize: '0.9rem' }),
    reason: Object.freeze({ minWidth: '240px' }),
});

export const makeDashboardGuidedModerationStyles = Object.freeze({
    /*
     * The controls stay with the moderator down the page. In the split view
     * there are two scrolling boxes stacked, so the page itself still
     * scrolls and the tag picker would otherwise leave the viewport while
     * they work through the second section.
     */
    controls: Object.freeze({
        padding: '16px',
        marginBottom: '24px',
        display: 'flex',
        alignItems: 'center',
        flexWrap: 'wrap',
        gap: '12px',
        position: 'sticky',
        top: 0,
        zIndex: 3,
    }),
    /*
     * Its own line above the picker: it explains what the checkboxes are
     * for, so it has to be read before them rather than squeezed between
     * two controls.
     */
    tagHelp: Object.freeze({ flexBasis: '100%', fontSize: '1rem' }),
    /*
     * MUI v3's body1 is 0.875rem, a size for a label beside a control.
     * These are paragraphs a moderator reads once and then acts on - what
     * the list is, and what approving will do - so they are set at 1rem.
     */
    prose: Object.freeze({
        fontSize: '1rem',
        /*
         * Its own line, always. Sharing one with the buttons, it held them
         * on the right of the panel until the sentence grew long enough to
         * wrap - and then they dropped to a line of their own. Where the
         * buttons sit should not depend on how wide the window is.
         */
        flexBasis: '100%',
        marginBottom: '4px',
    }),
    /*
     * Above the rows it is about, not among the page's controls: it acts on
     * one section rather than on the list, and a moderator reading "the
     * checks did not finish on these rows" should find the way to ask again
     * in the same breath.
     */
    recheck: Object.freeze({
        marginBottom: '12px',
    }),
    decision: Object.freeze({
        padding: '16px',
        marginBottom: '24px',
        display: 'flex',
        alignItems: 'center',
        flexWrap: 'wrap',
        gap: '12px',
    }),
    error: Object.freeze({ color: COLOURS.RED, marginBottom: '16px' }),
    summary: Object.freeze({ marginBottom: '16px', fontSize: '1rem' }),
    /*
     * The figures a moderator came for, read before any sentence. They
     * were a clause each in one running paragraph - "13 rows from Demo
     * Contributor. 0 where the checks did not finish, 4 to remove, 0 to
     * approve. 4 row(s) are still waiting..." - which has to be parsed
     * rather than looked at.
     */
    figures: Object.freeze({
        display: 'flex',
        flexWrap: 'wrap',
        gap: '32px',
        margin: '4px 0 16px',
    }),
    figure: Object.freeze({ minWidth: '110px' }),
    figureValue: Object.freeze({
        fontSize: '1.75rem',
        fontWeight: 700,
        lineHeight: 1.2,
    }),
    /*
     * Wraps rather than truncates: the labels say what a number means, and
     * "Waiting for the contributor" cut to "Waiting for the…" is the half
     * that matters gone.
     */
    figureLabel: Object.freeze({ fontSize: '0.9rem', maxWidth: '160px' }),
    /*
     * The contributor and the list size, which are context rather than
     * figures: true whatever state the list is in.
     */
    provenance: Object.freeze({
        fontSize: '1rem',
        marginBottom: '4px',
    }),
    /*
     * The same bar as the one at the top of the page, with room above it
     * so it reads as the end of the rows rather than part of the last
     * section.
     */
    decisionFooter: Object.freeze({
        display: 'flex',
        flexWrap: 'wrap',
        alignItems: 'center',
        gap: '12px',
        padding: '16px',
        marginTop: '24px',
    }),
    spacer: Object.freeze({ flexGrow: 1 }),
});

export const makeEditRowTagsDialogStyles = Object.freeze({
    /*
     * The two decisions on an unjudged row, side by side and set apart
     * from the tag controls above: they settle the row rather than change
     * what is on it.
     */
    decisions: Object.freeze({
        display: 'flex',
        flexWrap: 'wrap',
        gap: '12px',
        margin: '12px 0 4px',
    }),
    prose: Object.freeze({
        fontSize: '15px',
        lineHeight: 1.5,
        margin: '8px 0',
    }),
    values: Object.freeze({
        marginBottom: '16px',
        // On the children, not the box: Typography sets its own size, so a
        // size on the parent alone changes nothing. The submitted values
        // are what the decision is made on.
        '& p': Object.freeze({ fontSize: '0.9375rem' }),
    }),
    label: Object.freeze({ color: COLOURS.MEDIUM_GREY }),
    heading: Object.freeze({ marginTop: '8px' }),
    empty: Object.freeze({ fontStyle: 'italic' }),
    tags: Object.freeze({ margin: '8px 0' }),
    tagRow: Object.freeze({
        display: 'flex',
        alignItems: 'center',
        gap: '8px',
        marginBottom: '8px',
    }),
    chip: Object.freeze({ marginRight: '4px' }),
    /*
     * The rule a moderator is applying, not decoration: which section a row
     * is in follows from its errors, and that is the whole reason for
     * changing one.
     */
    rule: Object.freeze({
        color: COLOURS.MEDIUM_GREY,
        margin: '12px 0',
        fontSize: '1rem',
    }),
    warning: Object.freeze({
        color: COLOURS.AMBER_800,
        marginBottom: '8px',
        fontSize: '1rem',
    }),
    add: Object.freeze({
        display: 'flex',
        alignItems: 'center',
        gap: '12px',
        marginTop: '8px',
    }),
    select: Object.freeze({ minWidth: '260px' }),
    error: Object.freeze({ color: COLOURS.RED, marginTop: '12px' }),
});

/*
 * The rows a part-published list has already sent to OS Hub. Spaced away
 * from the sections above and visibly plainer, because nothing in it is
 * actionable - it is a record rather than a queue.
 */
export const makePublishedRowsSectionStyles = Object.freeze({
    section: Object.freeze({
        marginTop: '40px',
        marginBottom: '32px',
        padding: '16px',
    }),
    /*
     * The heading and the sentence under it are one target. The pointer
     * says so, and the outline is the keyboard's only sign of where it
     * is, so it is left alone rather than reset away.
     */
    headerTarget: Object.freeze({
        cursor: 'pointer',
        display: 'block',
    }),
    toggle: Object.freeze({
        textTransform: 'uppercase',
        fontWeight: 700,
        letterSpacing: '0.5px',
        whiteSpace: 'nowrap',
    }),
    rowRemoveButton: Object.freeze({
        whiteSpace: 'nowrap',
        minWidth: 0,
    }),
    header: Object.freeze({
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        flexWrap: 'wrap',
        gap: '8px',
    }),
    title: Object.freeze({ fontSize: '1.15rem' }),
    prose: Object.freeze({
        fontSize: '1rem',
        lineHeight: 1.5,
        margin: '8px 0',
    }),
    capped: Object.freeze({
        fontSize: '0.95rem',
        fontStyle: 'italic',
        margin: '8px 0',
    }),
    table: Object.freeze({ marginTop: '8px' }),
});

export const makeGuidedModerationSectionStyles = Object.freeze({
    section: Object.freeze({ marginBottom: '32px' }),
    clickableRow: Object.freeze({ cursor: 'pointer' }),
    editButton: Object.freeze({ whiteSpace: 'nowrap' }),
    editIcon: Object.freeze({ fontSize: '18px', marginRight: '4px' }),
    heading: Object.freeze({ marginBottom: '8px' }),
    // Prose under the heading, read before the table it describes.
    description: Object.freeze({ marginBottom: '8px', fontSize: '1rem' }),
    empty: Object.freeze({ padding: '16px', fontStyle: 'italic' }),
    /*
     * A row can carry several errors, and a Chip is taller than the line it
     * sits on: laid out as inline boxes they ride over each other when they
     * wrap, so the cell lays them out as a wrapping flex row instead.
     */
    tagList: Object.freeze({
        display: 'flex',
        flexWrap: 'wrap',
        alignItems: 'center',
    }),
    /*
     * Two errors of the same kind sit side by side, so each needs an edge of
     * its own: the gap alone reads as one long chip. The critical ones are
     * filled, so theirs is the page's own background rather than a colour
     * that would fight the fill; the suggestion-only ones are outlined
     * instead of faded, which took their text down with their background.
     */
    criticalChip: Object.freeze({
        margin: '3px 8px 3px 0',
        border: `1px solid ${COLOURS.WHITE}`,
    }),
    suggestionChip: Object.freeze({
        margin: '3px 8px 3px 0',
        backgroundColor: COLOURS.LIGHTEST_GREY,
        border: `1px solid ${COLOURS.LIGHT_BORDER_GREY}`,
        color: COLOURS.DARK_GREY,
    }),
    incomplete: Object.freeze({ fontStyle: 'italic' }),
    /*
     * The whole list goes on one page, so the box scrolls rather than the
     * page: a moderator keeps the controls and the headers in view while
     * working down a list of any length.
     */
    scrollBox: Object.freeze({
        maxHeight: '60vh',
        overflow: 'auto',
    }),
    /*
     * MUI v3's Table collapses its borders, and a browser does not honour
     * `position: sticky` on a cell inside a collapsed-border table.
     * Separating them (with no spacing, so nothing moves) is what makes the
     * header pin - the same thing MUI v4's `stickyHeader` does.
     */
    table: Object.freeze({
        borderCollapse: 'separate',
        borderSpacing: 0,
        /*
         * MUI v3 sets body cells to 0.8125rem and header cells to 0.75rem,
         * sizes meant for a table skimmed for one value. Every cell of
         * these is read: a moderator judges a row by the name and address
         * in it, so they are set to the size the rest of the page uses.
         */
        '& td': Object.freeze({ fontSize: '0.9375rem' }),
        '& th': Object.freeze({ fontSize: '0.875rem' }),
    }),
    /*
     * Sticky goes on each header cell, not on the row: a row's background
     * does not paint over the cells scrolling beneath it, so a sticky row
     * shows the body through itself.
     */
    stickyCell: Object.freeze({
        position: 'sticky',
        top: 0,
        zIndex: 2,
        backgroundColor: COLOURS.WHITE,
    }),
});

export const makeGuidedModerationEmailDialogStyles = Object.freeze({
    field: Object.freeze({ marginBottom: '16px' }),
    note: Object.freeze({ marginBottom: '16px' }),
    warning: Object.freeze({
        color: COLOURS.AMBER_800,
        marginBottom: '16px',
    }),
    error: Object.freeze({ color: COLOURS.RED, marginBottom: '16px' }),
    spacer: Object.freeze({ flexGrow: 1 }),
});
