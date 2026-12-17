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

## The ledger

`ledger.jsonl` is append-only. It records every rule proposed, accepted or
turned down, so a rule the team declined is never proposed a second time. Its
newest `until` value is the watermark the next run starts from, which is what
stops runs overlapping or leaving a gap.

## Requirements

The stage 2 step needs an `ANTHROPIC_API_KEY` repository secret. Without it,
stage 1 still runs and uploads the evidence pack as a build artifact.
