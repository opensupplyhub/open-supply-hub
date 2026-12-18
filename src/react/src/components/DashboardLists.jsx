import React, { useEffect } from 'react';
import { arrayOf, bool, func, number, shape, string } from 'prop-types';
import ReactSelect from 'react-select';
import { connect } from 'react-redux';
import { Link } from 'react-router-dom';

import sum from 'lodash/sum';
import moment from 'moment';

import Paper from '@material-ui/core/Paper';
import Table from '@material-ui/core/Table';
import TableHead from '@material-ui/core/TableHead';
import TableBody from '@material-ui/core/TableBody';
import TableCell from '@material-ui/core/TableCell';
import TableFooter from '@material-ui/core/TableFooter';
import TablePagination from '@material-ui/core/TablePagination';
import TableRow from '@material-ui/core/TableRow';

import FacilityListsTooltipTableCell from './FacilityListsTooltipTableCell';
import {
    publicationStateSummary,
    publicationStateExplanation,
} from '../util/publicationState';
import ShowOnly from './ShowOnly';
import FeatureFlag from './FeatureFlag';

import {
    fetchDashboardListContributors,
    fetchDashboardFacilityLists,
    setDashboardListContributor,
} from '../actions/dashboardLists';

import {
    DEFAULT_PAGE,
    facilitiesListTableTooltipTitles,
    matchResponsibilityChoices,
    rowsPerPageOptions,
    facilityListStatusChoices,
    ENABLE_GUIDED_MODERATION,
} from '../util/constants';

import {
    contributorOptionPropType,
    contributorOptionsPropType,
    facilityListPropType,
} from '../util/propTypes';

import {
    makeDashboardContributorListLink,
    makeFacilityListItemsDetailLink,
    makeGuidedModerationLink,
    createPaginationOptionsFromQueryString,
    getDashboardListParamsFromQueryString,
} from '../util/util';

const CONTRIBUTORS = 'CONTRIBUTORS';
const RESPONSIBILITY = 'RESPONSIBILITY';
const ALL_CONTRIBUTORS = { label: 'All', value: '' };
const STATUS = 'STATUS';

const styles = {
    container: {
        marginBottom: '60px',
        width: '100%',
    },
    /*
     * The table is wider than the card it sits in - eleven columns, and
     * the Published one now carries a sentence rather than a word - and a
     * Paper does not clip, so every row drew itself past the card's right
     * edge. On an active list that is visible: its blue outline ran out
     * into the page and stopped short of nothing, which read as the row
     * being misaligned rather than as the table being too wide.
     *
     * Scrolling here keeps whatever still overflows inside the card, the
     * way the contributor's own list table does. The columns below were
     * tightened enough to fit a 1080px card, so at that width this does
     * nothing; it is what catches the narrower ones.
     */
    tableScroll: {
        overflowX: 'auto',
    },
    filterRow: {
        padding: '20px',
        display: 'flex',
        flexDirection: 'column',
        gap: '20px',
    },
    filter: {
        flex: 1,
    },
    inactiveList: {
        cursor: 'pointer',
    },
    activeList: {
        backgroundColor: '#f3fafe',
        outlineWidth: '0.75px',
        outlineStyle: 'solid',
        outlineColor: '#1a9fe3',
        cursor: 'pointer',
    },
};

const getSelectTheme = theme => ({
    ...theme,
    colors: {
        ...theme.colors,
        primary: '#00319D',
    },
});

const selectStyles = {
    control: provided => ({
        ...provided,
        height: '56px',
    }),
};

/*
 * Whether the contributor list is still worth asking for.
 *
 * It reads whether the list has been *asked for*, never whether it came
 * back with anything. Those are different questions, and conflating them
 * was an unbounded request loop: an account with no contributors gets a
 * perfectly good `200 []`, which leaves `data` empty, so a guard reading
 * emptiness asks again, gets `[]` again, and never stops - thousands of
 * requests, the page re-rendering on each one. Emptiness is an answer.
 *
 * `!error` covers the same hazard on the failing side: a failed fetch
 * also leaves `data` empty and flips `fetching` back to false.
 *
 * One attempt is right either way: the contributor list does not change
 * while the page is open, and a failure is on screen for the moderator.
 */
