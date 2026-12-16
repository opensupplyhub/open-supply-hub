import React from 'react';
import { act, cleanup, fireEvent } from '@testing-library/react';

import renderWithProviders from '../../util/testUtils/renderWithProviders';
import ClaimLiveCheck from '../../components/ClaimLiveCheck/ClaimLiveCheck';
import apiRequest from '../../util/apiRequest';
import {
    CHECK_TIMEOUT_MS,
    FACT_INTERVAL_MS,
    POLL_INTERVAL_MS,
    RESULT_HOLD_MS,
} from '../../components/ClaimLiveCheck/constants';

jest.mock('../../util/apiRequest', () => ({
    get: jest.fn(),
    post: jest.fn(),
}));

const CLAIM_ID = 77;
const CHECK_URL = `/api/facility-claims/${CLAIM_ID}/live-check/`;
const CHECKING = 'We are checking your claim. Stay for your result.';
const STAY =
    'It takes up to one minute. If something needs a fix, you can fix it here and get approved faster.';
const UNAVAILABLE = 'This is taking longer than usual.';
const NOT_PASSED = 'Your claim is submitted, but it did not pass the check.';
const EMAIL_FOLLOWS =
    'We will email you the result. If the check cannot finish, a person will review your claim.';
const NOT_PASSED_DOCUMENTS =
    'Your claim is submitted, but we could not verify it from the documents you shared.';
const SAME_DOCUMENTS =
    'We have already checked the documents on your claim. Uploading the same ones again will not change the result.';
const WAIT = 'Wait for a person to review';
const UPLOAD =
    'A document that shows the name and address of the production location. A scan or screenshot is fine.';
const COMPANY_ADDRESS =
    'A document that shows the name and address of the production location, such as a utility bill or registration document.';

const answer = (status, fixes = [], checksLeft = 2) => ({
    data: { status, fixes, checks_left: checksLeft },
});

const setReducedMotion = matches => {
    window.matchMedia = jest.fn(() => ({ matches }));
};

