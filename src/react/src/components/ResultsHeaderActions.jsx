import React, { useState } from 'react';
import { bool, number } from 'prop-types';
import { connect } from 'react-redux';
import Button from '@material-ui/core/Button';
import LinearProgress from '@material-ui/core/LinearProgress';
import Tooltip from '@material-ui/core/Tooltip';
import LinkIcon from '@material-ui/icons/Link';
import { withStyles } from '@material-ui/core/styles';
import get from 'lodash/get';
import noop from 'lodash/noop';

import CopySearch from './CopySearch';
import DownloadButtonWithFlags from './DownloadButtonWithFlags';
import LoginRequiredDialog from './LoginRequiredDialog';
import { userPropType } from '../util/propTypes';
import { makeHeaderIconTooltipStyles } from '../util/styles';

const styles = theme =>
    Object.freeze({
        root: Object.freeze({
            display: 'flex',
            alignItems: 'center',
            flexShrink: 0,
        }),
        tooltip: makeHeaderIconTooltipStyles(theme),
        // Square icon button, the same size as the compact Download beside it.
        copyLinkButton: Object.freeze({
            width: '40px',
            height: '40px',
            minWidth: '40px',
            marginLeft: '8px',
            padding: 0,
            backgroundColor: 'rgba(13, 17, 40, 0.08)',
            '&:hover': {
                backgroundColor: 'rgba(13, 17, 40, 0.16)',
            },
        }),
        copyLinkIcon: Object.freeze({
            color: '#1C1B1F',
            transform: 'rotate(-45deg)',
        }),
        progress: Object.freeze({
            width: '120px',
            fontFamily: theme.typography.fontFamily,
            fontSize: '14px',
        }),
    });

// Download and Copy Link as icon buttons for the "Facilities" title line of
// the search results (OSDEV-2877). Each shows its name on hover.
function ResultsHeaderActions({
    facilitiesCount,
    isSameContributor,
    anonymisedOnly,
    downloadedRows,
    downloadingCSV,
    embed,
    user,
    classes,
}) {
    const [loginRequiredDialogIsOpen, setLoginRequiredDialogIsOpen] = useState(
        false,
    );

    const progress = facilitiesCount
        ? (downloadedRows * 100) / facilitiesCount
        : 0;

    return (
        <div className={classes.root}>
            {downloadingCSV ? (
                <div className={classes.progress}>
                    Downloading...
                    <LinearProgress variant="determinate" value={progress} />
                </div>
            ) : (
                <DownloadButtonWithFlags
                    compact
                    embed={embed}
                    facilitiesCount={facilitiesCount}
                    isSameContributor={isSameContributor}
                    userAllowedRecords={user.allowed_records_number}
                    setLoginRequiredDialogIsOpen={setLoginRequiredDialogIsOpen}
                    anonymisedOnly={anonymisedOnly}
                />
            )}
            <Tooltip
                title="Copy link to this search"
                placement="bottom"
                classes={{ tooltip: classes.tooltip }}
            >
                <span>
                    <CopySearch>
                        <Button
                            variant="text"
                            onClick={noop}
                            aria-label="Copy link to this search"
                            className={classes.copyLinkButton}
                        >
                            <LinkIcon className={classes.copyLinkIcon} />
                        </Button>
                    </CopySearch>
                </span>
            </Tooltip>
            <LoginRequiredDialog
                open={loginRequiredDialogIsOpen}
                onClose={() => setLoginRequiredDialogIsOpen(false)}
            />
        </div>
    );
}

ResultsHeaderActions.defaultProps = {
    user: { isAnon: true },
};

ResultsHeaderActions.propTypes = {
    facilitiesCount: number.isRequired,
    isSameContributor: bool.isRequired,
    anonymisedOnly: bool.isRequired,
    downloadedRows: number.isRequired,
    downloadingCSV: bool.isRequired,
    embed: bool.isRequired,
    user: userPropType,
};

const mapStateToProps = ({
    auth: {
        user: { user },
    },
    facilities: {
        facilities: { data },
    },
    facilitiesDownload: {
        facilities: { data: downloadData },
    },
    logDownload: { fetching: downloadingCSV },
    embeddedMap: { embed },
}) => ({
    user,
    facilitiesCount: get(data, 'count', 0) || 0,
    isSameContributor: !!get(data, 'is_same_contributor', false),
    anonymisedOnly: !!get(data, 'anonymised_only', false),
    downloadedRows: get(downloadData, 'results.rows', []).length,
    downloadingCSV,
    embed: !!embed,
});

export default connect(mapStateToProps)(
    withStyles(styles)(ResultsHeaderActions),
);
