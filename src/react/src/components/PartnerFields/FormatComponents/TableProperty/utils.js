export const TABLE_FORMAT = 'table';
export const DEFAULT_TABLE_DELIMITER = '|';

export const isPlainObject = candidate =>
    Boolean(candidate) &&
    typeof candidate === 'object' &&
    !Array.isArray(candidate);

// `key in object` is also true for inherited names such as
// "constructor", which a schema or value never means.
const hasOwn = (object, key) =>
    Object.prototype.hasOwnProperty.call(object, key);

// Formats whose `<key>_text` companion property holds the link text;
// the line-per-property renderer never shows such a companion on its
// own (see shouldSkipProperty), so a default row set must not either.
// Kept local to avoid an import cycle through the component registry.
const LINK_FORMATS = ['uri', 'url'];

const isLinkTextCompanion = (key, properties) => {
    if (!key.endsWith('_text')) {
        return false;
    }
    const baseSchema = properties[key.slice(0, -5)];
    return LINK_FORMATS.includes(baseSchema?.format);
};

const uniqueBy = (items, getKey) => {
    const seen = new Set();
    return items.filter(item => {
        const key = getKey(item);
        if (seen.has(key)) {
            return false;
        }
        seen.add(key);
        return true;
    });
};

const normaliseColumn = column => {
    if (typeof column === 'string' || typeof column === 'number') {
        return { key: String(column), title: String(column) };
    }
    if (
        isPlainObject(column) &&
        column.key !== undefined &&
        column.key !== null
    ) {
        const key = String(column.key);
        return { key, title: column.title ? String(column.title) : key };
    }
    return null;
};

/**
 * Columns derived from the row properties when the marker lists none:
 * the union of the rows' nested property keys in schema order, headed
 * by each nested property's title. This is the shape where every row
 * value is an object keyed by column.
 *
 * JavaScript orders integer-like keys ("2", "3") ahead of the others
 * ("1.5") whatever order the schema wrote them in, so a schema whose
 * column keys look like integers should list `columns` explicitly to
 * fix their order.
 */
const getColumnsFromRowSchemas = (rowKeys, properties) => {
    const seen = new Set();
    return rowKeys.reduce((columns, rowKey) => {
        const nestedProperties = properties[rowKey]?.properties;
        if (!isPlainObject(nestedProperties)) {
            return columns;
        }
        Object.keys(nestedProperties).forEach(columnKey => {
            if (seen.has(columnKey)) {
                return;
            }
            seen.add(columnKey);
            columns.push({
                key: columnKey,
                title: nestedProperties[columnKey]?.title || columnKey,
            });
        });
        return columns;
    }, []);
};

/**
 * Read the table marker off an object schema.
 *
 * A schema opts in with `"format": "table"` and may refine the table
 * through a `table` object:
 *   - `rows`: the property keys to show as rows (default: every
 *     property except a link's `_text` companion). Properties not
 *     listed render as they do today.
 *   - `columns`: the column headers, as strings or `{key, title}`
 *     objects. When absent, the columns come from the rows' nested
 *     property titles.
 *   - `delimiter`: the separator that splits a string row value into
 *     cells (default `|`; surrounding whitespace is ignored, and a
 *     delimiter that is only whitespace splits on that whitespace).
 *
 * Duplicate row keys and column keys keep their first occurrence.
 *
 * Returns null when the schema is not marked or no table could be
 * built from it, so the caller renders the value unchanged.
 */
export const getTableConfig = schema => {
    if (!isPlainObject(schema) || schema.format !== TABLE_FORMAT) {
        return null;
    }
    const properties = isPlainObject(schema.properties)
        ? schema.properties
        : {};
    const options = isPlainObject(schema.table) ? schema.table : {};

    const rowKeys = Array.isArray(options.rows)
        ? uniqueBy(
              options.rows.filter(
                  key => typeof key === 'string' && hasOwn(properties, key),
              ),
              key => key,
          )
        : Object.keys(properties).filter(
              key => !isLinkTextCompanion(key, properties),
          );
    if (!rowKeys.length) {
        return null;
    }

    const columns = Array.isArray(options.columns)
        ? uniqueBy(
              options.columns.map(normaliseColumn).filter(Boolean),
              column => column.key,
          )
        : getColumnsFromRowSchemas(rowKeys, properties);
    if (!columns.length) {
        return null;
    }

    // A delimiter that is only whitespace (a space-separated row) is
    // kept as written; any other delimiter is trimmed because the cell
    // parts are trimmed anyway.
    const delimiter =
        typeof options.delimiter === 'string' && options.delimiter
            ? options.delimiter.trim() || options.delimiter
            : DEFAULT_TABLE_DELIMITER;

    return { rowKeys, columns, delimiter };
};

const formatCell = cell => {
    if (cell === null || cell === undefined) {
        return '';
    }
    return isPlainObject(cell) ? JSON.stringify(cell) : String(cell);
};

/**
 * The cells of one row, one per column, as strings. A missing cell is
 * an empty string so the rest of the table still lines up.
 *
 * An object row value is read by column key; an array by position; any
 * other value is split on the delimiter and read by position.
 */
export const getCellValues = (
    rowValue,
    columns,
    delimiter = DEFAULT_TABLE_DELIMITER,
) => {
    if (rowValue === null || rowValue === undefined) {
        return columns.map(() => '');
    }
    if (isPlainObject(rowValue)) {
        return columns.map(column =>
            hasOwn(rowValue, column.key)
                ? formatCell(rowValue[column.key])
                : '',
        );
    }
    if (Array.isArray(rowValue)) {
        return columns.map((column, index) => formatCell(rowValue[index]));
    }
    const parts = String(rowValue)
        .split(delimiter)
        .map(part => part.trim());
    return columns.map((column, index) => formatCell(parts[index]));
};

export const getRowLabel = (rowKey, properties) =>
    properties[rowKey]?.title || rowKey.replace(/_/g, ' ');

/**
 * The rows to render: every row key the value carries (or whose schema
 * has a default, as the line-per-property renderer treats it), with
 * its label and cells.
 */
export const getTableRows = (config, properties, value) =>
    config.rowKeys.reduce((rows, rowKey) => {
        const propertySchema = properties[rowKey] || {};
        const hasValue = isPlainObject(value) && hasOwn(value, rowKey);
        if (!hasValue && !propertySchema.default) {
            return rows;
        }
        const rowValue = hasValue ? value[rowKey] : propertySchema.default;
        rows.push({
            propertyKey: rowKey,
            label: getRowLabel(rowKey, properties),
            cells: getCellValues(rowValue, config.columns, config.delimiter),
        });
        return rows;
    }, []);
