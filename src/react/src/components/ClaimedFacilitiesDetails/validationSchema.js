import * as Yup from 'yup';
import isEmpty from 'lodash/isEmpty';
import { isEmail } from 'validator';

import {
    isValidFacilityURL,
    isValidNumberOfWorkers,
    getNumberOfWorkersValidationError,
} from '../../util/util';

export const CLAIMED_TEXT_MAX_LENGTH = 200;
export const PARENT_COMPANY_LENGTH_ERROR = `Parent company must be ${CLAIMED_TEXT_MAX_LENGTH} characters or fewer`;
export const FEMALE_WORKERS_PERCENTAGE_ERROR =
    'Enter a whole number from 0 to 100';

// The backend rejects a claimed name or address that ContriCleaner's clean()
// reduces to nothing; this is the set of characters clean() strips, so a
// value made only of them is caught before the request is sent. Both
// fields are required while they are shown: the form pre-fills them with
// the values currently listed for the location, so the claimant always
// submits a name and an address.
const PUNCTUATION_ONLY = /^[\s\-/',:"]*$/;

const claimedTextSchema = label =>
    Yup.string()
        .nullable()
        .test('required', `${label} is required`, value =>
            Boolean((value || '').trim()),
        )
        .max(
            CLAIMED_TEXT_MAX_LENGTH,
            `${label} must be ${CLAIMED_TEXT_MAX_LENGTH} characters or fewer`,
        )
        .test(
            'not-punctuation-only',
            `${label} cannot consist solely of punctuation or whitespace`,
            value => !(value || '').trim() || !PUNCTUATION_ONLY.test(value),
        );

// The fields the form always shows. The component validates with this
// schema while the English name and address are hidden (switch off), so a
// stored value the form cannot display never blocks Save silently.
export const claimedFacilityDetailsBaseSchema = Yup.object().shape({
    facility_website: Yup.string()
        .nullable()
        .test('is-valid-url', 'Invalid website URL', value =>
            isEmpty(value) ? true : isValidFacilityURL(value),
        ),
    point_of_contact_email: Yup.string()
        .nullable()
        .test('is-valid-email', 'Invalid email address', value =>
            isEmpty(value) ? true : isEmail(value),
        ),
    facility_workers_count: Yup.string()
        .nullable()
        .test('is-valid-workers', function facilityWorkersCount(value) {
            if (isEmpty(value)) return true;
            if (isValidNumberOfWorkers(value)) return true;
            return this.createError({
                message: getNumberOfWorkersValidationError(value),
            });
        }),
    // A typed parent company is stored as a name, which has the same
    // length limit as the other claimed text. Characters are counted as
    // the server counts them: Array.from splits on code points, where
    // .length would count an emoji twice.
    facility_parent_company_name: Yup.string()
        .nullable()
        .test(
            'max-length',
            PARENT_COMPANY_LENGTH_ERROR,
            value =>
                Array.from((value || '').trim()).length <=
                CLAIMED_TEXT_MAX_LENGTH,
        ),
    // The form holds what was typed as text and a stored value as a
    // number, so both are checked as text. Plain digits only, the rule
    // the server applies: validator's isInt would also let "+50" and
    // "-0" through, which the server refuses.
    facility_female_workers_percentage: Yup.mixed()
        .nullable()
        .test(
            'is-valid-percentage',
            FEMALE_WORKERS_PERCENTAGE_ERROR,
            value =>
                value === null ||
                value === undefined ||
                value === '' ||
                (/^[0-9]{1,3}$/.test(String(value)) && Number(value) <= 100),
        ),
});

const claimedFacilityDetailsSchema = claimedFacilityDetailsBaseSchema.concat(
    Yup.object().shape({
        facility_name_english: claimedTextSchema('Facility name'),
        facility_address: claimedTextSchema('Facility address'),
    }),
);

export default claimedFacilityDetailsSchema;
