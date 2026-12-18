import React from 'react';
import { render, screen, fireEvent } from '@testing-library/react';

import {
    PublishedRowsSection,
    PUBLISHED_HELP,
    PUBLISHED_HELP_READ_ONLY,
} from '../../components/Dashboard/PublishedRowsSection';

const classes = {
    section: 'section',
    header: 'header',
    title: 'title',
    prose: 'prose',
    capped: 'capped',
    table: 'table',
    headerTarget: 'headerTarget',
    toggle: 'toggle',
    rowRemoveButton: 'rowRemoveButton',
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
         * zero - an empty box headed "Auto-approved and on Open Supply Hub (0)"
         * would say the opposite of what is true.
         */
        const { container } = show({ published: published(0, 0, []) });

        expect(container).toBeEmptyDOMElement();
    });

    it('names the true total in the heading', () => {
        show({ published: published(1936, 50, [row(1, 'Acme')]) });

        expect(
            screen.getByText(/Auto-approved and on Open Supply Hub \(1936\)/),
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

/*
 * The header is the target, not only the word at its right-hand end.
 */
describe('opening the section', () => {
    const open = () =>
        published(2, 2, [row(1, 'Acme'), row(2, 'Beta')]);

    it('opens when the sentence under the heading is clicked', () => {
        show({ published: open() });

        expect(screen.queryByText('Acme')).not.toBeInTheDocument();

        fireEvent.click(screen.getByText(PUBLISHED_HELP_READ_ONLY));

        expect(screen.getByText('Acme')).toBeInTheDocument();
    });

    it('opens when the heading itself is clicked', () => {
        show({ published: open() });

        fireEvent.click(
            screen.getByText(/^Auto-approved and on Open Supply Hub \(/),
        );

        expect(screen.getByText('Acme')).toBeInTheDocument();
    });

    it('closes again on a second click', () => {
        show({ published: open() });
        const target = screen.getByText(PUBLISHED_HELP_READ_ONLY);

        fireEvent.click(target);
        fireEvent.click(target);

        expect(screen.queryByText('Acme')).not.toBeInTheDocument();
    });

    it('opens from the keyboard, and says whether it is open', () => {
        show({ published: open() });
        const target = screen.getByRole('button', { expanded: false });

        fireEvent.keyDown(target, { key: 'Enter' });

        expect(screen.getByText('Acme')).toBeInTheDocument();
        expect(screen.getByRole('button', { expanded: true })).toBeTruthy();
    });

    it('says how the rows got onto the site, not only that they are there', () => {
        show({ published: open(), onRemoveRow: () => {} });

        expect(screen.getByText(PUBLISHED_HELP)).toBeInTheDocument();
        expect(PUBLISHED_HELP).toMatch(/automatically/);
    });
});

describe('removing a published row', () => {
    const two = () => published(2, 2, [row(1, 'Acme'), row(2, 'Beta')]);

    it('offers a Remove on each row when the page allows it', () => {
        show({ published: two(), onRemoveRow: () => {} });
        fireEvent.click(screen.getByText(PUBLISHED_HELP));

        expect(
            screen.getAllByRole('button', { name: /^Remove row/ }),
        ).toHaveLength(2);
    });

    it('offers none when the page does not', () => {
        show({ published: two() });
        fireEvent.click(screen.getByText(PUBLISHED_HELP_READ_ONLY));

        expect(
            screen.queryByRole('button', { name: /^Remove row/ }),
        ).not.toBeInTheDocument();
    });

    it('asks before removing, and hands back the row it was given', () => {
        const onRemoveRow = jest.fn();
        show({ published: two(), onRemoveRow });
        fireEvent.click(screen.getByText(PUBLISHED_HELP));

        fireEvent.click(
            screen.getByRole('button', {
                name: 'Remove row 3 from Open Supply Hub',
            }),
        );
        expect(onRemoveRow).not.toHaveBeenCalled();

        fireEvent.click(
            screen.getByRole('button', { name: 'Remove 1 row' }),
        );

        expect(onRemoveRow).toHaveBeenCalledTimes(1);
        expect(onRemoveRow.mock.calls[0][0].id).toBe(2);
    });

    it('does nothing when the question is cancelled', () => {
        const onRemoveRow = jest.fn();
        show({ published: two(), onRemoveRow });
        fireEvent.click(screen.getByText(PUBLISHED_HELP));

        fireEvent.click(
            screen.getByRole('button', {
                name: 'Remove row 3 from Open Supply Hub',
            }),
        );
        fireEvent.click(screen.getByRole('button', { name: 'Cancel' }));

        expect(onRemoveRow).not.toHaveBeenCalled();
    });

    it('does not offer removal while one is in flight', () => {
        show({ published: two(), onRemoveRow: () => {}, busy: true });
        fireEvent.click(screen.getByText(PUBLISHED_HELP));

        screen
            .getAllByRole('button', { name: /^Remove row/ })
            .forEach(button => expect(button).toBeDisabled());
    });
});
