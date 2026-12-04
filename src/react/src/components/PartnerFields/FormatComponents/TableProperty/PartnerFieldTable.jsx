import React from 'react';
import { object } from 'prop-types';
import { withStyles } from '@material-ui/core/styles';
import { getTableConfig, getTableRows } from './utils';
import tablePropertyStyles from './styles';

/**
 * Render an object value as a table, driven by the `format: "table"`
 * marker on its schema (see `getTableConfig`): one row per marked
 * property, labelled by the property's title, and one column per
 * header the schema names. Renders nothing when the schema carries no
 * usable marker or the value has no rows.
 */
const PartnerFieldTable = ({ jsonSchema, value, classes }) => {
    const config = getTableConfig(jsonSchema);
    if (!config) {
        return null;
    }

    const rows = getTableRows(config, jsonSchema.properties || {}, value);
    if (!rows.length) {
        return null;
    }

    return (
        <div className={classes.scroller}>
            <table className={classes.table}>
                <thead>
                    <tr>
                        <td className={classes.corner} />
                        {config.columns.map(column => (
                            <th
                                key={column.key}
                                scope="col"
                                className={classes.columnHeader}
                            >
                                {column.title}
                            </th>
                        ))}
                    </tr>
                </thead>
                <tbody>
                    {rows.map(row => (
                        <tr key={row.propertyKey}>
                            <th scope="row" className={classes.rowLabel}>
                                {row.label}
                            </th>
                            {row.cells.map((cell, index) => (
                                <td
                                    key={config.columns[index].key}
                                    className={classes.cell}
                                >
                                    {cell}
                                </td>
                            ))}
                        </tr>
                    ))}
                </tbody>
            </table>
        </div>
    );
};

PartnerFieldTable.propTypes = {
    jsonSchema: object.isRequired,
    value: object.isRequired,
    classes: object.isRequired,
};

export default withStyles(tablePropertyStyles)(PartnerFieldTable);
