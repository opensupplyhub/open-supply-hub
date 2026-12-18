import React, { useEffect, useState } from 'react';
import { bool, number, string } from 'prop-types';
import { connect } from 'react-redux';

import {
    ENABLE_GUIDED_MODERATION,
    ENABLE_LIST_AUTO_APPROVAL,
    facilityListStatusChoicesEnum,
} from '../../util/constants';
import {
    fetchListModerationStatus,
    makeGuidedModerationRoute,
    makePendingRowsRoute,
    plural,
} from '../../util/listModeration';
import { notice } from './styles';
import { Btn } from './ui';

const bannerStyle = Object.freeze({
    ...notice.base,
    margin: '0 0.5rem 20px 0.5rem',
});

/*
 * The one line the existing list page carries for list automation: a
 * way into guided moderation for a moderator, and for the owner a way
 * to the rows that are pending after an automatic approval. It asks
 * the server nothing, and draws nothing, while both switches are off.
 */
const ListModerationBanner = ({
    listID,
    listStatus,
    isListOwner,
    guidedEnabled,
    autoEnabled,
}) => {
    const [status, setStatus] = useState(null);
    const enabled = guidedEnabled || autoEnabled;

    useEffect(() => {
        if (!enabled) return undefined;
        let live = true;
        fetchListModerationStatus(listID)
            .then(data => {
                if (live) setStatus(data);
            })
            .catch(() => {
                // The banner is an extra; the list page works without it.
                if (live) setStatus(null);
            });
        return () => {
            live = false;
        };
    }, [enabled, listID, listStatus]);

    if (!enabled || !status) return null;

    const pending = status.pending_count || 0;
    const showModerate =
        status.can_moderate &&
        status.guided_enabled &&
        (listStatus === facilityListStatusChoicesEnum.PENDING || pending > 0);
    const showPending = pending > 0 && (isListOwner || status.can_moderate);
    const removed = status.removed_count || 0;
    // With nothing pending, the owner still needs a way to see which
    // rows a moderator left off OS Hub, and why.
    const showRemoved = removed > 0 && !showPending && isListOwner;

    if (!showModerate && !showPending && !showRemoved) return null;

    return (
        <>
            {showRemoved && (
                <div style={{ ...bannerStyle, ...notice.warning }}>
                    <p style={notice.text}>
                        {`${plural(
                            removed,
                            'row was',
                            'rows were',
                        )} removed by a moderator and ${
                            removed === 1 ? 'is' : 'are'
                        } not on OS Hub.`}
                    </p>
                    <Btn kind="primary" small to={makePendingRowsRoute(listID)}>
                        See which rows and why
                    </Btn>
                </div>
            )}
            {showPending && (
                <div style={{ ...bannerStyle, ...notice.warning }}>
                    <p style={notice.text}>
                        {isListOwner
                            ? `${plural(
                                  pending,
                                  'row is',
                                  'rows are',
                              )} pending and not on OS Hub yet. Fix them, or ask a moderator to take a look.`
                            : `${plural(
                                  pending,
                                  'row is',
                                  'rows are',
                              )} pending on this list and not on OS Hub.`}
                    </p>
                    {isListOwner && (
                        <Btn
                            kind="primary"
                            small
                            to={makePendingRowsRoute(listID)}
                        >
                            Fix pending rows
                        </Btn>
                    )}
                </div>
            )}
            {showModerate && (
                <div style={bannerStyle}>
                    <p style={notice.text}>
                        {listStatus === facilityListStatusChoicesEnum.PENDING
                            ? 'This list is ready for guided moderation: the automated checks have split it into rows to remove and rows to approve.'
                            : 'Open guided moderation to review the pending rows on this list.'}
                    </p>
                    <Btn
                        kind="primary"
                        small
                        to={makeGuidedModerationRoute(listID)}
                    >
                        Open guided moderation
                    </Btn>
                </div>
            )}
        </>
    );
};

ListModerationBanner.defaultProps = {
    listStatus: '',
};

ListModerationBanner.propTypes = {
    listID: number.isRequired,
    listStatus: string,
    isListOwner: bool.isRequired,
    guidedEnabled: bool.isRequired,
    autoEnabled: bool.isRequired,
};

const mapStateToProps = ({ featureFlags: { flags } }) => ({
    guidedEnabled: !!(flags && flags[ENABLE_GUIDED_MODERATION]),
    autoEnabled: !!(flags && flags[ENABLE_LIST_AUTO_APPROVAL]),
});

export default connect(mapStateToProps)(ListModerationBanner);
