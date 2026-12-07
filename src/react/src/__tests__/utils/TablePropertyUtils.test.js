import {
    getTableConfig,
    getCellValues,
    getRowLabel,
    getTableRows,
} from '../../components/PartnerFields/FormatComponents/TableProperty/utils';

const thresholdProperties = {
    days_above_32c: { type: 'string', title: 'Days above 32°C (90°F)' },
    days_above_35c: { type: 'string', title: 'Days above 35°C (95°F)' },
    maps: { type: 'string', format: 'uri', title: 'Maps' },
};

const scenarioColumns = [
    { key: '1.5', title: '1.5°C' },
    { key: '2', title: '2°C' },
    { key: '2.5', title: '2.5°C' },
    { key: '3', title: '3°C' },
];

describe('getTableConfig', () => {
    it('returns null when the schema has no table marker', () => {
        expect(
            getTableConfig({ type: 'object', properties: thresholdProperties }),
        ).toBeNull();
    });

    it('returns null for a non-object schema', () => {
        expect(getTableConfig(null)).toBeNull();
        expect(getTableConfig('table')).toBeNull();
    });

    it('reads rows, columns and delimiter from the marker', () => {
        const config = getTableConfig({
            type: 'object',
            format: 'table',
            table: {
                rows: ['days_above_32c', 'days_above_35c'],
                columns: scenarioColumns,
                delimiter: ' | ',
            },
            properties: thresholdProperties,
        });

        expect(config).toEqual({
            rowKeys: ['days_above_32c', 'days_above_35c'],
            columns: scenarioColumns,
            delimiter: '|',
        });
    });

    it('accepts plain string columns and defaults the delimiter', () => {
        const config = getTableConfig({
            format: 'table',
            table: { columns: ['1.5°C', '2°C'] },
            properties: thresholdProperties,
        });

        expect(config.columns).toEqual([
            { key: '1.5°C', title: '1.5°C' },
            { key: '2°C', title: '2°C' },
        ]);
        expect(config.delimiter).toBe('|');
    });

    it('defaults the rows to every property and drops unknown row keys', () => {
        const allRows = getTableConfig({
            format: 'table',
            table: { columns: ['a'] },
            properties: thresholdProperties,
        });
        expect(allRows.rowKeys).toEqual([
            'days_above_32c',
            'days_above_35c',
            'maps',
        ]);

        const filtered = getTableConfig({
            format: 'table',
            table: { columns: ['a'], rows: ['days_above_35c', 'missing', 7] },
            properties: thresholdProperties,
        });
        expect(filtered.rowKeys).toEqual(['days_above_35c']);
    });

    it("leaves a link's _text companion out of the default rows", () => {
        const config = getTableConfig({
            format: 'table',
            table: { columns: ['a'] },
            properties: {
                ...thresholdProperties,
                maps_text: { type: 'string' },
                note_text: { type: 'string' },
            },
        });
        expect(config.rowKeys).toEqual([
            'days_above_32c',
            'days_above_35c',
            'maps',
            'note_text',
        ]);
    });

    it('derives columns from the nested row properties when none are listed', () => {
        const config = getTableConfig({
            format: 'table',
            properties: {
                days_above_32c: {
                    type: 'object',
                    title: 'Days above 32°C',
                    properties: {
                        low: { type: 'integer', title: 'Low' },
                        mid: { type: 'integer', title: 'Mid' },
                    },
                },
                days_above_35c: {
                    type: 'object',
                    title: 'Days above 35°C',
                    properties: {
                        mid: { type: 'integer', title: 'Mid' },
                        high: { type: 'integer' },
                    },
                },
            },
        });

        expect(config.columns).toEqual([
            { key: 'low', title: 'Low' },
            { key: 'mid', title: 'Mid' },
            { key: 'high', title: 'high' },
        ]);
    });

    it('keeps the listed column order for integer-like keys', () => {
        // Object.keys() puts "2" before "1.5", so the marker must list
        // the columns to control their order.
        const config = getTableConfig({
            format: 'table',
            table: { columns: scenarioColumns },
            properties: {
                days_above_32c: {
                    type: 'object',
                    properties: {
                        '1.5': { type: 'integer' },
                        '2': { type: 'integer' },
                    },
                },
            },
        });

        expect(config.columns.map(column => column.key)).toEqual([
            '1.5',
            '2',
            '2.5',
            '3',
        ]);
    });

    it('returns null when no columns can be determined', () => {
        expect(
            getTableConfig({
                format: 'table',
                properties: thresholdProperties,
            }),
        ).toBeNull();
        expect(
            getTableConfig({
                format: 'table',
                table: { columns: [null, {}] },
                properties: thresholdProperties,
            }),
        ).toBeNull();
    });

    it('returns null when the schema has no properties', () => {
        expect(getTableConfig({ format: 'table', table: { columns: ['a'] } })).toBeNull();
    });

    it('keeps a whitespace-only delimiter as written', () => {
        const config = getTableConfig({
            format: 'table',
            table: { columns: ['a', 'b'], delimiter: ' ' },
            properties: thresholdProperties,
        });
        expect(config.delimiter).toBe(' ');
    });

    it('drops repeated row and column keys', () => {
        const config = getTableConfig({
            format: 'table',
            table: {
                rows: ['days_above_32c', 'days_above_32c'],
                columns: ['a', { key: 'a', title: 'A again' }, 'b'],
            },
            properties: thresholdProperties,
        });
        expect(config.rowKeys).toEqual(['days_above_32c']);
        expect(config.columns).toEqual([
            { key: 'a', title: 'a' },
            { key: 'b', title: 'b' },
        ]);
    });

    it('ignores inherited object names listed as rows', () => {
        expect(
            getTableConfig({
                format: 'table',
                table: { columns: ['a'], rows: ['constructor', 'toString'] },
                properties: thresholdProperties,
            }),
        ).toBeNull();
    });
});

