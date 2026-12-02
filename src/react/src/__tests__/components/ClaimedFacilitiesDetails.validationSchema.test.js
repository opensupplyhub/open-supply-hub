import claimedFacilityDetailsSchema, {
    CLAIMED_TEXT_MAX_LENGTH,
    FEMALE_WORKERS_PERCENTAGE_ERROR,
    PARENT_COMPANY_LENGTH_ERROR,
    claimedFacilityDetailsBaseSchema,
} from '../../components/ClaimedFacilitiesDetails/validationSchema';

const validate = values =>
    claimedFacilityDetailsSchema.validate(values, { abortEarly: false });

describe('Claimed facility details schema: English name and address', () => {
    it('accepts ordinary values', async () => {
        await expect(
            validate({
                facility_name_english: 'Factory',
                facility_address: '1 Main St, Springfield',
            }),
        ).resolves.toBeTruthy();
    });

    it('rejects blank, whitespace-only and null values as required', async () => {
        const required = {
            errors: expect.arrayContaining([
                'Facility name is required',
                'Facility address is required',
            ]),
        };
        await expect(
            validate({ facility_name_english: '', facility_address: '   ' }),
        ).rejects.toMatchObject(required);
        await expect(
            validate({ facility_name_english: null, facility_address: null }),
        ).rejects.toMatchObject(required);
    });

    it('rejects values over the maximum length', async () => {
        await expect(
            validate({
                facility_name_english: 'a'.repeat(CLAIMED_TEXT_MAX_LENGTH + 1),
                facility_address: 'b'.repeat(CLAIMED_TEXT_MAX_LENGTH + 1),
            }),
        ).rejects.toMatchObject({
            errors: expect.arrayContaining([
                `Facility name must be ${CLAIMED_TEXT_MAX_LENGTH} characters or fewer`,
                `Facility address must be ${CLAIMED_TEXT_MAX_LENGTH} characters or fewer`,
            ]),
        });
    });

    it('rejects values made only of the punctuation the backend strips', async () => {
        await expect(
            validate({
                facility_name_english: '-- , /',
                facility_address: "':,-",
            }),
        ).rejects.toMatchObject({
            errors: expect.arrayContaining([
                'Facility name cannot consist solely of punctuation or whitespace',
                'Facility address cannot consist solely of punctuation or whitespace',
            ]),
        });
    });
});

describe('Claimed facility details schema: percentage of female workers', () => {
    const check = value =>
        claimedFacilityDetailsBaseSchema.isValidSync({
            facility_female_workers_percentage: value,
        });

    it.each([
        null,
        undefined,
        '',
        0,
        100,
        40,
        '0',
        '100',
        '40',
        '007',
        ' 7 ',
        '55 ',
    ])(
        'accepts %p',
        value => {
            expect(check(value)).toBe(true);
        },
    );

    it.each([
        112,
        -3,
        '112',
        '-3',
        '45.5',
        45.5,
        'abc',
        ' ',
        '+50',
        '-0',
        '1e2',
        '\u0663\u0665',
        '9'.repeat(5000),
    ])(
        'rejects %p',
        value => {
            expect(check(value)).toBe(false);
        },
    );

    it('names the allowed range in the error', async () => {
        await expect(
            claimedFacilityDetailsBaseSchema.validate({
                facility_female_workers_percentage: '112',
            }),
        ).rejects.toMatchObject({ errors: [FEMALE_WORKERS_PERCENTAGE_ERROR] });
    });
});

describe('Claimed facility details schema: parent company', () => {
    const check = value =>
        claimedFacilityDetailsBaseSchema.isValidSync({
            facility_parent_company_name: value,
        });

    it.each([null, undefined, '', 'Parent Group', 'n'.repeat(200)])(
        'accepts %p',
        value => {
            expect(check(value)).toBe(true);
        },
    );

    it('ignores surrounding spaces, as the server does', () => {
        expect(check(`  ${'n'.repeat(200)}  `)).toBe(true);
    });

    it('counts a character outside the basic plane once, as the server does', () => {
        expect(check(`${'n'.repeat(199)}\u{1F3ED}`)).toBe(true);
        expect(check(`${'n'.repeat(200)}\u{1F3ED}`)).toBe(false);
    });

    it('rejects a name over the maximum length', async () => {
        await expect(
            claimedFacilityDetailsBaseSchema.validate({
                facility_parent_company_name: 'n'.repeat(201),
            }),
        ).rejects.toMatchObject({ errors: [PARENT_COMPANY_LENGTH_ERROR] });
    });
});
