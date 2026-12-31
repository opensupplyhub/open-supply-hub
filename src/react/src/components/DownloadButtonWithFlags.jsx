import React from 'react';
import { bool, number, func } from 'prop-types';
import FeatureFlag from './FeatureFlag';
import DownloadFacilitiesButton from './DownloadFacilitiesButton';
import { PRIVATE_INSTANCE, FACILITIES_DOWNLOAD_LIMIT } from '../util/constants';

function DownloadButtonWithFlags({
    embed,
    facilitiesCount,
    isSameContributor,
    userAllowedRecords,
    setLoginRequiredDialogIsOpen,
    anonymisedOnly,
    compact,
}) {
    const count = facilitiesCount == null ? 0 : facilitiesCount;

    return (
        <FeatureFlag
            flag={PRIVATE_INSTANCE}
            alternative={
                <DownloadFacilitiesButton
                    disabled={
                        anonymisedOnly ||
                        (embed && count > FACILITIES_DOWNLOAD_LIMIT)
                    }
                    upgrade={
                        !embed &&
                        !isSameContributor &&
                        count > userAllowedRecords
                    }
                    userAllowedRecords={userAllowedRecords}
                    setLoginRequiredDialogIsOpen={setLoginRequiredDialogIsOpen}
                    facilitiesCount={count}
                    isSameContributor={isSameContributor}
                    anonymisedOnly={anonymisedOnly}
                    compact={compact}
                />
            }
        >
            <DownloadFacilitiesButton
                disabled={anonymisedOnly || count > FACILITIES_DOWNLOAD_LIMIT}
                userAllowedRecords={FACILITIES_DOWNLOAD_LIMIT}
                setLoginRequiredDialogIsOpen={setLoginRequiredDialogIsOpen}
                facilitiesCount={count}
                isSameContributor={isSameContributor}
                anonymisedOnly={anonymisedOnly}
                compact={compact}
            />
        </FeatureFlag>
    );
}

DownloadButtonWithFlags.propTypes = {
    embed: bool.isRequired,
    facilitiesCount: number,
    isSameContributor: bool,
    userAllowedRecords: number.isRequired,
    setLoginRequiredDialogIsOpen: func.isRequired,
    anonymisedOnly: bool,
    compact: bool,
};

DownloadButtonWithFlags.defaultProps = {
    compact: false,
    facilitiesCount: 0,
    isSameContributor: false,
    anonymisedOnly: false,
};

export default DownloadButtonWithFlags;
