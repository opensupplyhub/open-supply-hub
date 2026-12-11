import React from 'react';
import { render, screen, within } from '@testing-library/react';
import PartnerFieldSchemaValue from '../../components/PartnerFields/PartnerFieldSchemaValue/PartnerFieldSchemaValue';
import TableProperty from '../../components/PartnerFields/FormatComponents/TableProperty/TableProperty';
import PartnerFieldTable from '../../components/PartnerFields/FormatComponents/TableProperty/PartnerFieldTable';

const scenarioColumns = [
    { key: '1.5', title: '1.5°C' },
    { key: '2', title: '2°C' },
    { key: '2.5', title: '2.5°C' },
    { key: '3', title: '3°C' },
];

const flatSchema = {
    type: 'object',
    format: 'table',
    table: {
        rows: ['days_above_32c', 'days_above_35c'],
        columns: scenarioColumns,
        delimiter: ' | ',
    },
    properties: {
        days_above_32c: { type: 'string', title: 'Days above 32°C (90°F)' },
        days_above_35c: { type: 'string', title: 'Days above 35°C (95°F)' },
        probable_futures_maps: {
            type: 'string',
            format: 'uri',
            text: 'Probable Futures maps',
            default: 'https://example.com/maps/',
        },
        note: { type: 'string', default: 'Average days per year.' },
    },
};

const flatValue = {
    days_above_32c: '234 | 246 | 260 | 274',
    days_above_35c: '146 | 157 | 173 | 188',
};

const nestedSchema = {
    type: 'object',
    properties: {
        average_days_per_year: {
            type: 'object',
            format: 'table',
            title: 'Average days per year',
            table: { columns: scenarioColumns.slice(0, 2) },
            properties: {
                days_above_32c: {
                    type: 'object',
                    title: 'Days above 32°C',
                    properties: {
                        '1.5': { type: 'integer', title: '1.5°C' },
                        '2': { type: 'integer', title: '2°C' },
                    },
                },
                days_above_35c: {
                    type: 'object',
                    title: 'Days above 35°C',
                    properties: {
                        '1.5': { type: 'integer', title: '1.5°C' },
                        '2': { type: 'integer', title: '2°C' },
                    },
                },
            },
        },
        source: { type: 'string', title: 'Source' },
    },
};

const nestedValue = {
    average_days_per_year: {
        days_above_32c: { '1.5': 234, '2': 246 },
        days_above_35c: { '2': 157 },
    },
    source: 'Probable Futures',
};

const getRow = label =>
    screen.getByRole('rowheader', { name: label }).closest('tr');

const getCells = row =>
    within(row)
        .getAllByRole('cell')
        .map(cell => cell.textContent);

describe('PartnerFieldSchemaValue with a table-marked schema', () => {
    it('renders the marked rows as a table with headers from the schema', () => {
        render(
            <PartnerFieldSchemaValue value={flatValue} jsonSchema={flatSchema} />,
        );

        const table = screen.getByRole('table');
        const headers = within(table)
            .getAllByRole('columnheader')
            .map(header => header.textContent);
        expect(headers).toEqual(['1.5°C', '2°C', '2.5°C', '3°C']);

        expect(getCells(getRow('Days above 32°C (90°F)'))).toEqual([
            '234',
            '246',
            '260',
            '274',
        ]);
        expect(getCells(getRow('Days above 35°C (95°F)'))).toEqual([
            '146',
            '157',
            '173',
            '188',
        ]);
    });

    it('renders properties outside the table as they render today', () => {
        render(
            <PartnerFieldSchemaValue value={flatValue} jsonSchema={flatSchema} />,
        );

        const link = screen.getByRole('link', { name: 'Probable Futures maps' });
        expect(link).toHaveAttribute('href', 'https://example.com/maps/');
        expect(screen.getByText('Average days per year.')).toBeInTheDocument();
        expect(screen.queryByText(/Days above 32°C \(90°F\):/)).not.toBeInTheDocument();
    });

    it('leaves a cell empty when a scenario is missing from a row', () => {
        render(
            <PartnerFieldSchemaValue
                value={{
                    days_above_32c: '234 | 246',
                    days_above_35c: '146 | 157 | 173 | 188',
                }}
                jsonSchema={flatSchema}
            />,
        );

        expect(getCells(getRow('Days above 32°C (90°F)'))).toEqual([
            '234',
            '246',
            '',
            '',
        ]);
        expect(getCells(getRow('Days above 35°C (95°F)'))).toEqual([
            '146',
            '157',
            '173',
            '188',
        ]);
    });

    it('renders a nested table-marked object through the format registry', () => {
        render(
            <PartnerFieldSchemaValue
                value={nestedValue}
                jsonSchema={nestedSchema}
            />,
        );

        expect(screen.getByText('Average days per year')).toBeInTheDocument();
        const headers = within(screen.getByRole('table'))
            .getAllByRole('columnheader')
            .map(header => header.textContent);
        expect(headers).toEqual(['1.5°C', '2°C']);
        expect(getCells(getRow('Days above 32°C'))).toEqual(['234', '246']);
        expect(getCells(getRow('Days above 35°C'))).toEqual(['', '157']);
        expect(screen.getByText(/Source:/)).toBeInTheDocument();
        expect(screen.getByText('Probable Futures')).toBeInTheDocument();
    });

    it('renders no table and the same lines as before when the schema has no marker', () => {
        const { format, table, ...unmarkedSchema } = flatSchema;
        render(
            <PartnerFieldSchemaValue
                value={flatValue}
                jsonSchema={unmarkedSchema}
            />,
        );

        expect(screen.queryByRole('table')).not.toBeInTheDocument();
        const label = screen.getByText('Days above 32°C (90°F):');
        expect(label.closest('div')).toHaveTextContent('234 | 246 | 260 | 274');
    });

    it('renders no table when the value carries none of the rows', () => {
        render(
            <PartnerFieldSchemaValue
                value={{ note: 'Only a note' }}
                jsonSchema={flatSchema}
            />,
        );

        expect(screen.queryByRole('table')).not.toBeInTheDocument();
        expect(screen.getByText('Only a note')).toBeInTheDocument();
    });
});

