# Evidence indexes

One file per run, named for that run's branch (`YYYY-MM-DD-index.md`, plus
the same `-2`, `-3` suffix if a day holds more than one run), written by
`mine_reviews.py --index` and committed by the pull request that proposes
rules from it. Naming them per run rather than per month is what stops a
second run overwriting the evidence behind a proposal still under review.

Each is a row per finding: the pull request it came from, the label stage 1
gave it, its quality rating, the file, the opening of the comment, and a link
to the comment itself. The header carries the exact command that produced it,
the window it covered, and an evidence digest that must match the
`findings_digest` of the pack the proposals were clustered from.

The evidence pack these are made from is a few hundred kilobytes of JSON and
stays outside the repository. This is the part a reviewer needs in order to
check a proposed rule against what was actually said, rather than taking the
proposal's word for it.

Old indexes can be deleted once the rules they justify have settled. They are
an audit trail for a review, not a dataset.
