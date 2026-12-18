import React, { useState } from 'react';
import { withStyles } from '@material-ui/core/styles';
import { arrayOf, bool, func, number, object, shape, string } from 'prop-types';
import Button from '@material-ui/core/Button';
import MenuItem from '@material-ui/core/MenuItem';
import Select from '@material-ui/core/Select';
import Typography from '@material-ui/core/Typography';

import { makeBulkRemoveBarStyles } from '../../util/styles';

export const NOTHING_CHECKED = 'Check a row to remove it.';

/*
 * Why a reason is picked rather than assumed: every critical tag carries
 * the sentence the contributor is sent about that row. Removing a row
 * with no tag would be the one way to drop a row from a list and leave
 * its contributor nothing to act on, so the reason is the price of the
 * bulk action rather than a step that could be skipped.
 */
export const REASON_PROMPT = 'Reason to send the contributor';

/*
 * Plain "Remove" until something is checked: "Remove 0 rows" beside a
 * line asking for a row to be checked is the button contradicting the
 * instruction next to it.
 */
export const removeLabel = count => {
    if (count === 0) {
        return 'Remove';
    }
    return count === 1 ? 'Remove 1 row' : `Remove ${count} rows`;
};

export const BulkRemoveBar = ({
    classes,
    catalog,
    checkedCount,
    busy,
    onRemove,
}) => {
    const [code, setCode] = useState('');

    /*
     * Only the tags that would actually move a row. A non-critical tag is
     * a note for other moderators - applying one here would leave the row
     * where it is and look like the button had failed.
     */
    const reasons = catalog.filter(tag => tag.is_critical);

    const ready = checkedCount > 0 && code !== '' && !busy;

    const remove = () => {
        if (!ready) {
            return;
        }
        onRemove(code);
        setCode('');
    };

    return (
        <div className={classes.bar}>
            <Typography className={classes.count}>
                {checkedCount === 0
                    ? NOTHING_CHECKED
                    : `${checkedCount} checked.`}
            </Typography>
            <Select
                value={code}
                onChange={event => setCode(event.target.value)}
                displayEmpty
                disabled={checkedCount === 0 || busy}
                className={classes.reason}
                inputProps={{ 'aria-label': REASON_PROMPT }}
                SelectDisplayProps={{
                    'aria-label': REASON_PROMPT,
                    role: 'button',
                }}
            >
                <MenuItem value="">{REASON_PROMPT}</MenuItem>
                {reasons.map(tag => (
                    <MenuItem key={tag.code} value={tag.code}>
                        {tag.label}
                    </MenuItem>
                ))}
            </Select>
            <Button
                variant="contained"
                color="secondary"
                disabled={!ready}
                onClick={remove}
            >
                {removeLabel(checkedCount)}
            </Button>
        </div>
    );
};

BulkRemoveBar.defaultProps = { busy: false };

BulkRemoveBar.propTypes = {
    classes: object.isRequired,
    catalog: arrayOf(
        shape({
            code: string.isRequired,
            label: string.isRequired,
            is_critical: bool,
        }),
    ).isRequired,
    checkedCount: number.isRequired,
    busy: bool,
    onRemove: func.isRequired,
};

export default withStyles(makeBulkRemoveBarStyles)(BulkRemoveBar);
