# Evidence indexes

One file per run, named `YYYY-MM-index.md`, written by
`mine_reviews.py --index` and committed by the pull request that proposes
rules from it.

Each is a row per finding: the pull request it came from, the label stage 1
gave it, its quality rating, the file, the opening of the comment, and a link
to the comment itself. The header carries the exact command that produced it
and the window it covered.

The evidence pack these are made from is a few hundred kilobytes of JSON and
stays outside the repository. This is the part a reviewer needs in order to
check a proposed rule against what was actually said, rather than taking the
proposal's word for it.

Old indexes can be deleted once the rules they justify have settled. They are
an audit trail for a review, not a dataset.
