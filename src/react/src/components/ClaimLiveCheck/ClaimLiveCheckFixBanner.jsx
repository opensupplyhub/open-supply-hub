import React from 'react';
import { object } from 'prop-types';
import Button from '@material-ui/core/Button';
import Typography from '@material-ui/core/Typography';
import { withStyles } from '@material-ui/core/styles';

import {
    CLAIM_LIVE_CHECK_FIELD_LABELS,
    makeFixBannerTitle,
    SAME_DOCUMENTS_TEXT,
} from './constants';
import { fixBannerStyles } from './styles';
import { focusFixField, getShownFixes, hadDocuments } from './utils';

// The banner at the top of the pending claim edit page while the
// claim's latest check did not pass: one link per flagged field.
const ClaimLiveCheckFixBanner = ({ classes, fixesByField }) => {
    const fields = Object.keys(fixesByField);
    if (fields.length === 0) {
        return null;
    }
    const fixes = fields.reduce(
        (all, field) => [...all, ...fixesByField[field]],
        [],
    );
    const claimHadDocuments = hadDocuments(fixes);
    return (
        <div className={classes.banner} role="status">
            <Typography component="h2" className={classes.bannerTitle}>
                {makeFixBannerTitle(
                    getShownFixes(fixes).length,
                    claimHadDocuments,
                )}
            </Typography>
            <ul className={classes.bannerLinks}>
                {fields.map(field => (
                    <li key={field}>
                        <Button
                            className={classes.bannerLink}
                            onClick={() =>
                                focusFixField(fixesByField[field][0])
                            }
                            disableRipple
                        >
                            {CLAIM_LIVE_CHECK_FIELD_LABELS[field]}
                        </Button>
                    </li>
                ))}
            </ul>
            {claimHadDocuments && (
                <Typography className={classes.bannerText}>
                    {SAME_DOCUMENTS_TEXT}
                </Typography>
            )}
        </div>
    );
};

ClaimLiveCheckFixBanner.propTypes = {
    classes: object.isRequired,
    fixesByField: object.isRequired,
};

export default withStyles(fixBannerStyles)(ClaimLiveCheckFixBanner);
