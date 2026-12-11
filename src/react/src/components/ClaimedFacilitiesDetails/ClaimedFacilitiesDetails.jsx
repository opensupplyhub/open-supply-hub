import React, { useEffect, useMemo, useState } from 'react';
import { connect } from 'react-redux';
import { arrayOf, bool, func, string, object } from 'prop-types';
import { withStyles } from '@material-ui/core/styles';
import CircularProgress from '@material-ui/core/CircularProgress';
import Typography from '@material-ui/core/Typography';
import TextField from '@material-ui/core/TextField';
import Button from '@material-ui/core/Button';
import Switch from '@material-ui/core/Switch';
import Checkbox from '@material-ui/core/Checkbox';
import Grid from '@material-ui/core/Grid';
import flow from 'lodash/flow';
import noop from 'lodash/noop';
import memoize from 'lodash/memoize';
import isEmpty from 'lodash/isEmpty';
import get from 'lodash/get';
import map from 'lodash/map';
import { toast } from 'react-toastify';
import { Link } from 'react-router-dom';
import AppOverflow from '../AppOverflow';
import AppGrid from '../AppGrid';
import ClaimedFacilitiesDetailsSidebar from '../ClaimedFacilitiesDetailsSidebar';
import {
    LoadingIndicator,
    AuthNotice,
    ErrorsList,
} from '../CheckComponentStatus';
import InputSection from '../InputSection';
import IsicInputSection from '../Filters/IsicSearch/IsicInputSection';
import InputErrorText from '../Contribute/InputErrorText';
import ContributionWarningDialog from '../Contribute/ContributionWarningDialog';
import {
    fetchClaimQualityWarnings,
    nameAddressUnchanged,
    rememberCheck,
    rememberedWarningsFor,
    toDismissedWarnings,
} from '../../util/claimQualityCheck';
import ImportantNote from '../InitialClaimFlow/Shared/ImportantNote/ImportantNote';

import {
    fetchClaimedFacilityDetails,
    clearClaimedFacilityDetails,
    updateClaimedFacilityNameNativeLanguage,
    updateClaimedFacilityNameEnglish,
    updateClaimedFacilityAddress,
    updateClaimedFacilityWorkersCount,
    updateClaimedFacilityFemaleWorkersPercentage,
    updateClaimedFacilityAffiliations,
    updateClaimedFacilityCertifications,
    updateClaimedFacilityProductTypes,
    updateClaimedFacilityProductionTypes,
    updateClaimedSector,
    updateClaimedIsic,
    updateClaimedFacilityPhone,
    updateClaimedFacilityPhoneVisibility,
    updateClaimedFacilityParentCompany,
    updateClaimedFacilityWebsite,
    updateClaimedFacilityWebsiteVisibility,
    updateClaimedFacilityDescription,
    updateClaimedFacilityMinimumOrder,
    updateClaimedFacilityAverageLeadTime,
    updateClaimedFacilityContactPersonName,
    updateClaimedFacilityContactEmail,
    updateClaimedFacilityPointOfContactVisibility,
    updateClaimedFacilityOfficeVisibility,
    updateClaimedFacilityOfficeName,
    updateClaimedFacilityOfficeAddress,
    updateClaimedFacilityOfficeCountry,
    updateClaimedFacilityOfficePhone,
    updateClaimedFacilityOpeningDate,
    updateClaimedEstimatedAnnualThroughput,
    updateClaimedEnergyCoal,
    updateClaimedEnergyNaturalGas,
    updateClaimedEnergyDiesel,
    updateClaimedEnergyKerosene,
    updateClaimedEnergyBiomass,
    updateClaimedEnergyCharcoal,
    updateClaimedEnergyAnimalWaste,
    updateClaimedEnergyElectricity,
    updateClaimedEnergyOther,
    updateClaimedEnergyCoalEnabled,
    updateClaimedEnergyNaturalGasEnabled,
    updateClaimedEnergyDieselEnabled,
    updateClaimedEnergyKeroseneEnabled,
    updateClaimedEnergyBiomassEnabled,
    updateClaimedEnergyCharcoalEnabled,
    updateClaimedEnergyAnimalWasteEnabled,
    updateClaimedEnergyElectricityEnabled,
    updateClaimedEnergyOtherEnabled,
    submitClaimedFacilityDetailsUpdate,
} from '../../actions/claimedFacilityDetails';

import { approvedFacilityClaimPropType } from '../../util/propTypes';

import {
    claimedFacilitiesDetailsStyles,
    textFieldErrorStyles,
} from '../../util/styles';

import {
    getValueFromEvent,
    getCheckedFromEvent,
    mapDjangoChoiceTuplesToSelectOptions,
} from '../../util/util';

import {
    mockedSectors,
    ENABLE_CLAIM_NAME_ADDRESS_EDIT,
    ENABLE_ISIC_TAXONOMY,
    contributeProductionLocationRoute,
} from '../../util/constants';
import freeEmissionsEstimateValidationSchema from '../FreeEmissionsEstimate/utils';
import { freeEmissionsEstimateFormConfig } from '../FreeEmissionsEstimate/constants.jsx';
import YearPicker from '../FreeEmissionsEstimate/YearPicker.jsx';
import claimedFacilityDetailsSchema, {
    claimedFacilityDetailsBaseSchema,
} from './validationSchema';