export const shouldFetchContributors = contributors =>
    !contributors.fetched && !contributors.fetching && !contributors.error;

function DashboardLists({
    dashboardLists: {
        contributor,
        contributors,
        facilityLists,
        facilityListsCount,
    },
    history: {
        location: { search },
        push,
        replace,
    },
    fetchContributors,
    setContributor,
    fetchLists,
}) {
    const {
        contributor: contributorID,
        matchResponsibility,
        status,
    } = getDashboardListParamsFromQueryString(search);

    const { page, rowsPerPage } = createPaginationOptionsFromQueryString(
        search,
    );

    useEffect(() => {
        /*
         * If contributors have not been initialized, fetch them.
         *
         * `!contributors.error` is load-bearing, not caution. A failed
         * fetch leaves `data` empty and flips `fetching` back to false,
         * and `fetching` is one of this effect's dependencies - so
         * without it the effect re-runs on the failure, finds the same
         * empty data, and fetches again, forever. The page renders on
         * every cycle, which is what the flicker was. One attempt is
         * right here anyway: the contributor list does not change while
         * the page is open, and the error is on screen for the moderator
         * to act on.
         */
        if (shouldFetchContributors(contributors)) {
            fetchContributors();
        }

        if (
            contributorID &&
            !contributor &&
            contributors.data.length &&
            !contributors.fetching
        ) {
            // If contributor is not set, but an ID is present in the URL,
            // e.g. when following a link or refreshing the page after
            // selecting a contributor, set the contributor and fetch its lists
            setContributor(
                contributors.data.find(c => c.value === contributorID),
            );
        }
        /*
         * The whole `contributors` slice, not three of its fields: it holds
         * exactly `data`, `fetching` and `error`, and the reducer replaces
         * the object whenever any of them changes, so this is the same
         * trigger set spelled in one term the linter can also see through.
         */
    }, [
        contributor,
        contributorID,
        contributors,
        fetchContributors,
        setContributor,
    ]);

    // Fetch lists when on page load or when form data changes
    useEffect(() => {
        if (!contributors.fetching) {
            fetchLists({
                contributorID: contributor?.value || undefined,
                matchResponsibility,
                status,
                page,
                pageSize: rowsPerPage,
            });
        }
    }, [
        contributor,
        contributors.fetching,
        matchResponsibility,
        status,
        page,
        rowsPerPage,
        fetchLists,
    ]);

    const newParams = {
        contributorID,
        matchResponsibility,
        status,
        page: DEFAULT_PAGE,
        rowsPerPage,
    };
    const onContributorUpdate = c => {
        replace(
            makeDashboardContributorListLink({
                ...newParams,
                contributorID: c.value,
            }),
        );
        setContributor(c);
    };

    const onMatchResponsibilityUpdate = opt => {
        replace(
            makeDashboardContributorListLink({
                ...newParams,
                matchResponsibility: opt.value,
            }),
        );
    };

    const onStatusUpdate = s => {
        replace(
            makeDashboardContributorListLink({
                ...newParams,
                status: s.value,
            }),
        );
    };

    const onPageChange = (_, newPage) => {
        replace(
            makeDashboardContributorListLink({
                ...newParams,
                page: newPage + 1,
            }),
        );
    };

    const onPageSizeChange = e => {
        replace(
            makeDashboardContributorListLink({
                ...newParams,
                rowsPerPage: e.target.value,
            }),
        );
    };

    const when = {
        initialLoad: facilityLists.data === null,
        contributorHasNoLists:
            contributor !== null &&
            !facilityLists.fetching &&
            facilityLists.data?.length === 0,
    };

    const fetchingData = contributors.fetching || facilityLists.fetching;

    return (
        <Paper style={styles.container}>
            <div style={styles.filterRow}>
                <div style={styles.filter}>
                    <label htmlFor={CONTRIBUTORS}>Organization</label>
                    <ReactSelect
                        id={CONTRIBUTORS}
                        name={CONTRIBUTORS}
                        classNamePrefix="select"
                        options={[ALL_CONTRIBUTORS, ...contributors.data]}
                        value={contributorID ? contributor : ALL_CONTRIBUTORS}
                        placeholder=""
                        onChange={onContributorUpdate}
                        disabled={fetchingData}
                        styles={selectStyles}
                        theme={getSelectTheme}
                    />
                </div>
                <div style={styles.filter}>
                    <label htmlFor={RESPONSIBILITY}>Match responsibility</label>
                    <ReactSelect
                        id={RESPONSIBILITY}
                        name={RESPONSIBILITY}
                        classNamePrefix="select"
                        options={matchResponsibilityChoices}
                        value={matchResponsibilityChoices.find(
                            m => m.value === matchResponsibility,
                        )}
                        onChange={onMatchResponsibilityUpdate}
                        disabled={fetchingData}
                        styles={selectStyles}
                        theme={getSelectTheme}
                    />
                </div>
                <div style={styles.filter}>
                    <label htmlFor={STATUS}>List Status</label>
                    <ReactSelect
                        id={STATUS}
                        name={STATUS}
                        classNamePrefix="select"
                        options={facilityListStatusChoices}
                        value={facilityListStatusChoices.find(
                            s => s.value === status,
                        )}
                        onChange={onStatusUpdate}
                        disabled={fetchingData}
                        styles={selectStyles}
                        theme={getSelectTheme}
                    />
                </div>
            </div>
            <div style={styles.tableScroll}>
                <Table>
                    <TableHead>
                        <TableRow>
                            {/*
                             * Dense like the rest of the row. Eleven
                             * columns at the default padding came to
                             * 1154px in a 1080px card, which is what
                             * pushed the last of them - the link into
                             * guided moderation - out of sight behind a
                             * scrollbar.
                             */}
                            <TableCell padding="dense">Date Created</TableCell>
                            <TableCell padding="dense">Name</TableCell>
                            <TableCell padding="dense">Description</TableCell>
                            <TableCell padding="dense">Published</TableCell>
                            <TableCell padding="dense">File Name</TableCell>
                            <TableCell padding="dense">Total</TableCell>
                            <TableCell padding="dense">Matched</TableCell>
                            <TableCell padding="dense">Error</TableCell>
                            <TableCell padding="dense">
                                Potential Match
                            </TableCell>
                            <TableCell padding="dense">Active</TableCell>
                            <FeatureFlag flag={ENABLE_GUIDED_MODERATION}>
                                <TableCell padding="dense">Moderate</TableCell>
                            </FeatureFlag>
                        </TableRow>
                    </TableHead>
                    <TableBody>
                        {facilityLists.data?.map(list => (
                            <TableRow
                                key={list.id}
                                hover
                                onClick={() =>
                                    push(
                                        makeFacilityListItemsDetailLink(
                                            list.id,
                                        ),
                                        {
                                            search,
                                        },
                                    )
                                }
                                style={
                                    list.is_active
                                        ? styles.activeList
                                        : styles.inactiveList
                                }
                            >
                                <TableCell padding="dense">
                                    {moment(list.created_at).format('L')}
                                </TableCell>
                                <TableCell padding="dense">
                                    {list.name}
                                </TableCell>
                                <TableCell padding="dense">
                                    {list.description}
                                </TableCell>
                                {/*
                                 * What has actually gone out, which `status`
                                 * does not answer for a v2 list: it reads
                                 * APPROVED while rows are still held. The
                                 * explanation is a tooltip on the one state
                                 * that needs it rather than on every row.
                                 */}
                                <FacilityListsTooltipTableCell
                                    tooltipTitle={
                                        publicationStateExplanation(
                                            list.publication_state,
                                        ) || ''
                                    }
                                    tableCellText={
                                        publicationStateSummary(
                                            list.publication_state,
                                            list.status_counts?.ITEM_PENDING,
                                        ) || ''
                                    }
                                />
                                <TableCell padding="dense">
                                    {list.file_name}
                                </TableCell>
                                <FacilityListsTooltipTableCell
                                    tooltipTitle={
                                        facilitiesListTableTooltipTitles.total
                                    }
                                    tableCellText={list.item_count}
                                />
                                <FacilityListsTooltipTableCell
                                    tooltipTitle={
                                        facilitiesListTableTooltipTitles.matched
                                    }
                                    tableCellText={sum([
                                        list.status_counts.MATCHED,
                                        list.status_counts.CONFIRMED_MATCH,
                                    ])}
                                />
                                <FacilityListsTooltipTableCell
                                    tooltipTitle={
                                        facilitiesListTableTooltipTitles.error
                                    }
                                    tableCellText={sum([
                                        list.parsing_errors.length,
                                        list.status_counts.ERROR,
                                        list.status_counts.ERROR_PARSING,
                                        list.status_counts.ERROR_GEOCODING,
                                        list.status_counts.ERROR_MATCHING,
                                    ])}
                                />
                                <FacilityListsTooltipTableCell
                                    tooltipTitle={
                                        facilitiesListTableTooltipTitles.potentialMatch
                                    }
                                    tableCellText={
                                        list.status_counts.POTENTIAL_MATCH
                                    }
                                />
                                <TableCell padding="dense">
                                    {list.is_active ? 'Active' : 'Inactive'}
                                </TableCell>
                                <FeatureFlag flag={ENABLE_GUIDED_MODERATION}>
                                    <TableCell padding="dense">
                                        {/*
                                         * The row itself navigates to the list
                                         * detail page, so this link stops the
                                         * click reaching it.
                                         */}
                                        <Link
                                            to={makeGuidedModerationLink(
                                                list.id,
                                            )}
                                            onClick={event =>
                                                event.stopPropagation()
                                            }
                                        >
                                            Guided
                                        </Link>
                                    </TableCell>
                                </FeatureFlag>
                            </TableRow>
                        ))}
                        <ShowOnly when={when.contributorHasNoLists}>
                            <TableRow>
                                <TableCell
                                    colSpan={12}
                                    style={{ textAlign: 'center' }}
                                >
                                    This contributor has no lists.
                                </TableCell>
                            </TableRow>
                        </ShowOnly>
                    </TableBody>
                    <ShowOnly when={facilityListsCount}>
                        <TableFooter>
                            <TableRow>
                                <TablePagination
                                    count={facilityListsCount}
                                    rowsPerPage={rowsPerPage}
                                    rowsPerPageOptions={rowsPerPageOptions}
                                    onChangeRowsPerPage={onPageSizeChange}
                                    page={page - 1}
                                    onChangePage={onPageChange}
                                />
                            </TableRow>
                        </TableFooter>
                    </ShowOnly>
                </Table>
            </div>
        </Paper>
    );
}

DashboardLists.propTypes = {
    dashboardLists: shape({
        contributor: contributorOptionPropType,
        contributors: shape({
            data: contributorOptionsPropType.isRequired,
            fetching: bool.isRequired,
            error: string,
        }).isRequired,
        facilityListsCount: number,
        facilityLists: shape({
            data: arrayOf(facilityListPropType),
            fetching: bool.isRequired,
            error: string,
        }).isRequired,
    }).isRequired,
    history: shape({
        replace: func.isRequired,
    }).isRequired,
    fetchContributors: func.isRequired,
    setContributor: func.isRequired,
    fetchLists: func.isRequired,
};

function mapStateToProps({ dashboardLists }) {
    return { dashboardLists };
}

function mapDispatchToProps(dispatch) {
    return {
        fetchContributors: () => dispatch(fetchDashboardListContributors()),
        setContributor: c => dispatch(setDashboardListContributor(c)),
        fetchLists: (opts = {}) => dispatch(fetchDashboardFacilityLists(opts)),
    };
}

export default connect(mapStateToProps, mapDispatchToProps)(DashboardLists);
