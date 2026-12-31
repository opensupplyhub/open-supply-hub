import React, { useEffect, useMemo, useState } from 'react';
import { arrayOf, string, bool, shape, number, object } from 'prop-types';
import { connect } from 'react-redux';
import includes from 'lodash/includes';
import Button from '@material-ui/core/Button';
import Tooltip from '@material-ui/core/Tooltip';
import { withStyles, withTheme } from '@material-ui/core/styles';

import { toast } from 'react-toastify';

import downloadFacilities from '../actions/downloadFacilities';
import {
    hideDownloadLimitCheckoutUrlError,
    clearDownloadLimitCheckoutUrl,
    downloadLimitCheckoutUrl,
} from '../actions/downloadLimit';
import DownloadIcon from './DownloadIcon';
import ArrowDropDownIcon from './ArrowDropDownIcon';
import { hideLogDownloadError } from '../actions/logDownload';
import DownloadMenu from '../components/DownloadMenu';
import {
    FREE_FACILITIES_DOWNLOAD_LIMIT,
    PRIVATE_INSTANCE,
} from '../util/constants';
import { convertFeatureFlagsObjectToListOfActiveFlags } from '../util/util';
import getTooltipForFacilitiesDownload from '../util/getTooltipForFacilitiesDownload';
import { makeHeaderIconTooltipStyles } from '../util/styles';

const downloadFacilitiesStyles = theme =>
    Object.freeze({
        listHeaderButtonStyles: Object.freeze({
            height: '45px',
            margin: '5px 0',
            marginRight: '1em',
            backgroundColor: theme.palette.action.main,
            color: theme.palette.getContrastText(theme.palette.action.main),
            fontSize: '16px',
            fontWeight: 900,
            lineHeight: '20px',
            '&:hover': {
                backgroundColor: theme.palette.action.dark,
            },
        }),
        // Icon-only variant for the results header (OSDEV-2877).
        compactTooltip: makeHeaderIconTooltipStyles(theme),
        compactTooltipTitle: Object.freeze({
            display: 'block',
            fontWeight: 800,
        }),
        // Square icon button, the same size as Copy Link beside it; the
        // brand yellow keeps Download easy to spot.
        compactButtonStyles: Object.freeze({
            width: '40px',
            height: '40px',
            minWidth: '40px',
            margin: 0,
            padding: 0,
            border: 'none',
            backgroundColor: theme.palette.action.main,
            '&:hover': {
                border: 'none',
                backgroundColor: theme.palette.action.dark,
            },
        }),
        buttonText: Object.freeze({
            marginLeft: '0.2rem',
            marginRight: '0.6rem',
        }),
        downloadTooltip: {
            fontSize: '0.875rem',
            fontFamily: theme.typography.fontFamily,
        },
        buttonContent: {
            display: 'flex',
            alignItems: 'center',
            textTransform: 'none',
        },
    });

