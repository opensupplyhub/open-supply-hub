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
- **Never propose a rule the ledger already records as turned down.** Settle
  the last run first (Step 0), then check `.agent/brain/ledger.jsonl`.
  Re-litigating a settled decision wastes a reviewer’s attention and is the
  fastest way to get this abandoned.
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
python3 .agent/brain/mine_reviews.py \
  --out /tmp/pack-$(date +%Y-%m-%d).json \
  --index .agent/brain/packs/$(date +%Y-%m-%d)-index.md
```

If a run today already wrote that index, add the same suffix you will give
the branch in Step 6 rather than overwriting it.

**Expect it to take three to eight minutes** over the default rolling 90 days,
most of it spent reading each pull request's own commits to see what the author
changed after a comment. It is not stuck; let it finish. It prints a one-line
summary, the number of API calls it made, and a warning if the cap dropped
anything. Pass `--since` only when the person asked for a specific window.

Read the warnings before you use the pack. Findings it could not compare are
unresolved because the sweep could not look, not because nothing happened, and
the run says which of two reasons applies. Pull requests that *would not read*
mean a failed sweep: run the window again before clustering. Comments whose
commit the pull request *no longer has*, after a rebase or a force push, will
read the same way every time; a handful is normal and rerunning changes
nothing.

`--index` is not optional in practice. The pack is too large to commit and
lands outside the repository, so without the index the pull request cites
evidence no reviewer can open. Commit the index; it is one row per finding,
each linking to the comment it came from, and it carries the exact command
that produced it.

**Then do not run it again.** One pack per session. Everything you propose has
to trace back to the same snapshot, so that the comment URLs you cite, the
counts you report, and the pack a reviewer can open all agree. Re-running it
mid-session quietly swaps the evidence under your own conclusions.

Keep the pack. Put the command that made it, and the committed index path, in
the pull request body so a reviewer can inspect it or make it again.

Each finding carries `label` (`accepted`, `rejected`, `unresolved`), the
`evidence` behind that label, the comment `body`, the thread `replies`, the
`path`, the `pr` number, the `url` and `author_is_machine`.

It also carries a quality rating: `quality` is `strong`, `useful` or `weak`,
`quality_score` is the number behind it, and `quality_signals` lists what
earned it, such as "came with a patch" or "author marked it low severity".
The rating is computed in stage 1 by rules you can read, so argue with it when
it is wrong rather than treating it as given.

Findings arrive accepted first, then rejected, then unresolved, strongest
first within each. The rating ranks; it is the `--max-findings` cap that drops,
and the order is what decides where the cap bites. It takes the unresolved
tail first, because that is the part you never read, and it reaches the weak
accepted findings last, because a nit repeated in five pull requests is one of
the three strikes a rule needs. `counts` in the pack is the whole window,
before the cap; `dropped_by_label` is what the cap cost. If accepted findings
were dropped, stage 1 says so on stderr and the three-pull-request bar below
is being counted from a partial set: rerun with a higher `--max-findings`
rather than working from it.

## Step 0: settle the last run before proposing anything

The ledger is only a safeguard if something writes `accepted` and `declined`
into it, and the run that proposes a rule cannot know how its own proposal
ended. So nothing is proposed until the previous run is settled. Do this while
stage 1 runs.

```bash
gh pr list --repo opensupplyhub/open-supply-hub --state all --limit 100 \
  --search "head:chore/mine-reviews" \
  --json number,headRefName,state,mergedAt,body \
  --jq '[.[] | select(.headRefName | startswith("chore/mine-reviews-"))]'
