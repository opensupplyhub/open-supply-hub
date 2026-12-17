/*
Profile completeness, shown to every visitor while the
show_profile_completeness switch is on. The indicator describes how
complete, recent and widely contributed-to a profile is. It does not check
whether the data is correct, so no copy here may call a profile verified,
trusted or accurate.
*/
export const PROFILE_COMPLETENESS_LABEL = 'Profile completeness';
export const PROFILE_COMPLETENESS_SECTION_ID = 'profile-completeness';
export const CALCULATION_HEADING = 'How is it calculated';
export const STRENGTHEN_SECTION_TITLE = 'How to strengthen this profile';

/*
Who takes each step, shown as a tag on its card. The facility (or whoever
claims it) can act on its own profile; the supply network (brands, civil
society, worker organizations) acts by contributing data.
*/
export const STEP_ACTORS = Object.freeze({
    FACILITY: 'facility',
    NETWORK: 'network',
});
export const STEP_ACTOR_LABELS = Object.freeze({
    [STEP_ACTORS.FACILITY]: 'Facility action',
    [STEP_ACTORS.NETWORK]: 'Network action',
});
export const BETA_LABEL = 'Beta';

/*
What each level means, keyed by level (1 = lowest). DRAFT copy: describes
how complete, recent and widely contributed-to a profile is, never whether
its data is correct.
*/
// Level names as the API sends them (LEVEL_NAMES in profile_completeness.py).
export const LEVEL_NAMES = Object.freeze({
    1: 'Essential',
    2: 'Enhanced',
    3: 'Extensive',
});

export const LEVELS_INFO_INTRO =
    'Profiles fall into one of three levels, based on their completeness score:';

// What each level means, without the level's name: the section shows it as
// "Extensive: a detailed…", the sidebar card beside the level's own chip.
export const LEVEL_DESCRIPTIONS = Object.freeze({
    1: 'the basics are on file, but many details are missing, out of date or come from a single source.',
    2: 'most core details are on file, with more than one source or recent updates behind them.',
    3: 'a detailed, current profile with contributions from several sources.',
});

/*
Info tooltips on components of the breakdown, keyed by the scorer's
component name. Field names match the labels on the profile page.
*/
export const COMPONENT_INFO = Object.freeze({
    recency_score:
        'Data recency looks at when each piece of information on this profile was last added or updated. Information from the last 6 months counts in full; older information counts for less, and nothing once it is 18 months old.',
    completeness_score:
        'Core fields are name, address, Location Type, Processing Type, Product Type, Industry / Sectors, Parent Company and Number of Workers.',
});

export const MAX_STRENGTHEN_STEPS = 3;

/*
When every component is above this, the profile is strong across the
board, so "How to strengthen this profile" is not shown at all.
*/
export const STRENGTHEN_HIDE_ABOVE = 0.8;

/*
PLACEHOLDER rules mapping scorer components to a suggested next step, in
priority order. `applies` receives the component values keyed by the
scorer's component names. The 0.5 thresholds are provisional.
*/
export const STRENGTHEN_STEPS = Object.freeze([
    Object.freeze({
        key: 'claim',
        applies: c => c.claimed_status === 0,
        actor: STEP_ACTORS.FACILITY,
        text: 'Claim this profile',
        detail:
            'Confirm you manage this location and add details only management can supply.',
    }),
    Object.freeze({
        key: 'fields',
        applies: c => c.completeness_score < 1,
        actor: STEP_ACTORS.FACILITY,
        text: 'Add core profile fields',
        detail: 'Some core profile fields are not on file yet.',
    }),
    Object.freeze({
        key: 'claimed-detail',
        applies: c => c.claimed_status === 1 && c.claimed_only_score < 0.5,
        actor: STEP_ACTORS.FACILITY,
        text: 'Add more detail to the claimed profile',
        detail:
            'Several of the fields only the claimant can supply are still empty.',
    }),
    Object.freeze({
        key: 'contributors',
        applies: c => c.contribution_count_score < 0.5,
        actor: STEP_ACTORS.NETWORK,
        text: 'Ask brands you work with to contribute',
        detail:
            'Another independent source strengthens what is here and shows others how brands work with you.',
    }),
    Object.freeze({
        key: 'contributor-mix',
        applies: c => c.contribution_mix_score < 0.5,
        actor: STEP_ACTORS.NETWORK,
        text:
            'Ask civil society or worker organizations to confirm relationships here',
        detail: 'Few types of contributor have added to this profile so far.',
    }),
    Object.freeze({
        key: 'recency',
        applies: c => c.recency_score < 0.5,
        actor: STEP_ACTORS.FACILITY,
        text: 'Keep information current',
        detail: 'It has been a while since anything on this profile changed.',
    }),
    Object.freeze({
        key: 'assessments',
        applies: c => c.assessments_audits_score === 0,
        actor: STEP_ACTORS.FACILITY,
        text: 'Link assessment or audit records, if any apply',
        detail:
            'No assessments or audits are currently linked to this location.',
    }),
    Object.freeze({
        key: 'certifications',
        applies: c => c.certifications_score === 0,
        actor: STEP_ACTORS.FACILITY,
        text: 'Add certification records, if any apply',
        detail: 'No certifications are currently linked to this location.',
    }),
]);
