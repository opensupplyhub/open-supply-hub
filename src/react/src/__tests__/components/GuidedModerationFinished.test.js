import {
    APPROVE_SECTION,
    FINISHED_APPROVED,
    FINISHED_REJECTED,
    OPEN,
    RELEASING,
    showSection,
    REMOVE_SECTION,
    UNFINISHED_SECTION,
    summaryFigures,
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

describe('the summary figures', () => {
    const figures = args =>
        summaryFigures({
            counts: { total: 10, waiting: 0 },
            published: null,
            toRemove: 2,
            toApprove: 8,
            unfinished: 0,
            ...args,
        });

    const labelled = (args, label) =>
        figures(args).find(figure => figure.label === label);

    it('counts work still to do while the list is open', () => {
        expect(labelled({ mode: OPEN }, 'To remove').value).toBe(2);
        expect(labelled({ mode: OPEN }, 'To approve').value).toBe(8);
    });

    it('counts what happened once the list is approved', () => {
        const done = { mode: FINISHED_APPROVED };

        expect(
            labelled(done, 'Loaded onto Open Supply Hub').value,
        ).toBe(8);
        expect(labelled(done, 'Removed').value).toBe(2);
    });

    it('says plainly that a rejected list loaded nothing', () => {
        const rejected = { mode: FINISHED_REJECTED };

        expect(labelled(rejected, 'Not loaded').value).toBe(10);
        expect(
            figures(rejected).some(figure =>
                /loaded onto/i.test(figure.label),
            ),
        ).toBe(false);
    });

    it('counts the whole list that went out, not the rows on screen', () => {
        /*
         * A releasing page holds only the waiting rows, so counting what
         * is rendered would report a fraction of the list as though it
         * were all of it.
         */
        const releasing = {
            mode: RELEASING,
            counts: { total: 13, waiting: 4 },
            published: { total: 9, shown: 9, rows: [] },
            toRemove: 4,
            toApprove: 0,
        };

        expect(labelled(releasing, 'On Open Supply Hub').value).toBe(9);
        expect(
            labelled(releasing, 'Waiting for the contributor').value,
        ).toBe(4);
    });

    it('reports nothing out rather than crashing before the rows land', () => {
        const releasing = { mode: RELEASING, published: null };

        expect(labelled(releasing, 'On Open Supply Hub').value).toBe(0);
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
    it('labels its figures by what is held, not what to decide', () => {
        const labels = summaryFigures({
            mode: RELEASING,
            counts: { total: 13, waiting: 4 },
            published: { total: 9, shown: 9, rows: [] },
            toRemove: 4,
            toApprove: 0,
            unfinished: 0,
        }).map(figure => figure.label);

        expect(labels).toContain('Waiting for the contributor');
        expect(labels).not.toContain('To remove');
        expect(labels).not.toContain('To approve');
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

/*
 * Three paragraphs used to stack up between the figures and the first
 * row, two of them carrying the same sentence about clearing the last
 * critical error. The figures say what went out and what is held, so the
 * prose only has to say what they cannot.
 */
describe('how much the page says before the rows', () => {
    it('draws an empty section while a moderator is deciding', () => {
        // "Rows to approve (0)" is a fact about the decision in front of
        // them: nothing would be loaded.
        expect(showSection(OPEN, [])).toBe(true);
    });

    it('leaves out a reason that holds nothing', () => {
        expect(showSection(RELEASING, [])).toBe(false);
    });

    it('still draws a reason that holds something', () => {
        expect(showSection(RELEASING, [{ id: 1 }])).toBe(true);
    });

    it('keeps an empty section on a closed list', () => {
        // The record of what happened, where a zero is part of the record.
        expect(showSection(FINISHED_APPROVED, [])).toBe(true);
        expect(showSection(FINISHED_REJECTED, [])).toBe(true);
    });
});
