'''
Profile completeness: how complete, recent and widely contributed-to a
production location's profile is.

The score says nothing about whether the data is correct, so nothing here
(or in what is built on it) may describe it as verified, trusted or
accurate.
'''

# Waffle switch: on, every visitor sees profile completeness; off, the
# endpoint answers 404 and the page shows nothing.
PROFILE_COMPLETENESS_SWITCH = 'show_profile_completeness'

# The eight components the scorer averages into the score, in display
# order, keyed by the scorer's own output column names.
COMPONENTS = (
    ('claimed_status', 'Claimed status'),
    ('recency_score', 'Data recency'),
    ('contribution_count_score', 'Contributor count'),
    ('contribution_mix_score', 'Contributor variety'),
    ('completeness_score', 'Core fields'),
    ('claimed_only_score', 'Claim details'),
    ('assessments_audits_score', 'Assessments & audits'),
    ('certifications_score', 'Certifications'),
)
COMPONENT_KEYS = tuple(key for key, _ in COMPONENTS)

# PLACEHOLDER cutoffs carried over from the design mockup. They are not
# calibrated: the real ones are to be set from the score's distribution
# over the whole population. Lower bound of level 2, then of level 3.
LEVEL_CUTOFFS = (0.45, 0.70)
MAX_LEVEL = len(LEVEL_CUTOFFS) + 1
# What each level is called on the page, lowest first.
LEVEL_NAMES = ('Essential', 'Enhanced', 'Extensive')


def level_for_score(score):
    '''The 1-based level (number of filled bars) a 0-1 score falls in.'''
    if score is None:
        return None
    return 1 + sum(1 for cutoff in LEVEL_CUTOFFS if score >= cutoff)


def level_name(level):
    return LEVEL_NAMES[level - 1] if level else None
