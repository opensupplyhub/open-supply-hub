export const CLAIM_LIVE_CHECK_STATUSES = Object.freeze({
    CHECKING: 'CHECKING',
    PASSED: 'PASSED',
    NOT_PASSED: 'NOT_PASSED',
    UNAVAILABLE: 'UNAVAILABLE',
});

export const CLAIM_LIVE_CHECK_FIELDS = Object.freeze({
    EMPLOYMENT: 'employment',
    ADDRESS: 'address',
});

export const CLAIM_LIVE_CHECK_FIELD_LABELS = Object.freeze({
    [CLAIM_LIVE_CHECK_FIELDS.EMPLOYMENT]: 'Employment verification',
    [CLAIM_LIVE_CHECK_FIELDS.ADDRESS]: 'Company address verification',
});

// The preset fixes, keyed as the API names them. `text` is the line in
// a list that already says to upload. `instruction` is the same line
// for under a field of the pending claim edit page, where it stands on
// its own. `targets` are CSS selectors on that page: the claimant is
// taken to the first one that is on the page.
const ADDRESS_PROOF_TARGETS = Object.freeze([
    'label[for="company-address-verification-documents"]',
    '#locationAddressVerificationMethod',
]);

export const CLAIM_LIVE_CHECK_FIXES = Object.freeze({
    upload_document: Object.freeze({
        text:
            'A document that shows the name and address of the production location. A scan or screenshot is fine.',
        instruction:
            'Upload a document that shows the name and address of the production location. A scan or screenshot is fine.',
        field: CLAIM_LIVE_CHECK_FIELDS.ADDRESS,
        targets: ADDRESS_PROOF_TARGETS,
    }),
    unreadable_document: Object.freeze({
        text: 'A clearer scan or screenshot, or a different document.',
        instruction:
            'Upload a clearer scan or screenshot, or a different document.',
        field: CLAIM_LIVE_CHECK_FIELDS.ADDRESS,
        targets: ADDRESS_PROOF_TARGETS,
    }),
    name_and_company_document: Object.freeze({
        text:
            'A document that shows your name and your role at the production location, such as an employment badge or letter of employment.',
        instruction:
            'Upload a document that shows your name and your role at the production location, such as an employment badge or letter of employment.',
        field: CLAIM_LIVE_CHECK_FIELDS.EMPLOYMENT,
        targets: Object.freeze([
            'label[for="employment-verification-upload"]',
            '#claimantEmploymentVerificationMethod',
        ]),
    }),
    company_name_document: Object.freeze({
        text:
            'A document that shows the name of the production location, such as a registration document.',
        instruction:
            'Upload a document that shows the name of the production location, such as a registration document.',
        field: CLAIM_LIVE_CHECK_FIELDS.ADDRESS,
        targets: ADDRESS_PROOF_TARGETS,
    }),
    company_address_document: Object.freeze({
        text:
            'A document that shows the name and address of the production location, such as a utility bill or registration document.',
        instruction:
            'Upload a document that shows the name and address of the production location, such as a utility bill or registration document.',
        field: CLAIM_LIVE_CHECK_FIELDS.ADDRESS,
        targets: ADDRESS_PROOF_TARGETS,
    }),
});

export const CHECK_AND_SUBMIT_BUTTON_TEXT = 'Submit and check my claim';
export const CHECK_AND_SUBMIT_HELPER_TEXT =
    'We check your claim right away. Stay for up to one minute to see your result.';
export const SAVE_AND_CHECK_AGAIN_BUTTON_TEXT = 'Save and check again';

export const CHECKING_TITLE =
    'We are checking your claim. Stay for your result.';
export const CHECKING_STAY_TEXT =
    'It takes up to one minute. If something needs a fix, you can fix it here and get approved faster.';
export const CHECKING_LEAVE_TEXT =
    'Have to leave? We will email your result. Fixing it later can delay your approval.';
export const CHECKING_BAR_LABEL = 'Checking your claim';