describe('TableProperty', () => {
    it('renders a marked scalar property as plain text', () => {
        render(
            <TableProperty
                propertyKey="summary"
                value={{ summary: '1 | 2' }}
                schemaProperties={{
                    summary: { type: 'string', format: 'table', title: 'Summary' },
                }}
            />,
        );

        expect(screen.queryByRole('table')).not.toBeInTheDocument();
        expect(screen.getByText('Summary:').closest('div')).toHaveTextContent(
            '1 | 2',
        );
    });

    it('tabulates the schema default when the value lacks the property', () => {
        render(
            <TableProperty
                propertyKey="average_days_per_year"
                value={{}}
                schemaProperties={{
                    average_days_per_year: {
                        ...nestedSchema.properties.average_days_per_year,
                        default: { days_above_32c: { '1.5': 1, '2': 2 } },
                    },
                }}
            />,
        );

        expect(getCells(getRow('Days above 32°C'))).toEqual(['1', '2']);
    });

    it('renders an empty nested value as text without crashing on an object default', () => {
        const schemaProperties = {
            average_days_per_year: {
                ...nestedSchema.properties.average_days_per_year,
                default: { days_above_32c: { '1.5': 1, '2': 2 } },
            },
        };

        expect(() =>
            render(
                <TableProperty
                    propertyKey="average_days_per_year"
                    value={{ average_days_per_year: null }}
                    schemaProperties={schemaProperties}
                />,
            ),
        ).not.toThrow();
        expect(screen.queryByRole('table')).not.toBeInTheDocument();
        expect(screen.queryByText('[object Object]')).not.toBeInTheDocument();
    });

    it('renders the nested object without a title when the schema has none', () => {
        const { title, ...untitled } = nestedSchema.properties.average_days_per_year;
        render(
            <TableProperty
                propertyKey="average_days_per_year"
                value={nestedValue}
                schemaProperties={{ average_days_per_year: untitled }}
            />,
        );

        expect(screen.queryByText('Average days per year')).not.toBeInTheDocument();
        expect(screen.getByRole('table')).toBeInTheDocument();
    });
});

describe('PartnerFieldTable', () => {
    it('renders nothing for an unmarked schema', () => {
        const { container } = render(
            <PartnerFieldTable
                jsonSchema={{ properties: flatSchema.properties }}
                value={flatValue}
            />,
        );
        expect(container).toBeEmptyDOMElement();
    });

    it('labels a row by its key when the schema has no title', () => {
        render(
            <PartnerFieldTable
                jsonSchema={{
                    format: 'table',
                    table: { columns: ['a', 'b'] },
                    properties: { nights_above_25c: { type: 'string' } },
                }}
                value={{ nights_above_25c: '1|2' }}
            />,
        );
        expect(
            screen.getByRole('rowheader', { name: 'nights above 25c' }),
        ).toBeInTheDocument();
    });
});
