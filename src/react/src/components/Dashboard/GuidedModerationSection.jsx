import React from 'react';
import { arrayOf, bool, func, number, shape, string } from 'prop-types';
import Checkbox from '@material-ui/core/Checkbox';
import Chip from '@material-ui/core/Chip';
import Paper from '@material-ui/core/Paper';
import Table from '@material-ui/core/Table';
import TableBody from '@material-ui/core/TableBody';
import TableCell from '@material-ui/core/TableCell';
import TableHead from '@material-ui/core/TableHead';
import TableRow from '@material-ui/core/TableRow';
import Typography from '@material-ui/core/Typography';

import { uploadedFileRowIndexOffset } from '../../util/constants';

const styles = Object.freeze({
    section: Object.freeze({ marginBottom: '32px' }),
    heading: Object.freeze({ marginBottom: '8px' }),
    empty: Object.freeze({ padding: '16px', fontStyle: 'italic' }),
    criticalChip: Object.freeze({ marginRight: '4px' }),
    suggestionChip: Object.freeze({
        marginRight: '4px',
        opacity: 0.65,
    }),
    incomplete: Object.freeze({ fontStyle: 'italic' }),
});

/*
 * One of the two sections a submitted list opens in. Which section a row is
 * in is decided by the server from the row's tags, so this component never
 * works that out - it renders what it is handed.
 */
const GuidedModerationSection = ({
    title,
    description,
    rows,
    columns,
    selected,
    onToggleRow,
}) => (
    <div style={styles.section}>
        <Typography variant="title" style={styles.heading}>
            {`${title} (${rows.length})`}
        </Typography>
        <Typography variant="body1" style={styles.heading}>
            {description}
        </Typography>
        <Paper>
            {rows.length === 0 ? (
                <Typography style={styles.empty}>No rows.</Typography>
            ) : (
                <Table>
                    <TableHead>
                        <TableRow>
                            <TableCell padding="checkbox" />
                            <TableCell>Row</TableCell>
                            {columns.map(column => (
                                <TableCell key={column}>{column}</TableCell>
                            ))}
                            <TableCell>Errors</TableCell>
                        </TableRow>
                    </TableHead>
                    <TableBody>
                        {rows.map(row => (
                            <TableRow key={row.id} hover>
                                <TableCell padding="checkbox">
                                    <Checkbox
                                        checked={selected.includes(row.id)}
                                        onChange={() => onToggleRow(row.id)}
                                        inputProps={{
                                            'aria-label': `Select row ${
                                                row.row_index + uploadedFileRowIndexOffset
                                            }`,
                                        }}
                                    />
                                </TableCell>
                                <TableCell>{row.row_index + uploadedFileRowIndexOffset}</TableCell>
                                {columns.map(column => (
                                    <TableCell key={column}>
                                        {row.columns[column] || ''}
                                    </TableCell>
                                ))}
                                <TableCell>
                                    {row.tags.map(tag => (
                                        <Chip
                                            key={`${tag.code}-${tag.field}`}
                                            label={
                                                tag.field
                                                    ? `${tag.label} (${tag.field})`
                                                    : tag.label
                                            }
                                            color={
                                                tag.is_critical
                                                    ? 'secondary'
                                                    : 'default'
                                            }
                                            style={
                                                tag.is_critical
                                                    ? styles.criticalChip
                                                    : styles.suggestionChip
                                            }
                                        />
                                    ))}
                                    {row.automated_check_incomplete && (
                                        <Typography
                                            variant="caption"
                                            style={styles.incomplete}
                                        >
                                            Automated checks did not finish for
                                            this row.
                                        </Typography>
                                    )}
                                </TableCell>
                            </TableRow>
                        ))}
                    </TableBody>
                </Table>
            )}
        </Paper>
    </div>
);

GuidedModerationSection.propTypes = {
    title: string.isRequired,
    description: string.isRequired,
    rows: arrayOf(
        shape({
            id: number.isRequired,
            row_index: number.isRequired,
            columns: shape({}).isRequired,
            automated_check_incomplete: bool,
            tags: arrayOf(
                shape({
                    code: string.isRequired,
                    label: string.isRequired,
                    field: string,
                    is_critical: bool,
                }),
            ).isRequired,
        }),
    ).isRequired,
    columns: arrayOf(string).isRequired,
    selected: arrayOf(number).isRequired,
    onToggleRow: func.isRequired,
};

export default GuidedModerationSection;
