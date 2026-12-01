import {
    focusFixField,
    makeFixLink,
    parseFixParams,
} from '../../components/ClaimLiveCheck/utils';
import claimLiveCheckReducer, {
    readAnswer,
} from '../../reducers/ClaimLiveCheckReducer';
import {
    completeClaimLiveCheck,
    failClaimLiveCheck,
    resetClaimLiveCheck,
    startClaimLiveCheck,
} from '../../actions/claimLiveCheck';

describe('makeFixLink', () => {
    test('carries the fix and the request to check again', () => {
        expect(makeFixLink(12, 'upload_document', true)).toBe(
            '/claimed/pending/12?fix=upload_document&check=1',
        );
    });

    test('leaves out the check when none is left', () => {
        expect(makeFixLink(12, 'upload_document', false)).toBe(
            '/claimed/pending/12?fix=upload_document',
        );
    });
});

describe('parseFixParams', () => {
    test('reads a known fix and the check flag', () => {
        expect(parseFixParams('?fix=company_name_document&check=1')).toEqual({
            fix: 'company_name_document',
            checkAgain: true,
        });
    });

    test('ignores anything it does not know', () => {
        expect(
            parseFixParams('?fix=%3Cscript%3E&check=yes&other=1'),
        ).toEqual({ fix: null, checkAgain: false });
        expect(parseFixParams('?fix=toString')).toEqual({
            fix: null,
            checkAgain: false,
        });
    });

    test('copes with no query string', () => {
        expect(parseFixParams('')).toEqual({ fix: null, checkAgain: false });
        expect(parseFixParams(undefined)).toEqual({
            fix: null,
            checkAgain: false,
        });
    });
});

describe('focusFixField', () => {
    const render = html => {
        const root = document.createElement('div');
        root.innerHTML = html;
        document.body.appendChild(root);
        root.querySelectorAll('*').forEach(element => {
            // JSDOM does not implement scrollIntoView.
            // eslint-disable-next-line no-param-reassign
            element.scrollIntoView = jest.fn();
        });
        return root;
    };

    afterEach(() => {
        document.body.innerHTML = '';
    });

    test('goes to the upload box when it is on the page', () => {
        const root = render(
            '<select id="locationAddressVerificationMethod"></select>' +
                '<label for="company-address-verification-documents">Upload</label>',
        );
        const label = root.querySelector('label');

        expect(focusFixField('company_address_document', root)).toBe(true);

        expect(label.scrollIntoView).toHaveBeenCalledWith({ block: 'center' });
        expect(document.activeElement).toBe(label);
    });

    test('falls back to the proof question when there is no upload box', () => {
        const root = render(
            '<select id="locationAddressVerificationMethod"></select>',
        );

        expect(focusFixField('upload_document', root)).toBe(true);

        expect(document.activeElement).toBe(root.querySelector('select'));
    });

    test('goes to the employment proof for the name and company fix', () => {
        const root = render(
            '<select id="claimantEmploymentVerificationMethod"></select>' +
                '<select id="locationAddressVerificationMethod"></select>',
        );

        focusFixField('name_and_company_document', root);

        expect(document.activeElement.id).toBe(
            'claimantEmploymentVerificationMethod',
        );
    });

    test('does nothing for a missing field', () => {
        const root = render('<input id="something-else" />');

        expect(focusFixField('upload_document', root)).toBe(false);
    });
});

describe('claimLiveCheck reducer', () => {
    const started = claimLiveCheckReducer(
        undefined,
        startClaimLiveCheck({ claimID: 5 }),
    );

    test('keeps the answer for the claim being checked', () => {
        const state = claimLiveCheckReducer(
            started,
            completeClaimLiveCheck({
                claimID: 5,
                data: {
                    status: 'NOT_PASSED',
                    fixes: ['upload_document'],
                    checks_left: 1,
                    ai_decision_reason: 'not for claimants',
                },
            }),
        );

        expect(state).toEqual({
            claimID: 5,
            status: 'NOT_PASSED',
            fixes: ['upload_document'],
            checksLeft: 1,
            noResult: false,
        });
    });

    test('a late "still checking" answer does not undo a settled one', () => {
        const answer = status =>
            completeClaimLiveCheck({
                claimID: 5,
                data: { status, fixes: [], checks_left: 2 },
            });
        const checking = claimLiveCheckReducer(started, answer('CHECKING'));

        ['PASSED', 'UNAVAILABLE'].forEach(status => {
            const settled = claimLiveCheckReducer(checking, answer(status));

            expect(claimLiveCheckReducer(settled, answer('CHECKING'))).toBe(
                settled,
            );
        });
        // The first answer of a check, and the ones while it runs, are
        // still taken.
        expect(checking.status).toBe('CHECKING');
        expect(
            claimLiveCheckReducer(checking, answer('CHECKING')).status,
        ).toBe('CHECKING');
    });

    test('drops an answer or a failure for another claim', () => {
        const stale = { claimID: 4, data: { status: 'PASSED', fixes: [] } };

        expect(
            claimLiveCheckReducer(started, completeClaimLiveCheck(stale)),
        ).toBe(started);
        expect(
            claimLiveCheckReducer(started, failClaimLiveCheck({ claimID: 4 })),
        ).toBe(started);
    });

    test('drops an answer that arrives after a reset', () => {
        const reset = claimLiveCheckReducer(started, resetClaimLiveCheck());

        expect(
            claimLiveCheckReducer(
                reset,
                completeClaimLiveCheck({
                    claimID: 5,
                    data: { status: 'PASSED', fixes: [] },
                }),
            ),
        ).toBe(reset);
    });

    test('not passed with nothing to show reads as not available', () => {
        const data = { status: 'NOT_PASSED', fixes: ['made_up'] };
        expect(readAnswer(data).status).toBe('UNAVAILABLE');
    });

    test('no result is read only from an unavailable answer that says so', () => {
        expect(
            readAnswer({ status: 'UNAVAILABLE', no_result: true }).noResult,
        ).toBe(true);
        expect(readAnswer({ status: 'UNAVAILABLE' }).noResult).toBe(false);
        expect(
            readAnswer({ status: 'UNAVAILABLE', no_result: 'true' }).noResult,
        ).toBe(false);
        expect(
            readAnswer({ status: 'CHECKING', no_result: true }).noResult,
        ).toBe(false);
        expect(
            readAnswer({
                status: 'NOT_PASSED',
                fixes: ['made_up'],
                no_result: true,
            }).noResult,
        ).toBe(false);
    });

    test('a new check forgets an earlier no result', () => {
        const ended = claimLiveCheckReducer(
            started,
            completeClaimLiveCheck({
                claimID: 5,
                data: { status: 'UNAVAILABLE', no_result: true },
            }),
        );
        expect(ended.noResult).toBe(true);

        const again = claimLiveCheckReducer(
            ended,
            startClaimLiveCheck({ claimID: 5 }),
        );

        expect(again.noResult).toBe(false);
    });

    test('an unknown status reads as not available', () => {
        expect(readAnswer({ status: 'NEW' }).status).toBe('UNAVAILABLE');
    });

    test('a failure reads as not available', () => {
        const state = claimLiveCheckReducer(
            started,
            failClaimLiveCheck({ claimID: 5 }),
        );

        expect(state.status).toBe('UNAVAILABLE');
        expect(state.fixes).toEqual([]);
    });
});