describe('ClaimLiveCheck component', () => {
    let history;
    let onNotStarted;
    let now;

    const renderCheck = (location = {}, props = {}) =>
        renderWithProviders(
            <ClaimLiveCheck
                claimID={CLAIM_ID}
                history={history}
                onNotStarted={onNotStarted}
                {...props}
            />,
            {
                preloadedState: {
                    contributeProductionLocation: {
                        singleProductionLocation: {
                            data: location,
                            fetching: false,
                            error: null,
                        },
                    },
                },
            },
        );

    // Let the pending request promises settle.
    const flush = () => act(() => Promise.resolve());

    // The legacy fake timers do not move the clock, and the waiting
    // screen measures the time passed with it, so move both together.
    const advance = async ms => {
        await act(async () => {
            now += ms;
            jest.advanceTimersByTime(ms);
        });
        await flush();
    };

    // Let the requests settle, then wait out the moment an answer is
    // held back while the bar fills.
    const settle = async () => {
        await flush();
        await advance(RESULT_HOLD_MS);
    };

    const bar = getByRole => getByRole('progressbar');
    const barValue = getByRole =>
        Number(bar(getByRole).getAttribute('aria-valuenow'));
    const stepStates = container =>
        Array.from(container.querySelectorAll('[data-step-state]')).map(
            step => step.getAttribute('data-step-state'),
        );

    beforeEach(() => {
        jest.useFakeTimers();
        jest.clearAllMocks();
        now = 1700000000000;
        jest.spyOn(Date, 'now').mockImplementation(() => now);
        history = { push: jest.fn() };
        onNotStarted = jest.fn();
        setReducedMotion(false);
        window.scrollTo = jest.fn();
        apiRequest.post.mockResolvedValue(answer('CHECKING'));
        apiRequest.get.mockResolvedValue(answer('CHECKING'));
    });

    afterEach(() => {
        // Unmount while the timers are still the fake ones, so the
        // component clears its own intervals rather than leaving them
        // to fire in the next test.
        cleanup();
        jest.clearAllTimers();
        jest.useRealTimers();
        Date.now.mockRestore();
    });

    test('starts the check once and asks the claimant to stay', async () => {
        const { getByText } = renderCheck();

        expect(getByText(CHECKING)).toBeInTheDocument();
        expect(getByText(STAY)).toBeInTheDocument();

        await settle();

        expect(apiRequest.post).toHaveBeenCalledTimes(1);
        expect(apiRequest.post).toHaveBeenCalledWith(CHECK_URL);
        expect(apiRequest.get).not.toHaveBeenCalled();
    });

    test('the steps tick off as time passes, the last one only at the result', async () => {
        const { container } = renderCheck();
        await flush();

        expect(
            Array.from(container.querySelectorAll('[data-step-state]')).map(
                step => step.textContent,
            ),
        ).toEqual([
            '\u2713Claim submitted (Done)',
            'Reading your documents (In progress)',
            'Checking the company name and address (Not started)',
            'Checking your link to the company (Not started)',
        ]);

        await advance(12000);
        expect(stepStates(container)).toEqual([
            'done',
            'done',
            'now',
            'waiting',
        ]);

        await advance(18000);
        expect(stepStates(container)).toEqual(['done', 'done', 'done', 'now']);

        await advance(25000);
        expect(stepStates(container)).toEqual(['done', 'done', 'done', 'now']);

        apiRequest.get.mockResolvedValue(answer('PASSED', [], 0));
        await advance(POLL_INTERVAL_MS);
    });

    test('the bar moves fast then slow and never fills before the result', async () => {
        const { getByRole } = renderCheck();
        await flush();

        expect(bar(getByRole)).toHaveAttribute(
            'aria-label',
            'Checking your claim',
        );
        expect(bar(getByRole)).toHaveAttribute('aria-valuemin', '0');
        expect(bar(getByRole)).toHaveAttribute('aria-valuemax', '100');
        expect(barValue(getByRole)).toBe(0);

        await advance(10000);
        const early = barValue(getByRole);
        await advance(10000);
        const middle = barValue(getByRole);
        expect(early).toBeGreaterThan(30);
        expect(middle - early).toBeLessThan(early);

        await advance(25000);
        expect(barValue(getByRole)).toBe(90);

        await advance(14000);
        expect(barValue(getByRole)).toBeLessThan(100);
        expect(barValue(getByRole)).toBeLessThanOrEqual(95);
    });

    test('the bar fills and every step ticks when the result arrives, then the result shows', async () => {
        const { container, getByRole, getByText, queryByText } = renderCheck();
        await flush();
        apiRequest.get.mockResolvedValue(answer('PASSED', [], 0));

        await act(async () => {
            now += POLL_INTERVAL_MS;
            jest.advanceTimersByTime(POLL_INTERVAL_MS);
        });
        await flush();

        expect(barValue(getByRole)).toBe(100);
        expect(stepStates(container)).toEqual(['done', 'done', 'done', 'done']);
        expect(queryByText('Your claim is approved.')).toBeNull();

        await advance(RESULT_HOLD_MS);

        expect(getByText('Your claim is approved.')).toBeInTheDocument();
        expect(queryByText(CHECKING)).toBeNull();
    });

    test('facts change every five seconds and start with the location', async () => {
        const { getByTestId } = renderCheck({
            name: 'Example Textiles',
            number_of_contributors: 4,
        });
        await flush();
        const fact = () => getByTestId('claim-live-check-fact');

        expect(fact()).toHaveAttribute('aria-live', 'off');
        expect(fact()).toHaveTextContent(
            'About this location4 organizations have shared data about Example Textiles on Open Supply Hub.',
        );

        await advance(FACT_INTERVAL_MS);
        expect(fact()).toHaveTextContent(
            'When your claim is approvedYour profile shows a Claimed badge. Buyers can see the details come from you.',
        );

        await advance(FACT_INTERVAL_MS);
        expect(fact()).toHaveTextContent(
            'When your claim is approvedYou can add your certifications, number of workers and product types.',
        );

        await advance(FACT_INTERVAL_MS);
        expect(fact()).toHaveTextContent('About this location');
    });

    test('one organization is written in the singular', async () => {
        const { getByTestId } = renderCheck({
            name: 'Example Textiles',
            contributors: [{ id: 1, name: 'Example Brand' }],
        });
        await flush();

        expect(getByTestId('claim-live-check-fact')).toHaveTextContent(
            '1 organization has shared data about Example Textiles on Open Supply Hub.',
        );
    });

    test('the location fact is left out when its data is missing', async () => {
        const { getByTestId } = renderCheck({ name: 'Example Textiles' });
        await flush();

        expect(getByTestId('claim-live-check-fact')).toHaveTextContent(
            'Your profile shows a Claimed badge.',
        );
    });

    test('nothing is announced over and over while waiting', async () => {
        const { container, getByTestId } = renderCheck();
        await flush();
        const panel = getByTestId('claim-live-check-checking');

        expect(getByTestId('claim-live-check-fact')).toHaveAttribute(
            'aria-live',
            'off',
        );
        expect(panel.querySelector('[aria-live="polite"]')).toBeNull();
        expect(panel.querySelector('[aria-live="assertive"]')).toBeNull();
        expect(container.querySelector('[role="status"]')).toBeNull();
    });

    test('every result has a real heading and is announced once', async () => {
        apiRequest.post.mockResolvedValue(
            answer('NOT_PASSED', ['upload_document']),
        );
        const { getByRole, container } = renderCheck();
        await settle();

        expect(
            getByRole('heading', { name: NOT_PASSED }),
        ).toBeInTheDocument();
        expect(container.querySelectorAll('[role="status"]')).toHaveLength(1);
    });

    test('a check that could not start hands back to the caller and promises nothing', async () => {
        apiRequest.post.mockResolvedValue(answer('UNAVAILABLE', [], 3));
        const { container } = renderCheck();
        await settle();

        expect(onNotStarted).toHaveBeenCalledTimes(1);
        expect(container).toBeEmptyDOMElement();
        await advance(POLL_INTERVAL_MS * 2);
        expect(apiRequest.get).not.toHaveBeenCalled();
    });

    test('a failed request to start hands back to the caller too', async () => {
        apiRequest.post.mockRejectedValue(new Error('network'));
        const { container } = renderCheck();
        await settle();

        expect(onNotStarted).toHaveBeenCalledTimes(1);
        expect(container).toBeEmptyDOMElement();
    });

    test('a check that started and then became unavailable stays on the page', async () => {
        apiRequest.get.mockResolvedValue(answer('UNAVAILABLE', [], 2));
        const { getByText, queryByRole } = renderCheck();
        await settle();
        await advance(POLL_INTERVAL_MS);

        expect(onNotStarted).not.toHaveBeenCalled();
        expect(getByText(UNAVAILABLE)).toBeInTheDocument();
        expect(getByText(EMAIL_FOLLOWS)).toBeInTheDocument();
        expect(queryByRole('progressbar')).toBeNull();
    });

    test('a check the pipeline ended without a result promises no email', async () => {
        apiRequest.get.mockResolvedValue({
            data: {
                status: 'UNAVAILABLE',
                fixes: [],
                checks_left: 3,
                no_result: true,
            },
        });
        const { getByRole, getByText, queryByText } = renderCheck();
        await flush();

        await advance(POLL_INTERVAL_MS);

        expect(
            getByRole('heading', {
                name: 'We could not check your claim right now.',
            }),
        ).toBeInTheDocument();
        expect(
            getByText(
                'Your claim is submitted. A person will review it, which can take up to 15 business days. You do not need to do anything.',
            ),
        ).toBeInTheDocument();
        expect(queryByText(EMAIL_FOLLOWS)).not.toBeInTheDocument();
        expect(queryByText(UNAVAILABLE)).not.toBeInTheDocument();
        expect(onNotStarted).not.toHaveBeenCalled();
        expect(getByRole('button', { name: 'To My Claims' })).toBeInTheDocument();
    });

    test('gives up after one minute, tells the API once and stops asking', async () => {
        const { getByText, queryByText } = renderCheck();
        await settle();
        apiRequest.post.mockResolvedValue(answer('UNAVAILABLE', [], 2));

        await advance(CHECK_TIMEOUT_MS - POLL_INTERVAL_MS);
        expect(getByText(STAY)).toBeInTheDocument();

        await advance(POLL_INTERVAL_MS);
        expect(queryByText(STAY)).toBeNull();
        const polls = apiRequest.get.mock.calls.length;
        await advance(POLL_INTERVAL_MS * 3);

        expect(apiRequest.get).toHaveBeenCalledTimes(polls);
        expect(apiRequest.post).toHaveBeenCalledTimes(2);
        expect(apiRequest.post).toHaveBeenLastCalledWith(CHECK_URL, {
            timed_out: true,
        });
        expect(onNotStarted).not.toHaveBeenCalled();
        expect(getByText(UNAVAILABLE)).toBeInTheDocument();
    });

    test('a device clock that is set back does not break the waiting screen', async () => {
        const { getByRole, getByTestId } = renderCheck();
        await flush();

        now -= 10 * 60 * 1000;
        await advance(1000);

        expect(barValue(getByRole)).toBeGreaterThanOrEqual(0);
        expect(getByTestId('claim-live-check-fact')).not.toBeEmptyDOMElement();
    });

    test('with reduced motion facts still change and the result is not held back', async () => {
        setReducedMotion(true);
        const { getByTestId, getByText } = renderCheck();
        await flush();

        await advance(FACT_INTERVAL_MS);
        expect(getByTestId('claim-live-check-fact')).toHaveTextContent(
            'You can add your certifications',
        );

        apiRequest.get.mockResolvedValue(answer('PASSED', [], 0));
        await act(async () => {
            now += POLL_INTERVAL_MS;
            jest.advanceTimersByTime(POLL_INTERVAL_MS);
        });
        await flush();

        expect(getByText('Your claim is approved.')).toBeInTheDocument();
    });

    test('polls while checking and stops at the answer', async () => {
        const { getByText, queryByText } = renderCheck();
        await settle();

        await advance(POLL_INTERVAL_MS);
        expect(apiRequest.get).toHaveBeenCalledTimes(1);
        expect(apiRequest.get).toHaveBeenCalledWith(CHECK_URL);
        expect(getByText(STAY)).toBeInTheDocument();

        apiRequest.get.mockResolvedValue(answer('PASSED', [], 0));
        await advance(POLL_INTERVAL_MS);
        await advance(RESULT_HOLD_MS);

        expect(getByText('Your claim is approved.')).toBeInTheDocument();
        expect(queryByText(STAY)).toBeNull();

        await advance(POLL_INTERVAL_MS * 4);
        expect(apiRequest.get).toHaveBeenCalledTimes(2);
    });

    test('an approved claim celebrates and offers the ways out', async () => {
        apiRequest.post.mockResolvedValue(answer('PASSED', [], 0));
        const { getByText, getByTestId } = renderCheck();
        await settle();

        expect(getByText('Your claim is approved.')).toBeInTheDocument();
        expect(getByTestId('claim-live-check-confetti')).toHaveAttribute(
            'aria-hidden',
            'true',
        );

        fireEvent.click(getByText('To My Claims'));
        expect(history.push).toHaveBeenCalledWith('/claimed');
    });

    test('a claim that did not pass lists the preset fixes and two choices', async () => {
        apiRequest.post.mockResolvedValue(
            answer('NOT_PASSED', ['upload_document', 'company_address_document']),
        );
        const { getByText, getAllByRole, queryByText } = renderCheck();
        await settle();

        expect(getByText(NOT_PASSED)).toBeInTheDocument();
        // The claim had no document, so nothing is called "different".
        // One document answers both fixes, so only the fuller line shows.
        expect(getByText('Upload a document:')).toBeInTheDocument();
        expect(queryByText(SAME_DOCUMENTS)).toBeNull();
        expect(
            getAllByRole('listitem').map(item => item.textContent),
        ).toEqual([COMPANY_ADDRESS]);
        expect(getByText('Choose one:')).toBeInTheDocument();
        expect(getByText('Update my claim')).toBeInTheDocument();
        expect(getByText(WAIT)).toBeInTheDocument();
        expect(queryByText(/Skip/)).toBeNull();
        expect(
            getByText(
                'Updating opens each field that needs a change. If you wait, a person will review your claim, which can take up to 15 business days.',
            ),
        ).toBeInTheDocument();
    });

    test('a claim that had documents is asked for different ones', async () => {
        apiRequest.post.mockResolvedValue(
            answer('NOT_PASSED', [
                'unreadable_document',
                'company_address_document',
            ]),
        );
        const { getByText, getAllByRole, queryByText } = renderCheck();
        await settle();

        expect(getByText(NOT_PASSED_DOCUMENTS)).toBeInTheDocument();
        expect(queryByText(NOT_PASSED)).toBeNull();
        expect(getByText('Upload different documents:')).toBeInTheDocument();
        expect(
            getAllByRole('listitem').map(item => item.textContent),
        ).toEqual([
            'A clearer scan or screenshot, or a different document.',
            COMPANY_ADDRESS,
        ]);
        expect(getByText(SAME_DOCUMENTS)).toBeInTheDocument();
    });

    test('one different document is asked for in the singular', async () => {
        apiRequest.post.mockResolvedValue(
            answer('NOT_PASSED', ['company_address_document']),
        );
        const { getByText } = renderCheck();
        await settle();

        expect(getByText('Upload a different document:')).toBeInTheDocument();
    });

    test('one fix is worded in the singular', async () => {
        apiRequest.post.mockResolvedValue(
            answer('NOT_PASSED', ['upload_document']),
        );
        const { getByText, queryByText } = renderCheck();
        await settle();

        expect(getByText('Upload a document:')).toBeInTheDocument();
        expect(getByText(UPLOAD)).toBeInTheDocument();
        expect(queryByText('Upload documents:')).toBeNull();
    });

    test('going back opens the edit page at the first fix', async () => {
        apiRequest.post.mockResolvedValue(
            answer('NOT_PASSED', ['upload_document', 'company_address_document']),
        );
        const { getByText } = renderCheck();
        await settle();

        fireEvent.click(getByText('Update my claim'));

        expect(history.push).toHaveBeenCalledWith(
            `/claimed/pending/${CLAIM_ID}?fix=upload_document&check=1`,
        );
    });

    test('with no checks left going back does not promise another check', async () => {
        apiRequest.post.mockResolvedValue(
            answer('NOT_PASSED', ['upload_document'], 0),
        );
        const { getByText, queryByText } = renderCheck();
        await settle();

        expect(
            getByText(
                'Updating opens each field that needs a change. We have received your claim, and a person will review it, which can take up to 15 business days.',
            ),
        ).toBeInTheDocument();
        expect(queryByText(/If you wait/)).toBeNull();

        fireEvent.click(getByText('Update my claim'));
        expect(history.push).toHaveBeenCalledWith(
            `/claimed/pending/${CLAIM_ID}?fix=upload_document`,
        );
    });

    test('"Wait for a person to review" confirms the claim waits for a person', async () => {
        apiRequest.post.mockResolvedValue(
            answer('NOT_PASSED', ['upload_document']),
        );
        const { getByText, queryByText } = renderCheck();
        await settle();

        fireEvent.click(getByText(WAIT));

        expect(
            getByText('Your claim is waiting for a person to review it.'),
        ).toBeInTheDocument();
        expect(queryByText('Upload a document:')).toBeNull();
        fireEvent.click(getByText('Search OS Hub'));
        expect(history.push).toHaveBeenCalledWith('/map');
    });

    test('an unknown fix is never shown', async () => {
        apiRequest.post.mockResolvedValue(
            answer('NOT_PASSED', ['upload_document', 'Raw model text']),
        );
        const { getAllByRole, queryByText } = renderCheck();
        await settle();

        expect(getAllByRole('listitem')).toHaveLength(1);
        expect(queryByText(/Raw model text/)).toBeNull();
    });

    test('a poll that fails on the network or the server is skipped and the page keeps asking', async () => {
        apiRequest.get
            .mockRejectedValueOnce(new Error('network'))
            .mockRejectedValueOnce({ response: { status: 502 } })
            .mockResolvedValue(answer('PASSED'));
        const { getByText, queryByText } = renderCheck();
        await settle();

        await advance(POLL_INTERVAL_MS * 2);
        expect(getByText(STAY)).toBeInTheDocument();
        expect(queryByText(UNAVAILABLE)).toBeNull();

        await advance(POLL_INTERVAL_MS);
        await settle();

        expect(apiRequest.get).toHaveBeenCalledTimes(3);
        expect(getByText('Your claim is approved.')).toBeInTheDocument();
    });

    test('polls that keep failing still end at the minute', async () => {
        apiRequest.get.mockRejectedValue(new Error('network'));
        apiRequest.post.mockResolvedValueOnce(answer('CHECKING'));
        apiRequest.post.mockResolvedValue(answer('UNAVAILABLE', [], 2));
        const { getByText } = renderCheck();
        await settle();

        await advance(CHECK_TIMEOUT_MS);
        const polls = apiRequest.get.mock.calls.length;
        await advance(POLL_INTERVAL_MS * 3);

        expect(apiRequest.get).toHaveBeenCalledTimes(polls);
        expect(apiRequest.post).toHaveBeenLastCalledWith(CHECK_URL, {
            timed_out: true,
        });
        expect(getByText(UNAVAILABLE)).toBeInTheDocument();
    });

    test('a poll the API refuses ends the wait at once', async () => {
        apiRequest.get.mockRejectedValue({ response: { status: 404 } });
        const { getByText } = renderCheck();
        await settle();

        await advance(POLL_INTERVAL_MS);
        const polls = apiRequest.get.mock.calls.length;
        await advance(POLL_INTERVAL_MS * 3);

        expect(apiRequest.get).toHaveBeenCalledTimes(polls);
        expect(getByText(UNAVAILABLE)).toBeInTheDocument();
    });

    test('stops asking and forgets the check when it is left', async () => {
        const { unmount, reduxStore } = renderCheck();
        await settle();
        await advance(POLL_INTERVAL_MS);
        const polls = apiRequest.get.mock.calls.length;

        unmount();
        await advance(POLL_INTERVAL_MS * 5);

        expect(apiRequest.get).toHaveBeenCalledTimes(polls);
        expect(reduxStore.getState().claimLiveCheck.claimID).toBeNull();
    });
});