const createCountrySelectOptions = memoize(
    mapDjangoChoiceTuplesToSelectOptions,
);

const {
    openingDateField,
    estimatedAnnualThroughputField,
    energyConsumptionLabel,
    energySourcesData,
} = freeEmissionsEstimateFormConfig;

const mergedStyles = {
    ...claimedFacilitiesDetailsStyles(),
    ...textFieldErrorStyles(),
    paddedTitle: {
        padding: '10px 0',
    },
    nameAddressNoteWrapper: {
        margin: '10px 0 20px',
    },
    noteLink: {
        color: 'inherit',
        fontWeight: 600,
        textDecoration: 'underline',
    },
};

function ClaimedFacilitiesDetails({
    fetching,
    errors,
    data,
    getDetails,
    clearDetails,
    updateFacilityNameNativeLanguage,
    updateFacilityNameEnglish,
    updateFacilityAddress,
    updateSector,
    updateIsic,
    updateFacilityPhone,
    updateFacilityWebsite,
    updateFacilityWebsiteVisibility,
    updateFacilityDescription,
    updateFacilityMinimumOrder,
    updateFacilityAverageLeadTime,
    updateFacilityWorkersCount,
    updateFacilityFemaleWorkersPercentage,
    updateFacilityAffiliations,
    updateFacilityCertifications,
    updateFacilityProductTypes,
    updateFacilityProductionTypes,
    updateContactPerson,
    updateContactEmail,
    updateOfficeName,
    updateOfficeAddress,
    updateOfficeCountry,
    updateOfficePhone,
    submitUpdate,
    updating,
    updateFacilityPhoneVisibility,
    updateContactVisibility,
    updateOfficeVisibility,
    errorUpdating,
    updateParentCompany,
    updateOpeningDate,
    updateEstimatedAnnualThroughput,
    energyValueUpdaters,
    energyEnabledUpdaters,
    userHasSignedIn,
    isNameAddressEditable,
    isIsicEnabled,
    loadedNameAddress,
    classes,
}) {
    /* eslint-disable react-hooks/exhaustive-deps */
    // disabled because we want to use this as just
    // componentDidMount and componentWillUpdate and declaring the
    // methods in the array here caused an infinite loop for some reason
    useEffect(() => {
        getDetails();

        return clearDetails;
    }, []);
    /* eslint-enable react-hooks/exhaustive-deps */
    const [isSavingForm, setIsSavingForm] = useState(false);
    // The advisory data-quality warnings returned for a changed name or
    // address (OSDEV-3489), shown before the save goes through, kept
    // with the values they were returned for; whether that check is in
    // flight; and the last check's result with the values it was for,
    // re-shown when those values are saved again.
    const [pendingWarnings, setPendingWarnings] = useState(null);
    const [checkingQuality, setCheckingQuality] = useState(false);
    const [lastQualityCheck, setLastQualityCheck] = useState(null);
    const TITLE = 'Claimed Facility Details';

    useEffect(() => {
        if (updating || errorUpdating) {
            noop();
        }

        if (!updating && isSavingForm) {
            setIsSavingForm(false);

            if (!errorUpdating) {
                toast('Claimed facility profile was saved');
            }
        }
    }, [isSavingForm, setIsSavingForm, updating, errorUpdating]);

    // A changed address is geocoded by the backend when it records the
    // contribution, with the same guards as claim approval (no move on an
    // approximate result, a review note when the pin stays). The form only
    // sends back the pin it was given, which the backend reads as "the
    // claimant did not place a pin".
    const submitWithDismissedWarnings = dismissedWarnings => {
        submitUpdate(dismissedWarnings);
        setIsSavingForm(true);
    };

    // A changed name or address goes through the backend's advisory
    // quality check first (OSDEV-3489); the same values as loaded assert
    // nothing new and save directly, and values the check already
    // answered re-show that answer rather than asking again. The check
    // fails open: a failed request saves as if nothing had been flagged.
    const currentNameAddress = () => ({
        name: data?.facility_name_english,
        address: data?.facility_address,
    });

    const saveForm = async () => {
        const values = currentNameAddress();
        if (
            isNameAddressEditable &&
            !nameAddressUnchanged(values, loadedNameAddress)
        ) {
            let warnings = rememberedWarningsFor(values, lastQualityCheck);
            if (warnings === null) {
                setCheckingQuality(true);
                warnings = await fetchClaimQualityWarnings(
                    get(data, 'facility.id'),
                    values,
                );
                setCheckingQuality(false);
                setLastQualityCheck(rememberCheck(values, warnings));
            }
            if (warnings.length > 0) {
                setPendingWarnings({ values, warnings });
                return;
            }
        }
        submitWithDismissedWarnings([]);
    };

    // "Save anyway" saves with the warnings dismissed for the values the
    // check answered. The fields are locked while the check runs and the
    // dialog is modal, so those cannot normally differ from what would
    // be saved, but if they do the current values go through the check
    // instead of being saved under the old warnings.
    const continuePastQualityWarnings = async () => {
        const { values, warnings } = pendingWarnings;
        setPendingWarnings(null);
        if (!nameAddressUnchanged(currentNameAddress(), values)) {
            await saveForm();
            return;
        }
        submitWithDismissedWarnings(toDismissedWarnings(warnings));
    };

    const facilityData = data || {};

    // The English name and address are validated only while they are shown,
    // so a stored value the form cannot display never blocks Save silently.
    const claimedValidationValues = useMemo(
        () => ({
            ...(isNameAddressEditable
                ? {
                      facility_name_english: facilityData.facility_name_english,
                      facility_address: facilityData.facility_address,
                  }
                : {}),
            facility_website: facilityData.facility_website,
            point_of_contact_email: facilityData.point_of_contact_email,
            facility_workers_count: facilityData.facility_workers_count,
            facility_female_workers_percentage:
                facilityData.facility_female_workers_percentage,
            facility_parent_company_name:
                get(facilityData, 'facility_parent_company.name', '') ||
                facilityData.parent_company_name ||
                '',
        }),
        [facilityData, isNameAddressEditable],
    );

    const claimedValidationSchema = isNameAddressEditable
        ? claimedFacilityDetailsSchema
        : claimedFacilityDetailsBaseSchema;

    const claimedValidationErrors = useMemo(() => {
        try {
            claimedValidationSchema.validateSync(claimedValidationValues, {
                abortEarly: false,
            });
            return {};
        } catch (validationError) {
            if (validationError?.inner?.length) {
                return validationError.inner.reduce((acc, err) => {
                    if (err.path) {
                        acc[err.path] = err.message;
                    }
                    return acc;
                }, {});
            }
            return {};
        }
    }, [claimedValidationSchema, claimedValidationValues]);

    const getClaimedValidationError = key => claimedValidationErrors[key];
    const hasClaimedValidationErrors = !isEmpty(claimedValidationErrors);

    const emissionsValidationValues = useMemo(
        () => ({
            openingDate: facilityData.opening_date,
            estimatedAnnualThroughput: facilityData.estimated_annual_throughput,
            energyCoal: facilityData.energy_coal,
            energyNaturalGas: facilityData.energy_natural_gas,
            energyDiesel: facilityData.energy_diesel,
            energyKerosene: facilityData.energy_kerosene,
            energyBiomass: facilityData.energy_biomass,
            energyCharcoal: facilityData.energy_charcoal,
            energyAnimalWaste: facilityData.energy_animal_waste,
            energyElectricity: facilityData.energy_electricity,
            energyOther: facilityData.energy_other,
            energyCoalEnabled:
                facilityData.energy_coal_enabled ??
                !isEmpty(facilityData.energy_coal),
            energyNaturalGasEnabled:
                facilityData.energy_natural_gas_enabled ??
                !isEmpty(facilityData.energy_natural_gas),
            energyDieselEnabled:
                facilityData.energy_diesel_enabled ??
                !isEmpty(facilityData.energy_diesel),
            energyKeroseneEnabled:
                facilityData.energy_kerosene_enabled ??
                !isEmpty(facilityData.energy_kerosene),
            energyBiomassEnabled:
                facilityData.energy_biomass_enabled ??
                !isEmpty(facilityData.energy_biomass),
            energyCharcoalEnabled:
                facilityData.energy_charcoal_enabled ??
                !isEmpty(facilityData.energy_charcoal),
            energyAnimalWasteEnabled:
                facilityData.energy_animal_waste_enabled ??
                !isEmpty(facilityData.energy_animal_waste),
            energyElectricityEnabled:
                facilityData.energy_electricity_enabled ??
                !isEmpty(facilityData.energy_electricity),
            energyOtherEnabled:
                facilityData.energy_other_enabled ??
                !isEmpty(facilityData.energy_other),
        }),
        [facilityData],
    );

    const emissionsValidationErrors = useMemo(() => {
        try {
            freeEmissionsEstimateValidationSchema.validateSync(
                emissionsValidationValues,
                { abortEarly: false },
            );
            return {};
        } catch (validationError) {
            if (validationError?.inner?.length) {
                return validationError.inner.reduce((acc, err) => {
                    if (err.path) {
                        acc[err.path] = err.message;
                    }
                    return acc;
                }, {});
            }
            return {};
        }
    }, [emissionsValidationValues]);

    const hasEmissionsErrors = !isEmpty(emissionsValidationErrors);

    const getEmissionError = key => emissionsValidationErrors[key];

    const countryOptions = useMemo(
        () => createCountrySelectOptions(facilityData.countries || []),
        [facilityData.countries],
    );

    const sectorValue = useMemo(() => get(facilityData, 'sector', []), [
        facilityData,
    ]);

    const sectorSelectOptions = useMemo(() => {
        const mockedOptions = mapDjangoChoiceTuplesToSelectOptions(
            mockedSectors,
        );
        const existingSectors = sectorValue;

        // Ensure previously saved sectors are selectable/displayable even if
        // they are not part of the mocked list. New selections still come from
        // the mocked options.
        const existingSectorOptions = existingSectors
            .filter(Boolean)
            .map(sector => ({
                value: sector,
                label: sector,
            }));

        const hasValue = new Set(mockedOptions.map(opt => opt.value));
        const mergedOptions = mockedOptions.slice();
        existingSectorOptions.forEach(option => {
            if (!hasValue.has(option.value)) {
                mergedOptions.push(option);
            }
        });

        return mergedOptions;
    }, [facilityData, sectorValue]);

    const productionTypeSelectOptions = useMemo(
        () =>
            mapDjangoChoiceTuplesToSelectOptions(
                facilityData.production_type_choices || [],
            ),
        [facilityData.production_type_choices],
    );

    const facilityProductionTypesValue = useMemo(() => {
        const selectedTypes = get(
            facilityData,
            'facility_production_types',
            [],
        );
        if (!selectedTypes.length) {
            return [];
        }

        const labelToValue = new Map(
            productionTypeSelectOptions.map(({ label, value }) => [
                label,
                value,
            ]),
        );

        return selectedTypes
            .map(type => labelToValue.get(type) || type)
            .filter(Boolean);
    }, [facilityData, productionTypeSelectOptions]);

    if (fetching) {
        return <LoadingIndicator title={TITLE} />;
    }

    if (!userHasSignedIn) {
        return <AuthNotice title={TITLE} />;
    }

    if (errors && errors.length > 0) {
        return <ErrorsList title={TITLE} errors={errors} />;
    }

    if (!data) {
        return null;
    }

    const energyFieldNameMap = {
        energyCoal: 'energy_coal',
        energyNaturalGas: 'energy_natural_gas',
        energyDiesel: 'energy_diesel',
        energyKerosene: 'energy_kerosene',
        energyBiomass: 'energy_biomass',
        energyCharcoal: 'energy_charcoal',
        energyAnimalWaste: 'energy_animal_waste',
        energyElectricity: 'energy_electricity',
        energyOther: 'energy_other',
    };

    const energyUpdaterMap = energyValueUpdaters;

    const energyEnabledKeyMap = {
        energyCoal: 'energy_coal_enabled',
        energyNaturalGas: 'energy_natural_gas_enabled',
        energyDiesel: 'energy_diesel_enabled',
        energyKerosene: 'energy_kerosene_enabled',
        energyBiomass: 'energy_biomass_enabled',
        energyCharcoal: 'energy_charcoal_enabled',
        energyAnimalWaste: 'energy_animal_waste_enabled',
        energyElectricity: 'energy_electricity_enabled',
        energyOther: 'energy_other_enabled',
    };

    const energyEnabledUpdaterMap = energyEnabledUpdaters;

    return (
        <AppOverflow>
            <AppGrid title={TITLE}>
                <div className={classes.containerStyles}>
                    <div className={classes.widthStyle}>
                        <Typography variant="title">
                            Facility Details
                        </Typography>
                        {isNameAddressEditable && (
                            <>
                                <InputSection
                                    label="Facility name (English)"
                                    value={data.facility_name_english || ''}
                                    onChange={updateFacilityNameEnglish}
                                    disabled={updating || checkingQuality}
                                    hasValidationErrorFn={() =>
                                        Boolean(
                                            getClaimedValidationError(
                                                'facility_name_english',
                                            ),
                                        )
                                    }
                                />
                                {getClaimedValidationError(
                                    'facility_name_english',
                                ) && (
                                    <InputErrorText
                                        text={getClaimedValidationError(
                                            'facility_name_english',
                                        )}
                                    />
                                )}
                                <InputSection
                                    label="Facility address"
                                    value={data.facility_address || ''}
                                    onChange={updateFacilityAddress}
                                    disabled={updating || checkingQuality}
                                    hasValidationErrorFn={() =>
                                        Boolean(
                                            getClaimedValidationError(
                                                'facility_address',
                                            ),
                                        )
                                    }
                                />
                                {getClaimedValidationError(
                                    'facility_address',
                                ) && (
                                    <InputErrorText
                                        text={getClaimedValidationError(
                                            'facility_address',
                                        )}
                                    />
                                )}
                                <div className={classes.nameAddressNoteWrapper}>
                                    <ImportantNote
                                        text={
                                            <>
                                                The name and address you enter
                                                here are shown on the production
                                                location page while your claim
                                                is approved, and they should
                                                match the name and address on
                                                the documents or web page you
                                                submitted to verify your claim.
                                                If this production location has
                                                moved to a new address, do not
                                                edit the address here. Instead,
                                                submit the new location through
                                                the{' '}
                                                <Link
                                                    to={
                                                        contributeProductionLocationRoute
                                                    }
                                                    target="_blank"
                                                    rel="noopener noreferrer"
                                                    className={classes.noteLink}
                                                >
                                                    Single Location Contribution
                                                    form
                                                </Link>{' '}
                                                so a new OS ID can be created.
                                            </>
                                        }
                                    />
                                </div>
                            </>
                        )}
                        <InputSection
                            label="Facility name (native language)"
                            value={data.facility_name_native_language}
                            onChange={updateFacilityNameNativeLanguage}
                            disabled={updating}
                        />
                        <InputSection
                            label="Sector"
                            value={sectorValue}
                            onChange={updateSector}
                            disabled={updating}
                            isSelect
                            isMultiSelect
                            selectOptions={sectorSelectOptions}
                            selectPlaceholder="Select..."
                        />
                        {isIsicEnabled && (
                            <IsicInputSection
                                isic4={data.isic_4}
                                isic5={data.isic_5}
                                onChange={updateIsic}
                                disabled={updating}
                            />
                        )}
                        <InputSection
                            label="Phone Number"
                            value={data.facility_phone_number}
                            onChange={updateFacilityPhone}
                            disabled={updating}
                            hasSwitch
                            switchValue={
                                data.facility_phone_number_publicly_visible
                            }
                            onSwitchChange={updateFacilityPhoneVisibility}
                        />
                        <InputSection
                            label="Website"
                            value={data.facility_website}
                            onChange={updateFacilityWebsite}
                            disabled={updating}
                            hasValidationErrorFn={() =>
                                Boolean(
                                    getClaimedValidationError(
                                        'facility_website',
                                    ),
                                )
                            }
                            hasSwitch
                            switchValue={data.facility_website_publicly_visible}
                            onSwitchChange={updateFacilityWebsiteVisibility}
                        />
                        <InputSection
                            label="Description"
                            value={data.facility_description}
                            multiline
                            onChange={updateFacilityDescription}
                            disabled={updating}
                        />
                        <InputSection
                            label="Parent Company / Supplier Group"
                            value={
                                get(data, 'facility_parent_company.name', '') ||
                                data.parent_company_name ||
                                ''
                            }
                            onChange={updateParentCompany}
                            disabled={updating}
                            hasValidationErrorFn={() =>
                                Boolean(
                                    getClaimedValidationError(
                                        'facility_parent_company_name',
                                    ),
                                )
                            }
                        />
                        {getClaimedValidationError(
                            'facility_parent_company_name',
                        ) && (
                            <InputErrorText
                                text={getClaimedValidationError(
                                    'facility_parent_company_name',
                                )}
                            />
                        )}
                        <InputSection
                            label="Minimum order quantity"
                            value={data.facility_minimum_order_quantity}
                            onChange={updateFacilityMinimumOrder}
                            disabled={updating}
                        />
                        <InputSection
                            label="Average lead time"
                            value={data.facility_average_lead_time}
                            onChange={updateFacilityAverageLeadTime}
                            disabled={updating}
                        />
                        <Typography
                            component="h2"
                            className={classes.titleStyles}
                        >
                            Number of Workers
                        </Typography>
                        <TextField
                            variant="outlined"
                            className={classes.textInputStyles}
                            value={data.facility_workers_count}
                            onChange={updateFacilityWorkersCount}
                            disabled={updating}
                            error={Boolean(
                                getClaimedValidationError(
                                    'facility_workers_count',
                                ),
                            )}
                            helperText={
                                getClaimedValidationError(
                                    'facility_workers_count',
                                ) && (
                                    <InputErrorText
                                        text={getClaimedValidationError(
                                            'facility_workers_count',
                                        )}
                                    />
                                )
                            }
                            FormHelperTextProps={{
                                className: classes.helperText,
                            }}
                            InputProps={{
                                classes: {
                                    input: `
                                ${
                                    getClaimedValidationError(
                                        'facility_workers_count',
                                    ) && classes.errorStyle
                                }`,
                                },
                            }}
                        />
                        <InputSection
                            label="Percentage of female workers"
                            value={data.facility_female_workers_percentage}
                            onChange={updateFacilityFemaleWorkersPercentage}
                            disabled={updating}
                            hasValidationErrorFn={() =>
                                Boolean(
                                    getClaimedValidationError(
                                        'facility_female_workers_percentage',
                                    ),
                                )
                            }
                        />
                        {getClaimedValidationError(
                            'facility_female_workers_percentage',
                        ) && (
                            <InputErrorText
                                text={getClaimedValidationError(
                                    'facility_female_workers_percentage',
                                )}
                            />
                        )}
                        <InputSection
                            label="Affiliations"
                            value={get(data, 'facility_affiliations', [])}
                            onChange={updateFacilityAffiliations}
                            disabled={updating}
                            isSelect
                            isMultiSelect
                            selectOptions={mapDjangoChoiceTuplesToSelectOptions(
                                data.affiliation_choices,
                            )}
                        />
                        <InputSection
                            label="Certifications/Standards/Regulations"
                            value={get(data, 'facility_certifications', [])}
                            onChange={updateFacilityCertifications}
                            disabled={updating}
                            isSelect
                            isMultiSelect
                            selectOptions={mapDjangoChoiceTuplesToSelectOptions(
                                data.certification_choices,
                            )}
                        />
                        <InputSection
                            label="Facility / Processing Types"
                            value={facilityProductionTypesValue}
                            onChange={updateFacilityProductionTypes}
                            disabled={updating}
                            isSelect
                            isMultiSelect
                            selectOptions={productionTypeSelectOptions}
                        />
                        <InputSection
                            label="Product Types"
                            value={get(data, 'facility_product_types', [])}
                            onChange={updateFacilityProductTypes}
                            disabled={updating}
                            isSelect
                            isMultiSelect
                            isCreatable
                            selectPlaceholder="e.g. Jackets - Use <Enter> or <Tab> to add multiple values"
                        />
                        <Typography
                            variant="headline"
                            className={classes.headingStyles}
                        >
                            Free Emissions Estimates
                        </Typography>
                        <Grid container spacing={24}>
                            <Grid item xs={12} md={6}>
                                <YearPicker
                                    value={data.opening_date || ''}
                                    label={openingDateField.label}
                                    tooltipText={openingDateField.tooltipText}
                                    placeholder={openingDateField.placeholder}
                                    helperText={
                                        getEmissionError('openingDate') && (
                                            <InputErrorText
                                                text={getEmissionError(
                                                    'openingDate',
                                                )}
                                            />
                                        )
                                    }
                                    disabled={updating}
                                    error={Boolean(
                                        getEmissionError('openingDate'),
                                    )}
                                    onChange={updateOpeningDate}
                                />
                            </Grid>
                        </Grid>
                        <div>
                            <InputSection
                                label={estimatedAnnualThroughputField.label}
                                value={data.estimated_annual_throughput || ''}
                                onChange={updateEstimatedAnnualThroughput}
                                disabled={updating}
                                hasValidationErrorFn={() =>
                                    Boolean(
                                        getEmissionError(
                                            'estimatedAnnualThroughput',
                                        ),
                                    )
                                }
                            />
                            {getEmissionError('estimatedAnnualThroughput') && (
                                <InputErrorText
                                    text={getEmissionError(
                                        'estimatedAnnualThroughput',
                                    )}
                                />
                            )}
                        </div>
                        <Typography
                            variant="title"
                            className={classes.paddedTitle}
                        >
                            {energyConsumptionLabel.label}
                        </Typography>
                        {energySourcesData.map(sourceData => {
                            const { valueFieldName, source } = sourceData;
                            const dataKey = energyFieldNameMap[valueFieldName];
                            const enabledKey =
                                energyEnabledKeyMap[valueFieldName];
                            const updater = energyUpdaterMap[valueFieldName];
                            const enabledUpdater =
                                energyEnabledUpdaterMap[valueFieldName];
                            const enabled =
                                data[enabledKey] ?? !isEmpty(data[dataKey]);
                            const errorText = getEmissionError(valueFieldName);
                            return (
                                <div key={valueFieldName}>
                                    <div
                                        style={{
                                            display: 'flex',
                                            alignItems: 'center',
                                            gap: '12px',
                                            flexWrap: 'wrap',
                                        }}
                                    >
                                        <div
                                            className={
                                                classes.switchSectionStyles
                                            }
                                            style={{
                                                alignItems: 'center',
                                                minWidth: 220,
                                                flexShrink: 0,
                                            }}
                                        >
                                            <Checkbox
                                                color="primary"
                                                onChange={event => {
                                                    const {
                                                        checked,
                                                    } = event.target;
                                                    enabledUpdater(event);
                                                    if (!checked) {
                                                        updater({
                                                            target: {
                                                                value: '',
                                                            },
                                                        });
                                                    }
                                                }}
                                                checked={enabled}
                                            />
                                            <Typography variant="body1">
                                                {`${source.label} (${source.unit})`}
                                            </Typography>
                                        </div>
                                        <div style={{ flex: 1, minWidth: 260 }}>
                                            <InputSection
                                                label={null}
                                                value={data[dataKey] || ''}
                                                onChange={updater}
                                                disabled={updating || !enabled}
                                                hasValidationErrorFn={() =>
                                                    enabled &&
                                                    Boolean(errorText)
                                                }
                                            />
                                        </div>
                                    </div>
                                    {enabled && errorText && (
                                        <InputErrorText text={errorText} />
                                    )}
                                </div>
                            );
                        })}
                        <Typography
                            variant="title"
                            className={classes.headingStyles}
                        >
                            Point of contact{' '}
                            <span className={classes.switchSectionStyles}>
                                <Switch
                                    color="primary"
                                    onChange={updateContactVisibility}
                                    checked={
                                        data.point_of_contact_publicly_visible
                                    }
                                />
                                Publicly visible
                            </span>
                        </Typography>
                        <InputSection
                            label="Contact person name"
                            value={data.point_of_contact_person_name}
                            onChange={updateContactPerson}
                            disabled={updating}
                        />
                        <InputSection
                            label="Email"
                            value={data.point_of_contact_email}
                            onChange={updateContactEmail}
                            disabled={updating}
                            hasValidationErrorFn={() =>
                                Boolean(
                                    getClaimedValidationError(
                                        'point_of_contact_email',
                                    ),
                                )
                            }
                        />
                        <Typography
                            variant="headline"
                            className={classes.headingStyles}
                        >
                            Office information{' '}
                            <span className={classes.switchSectionStyles}>
                                <Switch
                                    color="primary"
                                    onChange={updateOfficeVisibility}
                                    checked={data.office_info_publicly_visible}
                                />
                                Publicly visible
                            </span>
                        </Typography>
                        <aside className={classes.asideStyles}>
                            If different from facility address
                        </aside>
                        <InputSection
                            label="Office name"
                            value={data.office_official_name}
                            onChange={updateOfficeName}
                            disabled={updating}
                        />
                        <InputSection
                            label="Address"
                            value={data.office_address}
                            onChange={updateOfficeAddress}
                            disabled={updating}
                        />
                        <InputSection
                            label="Country"
                            value={data.office_country_code}
                            onChange={updateOfficeCountry}
                            disabled={updating}
                            isSelect
                            selectOptions={countryOptions || []}
                        />
                        <InputSection
                            label="Phone number"
                            value={data.office_phone_number}
                            onChange={updateOfficePhone}
                            disabled={updating}
                        />
                        {errorUpdating && (
                            <div className={classes.errorStyles}>
                                <Typography variant="body1">
                                    <span className={classes.errorTextStyle}>
                                        The following errors prevented updating
                                        the facility claim:
                                    </span>
                                </Typography>
                                <ul>
                                    {errorUpdating.map(err => (
                                        <li key={err}>
                                            <span
                                                className={
                                                    classes.errorTextStyle
                                                }
                                            >
                                                {err}
                                            </span>
                                        </li>
                                    ))}
                                </ul>
                            </div>
                        )}
                        <div className={classes.controlStyles}>
                            <Button
                                onClick={saveForm}
                                variant="contained"
                                color="primary"
                                disabled={
                                    updating ||
                                    checkingQuality ||
                                    hasClaimedValidationErrors ||
                                    hasEmissionsErrors
                                }
                            >
                                Save
                            </Button>
                            {(updating || checkingQuality) && (
                                <CircularProgress />
                            )}
                        </div>
                    </div>
                    <ContributionWarningDialog
                        open={pendingWarnings !== null}
                        onClose={() => setPendingWarnings(null)}
                        onSubmitAnyway={continuePastQualityWarnings}
                        warnings={pendingWarnings?.warnings ?? []}
                        submitAnywayLabel="Save anyway"
                    />
                    <ClaimedFacilitiesDetailsSidebar
                        facilityDetails={data.facility}
                    />
                </div>
            </AppGrid>
        </AppOverflow>
    );
}

