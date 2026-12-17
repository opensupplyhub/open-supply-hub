import React from 'react';
import { render, screen, fireEvent } from '@testing-library/react';

import { PublishedRowsSection } from '../../components/Dashboard/PublishedRowsSection';

const classes = {
    section: 'section',
    header: 'header',
    title: 'title',
    prose: 'prose',
    capped: 'capped',
    table: 'table',
};

const COLUMNS = ['country', 'name', 'address'];

const row = (id, name) => ({
    id,
    row_index: id - 1,
    name,
    address: '1 Test Street',
    country_code: 'BD',
    status: 'MATCHED',
    columns: { country: 'BD', name, address: '1 Test Street' },
});

const published = (total, shown, rows) => ({ total, shown, rows });

const show = props =>
    render(
        <PublishedRowsSection
            classes={classes}
            columns={COLUMNS}
            {...props}
        />,
    );

describe('<PublishedRowsSection />', () => {
    it('renders nothing for a list that has published nothing', () => {
        const { container } = show({ published: null });

        expect(container).toBeEmptyDOMElement();
    });

    it('renders nothing when the count is zero', () => {
        /*
         * A list still being moderated sends no section at all, but a
         * releasing list whose every row is held sends one with a total of
         * zero - an empty box headed "Already on Open Supply Hub (0)"
         * would say the opposite of what is true.
         */
        const { container } = show({ published: published(0, 0, []) });

        expect(container).toBeEmptyDOMElement();
    });

    it('names the true total in the heading', () => {
        show({ published: published(1936, 50, [row(1, 'Acme')]) });

        expect(
            screen.getByText(/Already on Open Supply Hub \(1936\)/),
        ).toBeInTheDocument();
    });

    it('is collapsed until it is asked for', () => {
        show({ published: published(1, 1, [row(1, 'Acme')]) });

        expect(screen.queryByText('Acme')).not.toBeInTheDocument();
    });

    it('shows the rows once opened', () => {
        show({ published: published(1, 1, [row(1, 'Acme')]) });

        fireEvent.click(screen.getByText('Show'));

        expect(screen.getByText('Acme')).toBeInTheDocument();
    });

    it('says when the sample is short of the whole', () => {
        show({ published: published(1936, 50, [row(1, 'Acme')]) });

        fireEvent.click(screen.getByText('Show'));

        expect(
            screen.getByText('Showing the first 50 of 1936.'),
        ).toBeInTheDocument();
    });

    it('does not say so when every row is shown', () => {
        show({ published: published(1, 1, [row(1, 'Acme')]) });

        fireEvent.click(screen.getByText('Show'));

        expect(screen.queryByText(/Showing the first/)).toBeNull();
    });

    it('offers no way to change a published row', () => {
        /*
         * The server refuses changes to these rows, so a control that
         * looked live would promise something it cannot do.
         */
        show({ published: published(1, 1, [row(1, 'Acme')]) });

        fireEvent.click(screen.getByText('Show'));

        expect(screen.queryByText('Edit')).toBeNull();
        expect(screen.queryByRole('checkbox')).toBeNull();
    });

    it('numbers rows as the uploaded file does', () => {
        /*
         * row_index is 0-based over data rows; the contributor's file has
         * a header, so their row 1 is our index -1 + 2.
         */
        show({ published: published(1, 1, [row(3, 'Acme')]) });

        fireEvent.click(screen.getByText('Show'));

        expect(screen.getByText('4')).toBeInTheDocument();
    });
});