// The review service does not report its stages yet, so the steps
// follow the time passed since the check started.
export const CHECKING_STEPS = Object.freeze([
    Object.freeze({ label: 'Claim submitted', startsAtMs: 0 }),
    Object.freeze({ label: 'Reading your documents', startsAtMs: 0 }),
    Object.freeze({
        label: 'Checking the company name and address',
        startsAtMs: 12000,
    }),
    Object.freeze({
        label: 'Checking your link to the company',
        startsAtMs: 30000,
    }),
]);

export const FACT_LABEL_LOCATION = 'About this location';
export const FACT_LABEL_APPROVED = 'When your claim is approved';
export const CHECKING_FACTS = Object.freeze([
    Object.freeze({
        label: FACT_LABEL_APPROVED,
        text:
            'Your profile shows a Claimed badge. Buyers can see the details come from you.',
    }),
    Object.freeze({
        label: FACT_LABEL_APPROVED,
        text:
            'You can add your certifications, number of workers and product types.',
    }),
]);
export const FACT_INTERVAL_MS = 5000;

export const WAITING_TICK_MS = 250;
export const RESULT_HOLD_MS = 600;

export const PASSED_TITLE = 'Your claim is approved.';

export const NOT_PASSED_TITLE =
    'Your claim is submitted, but it did not pass the check.';
// Shown when the claim had documents: the problem is with them.
export const NOT_PASSED_DOCUMENTS_TITLE =
    'Your claim is submitted, but we could not verify it from the documents you shared.';
// The fix a claim gets when it had no document at all. Nothing is
// called "different" then, because there is no earlier document.
export const NO_DOCUMENTS_FIX = 'upload_document';
// These ask for a document that also answers NO_DOCUMENTS_FIX, so that
// line is not shown next to them.
export const FIXES_COVERING_NO_DOCUMENTS = Object.freeze([
    'company_name_document',
    'company_address_document',
]);
const makeUploadTitle = (count, hadDocuments) => {
    if (hadDocuments) {
        return count === 1
            ? 'Upload a different document'
            : 'Upload different documents';
    }
    return count === 1 ? 'Upload a document' : 'Upload documents';
};
export const makeFixLabel = (count, hadDocuments) =>
    `${makeUploadTitle(count, hadDocuments)}:`;
export const SAME_DOCUMENTS_TEXT =
    'We have already checked the documents on your claim. Uploading the same ones again will not change the result.';
export const GO_BACK_BUTTON_TEXT = 'Update my claim';
export const CHOOSE_ONE_LABEL = 'Choose one:';
export const CHOICES_HELPER_TEXT =
    'Updating opens each field that needs a change. If you wait, a person will review your claim, which can take up to 15 business days.';
export const CHOICES_NO_CHECKS_HELPER_TEXT =
    'Updating opens each field that needs a change. We have received your claim, and a person will review it, which can take up to 15 business days.';
export const LEAVE_BUTTON_TEXT = 'Wait for a person to review';

export const UNAVAILABLE_TITLE = 'This is taking longer than usual.';
export const UNAVAILABLE_TEXT =
    'Your claim is submitted. You do not need to do anything.';
export const UNAVAILABLE_EMAIL_TEXT =
    'We will email you the result. If the check cannot finish, a person will review your claim.';

// The check ended without a result and none is coming, so nothing is
// promised by email.
export const NO_RESULT_TITLE = 'We could not check your claim right now.';
export const NO_RESULT_TEXT =
    'Your claim is submitted. A person will review it, which can take up to 15 business days. You do not need to do anything.';

export const makeFixBannerTitle = makeUploadTitle;

export const PANEL_SCROLL_MARGIN_PX = 24;

export const LEFT_FOR_REVIEW_TITLE =
    'Your claim is waiting for a person to review it.';

// The API gives up on a check after the same minute.
export const POLL_INTERVAL_MS = 3000;
export const CHECK_TIMEOUT_MS = 60000;

export const FIX_QUERY_PARAM = 'fix';
export const CHECK_AGAIN_QUERY_PARAM = 'check';