ClaimedFacilitiesDetails.defaultProps = {
    errors: null,
    data: null,
    errorUpdating: null,
    isNameAddressEditable: false,
    isIsicEnabled: false,
    loadedNameAddress: null,
};

ClaimedFacilitiesDetails.propTypes = {
    fetching: bool.isRequired,
    errors: arrayOf(string),
    data: approvedFacilityClaimPropType,
    getDetails: func.isRequired,
    clearDetails: func.isRequired,
    updateFacilityNameNativeLanguage: func.isRequired,
    updateFacilityNameEnglish: func.isRequired,
    updateFacilityAddress: func.isRequired,
    updateSector: func.isRequired,
    updateIsic: func.isRequired,
    updateFacilityWorkersCount: func.isRequired,
    updateFacilityFemaleWorkersPercentage: func.isRequired,
    updateFacilityPhone: func.isRequired,
    updateFacilityWebsite: func.isRequired,
    updateFacilityWebsiteVisibility: func.isRequired,
    updateFacilityDescription: func.isRequired,
    updateFacilityMinimumOrder: func.isRequired,
    updateFacilityAverageLeadTime: func.isRequired,
    updateFacilityAffiliations: func.isRequired,
    updateFacilityCertifications: func.isRequired,
    updateFacilityProductTypes: func.isRequired,
    updateFacilityProductionTypes: func.isRequired,
    updateContactPerson: func.isRequired,
    updateContactEmail: func.isRequired,
    updateOfficeName: func.isRequired,
    updateOfficeAddress: func.isRequired,
    updateOfficeCountry: func.isRequired,
    updateOfficePhone: func.isRequired,
    submitUpdate: func.isRequired,
    updating: bool.isRequired,
    errorUpdating: arrayOf(string),
    updateFacilityPhoneVisibility: func.isRequired,
    updateContactVisibility: func.isRequired,
    updateOfficeVisibility: func.isRequired,
    updateParentCompany: func.isRequired,
    updateOpeningDate: func.isRequired,
    updateEstimatedAnnualThroughput: func.isRequired,
    energyValueUpdaters: object.isRequired,
    energyEnabledUpdaters: object.isRequired,
    userHasSignedIn: bool.isRequired,
    isNameAddressEditable: bool,
    isIsicEnabled: bool,
    loadedNameAddress: object,
    classes: object.isRequired,
};

