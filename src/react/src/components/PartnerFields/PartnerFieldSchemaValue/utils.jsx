import React from 'react';
import {
    FORMAT_TYPES,
    FORMAT_COMPONENTS,
    TYPE_COMPONENTS,
    DEFAULT_COMPONENT,
} from './constants';

const getFormatFromSchema = propertySchema => propertySchema?.format || null;

const getTypeFromSchema = propertySchema => propertySchema?.type || null;

export const shouldSkipProperty = (propertyKey, schemaProperties) => {
    if (!(propertyKey in schemaProperties)) {
        return true;
    }

    if (!propertyKey.endsWith('_text')) {
        return false;
    }

    const baseKey = propertyKey.slice(0, -5);
    const baseSchema = schemaProperties[baseKey];
    const baseFormat = getFormatFromSchema(baseSchema);

    return [FORMAT_TYPES.URI, FORMAT_TYPES.URL].includes(baseFormat);
};

const isNestedObject = (propertySchema, propertyValue) =>
    propertySchema?.type === 'object' &&
    propertySchema?.properties &&
    propertyValue &&
    typeof propertyValue === 'object' &&
    !Array.isArray(propertyValue);

const getComponentForProperty = (propertySchema, propertyValue) => {
    const format = getFormatFromSchema(propertySchema);
    if (format && FORMAT_COMPONENTS[format]) {
        return FORMAT_COMPONENTS[format];
    }

    if (isNestedObject(propertySchema, propertyValue)) {
        return TYPE_COMPONENTS.object;
    }

    const type = getTypeFromSchema(propertySchema);
    if (type && type !== 'object' && TYPE_COMPONENTS[type]) {
        return TYPE_COMPONENTS[type];
    }

    return DEFAULT_COMPONENT;
};

const renderProperty = (
    propertyKey,
    value,
    schemaProperties,
    partnerConfigFields,
    gaSpotlightAnalytics,
) => {
    const propertySchema = schemaProperties[propertyKey] || {};
    const propertyValue = value[propertyKey];
    const Component = getComponentForProperty(propertySchema, propertyValue);

    return (
        <Component
            key={propertyKey}
            propertyKey={propertyKey}
            value={value}
            schemaProperties={schemaProperties}
            partnerConfigFields={partnerConfigFields}
            gaSpotlightAnalytics={gaSpotlightAnalytics}
        />
    );
};

export const isValidValue = (value, jsonSchema) => {
    if (!jsonSchema || !value) {
        return false;
    }
    if (typeof value !== 'object' || Array.isArray(value)) {
        return false;
    }
    return true;
};

export const getSchemaProperties = jsonSchema => jsonSchema?.properties || {};

export const renderProperties = (
    value,
    schemaProperties,
    partnerConfigFields,
    gaSpotlightAnalytics,
    excludedKeys = [],
) =>
    Object.keys(schemaProperties).reduce((acc, propertyKey) => {
        if (
            excludedKeys.includes(propertyKey) ||
            shouldSkipProperty(propertyKey, schemaProperties)
        ) {
            return acc;
        }

        const propertySchema = schemaProperties[propertyKey] || {};
        if (!(propertyKey in value) && !propertySchema.default) {
            return acc;
        }

        const rendered = renderProperty(
            propertyKey,
            value,
            schemaProperties,
            partnerConfigFields,
            gaSpotlightAnalytics,
        );
        if (rendered) {
            acc.push(rendered);
        }
        return acc;
    }, []);
