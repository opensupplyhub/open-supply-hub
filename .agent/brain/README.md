# The dev brain

The "dev brain" is everything that steers an agent working in this repository:
the root `AGENTS.md`, any nested `AGENTS.md`, the skills under `.agent/skills/`
and the hooks under `.claude/hooks/`.

It goes stale. PR #1520, "Bring the June agents up to date and mark ship and
copy-ship out of date", was that staleness being repaired by hand. Meanwhile
reviewers keep writing the same corrections into pull requests, and nothing
carries them back into the brain, so the next agent earns the same comment.

This directory is the loop that closes that gap.

## How it runs

`.github/workflows/mine-reviews.yml` runs on the 1st of each month, and on
demand through **Actions, `[Brain] Mine reviewer comments`, Run workflow**.

### Stage 1, deterministic

`mine_reviews.py` pulls inline review comments, rebuilds the threads, and
labels each finding `accepted`, `rejected` or `unresolved`. No model is
involved, so the result is reproducible and testable.

```bash
python3 .agent/brain/mine_reviews.py --since 2026-11-01 --out pack.json
python3 -m unittest discover -s .agent/brain -p 'test_*.py'
```

A finding counts as accepted when the code near the comment changed afterwards,
or when someone replied saying they fixed it. An explicit decline in the thread
beats a nearby edit, because code around a declined finding moves for all sorts
of unrelated reasons.

### Stage 2, judgment

`.agent/skills/mine-reviews/SKILL.md` clusters the accepted findings, keeps only
those appearing in three or more pull requests, routes each to the right place,
and writes the proposed edits plus a pull request body.

## The rules that keep this safe

- **Proposals only.** The workflow opens a draft pull request with no reviewers.
  Nothing reaches the brain without a person approving it.
- **Three strikes.** A rule needs three distinct pull requests behind it. One
  reviewer's one-off preference is not a team standard, and a brain that
  absorbs every nit grows until nobody reads it.
- **Route before writing.** Root `AGENTS.md` loads on every run, so it is the
  scarcest space in the system. Prefer a hook, then the owning skill, then a
  nested `AGENTS.md`. A hook fires every time; a sentence fires when the model
  happens to recall it.
- **Evict as well as add.** Every run also proposes deletions for rules whose
  code no longer exists.

## Why monthly, and over a rolling window

Each run mines a rolling 90 days rather than only what is new since the last
run. The three-pull-request bar is then recomputed from scratch every time, so
no count has to survive between runs, re-running the job cannot change the
answer, and a missed run costs nothing.

Monthly is deliberate. A rule needs the same mistake in three distinct pull
requests, and the repository produces roughly 12 accepted findings a week
spread across many different categories. Running weekly would not make a rule
land sooner, because the bar is set by how fast a pattern recurs rather than by
how often the job looks. It would multiply the API and model cost by four and
train everyone to skim past the job's pull requests. If a shorter loop is what
is wanted, the lever is `oshub-code-review` on each pull request, which catches
these at review time rather than a month later.

Running more often is safe, though: the job opens nothing when it has nothing
to propose.

A narrow window also reads the evidence wrong. Over 2026-12-10 to 2026-12-17,
8 findings came back accepted; over the five days of 2026-12-01 to 2026-12-05,
25 did. The difference is not that the second week went better, it is that its
pull requests had since merged, while the recent window was still full of open
ones whose fixes had not landed yet. Judging a window before the work in it has
finished understates what the team acted on, which is the other reason to look
back 90 days rather than 7.

Read `accepted` as "not declined, and the code it pointed at moved afterwards"
rather than as proof of cause. That is why the quality score, the
three-pull-request bar and a person reading the pull request all sit downstream
of it.

## What it costs

Three of the four inputs are free. GitHub Actions minutes are free for public
repositories on standard runners, the GitHub API calls sit well inside the
authenticated rate limit (about 300 calls for a 90-day window), and stage 1
runs no model at all. The only real cost is the stage 2 model call.

Sizing it from measured packs: a finding serializes to roughly 1.5KB to 2.6KB,
so the 150-finding cap puts the evidence pack near 300KB, call it 85,000
tokens, and the skill plus the brain files it reads bring the working context
to something like 105,000. Across the 15 to 25 turns a clustering and drafting
run takes, with prompt caching doing the work it does by default, that lands
around **two to five dollars a month**. Without caching the same run would be
closer to eleven, which is the reason the cap exists at all.

Backfilling the full history is 11 quarterly chunks, so **thirty to sixty
dollars once**.

If that needs to come down, `--max-findings` is the lever, and it is honest
about it: the run prints how many it dropped and records the number in the
pack, so a smaller cap never reads as full coverage. Findings are sorted best
first, so a lower cap drops the weakest.

## Backfilling

The repository has review comments back to February 2024, around 8,400 of them.
Running the window wide on the first pass gives the three-pull-request bar real
material to work with instead of waiting a quarter to accumulate it.

Do it in chunks rather than one sweep, so each pass is small enough to read:

```bash
python3 .agent/brain/mine_reviews.py \
  --since 2026-07-01 --until 2026-09-30 --out q3.json
```

Two things to expect. Pull requests whose branches were deleted or force-pushed
leave the comment anchored to a commit that no longer exists, and those
findings come back `unresolved` rather than guessed at; in a sample of the
oldest pull requests in the repository, 13 of 15 still compared cleanly. And
the further back a chunk goes, the more its findings describe code that has
since been rewritten, so weight recent quarters more heavily and lean on the
deletion step.

## The ledger

`ledger.jsonl` is append-only. It records every rule proposed, accepted or
turned down, so a rule the team declined is never proposed a second time. Its
newest `until` value is the watermark the next run starts from, which is what
stops runs overlapping or leaving a gap.

## Requirements

Stage 2 calls Claude through **Bedrock**, so its spend lands on the AWS bill
beside the SLC submission quality check, under the same invocation alarm and
cost budget, rather than through a separate vendor account. No long-lived API
key is involved.

`claude-code-action` accepts only OIDC for Bedrock, not the static
`AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` the deploy workflows carry, so
the workflow mints a short-lived OIDC token and assumes a dedicated role.

Three things have to exist before the first run, none of which this branch
applies on its own:

1. **The OIDC provider and role.** `deployment/terraform/github_oidc.tf`
   defines both, gated on `manage_github_oidc_provider`. The provider is
   account-wide, so set that true in exactly one environment per AWS account,
   the same ownership pattern as `manage_bedrock_cost_budget`. Trust is pinned
   to this repository's default branch rather than a repository-wide wildcard.
2. **The `AWS_BEDROCK_ROLE_TO_ASSUME` secret**, holding the ARN of the role
   that Terraform creates.
3. **Budget headroom.** The account-level Bedrock budget defaults to $25 a
   month and today covers the submission quality check alone. This job adds
   roughly $2 to $5, so raise the limit or the 80% alert will start firing on
   the combined total.

The model is pinned to the `eu.anthropic.claude-opus-5` inference profile in
eu-west-1, granted in `github_oidc.tf` and named in the workflow. **Keep those
two in sync**: an ungranted model is denied, and the same mismatch already
fails invisibly for the submission quality check.

One thing to confirm on the first real run rather than assume: Bedrock supports
explicit `cache_control` breakpoints but not automatic prompt caching, and the
cost estimate above assumes caching engages. If it does not, a run costs closer
to $12 than $3, which is most of the budget. Check
`cache_read_input_tokens` on the first run before trusting the monthly figure.
