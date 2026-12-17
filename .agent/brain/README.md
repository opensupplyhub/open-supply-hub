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

A person runs it, roughly monthly, from Claude Code:

```
/mine-reviews
```

There is deliberately no scheduled job yet. A GitHub Action would need its own
AWS credentials, which means an OIDC provider and an IAM role in production,
and none of that is worth standing up for a loop that has not yet proved it
produces rules worth having. Run it by hand for a few months first. If it earns
its place, moving it to a schedule is a small change, and nothing about the two
stages has to change to make that move.

To put it on a cadence without any of that infrastructure, schedule it as a
recurring Claude Code task instead, which runs under your own account.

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

- **Proposals only.** It opens a draft pull request with no reviewers. Nothing
  reaches the brain without a person approving it.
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
how often you look. It would just produce a stream of pull requests proposing
nothing, which trains everyone to skim past them. If a shorter loop is what is
wanted, the lever is `oshub-code-review` on each pull request, which catches
these at review time rather than a month later.

Running it more often is harmless, though, which matters when a person rather
than a schedule decides: the window is a rolling one, the bar is recomputed
from scratch, and a run with nothing to propose opens nothing. So running it
twice in a week, or forgetting it for two months, both do the right thing.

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

Run from Claude Code, it draws on the operator's own plan rather than billing
per token, so there is no invoice attached to this directory and no budget to
raise. Stage 1 is free whatever happens: it runs no model, and its GitHub API
calls sit well inside the authenticated rate limit, about 300 for a 90-day
window.

The size is still worth knowing, because it is what a run costs in context and
in patience. Measured from real packs, a finding serializes to roughly 1.5KB to
2.6KB, so the 150-finding cap puts the pack near 300KB, call it 85,000 tokens,
and the skill plus the brain files bring the working context to something like
105,000 across 15 to 25 turns. For reference, metered at Bedrock's Opus 5 rates
that would be a few dollars a run and roughly thirty for a full backfill, which
is the scale to expect if this ever does move to a scheduled job.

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
turned down, and that is its only job: so a rule the team declined is never
proposed a second time.

It deliberately does **not** record where the last run stopped. An earlier
version did, and the window then started from that mark instead of 90 days
back, so every run after the first saw only the days since the previous one.
That silently defeated the three-pull-request bar, because a pattern recurring
over two months could never be counted inside a one-month window. The window
is always rolling and never remembers.

## Requirements

Python 3 and an authenticated `gh`. That is the whole list. There is no
service, no secret, and no cloud credential, because nothing here runs
unattended.

The one consequence worth stating plainly: whoever runs it owns it. A pull
request from this loop arrives under their name, and if they stop running it
the loop stops with no signal that it has. That is the trade being made while
the idea is still unproven, and it is the thing to revisit if the proposals
turn out to be worth having.

## If it later earns a schedule

Everything needed to automate it already works unchanged: stage 1 is a plain
script, and stage 2 is a skill file. What a scheduled run would add is
credentials of its own, and that is the part deliberately deferred. For the
record, so the next person does not have to rediscover it:

- A GitHub Action would call Claude through **Bedrock**, putting the spend on
  the AWS bill beside the SLC submission quality check rather than on a
  separate vendor account.
- `claude-code-action` accepts only OIDC there, not the static
  `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` the deploy workflows carry, so
  it needs a GitHub OIDC provider and an IAM role in the account. Neither
  exists today.
- The model would be the `eu.anthropic.claude-opus-5` inference profile over
  the `anthropic.claude-opus-5` foundation model, both confirmed active in
  eu-west-1. The IAM grant has to name the same model the workflow does: an
  ungranted model is denied, and that mismatch already fails invisibly for the
  submission quality check.
- Bedrock supports explicit `cache_control` breakpoints but not automatic
  prompt caching. The in-house precedent is ListBot's warm-up call before its
  fan-out, which makes every later call a cache read.
