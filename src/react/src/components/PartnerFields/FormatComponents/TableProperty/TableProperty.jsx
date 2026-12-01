import React from 'react';
import { string, object, shape } from 'prop-types';
import { withStyles } from '@material-ui/core/styles';
import { getTitleFromSchema } from '../../utils';
import PartnerFieldSchemaValue from '../../PartnerFieldSchemaValue/PartnerFieldSchemaValue';
import DefaultProperty from '../../TypeComponents/DefaultProperty/DefaultProperty';
import tablePropertyStyles from './styles';

const isPlainObject = candidate =>
    Boolean(candidate) &&
    typeof candidate === 'object' &&
    !Array.isArray(candidate);

/**
 * A nested object property whose schema carries the table marker:
 * the property's title, then its value rendered by the schema
 * renderer, which lays the marked rows out as a table and the rest of
 * the nested properties as they render today.
 *
 * A marker on a property whose value is not an object has nothing to
 * tabulate, so the value renders as plain text.
 */
const TableProperty = ({
    propertyKey,
    value,
    schemaProperties,
    partnerConfigFields,
    gaSpotlightAnalytics,
    classes,
}) => {
    const nestedValue = value[propertyKey];
    if (!isPlainObject(nestedValue)) {
        return (
            <DefaultProperty
                propertyKey={propertyKey}
                value={value}
                schemaProperties={schemaProperties}
            />
        );
    }

    const title = getTitleFromSchema(propertyKey, schemaProperties);

    return (
        <div className={classes.container}>
            {title && <div className={classes.title}>{title}</div>}
            <PartnerFieldSchemaValue
                value={nestedValue}
                jsonSchema={schemaProperties[propertyKey]}
                partnerConfigFields={partnerConfigFields}
                gaSpotlightAnalytics={gaSpotlightAnalytics}
            />
        </div>
    );
};

TableProperty.propTypes = {
    propertyKey: string.isRequired,
    value: object.isRequired,
    schemaProperties: object.isRequired,
    partnerConfigFields: shape({
        baseUrl: string,
        displayText: string,
    }),
    gaSpotlightAnalytics: object,
    classes: object.isRequired,
};

TableProperty.defaultProps = {
    partnerConfigFields: null,
    gaSpotlightAnalytics: null,
};

export default withStyles(tablePropertyStyles)(TableProperty);