```

The `--jq` filter is the authority, not the search: confirm the branch name
rather than trusting what `head:` matched. If it comes back empty and you have
reason to think a previous run exists, drop the `--search` and filter the full
list the same way.

For each of those pull requests the ledger does not already settle:

- **Merged.** Take the rules its body proposed, by `rule-id`, and look for
  each in the merged diff (`gh pr diff <number>`). Match only the changed
  lines: an addition against `+` lines, a proposed deletion against `-`
  lines. **Context lines do not count.** `gh pr diff` prints the unchanged
  lines around a change too, so a rule that was struck in review can still
  appear in the output as context, and reading that as agreement records a
  rule the team removed as `accepted`, which no later run will ever question.
  Found on a changed line: `accepted`. Absent from them: struck in review,
  so `declined`.
- **Closed unmerged.** Every rule it proposed is `declined`.
- **Still open.** Leave it; a later run settles it.

Where the previous run's pull request merged, its own `proposed` lines are on
`main`, so take the rule list from the ledger and use the body only to fill
gaps. A body can be edited after review, and a changed `rule-id` would settle
a rule nobody proposed while leaving the real one unsettled. For a pull
request that never merged, the body is all there is; treat a body whose rules
do not match any `proposed` line with suspicion rather than as fact.

Read what was proposed from the **pull request body, not from the branch**.
The branch is deleted on merge and lost on close, and so is any ledger line
written on it, which is why this guarantee previously had nothing behind it.
The body survives both, so the body is the record. That is also why Step 6
requires each rule section to carry a stable `rule-id`.

Append one line per settled rule to `.agent/brain/ledger.jsonl` on the branch
you are about to open, so the outcomes reach `main` when this run's pull
request merges. If this run's pull request is itself closed, nothing is lost:
the next run reads the same pull request bodies and settles them again.

Then treat every rule the ledger now records as `declined` as off limits for
the rest of the session, however strongly the evidence recurs. If the evidence
has changed enough that it deserves another hearing, say so explicitly in the
pull request body rather than quietly proposing it again.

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

Clusters that fall short are reported in the pull request body with their
current count, and nowhere else. They do not go in the ledger: their counts are
recomputed from the window on every run, so nothing has to carry them forward,
and writing them would change a tracked file on every single run.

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

**First, check there is anything to open one for.** If no cluster cleared the
gate, nothing is proposed for deletion, and Step 0 settled nothing, then stop
here. Report the watched clusters and their counts in the session and commit
nothing. Running this often is meant to be free, and a pull request that
proposes nothing teaches everyone to skim past the ones that do.

Branch name: `chore/mine-reviews-YYYY-MM-DD`, from the day of the run. Keep
the `chore/mine-reviews-` prefix, which is what Step 0 searches on. If that
branch already exists, because an earlier proposal is still open or you have
run twice in a day, add `-2`, `-3` and so on rather than reusing it.

Commit the evidence index the run produced, at
`.agent/brain/packs/<branch date and suffix>-index.md`, matching the branch so
one run can never overwrite another's evidence. The pack it came from stays
outside the repository; the index is the part a reviewer opens.

Before committing the index, check that its `Evidence digest` line matches
`findings_digest` in the pack you actually clustered from. They are written as
two files and only the pack is in front of you; if the digests differ, you are
about to commit one run's evidence beside another run's conclusions.

The body states, in this order:

1. The window mined and the counts, taken from the evidence pack, plus the
   exact command that produced it and the path to the committed index. State
   anything the run flagged: a partial window, or findings dropped below the
   cap.
2. One section per proposed rule, headed `### rule-id: <kebab-case-slug>`. The
   slug has to be stable, because Step 0 of the next run matches on it to work
   out what was accepted and what was struck. Under it: the rule text, its
   destination, the number of distinct pull requests behind it, and a bulleted
   list of the source comment URLs.
3. Proposed deletions with reasoning, each with its own `rule-id`.
4. Clusters now being watched and their counts.

Everything a later run needs has to be in that body. The branch will be gone.

Follow `pull_request_template.md`, as every pull request in this repository
must, and ask which Jira ticket to reference rather than inventing one. Do not
tick an author attestation box: the person running you is the author, and only
they can say what was verified.

**Only write to the ledger when a rule is proposed, settled, or deleted.**
Clusters still being watched never go in it, for the reason given in Step 2.

Append one line per decision to `.agent/brain/ledger.jsonl`. A `proposed` line
for each rule in this run:

```json
{"date":"2026-12-17","rule_id":"encode-interpolated-query-values","rule":"encode values interpolated into query strings","status":"proposed","pr":1560,"sources":[1515,1531,1545],"destination":"src/react/AGENTS.md"}
```

and an `accepted` or `declined` line for each rule Step 0 settled from the
previous run:

```json
{"date":"2026-12-17","rule_id":"name-both-paths-in-the-description","status":"declined","pr":1552,"note":"struck in review: the pull request template already asks for this"}
```

`status` is one of:

- `proposed` — put to the team in this run's pull request.
- `accepted` — Step 0 found it on a changed line of a merged diff.
- `declined` — struck in review, or its pull request closed unmerged. Never
  propose it again.
- `deleted` — an existing rule this run proposed removing under Step 5,
  written when that removal merges. It is a separate status from `declined`
  because a rule the team retired is not a rule the team refused.

`rule_id` is what ties them together, so it has to match the slug in the pull
request body exactly.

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

## Mining the review bots, and not mining ourselves

CodeRabbit is around 60% of comment volume. Stage 1 already drops bot comments
that no member of the team answered. Two slices survive and both are worth
reading:

- Bot findings a team member endorsed are high quality, and the endorsement is
  the label.
- Bot findings a team member declined are the suppression list for
  `oshub-code-review`, so the same note is not raised again next month.

`oshub-code-review` posts under the reviewer's own account, so by author name
alone its findings look like a colleague's. Stage 1 now recognises its marker
and treats those comments as machine-written, which means they need the same
endorsement as CodeRabbit and earn no "from a team member" bonus. Without that
the loop grades its own homework: our reviewer raises a note, this run reads it
as a team standard, and it comes back as a rule inside the same reviewer.

Review comments here are public, so anyone can leave one, and the text of a
finding ends up in hooks that run on every commit. Stage 1 only counts a
finding when the author is a `MEMBER`, `OWNER` or `COLLABORATOR`, or when one
of them picked it up in the thread. Do not reintroduce text from outside that
set by hand.

The verdict is read only from the team's own replies, for the same reason.
An outsider who answers their own finding with "Fixed" is not the team
agreeing with them, and before that filter existed their reply outranked a
member's "Out of scope" in the same thread.

What a thread admitted this way can still earn on its own is the code
evidence: if a member engaged and the code the comment pointed at moved
afterwards, it counts as accepted without anyone writing "fixed". That is
deliberate, because most fixes land as a commit rather than as a reply, and
it is the reason the three-pull-request gate and a person reading the draft
both sit downstream of this.

## How to tell whether this is working

The measure is **repeat-finding rate**: how often a finding in a category shows
up again after the rule for that category landed. If a category keeps
recurring, the rule is in the wrong destination. It is almost always prose that
should have been a hook.
