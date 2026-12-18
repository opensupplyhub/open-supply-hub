import {
    APPROVE_SECTION,
    FINISHED_APPROVED,
    FINISHED_REJECTED,
    OPEN,
    RELEASING,
    REMOVE_SECTION,
    UNFINISHED_SECTION,
    countsSentence,
    isDecided,
    pageMode,
    sectionCopy,
    tagHelp,
    wasApproved,
} from '../../components/Dashboard/DashboardGuidedModeration';

/*
 * A decided list was drawn with the undecided copy: a banner saying the
 * list had been approved and its contributor emailed, above two sections
 * headed "Rows to remove" and "Rows to approve" explaining what would
 * happen when the moderator decided. These pin the tense.
 */
describe('which state the page is in', () => {
    it('is open while nothing has been decided', () => {
        expect(pageMode(false, false, false)).toBe(OPEN);
    });

    it('is releasing while a decided list still holds rows', () => {
        expect(pageMode(false, false, true)).toBe(RELEASING);
    });

    it('tells an approved finish from a rejected one', () => {
        expect(pageMode(true, true, false)).toBe(FINISHED_APPROVED);
        expect(pageMode(true, false, false)).toBe(FINISHED_REJECTED);
    });
});

describe('the section headings', () => {
    it('asks for a decision only while one is still to be made', () => {
        expect(sectionCopy(REMOVE_SECTION, OPEN).title).toBe('Rows to remove');
        expect(sectionCopy(APPROVE_SECTION, OPEN).title).toBe(
            'Rows to approve',
        );
    });

    it('reports what happened once the list is closed', () => {
        expect(sectionCopy(REMOVE_SECTION, FINISHED_APPROVED).title).toBe(
            'Rows removed',
        );
        expect(sectionCopy(APPROVE_SECTION, FINISHED_APPROVED).title).toBe(
            'Rows loaded onto Open Supply Hub',
        );
    });

    it('never asks for an approval on a closed list', () => {
        [FINISHED_APPROVED, FINISHED_REJECTED].forEach(mode => {
            [UNFINISHED_SECTION, REMOVE_SECTION, APPROVE_SECTION].forEach(
                section => {
                    const { title, description } = sectionCopy(section, mode);
                    expect(title).not.toMatch(/to remove|to approve/i);
                    expect(description).not.toMatch(
                        /when you approve|moves it down|moves it up/i,
                    );
                },
            );
        });
    });

    it('does not claim a rejected list loaded anything', () => {
        [UNFINISHED_SECTION, REMOVE_SECTION, APPROVE_SECTION].forEach(
            section => {
                const { description } = sectionCopy(
                    section,
                    FINISHED_REJECTED,
                );
                expect(description).not.toMatch(/were loaded onto/i);
            },
        );
    });

    it('has copy for every section in every state', () => {
        [OPEN, RELEASING, FINISHED_APPROVED, FINISHED_REJECTED].forEach(
            mode => {
                [
                    UNFINISHED_SECTION,
                    REMOVE_SECTION,
                    APPROVE_SECTION,
                ].forEach(section => {
                    const { title, description } = sectionCopy(section, mode);
                    expect(title.length).toBeGreaterThan(0);
                    expect(description.length).toBeGreaterThan(0);
                });
            },
        );
    });
});

describe('the summary line', () => {
    it('counts work to do while the list is open', () => {
        expect(countsSentence(2, 8, OPEN, false)).toBe(
            '2 to remove, 8 to approve.',
        );
    });

    it('counts what happened once it is approved', () => {
        expect(countsSentence(0, 8, FINISHED_APPROVED, true)).toBe(
            '0 removed, 8 loaded onto Open Supply Hub.',
        );
    });

    it('says plainly that a rejected list loaded nothing', () => {
        const sentence = countsSentence(2, 8, FINISHED_REJECTED, false);

        expect(sentence).toMatch(/rejected/);
        expect(sentence).toMatch(/no rows were loaded/);
        expect(sentence).not.toMatch(/to approve/);
    });

    it('quotes no row count of its own on a rejected list', () => {
        /*
         * The two sections exclude the rows whose checks did not finish,
         * so any total built from them contradicts the "N rows from X"
         * that opens the same line.
         */
        expect(countsSentence(2, 8, FINISHED_REJECTED, false)).not.toMatch(/\b10\b/);
    });
});

/*
 * The regression that sent me back here: the server started writing
 * IN_PROGRESS where it used to write APPROVED, for a list automatic
 * approval had decided while holding some of its rows. The page knew only
 * APPROVED and REJECTED, so it read that list as undecided and drew it
 * with the Approve and Reject buttons and two sections headed "Rows to
 * remove" and "Rows to approve" - on a list that had already published
 * most of itself and emailed its contributor.
 */
describe('a list the automation decided while holding rows', () => {
    const listWith = status => ({ status });

    it('counts as decided, so the buttons stay away', () => {
        expect(isDecided(null, listWith('IN_PROGRESS'))).toBe(true);
        expect(isDecided(null, listWith('APPROVED'))).toBe(true);
        expect(isDecided(null, listWith('REJECTED'))).toBe(true);
        expect(isDecided(null, listWith('PENDING'))).toBe(false);
    });

    it('counts as approved, not rejected', () => {
        expect(wasApproved(null, listWith('IN_PROGRESS'))).toBe(true);
        expect(wasApproved(null, listWith('REJECTED'))).toBe(false);
    });

    it('reads the status from a decision this page just took', () => {
        const decision = { list: { status: 'IN_PROGRESS' } };

        expect(wasApproved(decision, listWith('PENDING'))).toBe(true);
    });
});

/*
 * The third tense. A releasing list was given the undecided wording: a
 * summary reading "4 to remove, 0 to approve" and help telling a moderator
 * that clearing an error "moves it down to the rows to approve" - on a
 * page whose sections are headed "Rows with a critical error" and "Rows
 * with no critical error", where clearing the last error does not move a
 * row down a list, it puts it on Open Supply Hub.
 */
describe('the wording on a list that is still releasing', () => {
    it('counts why rows are held, not what to decide', () => {
        const sentence = countsSentence(4, 0, RELEASING, false);

        expect(sentence).toContain('held by a critical error');
        expect(sentence).not.toContain('to remove');
        expect(sentence).not.toContain('to approve');
    });

    it('does not send a moderator to a section that is not there', () => {
        const help = tagHelp(RELEASING, false);

        expect(help).toContain('Open Supply Hub');
        expect(help).not.toContain('rows to approve');
        expect(help).not.toContain('row to remove');
    });

    it('still gives each of the other states its own help', () => {
        expect(tagHelp(OPEN, false)).toContain('rows to approve');
        expect(tagHelp(FINISHED_APPROVED, true)).toContain('closed');
        expect(tagHelp(FINISHED_REJECTED, false)).toContain('closed');
    });
});
