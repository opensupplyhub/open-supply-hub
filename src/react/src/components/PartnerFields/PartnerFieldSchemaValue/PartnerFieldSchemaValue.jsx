import React from 'react';
import { oneOfType, object, string, number, bool, shape } from 'prop-types';
import {
    isValidValue,
    getSchemaProperties,
    renderProperties,
} from './utils.jsx';
import PartnerFieldTable from '../FormatComponents/TableProperty/PartnerFieldTable';
import { getTableConfig } from '../FormatComponents/TableProperty/utils';

const PartnerFieldSchemaValue = ({
    value,
    jsonSchema,
    partnerConfigFields,
    gaSpotlightAnalytics,
}) => {
    if (!isValidValue(value, jsonSchema)) {
        return null;
    }

    const schemaProperties = getSchemaProperties(jsonSchema);

    // A schema marked `format: "table"` lays its listed rows out as a
    // table first; every other property renders a line each as before.
    const tableConfig = getTableConfig(jsonSchema);

    const renderedItems = renderProperties(
        value,
        schemaProperties,
        partnerConfigFields,
        gaSpotlightAnalytics,
        tableConfig ? tableConfig.rowKeys : [],
    );

    return (
        <>
            {tableConfig && (
                <PartnerFieldTable jsonSchema={jsonSchema} value={value} />
            )}
            {renderedItems}
        </>
    );
};

PartnerFieldSchemaValue.propTypes = {
    value: oneOfType([object, string, number, bool]).isRequired,
    jsonSchema: shape({
        properties: object,
    }),
    partnerConfigFields: shape({
        baseUrl: string,
        displayText: string,
    }),
    gaSpotlightAnalytics: object,
};

PartnerFieldSchemaValue.defaultProps = {
    jsonSchema: null,
    partnerConfigFields: null,
    gaSpotlightAnalytics: null,
};

export default PartnerFieldSchemaValue;
