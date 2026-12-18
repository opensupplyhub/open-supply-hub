import {
    APPROVE_SECTION,
    FINISHED_APPROVED,
    FINISHED_REJECTED,
    OPEN,
    RELEASING,
    REMOVE_SECTION,
    UNFINISHED_SECTION,
    countsSentence,
    pageMode,
    sectionCopy,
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
        expect(countsSentence(2, 8, false, false)).toBe(
            '2 to remove, 8 to approve.',
        );
    });

    it('counts what happened once it is approved', () => {
        expect(countsSentence(0, 8, true, true)).toBe(
            '0 removed, 8 loaded onto Open Supply Hub.',
        );
    });

    it('says plainly that a rejected list loaded nothing', () => {
        const sentence = countsSentence(2, 8, true, false);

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
        expect(countsSentence(2, 8, true, false)).not.toMatch(/\b10\b/);
    });
});