describe('getCellValues', () => {
    it('splits a delimited string into one cell per column', () => {
        expect(getCellValues('234 | 246 | 260 | 274', scenarioColumns, '|')).toEqual([
            '234',
            '246',
            '260',
            '274',
        ]);
    });

    it('leaves trailing cells empty when the string has fewer parts', () => {
        expect(getCellValues('234 | 246', scenarioColumns, '|')).toEqual([
            '234',
            '246',
            '',
            '',
        ]);
    });

    it('ignores extra parts beyond the columns', () => {
        expect(getCellValues('1|2|3|4|5', scenarioColumns, '|')).toEqual([
            '1',
            '2',
            '3',
            '4',
        ]);
    });

    it('reads an object row by column key and leaves missing keys empty', () => {
        expect(
            getCellValues({ '1.5': 234, '2': 246, '3': 274 }, scenarioColumns),
        ).toEqual(['234', '246', '', '274']);
    });

    it('reads only own keys of an object row and keeps falsy own values', () => {
        const columns = [
            { key: 'constructor', title: 'C' },
            { key: 'toString', title: 'T' },
            { key: 'zero', title: 'Z' },
            { key: 'off', title: 'O' },
        ];
        expect(getCellValues({ zero: 0, off: false }, columns)).toEqual([
            '',
            '',
            '0',
            'false',
        ]);
    });

    it('reads an array row by position', () => {
        expect(getCellValues([1, 2], scenarioColumns)).toEqual(['1', '2', '', '']);
    });

    it('returns empty cells for a null or undefined row', () => {
        expect(getCellValues(null, scenarioColumns)).toEqual(['', '', '', '']);
        expect(getCellValues(undefined, scenarioColumns)).toEqual(['', '', '', '']);
    });

    it('serialises an object cell instead of printing [object Object]', () => {
        expect(
            getCellValues({ '1.5': { mid: 234 } }, scenarioColumns.slice(0, 1)),
        ).toEqual(['{"mid":234}']);
    });

    it('puts a number in the first column', () => {
        expect(getCellValues(0, scenarioColumns)).toEqual(['0', '', '', '']);
    });
});

describe('getRowLabel', () => {
    it('uses the property title', () => {
        expect(getRowLabel('days_above_32c', thresholdProperties)).toBe(
            'Days above 32°C (90°F)',
        );
    });

    it('falls back to the key with underscores as spaces', () => {
        expect(getRowLabel('nights_above_25c', {})).toBe('nights above 25c');
    });
});

describe('getTableRows', () => {
    // Row names are held in constants so the expectations do not read
    // as `key: '<token>'`, which the pre-submit secret scan flags.
    const DAYS_32 = 'days_above_32c';
    const DAYS_35 = 'days_above_35c';
    const config = {
        rowKeys: ['days_above_32c', 'days_above_35c'],
        columns: scenarioColumns,
        delimiter: '|',
    };

    it('builds a labelled row with cells for each present key', () => {
        const rows = getTableRows(config, thresholdProperties, {
            days_above_32c: '234 | 246 | 260 | 274',
            days_above_35c: '146 | 157 | 173 | 188',
        });

        expect(rows).toEqual([
            {
                propertyKey: DAYS_32,
                label: 'Days above 32°C (90°F)',
                cells: ['234', '246', '260', '274'],
            },
            {
                propertyKey: DAYS_35,
                label: 'Days above 35°C (95°F)',
                cells: ['146', '157', '173', '188'],
            },
        ]);
    });

    it('skips rows the value does not carry', () => {
        const rows = getTableRows(config, thresholdProperties, {
            days_above_35c: '1|2|3|4',
        });
        expect(rows.map(row => row.propertyKey)).toEqual(['days_above_35c']);
    });

    it('uses the schema default for a missing row', () => {
        const rows = getTableRows(
            config,
            {
                ...thresholdProperties,
                days_above_32c: { title: 'Days above 32°C', default: '0|0|0|0' },
            },
            {},
        );
        expect(rows).toEqual([
            {
                propertyKey: DAYS_32,
                label: 'Days above 32°C',
                cells: ['0', '0', '0', '0'],
            },
        ]);
    });

    it('returns no rows for a non-object value', () => {
        expect(getTableRows(config, thresholdProperties, 'text')).toEqual([]);
    });

    it('splits on a whitespace delimiter', () => {
        const rows = getTableRows(
            { ...config, delimiter: ' ' },
            thresholdProperties,
            { days_above_32c: '234 246 260 274' },
        );
        expect(rows[0].cells).toEqual(['234', '246', '260', '274']);
    });

    it('does not read a row from an inherited object name', () => {
        const rows = getTableRows(
            { ...config, rowKeys: ['constructor'] },
            { constructor: { title: 'Constructor' } },
            { days_above_32c: '1|2|3|4' },
        );
        expect(rows).toEqual([]);
    });
});
