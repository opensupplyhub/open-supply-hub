---
name: mine-reviews
description: Turn historical reviewer comments into proposed updates to the dev brain (AGENTS.md, skills, hooks) and open a draft pull request with the evidence. Use when asked to mine review comments, learn from past reviews, or update AGENTS.md from reviewer feedback. Run roughly monthly; it builds its own evidence pack and proposes only rules that recur across three or more pull requests.
---

# Mining reviewer comments into the dev brain

Reviewers repeat themselves. When the same correction lands in three different
pull requests, that is a team standard nobody has written down yet, and the next
agent will earn the same comment again. This skill turns those repeats into
proposed changes to the dev brain, with the evidence attached.

It runs in two stages. Stage 1 is `.agent/brain/mine_reviews.py`, which is
deterministic, uses no model, and produces an evidence pack. This skill is
stage 2: the judgment. You run both, in that order, in one session.

## What this skill must never do

- **Never write to the brain directly.** The output is always a draft pull
  request. A job that edits `AGENTS.md` unattended fills it with confident
  nonsense that then steers every future run.
- **Never propose a rule the ledger already records as turned down.** Check
  `.agent/brain/ledger.jsonl` first. Re-litigating a settled decision wastes a
  reviewer’s attention and is the fastest way to get this abandoned.
- **Never request reviewers.** Open the pull request as a draft with an empty
  reviewer list.
- **Never invent a finding.** Every proposed rule cites the comment URLs it came
  from. If a rule cannot be traced to specific comments, drop it.
- **Never rebuild the evidence pack mid-session.** Build it once, then cluster
  from that one snapshot; see Inputs.

## Inputs

Build the evidence pack once, as your first step, unless the person invoking
you has already given you one:

```bash
python3 .agent/brain/mine_reviews.py --out /tmp/pack-$(date +%Y-%m-%d).json
```

**Expect it to take about five minutes** over the default rolling 90 days,
most of it spent comparing each comment's anchor commit against its pull
request head. It is not stuck; let it finish. It prints a one-line summary and
warns if it dropped findings below the cap. Pass `--since` only when the person
asked for a specific window, and tell them the wait is normal.

**Then do not run it again.** One pack per session. Everything you propose has
to trace back to the same snapshot, so that the comment URLs you cite, the
counts you report, and the pack a reviewer can open all agree. Re-running it
mid-session quietly swaps the evidence under your own conclusions.

Keep the pack. Reference its path in the pull request body so a reviewer can
regenerate or inspect exactly what the proposals came from.

Each finding carries `label` (`accepted`, `rejected`, `unresolved`), the
`evidence` behind that label, the comment `body`, the thread `replies`, the
`path`, the `pr` number and the `url`.

It also carries a quality rating: `quality` is `strong`, `useful` or `weak`,
`quality_score` is the number behind it, and `quality_signals` lists what
earned it, such as "came with a patch" or "author marked it low severity".
Findings arrive sorted best first. The rating is computed in stage 1 by rules
you can read, so argue with it when it is wrong rather than treating it as
given. It ranks findings and never drops them, because a nit repeated in five
pull requests is still a real standard.

## Step 1: cluster the accepted findings

Work only from findings labelled `accepted`. Group them by the underlying
mistake, not by file or by wording. Two comments belong together when the same
sentence would have prevented both.

Discard clusters that are specific to one feature. "The claim campaign code
should be URL encoded" is a bug that was fixed. "Values interpolated into a
query string need encoding" is a rule.

## Step 2: apply the three-strikes gate

A cluster is only promoted when it covers **three or more distinct pull
requests** *and* contains at least one finding rated `strong` or `useful`.
Prefer clusters that more than one reviewer raised.

Both halves of that gate matter. Three pull requests is what separates a team
standard from one reviewer's preference. The quality half stops the count being
gamed by repetition: three identical generic scanner warnings, each rated
`weak` and none of them explaining a failure anyone could hit, are three copies
of one unexamined alert, not evidence of anything. Volume is not agreement.

Write the rule from the strongest finding in the cluster, because that is the
one that explains why the rule exists, and cite the rest as recurrence.

Clusters that fall short are recorded in the ledger as `watching`, with their
current count, so a later run can promote them.

## Step 3: route each rule to the right destination

Where a rule lands matters more than how it is worded. `AGENTS.md` sits in
context on every single run, so it is the scarcest space in the system. Work
down this list and stop at the first destination that fits:

