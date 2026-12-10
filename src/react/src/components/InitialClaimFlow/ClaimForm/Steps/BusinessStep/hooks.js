import { useEffect } from 'react';

import findSelectedOption from '../utils';
import { COMPANY_ADDRESS_VERIFICATION_OPTIONS } from './constants';

// The stored method is the option's label, so resolve it to its option
// the same way the step's select does.
const isWebsiteVerification = verificationMethod =>
    findSelectedOption(COMPANY_ADDRESS_VERIFICATION_OPTIONS, verificationMethod)
        ?.value === 'company-website-address';

/**
 * Custom hook to handle verification URL field clearing when verification
 * method changes. Clears the URL and documents fields when switching
 * between different verification methods.
 *
 * `businessWebsite` is also the Company Website field of the production
 * location profile (OSDEV-2680), so it and its "Show on profile" switch
 * are cleared only when the website was the evidence being replaced.
 * Switching between other methods leaves the profile website untouched.
 */
const useVerificationMethodChange = (
    verificationMethod,
    prevVerificationMethod,
    updateField,
) => {
    useEffect(() => {
        if (
            prevVerificationMethod &&
            verificationMethod !== prevVerificationMethod
        ) {
            // Clear verification URLs and documents when switching methods.
            updateField('businessLinkedinProfile', '');
            updateField('companyAddressVerificationDocuments', []);

            if (isWebsiteVerification(prevVerificationMethod)) {
                updateField('businessWebsite', '');
                updateField('facilityWebsitePubliclyVisible', false);
            }
        }
    }, [verificationMethod, prevVerificationMethod, updateField]);
};

export default useVerificationMethodChange;