const DownloadFacilitiesButton = ({
    /* from state */
    dispatch,
    isEmbedded,
    activeFeatureFlags,
    logDownloadError,
    user,
    userAllowedRecords,
    checkoutUrl,
    checkoutUrlError,
    /* from props */
    disabled,
    upgrade,
    setLoginRequiredDialogIsOpen,
    classes,
    theme,
    facilitiesCount,
    isSameContributor,
    anonymisedOnly,
    compact,
}) => {
    const [anchorEl, setAnchorEl] = React.useState(null);
    // The compact button's hover text opens below it, over the CSV / Excel
    // menu, so it is shown only while that menu is closed.
    const [compactTooltipHovered, setCompactTooltipHovered] = useState(false);
    const isPrivateInstance = includes(activeFeatureFlags, PRIVATE_INSTANCE);

    const actionContrastText = theme.palette.getContrastText(
        theme.palette.action.main,
    );

    useEffect(() => {
        if (Array.isArray(logDownloadError) && logDownloadError.length > 0) {
            toast(logDownloadError[0]);
            dispatch(hideLogDownloadError());
        }
    }, [logDownloadError]);

    useEffect(() => {
        if (checkoutUrl) {
            window.location.href = checkoutUrl;
            dispatch(clearDownloadLimitCheckoutUrl());
        }
        if (checkoutUrlError) {
            toast(checkoutUrlError);
            dispatch(hideDownloadLimitCheckoutUrlError());
        }
    }, [checkoutUrl, checkoutUrlError]);

    const handleUpgrade = () => {
        const redirectPath = window.location.pathname + window.location.search;
        dispatch(downloadLimitCheckoutUrl(redirectPath));
    };
    const handleClick = event => {
        if (upgrade && !user.isAnon) {
            handleUpgrade();
        } else {
            setAnchorEl(event.currentTarget);
        }
    };
    const handleClose = () => setAnchorEl(null);
    const handleDownload = format => {
        dispatch(downloadFacilities(format, { isEmbedded, isSameContributor }));
    };
    const selectFormatAndDownload = format => {
        if (!user.isAnon || isEmbedded) {
            handleDownload(format);
        } else {
            setLoginRequiredDialogIsOpen(true);
        }
        handleClose();
    };

    const tooltipTitle = useMemo(
        () =>
            getTooltipForFacilitiesDownload({
                user,
                userAllowedRecords,
                isEmbedded,
                isPrivateInstance,
                upgrade,
                classes,
                facilitiesCount,
                isSameContributor,
                anonymisedOnly,
            }),
        [
            user,
            userAllowedRecords,
            isEmbedded,
            isPrivateInstance,
            upgrade,
            classes,
            facilitiesCount,
            isSameContributor,
            anonymisedOnly,
        ],
    );

    const buttonLabel =
        upgrade && !user.isAnon ? 'Purchase More Downloads' : 'Download';
    const compactLabel =
        upgrade && !user.isAnon
            ? 'Purchase More Downloads'
            : 'Download as CSV or Excel';

    // The icon-only button shows its name on hover, above any limit or
    // upgrade note the full-size button already shows there.
    const compactTooltipTitle = (
        <>
            <span className={classes.compactTooltipTitle}>{compactLabel}</span>
            {tooltipTitle || null}
        </>
    );

    return (
        <Tooltip
            title={compact ? compactTooltipTitle : tooltipTitle}
            placement={compact ? 'bottom' : 'left'}
            classes={compact ? { tooltip: classes.compactTooltip } : undefined}
            {...(compact
                ? {
                      open: compactTooltipHovered && !anchorEl,
                      onOpen: () => setCompactTooltipHovered(true),
                      onClose: () => setCompactTooltipHovered(false),
                  }
                : {})}
        >
            <div>
                <Button
                    disabled={disabled}
                    variant={compact ? 'text' : 'outlined'}
                    className={
                        compact
                            ? classes.compactButtonStyles
                            : classes.listHeaderButtonStyles
                    }
                    aria-label={compact ? compactLabel : undefined}
                    aria-owns={anchorEl ? 'download-menu' : undefined}
                    aria-haspopup="true"
                    onClick={handleClick}
                >
                    <div className={classes.buttonContent}>
                        <DownloadIcon
                            color={
                                disabled
                                    ? 'rgba(0, 0, 0, 0.26)'
                                    : actionContrastText
                            }
                        />
                        {compact ? null : (
                            <span className={classes.buttonText}>
                                {buttonLabel}
                            </span>
                        )}
                        {upgrade || compact ? (
                            ''
                        ) : (
                            <ArrowDropDownIcon
                                color={
                                    disabled
                                        ? 'rgba(0, 0, 0, 0.26)'
                                        : actionContrastText
                                }
                            />
                        )}
                    </div>
                </Button>
                <DownloadMenu
                    anchorEl={anchorEl}
                    onClose={handleClose}
                    onSelectFormat={selectFormatAndDownload}
                />
            </div>
        </Tooltip>
    );
};

DownloadFacilitiesButton.defaultProps = {
    compact: false,
    disabled: false,
    upgrade: false,
    userAllowedRecords: FREE_FACILITIES_DOWNLOAD_LIMIT,
    logDownloadError: null,
    checkoutUrl: null,
    checkoutUrlError: null,
    isSameContributor: false,
    anonymisedOnly: false,
};

DownloadFacilitiesButton.propTypes = {
    compact: bool,
    disabled: bool,
    upgrade: bool,
    anonymisedOnly: bool,
    userAllowedRecords: number,
    logDownloadError: arrayOf(string),
    user: shape({
        isAnon: bool.isRequired,
    }).isRequired,
    checkoutUrl: string,
    checkoutUrlError: string,
    classes: object.isRequired,
    activeFeatureFlags: arrayOf(string).isRequired,
    facilitiesCount: number.isRequired,
    isSameContributor: bool,
};

function mapStateToProps({
    auth: {
        user: { user },
    },
    logDownload: { error: logDownloadError },
    embeddedMap: { embed: isEmbedded },
    downloadLimit: {
        checkout: { checkoutUrl, error: checkoutUrlError },
    },
    featureFlags: { flags },
}) {
    return {
        user,
        logDownloadError,
        isEmbedded,
        checkoutUrl,
        checkoutUrlError,
        activeFeatureFlags: convertFeatureFlagsObjectToListOfActiveFlags(flags),
    };
}

export default connect(mapStateToProps)(
    withTheme()(withStyles(downloadFacilitiesStyles)(DownloadFacilitiesButton)),
);