function mapStateToProps({
    auth: {
        user: { user },
    },
    claimedFacilityDetails: {
        retrieveData: { fetching: fetchingData, error },
        updateData: { fetching: updating, error: errorUpdating },
        data,
        loadedNameAddress,
    },
    featureFlags: { flags },
}) {
    return {
        fetching: fetchingData,
        data,
        // Only a failed load replaces the page. A failed save is listed
        // beside the Save button (errorUpdating), with the form and what
        // the claimant typed still on screen.
        errors: error,
        updating,
        errorUpdating,
        userHasSignedIn: !user.isAnon,
        isNameAddressEditable: !!flags[ENABLE_CLAIM_NAME_ADDRESS_EDIT],
        isIsicEnabled: !!flags[ENABLE_ISIC_TAXONOMY],
        loadedNameAddress,
    };
}

function mapDispatchToProps(
    dispatch,
    {
        match: {
            params: { claimID },
        },
    },
) {
    const makeDispatchValueFn = updateFn =>
        flow(getValueFromEvent, updateFn, dispatch);

    const makeDispatchCheckedFn = updateFn =>
        flow(getCheckedFromEvent, updateFn, dispatch);

    const makeDispatchMultiSelectFn = updateFn =>
        flow(selection => map(selection, 'value'), updateFn, dispatch);

    return {
        getDetails: () => dispatch(fetchClaimedFacilityDetails(claimID)),
        clearDetails: () => dispatch(clearClaimedFacilityDetails()),
        updateFacilityNameNativeLanguage: makeDispatchValueFn(
            updateClaimedFacilityNameNativeLanguage,
        ),
        updateFacilityNameEnglish: makeDispatchValueFn(
            updateClaimedFacilityNameEnglish,
        ),
        updateFacilityAddress: makeDispatchValueFn(
            updateClaimedFacilityAddress,
        ),
        updateSector: makeDispatchMultiSelectFn(updateClaimedSector),
        updateIsic: isic => dispatch(updateClaimedIsic(isic)),
        updateFacilityPhone: makeDispatchValueFn(updateClaimedFacilityPhone),
        updateFacilityPhoneVisibility: makeDispatchCheckedFn(
            updateClaimedFacilityPhoneVisibility,
        ),
        updateParentCompany: makeDispatchValueFn(
            updateClaimedFacilityParentCompany,
        ),
        updateContactVisibility: makeDispatchCheckedFn(
            updateClaimedFacilityPointOfContactVisibility,
        ),
        updateOfficeVisibility: makeDispatchCheckedFn(
            updateClaimedFacilityOfficeVisibility,
        ),
        updateFacilityWebsite: makeDispatchValueFn(
            updateClaimedFacilityWebsite,
        ),
        updateFacilityWebsiteVisibility: makeDispatchCheckedFn(
            updateClaimedFacilityWebsiteVisibility,
        ),
        updateFacilityDescription: makeDispatchValueFn(
            updateClaimedFacilityDescription,
        ),
        updateFacilityMinimumOrder: makeDispatchValueFn(
            updateClaimedFacilityMinimumOrder,
        ),
        updateFacilityAverageLeadTime: makeDispatchValueFn(
            updateClaimedFacilityAverageLeadTime,
        ),
        updateFacilityWorkersCount: makeDispatchValueFn(
            updateClaimedFacilityWorkersCount,
        ),
        updateFacilityFemaleWorkersPercentage: makeDispatchValueFn(
            updateClaimedFacilityFemaleWorkersPercentage,
        ),
        updateFacilityAffiliations: makeDispatchMultiSelectFn(
            updateClaimedFacilityAffiliations,
        ),
        updateFacilityCertifications: makeDispatchMultiSelectFn(
            updateClaimedFacilityCertifications,
        ),
        updateFacilityProductTypes: makeDispatchMultiSelectFn(
            updateClaimedFacilityProductTypes,
        ),
        updateFacilityProductionTypes: makeDispatchMultiSelectFn(
            updateClaimedFacilityProductionTypes,
        ),
        updateContactPerson: makeDispatchValueFn(
            updateClaimedFacilityContactPersonName,
        ),
        updateContactEmail: makeDispatchValueFn(
            updateClaimedFacilityContactEmail,
        ),
        updateOfficeName: makeDispatchValueFn(updateClaimedFacilityOfficeName),
        updateOfficeAddress: makeDispatchValueFn(
            updateClaimedFacilityOfficeAddress,
        ),
        updateOfficeCountry: ({ value }) =>
            dispatch(updateClaimedFacilityOfficeCountry(value)),
        updateOfficePhone: makeDispatchValueFn(
            updateClaimedFacilityOfficePhone,
        ),
        updateOpeningDate: value =>
            dispatch(updateClaimedFacilityOpeningDate(value)),
        updateEstimatedAnnualThroughput: makeDispatchValueFn(
            updateClaimedEstimatedAnnualThroughput,
        ),
        energyValueUpdaters: {
            energyCoal: makeDispatchValueFn(updateClaimedEnergyCoal),
            energyNaturalGas: makeDispatchValueFn(
                updateClaimedEnergyNaturalGas,
            ),
            energyDiesel: makeDispatchValueFn(updateClaimedEnergyDiesel),
            energyKerosene: makeDispatchValueFn(updateClaimedEnergyKerosene),
            energyBiomass: makeDispatchValueFn(updateClaimedEnergyBiomass),
            energyCharcoal: makeDispatchValueFn(updateClaimedEnergyCharcoal),
            energyAnimalWaste: makeDispatchValueFn(
                updateClaimedEnergyAnimalWaste,
            ),
            energyElectricity: makeDispatchValueFn(
                updateClaimedEnergyElectricity,
            ),
            energyOther: makeDispatchValueFn(updateClaimedEnergyOther),
        },
        energyEnabledUpdaters: {
            energyCoal: makeDispatchCheckedFn(updateClaimedEnergyCoalEnabled),
            energyNaturalGas: makeDispatchCheckedFn(
                updateClaimedEnergyNaturalGasEnabled,
            ),
            energyDiesel: makeDispatchCheckedFn(
                updateClaimedEnergyDieselEnabled,
            ),
            energyKerosene: makeDispatchCheckedFn(
                updateClaimedEnergyKeroseneEnabled,
            ),
            energyBiomass: makeDispatchCheckedFn(
                updateClaimedEnergyBiomassEnabled,
            ),
            energyCharcoal: makeDispatchCheckedFn(
                updateClaimedEnergyCharcoalEnabled,
            ),
            energyAnimalWaste: makeDispatchCheckedFn(
                updateClaimedEnergyAnimalWasteEnabled,
            ),
            energyElectricity: makeDispatchCheckedFn(
                updateClaimedEnergyElectricityEnabled,
            ),
            energyOther: makeDispatchCheckedFn(updateClaimedEnergyOtherEnabled),
        },
        submitUpdate: dismissedWarnings =>
            dispatch(
                submitClaimedFacilityDetailsUpdate(claimID, dismissedWarnings),
            ),
    };
}

export default connect(
    mapStateToProps,
    mapDispatchToProps,
)(withStyles(mergedStyles)(ClaimedFacilitiesDetails));
