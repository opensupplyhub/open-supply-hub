import React from 'react';
import { fireEvent, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';

import renderWithProviders from '../../util/testUtils/renderWithProviders';
import DashboardGuidedModeration from '../../components/Dashboard/DashboardGuidedModeration';
import GuidedModerationEmailDialog from '../../components/Dashboard/GuidedModerationEmailDialog';
import apiRequest from '../../util/apiRequest';
import reducer from '../../reducers/GuidedModerationReducer';
import {
    completeFetchGuidedModerationEmail,
    completeDecideGuidedModeration,
    editGuidedModerationEmail,
    closeGuidedModerationEmail,
    startFetchGuidedModerationEmail,
    failDecideGuidedModeration,
} from '../../actions/guidedModeration';
import {
    makeGuidedModerationEmailURL,
    makeGuidedModerationApproveURL,
    makeGuidedModerationRejectURL,
} from '../../util/util';

jest.mock('../../util/apiRequest');

const row = (id, tags = []) => ({
    id,
    row_index: id,
    columns: { country: 'BD', name: `Facility ${id}`, address: 'PO Box 1' },
    automated_check_incomplete: false,
    tags,
});

const criticalTag = {
    id: 1,
    code: 'address_po_box',
    label: 'PO Box address',
    is_critical: true,
    field: 'address',
    note: '',
    source: 'AUTOMATED',
};

const listPayload = {
    list: { id: 7, name: 'Test List', status: 'PENDING', contributor: 'Acme' },
    columns: ['country', 'name', 'address'],
    counts: { total: 2, to_remove: 1, to_approve: 1, incomplete_checks: 0 },
    to_remove: [row(1, [criticalTag])],
    to_approve: [row(2)],
    catalog: [{ code: 'address_po_box', label: 'PO Box address' }],
};

const draft = {
    subject: 'About your list',
    body: 'One row has a PO box address.',
    decision: 'approve',
    rows_not_approved: 1,
    groups: [],
    codes_without_wording: [],
    revision: 'rev-from-the-draft',
};

const decided = {
    list: { id: 7, name: 'Test List', status: 'APPROVED' },
    removed_item_ids: [1],
    feedback_email: {
        id: 3,
        decision: 'APPROVED',
        recipient: 'contrib@example.com',
        will_send: true,
        was_edited: false,
        rows_not_approved: 1,
    },
};

describe('guided moderation decision URLs', () => {
    it('ask for the draft of the decision about to be made', () => {
        expect(makeGuidedModerationEmailURL(7, 'approve')).toBe(
            '/api/facility-lists/7/guided-moderation/feedback-email/?decision=approve',
        );
        expect(makeGuidedModerationEmailURL(7, 'reject')).toBe(
            '/api/facility-lists/7/guided-moderation/feedback-email/?decision=reject',
        );
        expect(makeGuidedModerationApproveURL(7)).toBe(
            '/api/facility-lists/7/guided-moderation/approve/',
        );
        expect(makeGuidedModerationRejectURL(7)).toBe(
            '/api/facility-lists/7/guided-moderation/reject/',
        );
    });
});

describe('GuidedModerationReducer, email review', () => {
    const open = reducer(
        reducer(undefined, startFetchGuidedModerationEmail('approve')),
        completeFetchGuidedModerationEmail(draft),
    );

    it('opens the review on the decision that asked for it', () => {
        expect(open.email.open).toBe(true);
        expect(open.email.decision).toBe('approve');
        expect(open.email.subject).toBe('About your list');
        expect(open.email.fetching).toBe(false);
    });

    it('keeps the generated wording beside the editable copy', () => {
        const edited = reducer(
            open,
            editGuidedModerationEmail({ field: 'body', value: 'Rewritten.' }),
        );

        expect(edited.email.body).toBe('Rewritten.');
        expect(edited.email.generated.body).toBe(
            'One row has a PO box address.',
        );
    });

    it('records the decision and closes the review', () => {
        const after = reducer(open, completeDecideGuidedModeration(decided));

        expect(after.email.open).toBe(false);
        expect(after.decision).toEqual(decided);
        expect(after.list.status).toBe('APPROVED');
    });

    it('leaves the sections as the moderator decided on them', () => {
        // Re-reading them now would show the list after removal, as though
        // the page had decided something other than what it displayed.
        const withRows = reducer(
            { ...open, toRemove: [row(1)], toApprove: [row(2)] },
            completeDecideGuidedModeration(decided),
        );

        expect(withRows.toRemove).toHaveLength(1);
        expect(withRows.toApprove).toHaveLength(1);
    });

    it('keeps the review open when the decision fails', () => {
        const failed = reducer(open, failDecideGuidedModeration(['Nope.']));

        expect(failed.email.open).toBe(true);
        expect(failed.deciding).toBe(false);
        expect(failed.decideError).toEqual(['Nope.']);
        expect(failed.decision).toBeNull();
    });

    it('throws the draft away when the review is cancelled', () => {
        const closed = reducer(open, closeGuidedModerationEmail());

        expect(closed.email.open).toBe(false);
        expect(closed.email.subject).toBe('');
        expect(closed.decision).toBeNull();
    });

    it('ignores a draft that is no longer the one being waited for', () => {
        // A moderator who asks for the approval draft, cancels, then asks
        // for the rejection draft has two in flight. The slower one must
        // not land: the draft carries the decision the confirm sends.
        const waiting = reducer(
            open,
            startFetchGuidedModerationEmail({
                decision: 'reject',
                requestID: 99,
            }),
        );

        const stale = reducer(
            waiting,
            completeFetchGuidedModerationEmail({
                ...draft,
                decision: 'approve',
                requestID: 1,
            }),
        );

        expect(stale.email.decision).toBe('reject');
        expect(stale.email.fetching).toBe(true);
    });

    it('keeps the contributor on the list after a decision', () => {
        // The decision returns id, name and status; the fetch also returned
        // the contributor, and replacing would lose it from the summary.
        const withList = {
            ...open,
            list: { id: 7, name: 'Test List', contributor: 'Acme' },
        };

        const after = reducer(
            withList,
            completeDecideGuidedModeration(decided),
        );

        expect(after.list.contributor).toBe('Acme');
        expect(after.list.status).toBe('APPROVED');
    });
});

describe('GuidedModerationEmailDialog', () => {
    const email = {
        open: true,
        decision: 'approve',
        fetching: false,
        error: null,
        subject: 'About your list',
        body: 'One row has a PO box address.',
        generated: {
            subject: 'About your list',
            body: 'One row has a PO box address.',
        },
        rowsNotApproved: 1,
        codesWithoutWording: [],
        revision: 'rev-from-the-draft',
    };

    const renderDialog = ({ email: emailProps, ...props } = {}) =>
        renderWithProviders(
            <GuidedModerationEmailDialog
                deciding={false}
                decideError={null}
                onEdit={jest.fn()}
                onClose={jest.fn()}
                onConfirm={jest.fn()}
                {...props}
                email={{ ...email, ...(emailProps || {}) }}
            />,
        );

    it('says what approving will do before it is done', () => {
        renderDialog();

        expect(screen.getByText(/1 row\(s\) will be removed/)).toBeVisible();
        expect(screen.getByText('Approve and send')).toBeVisible();
    });

    it('says so when approving removes nothing', () => {
        renderDialog({ email: { rowsNotApproved: 0 } });

        expect(screen.getByText(/No rows are being removed/)).toBeVisible();
    });

    it('never claims rows were published when rejecting', () => {
        renderDialog({ email: { decision: 'reject' } });

        expect(screen.getByText(/No rows from this list/)).toBeVisible();
        expect(screen.getByText('Reject and send')).toBeVisible();
    });

    it('warns about errors the email cannot describe', () => {
        // A critical error with no contributor wording is left out of the
        // email, and this is the moderator's only chance to notice.
        renderDialog({ email: { codesWithoutWording: ['odd_code'] } });

        expect(screen.getByText(/odd_code/)).toBeVisible();
    });

    it('sends the moderator wording, not the generated draft', () => {
        const onConfirm = jest.fn();
        renderDialog({
            email: { body: 'My own words.' },
            onConfirm,
        });

        fireEvent.click(screen.getByText('Approve and send'));

        expect(onConfirm).toHaveBeenCalledWith(
            'approve',
            'About your list',
            'My own words.',
            'rev-from-the-draft',
        );
    });

    it('will not send an empty email', () => {
        renderDialog({ email: { body: '   ' } });

        expect(
            screen.getByText('Approve and send').closest('button'),
        ).toBeDisabled();
    });

    it('says when the moderator has changed the wording', () => {
        renderDialog({ email: { subject: 'Changed' } });

        expect(screen.getByText(/Edited from the generated/)).toBeVisible();
    });
});

describe('DashboardGuidedModeration decision', () => {
    const renderPage = () =>
        renderWithProviders(
            <MemoryRouter>
                <DashboardGuidedModeration match={{ params: { listID: '7' } }} />
            </MemoryRouter>,
        );

    beforeEach(() => {
        jest.clearAllMocks();
        apiRequest.get.mockImplementation(url =>
            Promise.resolve({
                data: url.includes('feedback-email') ? draft : listPayload,
            }),
        );
        apiRequest.post.mockResolvedValue({ data: decided });
    });

    it('reads the email before anything happens to the list', async () => {
        renderPage();
        await screen.findByText('Test List');

        fireEvent.click(screen.getAllByText('Approve list')[0]);

        await screen.findByText('Approve and send');
        expect(apiRequest.get).toHaveBeenCalledWith(
            '/api/facility-lists/7/guided-moderation/feedback-email/?decision=approve',
        );
        // Opening the review decides nothing.
        expect(apiRequest.post).not.toHaveBeenCalled();
    });

    it('asks for the rejection email when rejecting', async () => {
        renderPage();
        await screen.findByText('Test List');

        fireEvent.click(screen.getAllByText('Reject list')[0]);

        await waitFor(() =>
            expect(apiRequest.get).toHaveBeenCalledWith(
                '/api/facility-lists/7/guided-moderation/feedback-email/?decision=reject',
            ),
        );
    });

    it('carries out the decision only when the moderator confirms', async () => {
        renderPage();
        await screen.findByText('Test List');
        fireEvent.click(screen.getAllByText('Approve list')[0]);
        await screen.findByText('Approve and send');

        fireEvent.change(screen.getByLabelText('Email message'), {
            target: { value: 'Checked and edited.' },
        });
        fireEvent.click(screen.getByText('Approve and send'));

        await waitFor(() =>
            expect(apiRequest.post).toHaveBeenCalledWith(
                '/api/facility-lists/7/guided-moderation/approve/',
                {
                    subject: 'About your list',
                    body: 'Checked and edited.',
                    // Carried from the draft, so the server can refuse a
                    // decision whose wording describes a list that has
                    // since moved.
                    revision: 'rev-from-the-draft',
                },
            ),
        );
    });

    it('reports what the decision did and stops offering it again', async () => {
        renderPage();
        await screen.findByText('Test List');
        fireEvent.click(screen.getAllByText('Approve list')[0]);
        await screen.findByText('Approve and send');
        fireEvent.click(screen.getByText('Approve and send'));

        await screen.findByText(/Approved\./);

        expect(screen.getByText(/1 row\(s\) were removed/)).toBeVisible();
        expect(screen.getByText(/contrib@example.com/)).toBeVisible();
        expect(screen.queryAllByText('Approve list')).toHaveLength(0);
        expect(screen.queryAllByText('Reject list')).toHaveLength(0);
    });

    it('stops offering a decision on a list already decided elsewhere', async () => {
        // Returning to an approved list used to offer the buttons again, so
        // a moderator wrote and edited an email for a decision the server
        // was always going to refuse.
        apiRequest.get.mockResolvedValue({
            data: {
                ...listPayload,
                list: { ...listPayload.list, status: 'APPROVED' },
            },
        });
        renderPage();
        await screen.findByText('Test List');

        expect(screen.getByText(/already been approved/)).toBeVisible();
        expect(screen.queryAllByText('Approve list')).toHaveLength(0);

        // Nor a tag change, which the server would refuse on a closed list.
        fireEvent.click(screen.getByLabelText(/^Row 3\b/));
        expect(screen.queryByText('Add an error')).not.toBeInTheDocument();
    });

    it('does not claim an email went out when there was no address', async () => {
        apiRequest.post.mockResolvedValue({
            data: {
                ...decided,
                feedback_email: {
                    ...decided.feedback_email,
                    recipient: '',
                    will_send: false,
                },
            },
        });
        renderPage();
        await screen.findByText('Test List');
        fireEvent.click(screen.getAllByText('Approve list')[0]);
        await screen.findByText('Approve and send');
        fireEvent.click(screen.getByText('Approve and send'));

        await screen.findByText(/no email was sent/);
    });
});

/*
 * The decision used to sit only above the rows. On a list long enough to
 * need the scrolling box, a moderator who had read the rows had nothing
 * to act on in sight - which read as there being no way to remove a row
 * at all.
 */
describe('the decision at the end of the rows', () => {
    const renderPage = () =>
        renderWithProviders(
            <MemoryRouter>
                <DashboardGuidedModeration match={{ params: { listID: '7' } }} />
            </MemoryRouter>,
        );

    beforeEach(() => {
        jest.clearAllMocks();
        apiRequest.get.mockImplementation(url =>
            Promise.resolve({
                data: url.includes('feedback-email') ? draft : listPayload,
            }),
        );
    });

    it('offers the decision twice while the list is undecided', async () => {
        renderPage();
        await screen.findByText('Test List');

        expect(screen.getAllByText('Approve list')).toHaveLength(2);
        expect(screen.getAllByText('Reject list')).toHaveLength(2);
    });

    it('decides the list from the copy at the end too', async () => {
        renderPage();
        await screen.findByText('Test List');

        fireEvent.click(screen.getAllByText('Approve list')[1]);

        await screen.findByText('Approve and send');
        expect(apiRequest.get).toHaveBeenCalledWith(
            '/api/facility-lists/7/guided-moderation/feedback-email/?decision=approve',
        );
    });

    it('offers the decision at the end of the combined view too', async () => {
        /*
         * The combined view is the longest scroll on the page, so it is
         * the one place the footer most has to be.
         */
        renderPage();
        await screen.findByText('Test List');

        fireEvent.click(screen.getByLabelText('Show as one list'));

        expect(screen.getAllByText('Approve list')).toHaveLength(2);
    });

    it('takes both copies away once the list is decided', async () => {
        /*
         * Not only the one at the top: a pair left behind at the end
         * would be a way to decide a list that is already decided.
         */
        apiRequest.get.mockResolvedValue({
            data: {
                ...listPayload,
                list: { ...listPayload.list, status: 'APPROVED' },
            },
        });
        renderPage();
        await screen.findByText('Test List');

        expect(screen.queryAllByText('Approve list')).toHaveLength(0);
    });
});