| Destination | Use when | Example |
|---|---|---|
| A hook under `.claude/hooks/` | The rule is mechanically checkable | line length, `usedforsecurity=False`, `json.dumps(..., allow_nan=False)` |
| The skill that owns the phase | The rule only applies during one activity | release-note placement belongs in `release-notes`, not in `AGENTS.md` |
| A nested `AGENTS.md` | The rule only applies to one tree | `src/django/AGENTS.md`, `src/react/AGENTS.md`, `deployment/terraform/AGENTS.md` |
| Root `AGENTS.md` | Global, recurring, and not checkable | the two-paths heuristic below |

Prefer a hook every time one is possible. A hook fires on every run; a sentence
in a markdown file fires when the model happens to recall it. There is a worked
example at `.claude/hooks/check-platform-dependencies.py`.

## Step 4: write the rules

Each rule is one or two sentences, in the imperative, naming the failure it
prevents. A rule nobody can act on is noise.

Bad: "Be careful with caches."

Good: "A cache that is bounded in the request path is usually unbounded in a
management command, because the command holds one serializer across the whole
batch loop. Check both call sites before adding one."

Carry the date and the source pull requests in a trailing comment so a later
pass can judge whether the rule still earns its place.

## Step 5: propose deletions too

Growth without eviction ends with a brain too long to read. In each run, check
whether any existing rule:

- refers to code, a file or a command that no longer exists;
- duplicates a rule added later;
- has not matched a review comment in two quarters and is not a safety rule.

Propose those for deletion in the same pull request, with the reasoning. PR
#1520 did this by hand for the June agents; the point of the loop is that nobody
has to notice next time.

## Step 6: open the draft pull request

Branch name: `chore/mine-reviews-YYYY-MM`.

The body states, in this order:

1. The window mined and the counts, taken from the evidence pack.
2. One section per proposed rule: the rule text, its destination, the number of
   distinct pull requests behind it, and a bulleted list of the source comment
   URLs.
3. Proposed deletions with reasoning.
4. Clusters now being watched and their counts.

Follow `pull_request_template.md`, as every pull request in this repository
must, and ask which Jira ticket to reference rather than inventing one. Do not
tick an author attestation box: the person running you is the author, and only
they can say what was verified.

**Only write to the ledger when a rule is promoted, deleted or declined.**
Clusters still being watched are reported in the pull request body and nowhere
else. Their counts are recomputed from the window on every run, so they do not
need to be carried forward, and recording them would change a file on every
single run and open a pull request that proposes nothing.

Then append one line per decision to `.agent/brain/ledger.jsonl`:

```json
{"date":"2026-12-17","rule":"encode values interpolated into query strings","status":"proposed","pr":1560,"sources":[1515,1531,1545],"destination":"src/react/AGENTS.md"}
```

**Do not record where this run stopped.** The ledger holds decisions, not a
watermark. The window is always a rolling 90 days, recomputed from scratch,
which is what lets a pattern spread over two months reach three pull requests
in a single run.

## What the evidence already says

The first run over 2026-11-09 to 2026-12-17 found that accepted findings in this
repository are mostly not style. Over half fit one shape: **the same logic lives
in two paths and the two paths disagree**, or **it is bounded in one path and
unbounded in another**.

- `ZoneSetDownloadHelper` caches per facility and never evicts. Bounded in the
  API path, where the viewset builds a serializer per request. Unbounded in
  `export_csv`, which holds one module-level serializer across the batch loop.
- Terraform emits `CLAIMS_LIVE_REVIEW_REGION=""` outside production, while
  Django reads `os.getenv('CLAIMS_LIVE_REVIEW_REGION', 'us-east-1')`. The
  default only applies when the variable is missing, not when it is empty.
- `candidate_listing` pins latitude at 75 degrees while
  `candidate_matches._degree_radius` uses the point's own latitude, so the list
  and the detail page disagree about the same candidate.

So the highest-value rule is a working heuristic rather than a coding standard:

> When you change behavior in one path, find the other path that computes the
> same thing and confirm they still agree. Name both paths in the PR
> description.

Treat this as the worked example of what a promoted rule looks like.

## Mining the review bots

CodeRabbit is around 60% of comment volume. Stage 1 already drops bot comments
that no human answered. Two slices survive and both are worth reading:

- Bot findings a human endorsed are high quality, and the endorsement is the
  label.
- Bot findings a human declined are the suppression list for
  `oshub-code-review`, so the same note is not raised again next month.

## How to tell whether this is working

The measure is **repeat-finding rate**: how often a finding in a category shows
up again after the rule for that category landed. If a category keeps
recurring, the rule is in the wrong destination. It is almost always prose that
should have been a hook.
