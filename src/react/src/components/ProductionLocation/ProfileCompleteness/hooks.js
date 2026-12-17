import { useEffect, useState } from 'react';
import { useSelector } from 'react-redux';

import apiRequest from '../../../util/apiRequest';
import { makeGetProfileCompletenessURL } from '../../../util/util';
import { SHOW_PROFILE_COMPLETENESS } from '../../../util/constants';

/*
The sidebar card, the "Jump to" entry and the section all read the score,
so one request per location is shared between them. Only the latest
location is kept: the page shows one location at a time.
*/
let cachedRequest = { osId: null, promise: null };

const fetchProfileCompleteness = osId => {
    if (cachedRequest.osId !== osId) {
        cachedRequest = {
            osId,
            promise: apiRequest
                .get(makeGetProfileCompletenessURL(osId))
                .then(({ data }) => data)
                .catch(() => null),
        };
    }
    return cachedRequest.promise;
};

/*
Loads the profile completeness score for a production location.

No request is made while the show_profile_completeness switch is off. The
endpoint also answers 404 then, and for a location with no score, so
anything but a successful response means "show nothing".
*/
const useProfileCompleteness = (osId, { skip = false } = {}) => {
    const isSwitchOn = useSelector(
        ({ featureFlags }) =>
            !featureFlags?.fetching &&
            !!featureFlags?.flags?.[SHOW_PROFILE_COMPLETENESS],
    );
    const [profileCompleteness, setProfileCompleteness] = useState(null);

    useEffect(() => {
        setProfileCompleteness(null);

        if (!osId || !isSwitchOn || skip) {
            return undefined;
        }

        let isCurrent = true;
        fetchProfileCompleteness(osId).then(data => {
            if (isCurrent) {
                setProfileCompleteness(data);
            }
        });

        return () => {
            isCurrent = false;
        };
    }, [osId, isSwitchOn, skip]);

    return profileCompleteness;
};

export default useProfileCompleteness;
