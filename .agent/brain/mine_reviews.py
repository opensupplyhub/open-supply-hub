#!/usr/bin/env python3
"""Collect reviewer comments and label which findings the team acted on.

Stage 1 of the review-mining loop (OSDEV ticket pending). This stage is
deterministic and uses no model: it pulls inline review comments, rebuilds the
threads, and decides for each finding whether the code it pointed at changed
afterwards. The result is an evidence pack that stage 2 (the mine-reviews
skill) clusters into proposed rules.

Keeping the two stages apart means the expensive, non-reproducible half runs
only on findings that are already labelled, and this half can be tested.

Authentication comes from the `gh` CLI, so the script works unchanged on a
laptop, in a scheduled task, or anywhere else `gh` is authenticated.
"""

import argparse
import hashlib
import json
import re
import shlex
import subprocess
import sys
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone

# Replies that announce the author fixed something. Used as a secondary signal
# only: the diff is the primary one, because plenty of findings are acted on
# without anyone saying so.
ACCEPTED_REPLY = re.compile(
    r"^\s*\W*(fixed|done|good catch|nice catch|agreed|addressed|confirmed|"
    r"updated|you'?re right|makes sense)",
    re.I,
)

# Replies that decline a finding. These are as useful as acceptances: they say
# what the team treats as out of scope, which stage 2 turns into suppressions
# for the review skill rather than into rules.
REJECTED_REPLY = re.compile(
    r"(not worried|not concerned|keeping (this|it)|leaving (this|it)|"
    r"\bas is\b|"  # bare "as is" also matched inside "as issue"
    r"by design|wont fix|won'?t fix|not critical|intentional|out of scope|"
    r"follow[- ]up ticket|separate ticket)",
    re.I,
)

# GitHub's reply box quotes the comment being answered. The quoted text is
# the *other* person's words, so matching against it reads their position as
# the replier's: a "> this is intentional" quote above "Fixed in abc1234"
# turned an acceptance into a decline.
QUOTE_LINE = re.compile(r"^\s*>.*$", re.M)


def reply_text(body):
    """A reply's own words: quotes and markup removed."""
    return strip_markup(QUOTE_LINE.sub("", body or "")).strip()


BOT = re.compile(
    r"(\[bot\]|coderabbit|dependabot|github-advanced-security)", re.I
)

# Our own review skill posts its findings under the reviewer's human account,
# so nothing in the author name says a model wrote them. Without this the loop
# learns from itself: `oshub-code-review` raises a note, this miner reads it as
# a team member's finding, and it comes back as a rule inside
# `oshub-code-review`. Matched against the raw body, before markup is
# stripped, because one of the two markers that skill leaves is an HTML
# comment.
OUR_REVIEWER = re.compile(r"oshub-code-review", re.I)

# This repository is public, so anyone can leave a review comment, and stage 2
# turns the text of a finding into hooks and `AGENTS.md` rules. Only the team's
# own words steer the brain. Anything else has to be picked up by a team member
# in the thread before it counts.
TRUSTED_ASSOCIATIONS = ("MEMBER", "OWNER", "COLLABORATOR")


def is_machine(comment):
    """Was this written by a model rather than by a person?"""
    return bool(
        BOT.search(comment["user"]["login"])
        or OUR_REVIEWER.search(comment.get("body") or "")
    )


def is_trusted(comment):
    """Is the author someone who can steer this repository's dev brain?"""
    return comment.get("author_association") in TRUSTED_ASSOCIATIONS


def worth_mining(head, replies):
    """Should this thread be allowed to shape the brain at all?

    A model's finding, or an outside contributor's, counts only once a member
    of the team has engaged with it in the thread. That endorsement is the
    whole safeguard: it is what keeps text written by a stranger, or by our
    own reviewer, out of a hook that then runs on every commit.
    """
    endorsed = any(
        is_trusted(reply) and not is_machine(reply) for reply in replies
    )
    return endorsed or (is_trusted(head) and not is_machine(head))

# A one-line acknowledgement or dismissal carries no rule, even when it happens
# to open a thread. Dropping these stops stage 2 clustering politeness.
ACK_ONLY = re.compile(
    r"^\W*(thanks|thank you|ok|okay|sounds good|lgtm|nice|great|sure)"
    r"\b[\s.!?]*$",
    re.I,
)
MIN_FINDING_CHARS = 80

# A rolling window wide enough that a recurring mistake can reach the
# three-pull-request bar inside one run, so no count is carried between runs.
WINDOW_DAYS = 90
# High enough to walk back past the whole comment history, because reaching an
# old window means paging through everything newer than it.
MAX_PAGES = 200

# Review bodies carry HTML, review-tool markers and badge images. Stage 2 reads
# the text, so the markup is noise that would crowd out the argument.
MARKUP = [
    (re.compile(r"<!--.*?-->", re.S), " "),
    (re.compile(r"!\[[^\]]*\]\([^)]*\)"), " "),
    # Only something that looks like a tag. A bare `<[^>]+>` ate the prose
    # between any two comparison operators, so "`a <= b` because `a >= b`
    # reverses it" came out mangled, and the mangled text then decided
    # whether the comment counted as a finding at all.
    (re.compile(r"</?[A-Za-z][A-Za-z0-9-]*(?:\s[^<>]*)?/?>"), " "),
    (re.compile(r"https://storage\.googleapis\.com/\S+"), " "),
    (re.compile(r"[ \t]+"), " "),
    (re.compile(r"\n{3,}"), "\n\n"),
]
BODY_LIMIT = 2000
REPLY_LIMIT = 600
# What a nit is worth is that it recurred, not how it was argued, so weak
# findings carry a shorter excerpt. Trimming them is what makes room to keep
# every accepted finding instead of dropping the tail of them at the cap, and
# that tail is exactly the repeated nits a cluster needs to reach three pull
# requests.
WEAK_BODY_LIMIT = 800
WEAK_REPLY_LIMIT = 300


def excerpt(text, tier, limit, weak_limit):
    return text[:weak_limit if tier == "weak" else limit]


def strip_markup(body):
    text = body or ""
    for pattern, replacement in MARKUP:
        text = pattern.sub(replacement, text)
    return text.strip()


# Quality signals. Scored here, deterministically, rather than left to the
# model, so the ranking can be argued with. The score only ranks; the cap is
# the one thing that drops a finding, and the order decides where it bites. A
# nit repeated in five pull requests is still a real standard, it just should
# not outrank a correctness finding when space is scarce.
SUGGESTION = re.compile(r"```suggestion")
IDENTIFIER = re.compile(r"`[^`\n]+`")
REASONING = re.compile(
    r"\b(because|so that|which means|otherwise|instead|"
    r"fails|breaks|silently|never|ends up)\b",
    re.I,
)
SCENARIO = re.compile(
    r"\b(a (user|claimant|contributor|caller)|when the|if the|at \d|"
    r"every \d|over the cap|at scale)\b",
    re.I,
)
# Reviewers and review bots both label their own severity, but not always as a
# strict prefix: "**oshub-code-review (nit):**" and CodeRabbit's "**Minor**"
# both say the same thing a few characters in. Look at the opening rather than
# anchoring, and believe what it says.
# Match the label form ("nit:", "(nit)", "**Minor**", "Optional.") rather
# than the bare word, and never inside backticks. `style` as a prop name is
# not an author calling their own finding a nit, and rating it weak that way
# disqualifies its whole cluster.
SELF_DECLARED_NIT = re.compile(
    r"(^|[\s*(\[])(nit|nitpick|optional|minor|style|quick win)s?\s*[:)\]*.]",
    re.I,
)
BACKTICKED = re.compile(r"`[^`\n]*`")
NIT_PREFIX_CHARS = 80
HEDGED = re.compile(
    r"(not blocking|non[- ]blocking|follow[- ]up|happy to|up to you|"
    r"take it or leave it|bikeshed)",
    re.I,
)
BOT_SEVERITY = re.compile(r"\*\*(Major|Critical|Blocker)\*\*", re.I)

STRONG = 6
USEFUL = 3


def score_finding(text, replies, association):
    """Rate how much a finding is worth learning from.

    Returns the score, the signals behind it and a tier, so a reviewer can see
    why something ranked where it did instead of trusting a number.
    """
    score = 0
    signals = []

    if len(text) >= 400:
        score += 2
        signals.append("argued in detail")
    elif len(text) >= 160:
        score += 1
        signals.append("explained")

    if SUGGESTION.search(text):
        score += 2
        signals.append("came with a patch")

    identifiers = len(IDENTIFIER.findall(text))
    if identifiers >= 3:
        score += 2
        signals.append("names the code it means")
    elif identifiers >= 1:
        score += 1
        signals.append("names some code")

    if REASONING.search(text):
        score += 1
        signals.append("gives a reason")
    if SCENARIO.search(text):
        score += 1
        signals.append("describes a failure case")
    if BOT_SEVERITY.search(text):
        score += 2
        signals.append("flagged high severity")
    if association in TRUSTED_ASSOCIATIONS:
        score += 1
        signals.append("from a team member")
    if len(replies) >= 2:
        score += 1
        signals.append("drew discussion")

    # Self-declared nits and hedges are the reviewer telling you how much
    # weight they wanted the point to carry. Believe them.
    opening = BACKTICKED.sub(" ", text[:NIT_PREFIX_CHARS])
    if SELF_DECLARED_NIT.search(opening):
        score -= 2
        signals.append("author marked it low severity")
    if HEDGED.search(text):
        score -= 1
        signals.append("hedged")

    score = max(score, 0)
    return score, signals, tier_for(score)


def tier_for(score):
    """Band a score. Separate from scoring so the thresholds are testable."""
    if score >= STRONG:
        return "strong"
    if score >= USEFUL:
        return "useful"
    return "weak"


def is_finding(text):
    """Is this comment a reviewable claim rather than a reaction?"""
    if not text:
        return False
    if len(text) >= MIN_FINDING_CHARS:
        return True
    return not (
        ACK_ONLY.match(text)
        or REJECTED_REPLY.search(text)
        or ACCEPTED_REPLY.match(text)
    )


def iso_day(value):
    """Accept only YYYY-MM-DD, and say so loudly otherwise.

    Windows are compared as strings against the API's ISO timestamps, so a
    malformed date does not raise: it simply matches nothing, and the run
    reports zero findings exactly as a genuinely quiet month would. Rejecting
    it here keeps "the window was wrong" from looking like "there was nothing
    to learn".
    """
    try:
        parsed = datetime.strptime(value, "%Y-%m-%d")
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"expected a date as YYYY-MM-DD, got {value!r}"
        )
    # strptime accepts an unpadded day, but "2026-11-9" sorts after
    # "2026-11-09T..." and would quietly cut the window short, so insist on
    # the padded form it round-trips to.
    if parsed.strftime("%Y-%m-%d") != value:
        raise argparse.ArgumentTypeError(
            f"expected a zero-padded date as YYYY-MM-DD, got {value!r}"
        )
    return value


# Counted so a run can report what it cost, and so the figures in README.md
# can be checked rather than taken on trust.
api_calls = 0

# A dropped connection must not quietly turn an accepted finding into an
# unresolved one. One flaky run moved 13 findings that way: TLS timeouts made
# ten pull requests unreadable, every comment on them lost its comparison, and
# the pack looked like a quieter quarter rather than a failed sweep.
API_ATTEMPTS = 3
API_BACKOFF_SECONDS = 2


def gh_api(path):
    """Call the GitHub REST API through the gh CLI and return parsed JSON."""
    global api_calls
    cmd = ["gh", "api", "-H", "Accept: application/vnd.github+json", path]
    failure = ""
    for attempt in range(API_ATTEMPTS):
        api_calls += 1
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode == 0:
            return json.loads(result.stdout or "[]")
        failure = result.stderr.strip()
        if attempt + 1 < API_ATTEMPTS:
            time.sleep(API_BACKOFF_SECONDS * (attempt + 1))
    raise RuntimeError(
        f"gh api {path} failed {API_ATTEMPTS} times: {failure}"
    )


def pr_number(comment):
    return int(comment["pull_request_url"].rsplit("/", 1)[-1])


def fetch_comments(repo, since):
    """Pull inline review comments created on or after `since`."""
    comments = []
    page = 1
    truncated = False
    while True:
        batch = gh_api(
            f"repos/{repo}/pulls/comments"
            f"?per_page=100&sort=created&direction=desc&page={page}"
        )
        if not batch:
            break
        comments.extend(batch)
        if batch[-1]["created_at"] < since:
            break
        page += 1
        if page > MAX_PAGES:
            # The API only pages newest-first, so an old window is reached by
            # walking back through everything newer. The cap has to clear the
            # whole history or a backfill chunk silently returns nothing.
            truncated = True
            print(
                f"ERROR: stopped at {MAX_PAGES} pages without reaching "
                f"{since}. The window is incomplete, so treat this pack as "
                f"partial rather than as coverage.",
                file=sys.stderr,
            )
            break
    reached = comments[-1]["created_at"] if comments else None
    in_window = [c for c in comments if c["created_at"] >= since]
    return in_window, reached, truncated


HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", re.M)

# Comment line numbers are anchored to the commit under review, while the hunks
# come from the commits that followed it, so the two drift as edits land above
# them. A window absorbs that drift and still keeps the signal tied to a region
# rather than to a whole file.
LINE_WINDOW = 25


def changed_ranges(patch):
    """Line ranges a unified diff touched, on both sides of the change.

    Both sides, because a comment is anchored to the file as it was. A commit
    that deletes lines 1 to 180 of a 200-line file leaves a new-side hunk of
    1 to 3, so a comment on line 140 falls well outside it and reads as
    untouched, when the lines it pointed at are exactly the ones that went.
    The old-side range still covers it.
    """
    ranges = []
    for match in HUNK.finditer(patch or ""):
        for start_group, length_group in ((1, 2), (3, 4)):
            start = int(match.group(start_group))
            length = int(match.group(length_group) or 1)
            ranges.append((start, start + max(length, 1) - 1))
    return ranges


# The API lists at most 250 of a pull request's commits, so a list that long
# is capped rather than complete and cannot be trusted to hold the commit a
# comment was anchored to.
PR_COMMIT_LIMIT = 250


def pr_commits(repo, number, cache):
    """Every commit on a pull request, oldest first.

    Returns None when the list could not be read or is capped by the API,
    which is kept distinct from "no commits" so a finding is never labelled on
    the strength of a list that was never complete.
    """
    if number in cache:
        return cache[number]
    commits = []
    page = 1
    try:
        while True:
            batch = gh_api(
                f"repos/{repo}/pulls/{number}/commits"
                f"?per_page=100&page={page}"
            )
            commits.extend(batch)
            if len(batch) < 100:
                break
            page += 1
        if len(commits) >= PR_COMMIT_LIMIT:
            print(
                f"warning: #{number} has more commits than the API will "
                f"list, so its findings stay unresolved",
                file=sys.stderr,
            )
            commits = None
    except RuntimeError as exc:
        print(
            f"warning: could not read the commits of #{number}: {exc}",
            file=sys.stderr,
        )
        commits = None
    cache[number] = (
        None
        if commits is None
        else [
            {
                "sha": c["sha"],
                "is_merge": len(c.get("parents", [])) > 1,
                "date": (c.get("commit") or {})
                .get("committer", {})
                .get("date"),
            }
            for c in commits
        ]
    )
    return cache[number]


# The API lists at most 300 of a commit's files, three pages of 100. Past
# that the rest of the commit is invisible, and calling those files untouched
# would be a guess rather than a reading.
COMMIT_FILE_LIMIT = 300


def commit_ranges(repo, sha, cache):
    """Line ranges a single commit touched, by filename."""
    if sha in cache:
        return cache[sha]
    try:
        changed = {}
        page = 1
        while True:
            data = gh_api(
                f"repos/{repo}/commits/{sha}?per_page=100&page={page}"
            )
            files = data.get("files") or []
            for entry in files:
                # Very large diffs come back without a patch. Fall back to
                # marking the file as touched everywhere rather than
                # dropping it.
                patch = entry.get("patch")
                changed[entry["filename"]] = (
                    changed_ranges(patch) if patch else None
                )
            if len(files) < 100:
                break
            page += 1
        if len(changed) >= COMMIT_FILE_LIMIT:
            print(
                f"warning: commit {sha[:7]} changed more files than the API "
                f"will list",
                file=sys.stderr,
            )
            changed = None
    except RuntimeError as exc:
        print(
            f"warning: could not read commit {sha[:7]}: {exc}",
            file=sys.stderr,
        )
        changed = None
    cache[sha] = changed
    return changed


def fold_ranges(total, addition):
    """Add one commit's ranges to the running total, in place."""
    for name, ranges in addition.items():
        if name not in total:
            total[name] = None if ranges is None else list(ranges)
        elif total[name] is None or ranges is None:
            # One of the two withheld its patch, so the file was touched
            # somewhere unknown and file-level is the best that can be said.
            total[name] = None
        else:
            total[name].extend(ranges)


def changes_after(repo, number, anchor, posted, commits, ranges, cache):
    """Line ranges the pull request's own later commits touched.

    Later than the comment, not merely later than the commit it hangs off.
    A review can be left on a commit that is not the branch tip, so work that
    already existed when the reviewer wrote can sit after the anchor in the
    list; counting it would read the author's earlier work as a response.

    Merges are skipped deliberately. This used to compare the comment's commit
    against the pull request head, which swept in everything a "Merge branch
    'main'" commit carried with it. We merge `main` into branches routinely and
    `doc/release/RELEASE-NOTES.md` moves on almost every merge, so findings in
    shared files came back "the code it pointed at changed afterwards" no
    matter what the author did. That is the one signal this whole loop rests
    on, so it has to mean the author's own work.

    Returns None when the comparison could not be made, which is kept distinct
    from "nothing changed" so a finding is never labelled on a failed call.
    """
    # The timestamp belongs in the key: two comments can share an anchor and
    # still have different work following them.
    key = (number, anchor, posted)
    if key in cache:
        return cache[key]
    listing = pr_commits(repo, number, commits)
    if listing is None:
        cache[key] = (None, UNREADABLE)
        return cache[key]
    shas = [commit["sha"] for commit in listing]
    if anchor not in shas:
        # A force push or a rebase orphans the commit a comment was anchored
        # to, and nothing after it can be attributed to this pull request.
        cache[key] = (None, ORPHANED_ANCHOR)
        return cache[key]
    total = {}
    for commit in listing[shas.index(anchor) + 1:]:
        if commit["is_merge"]:
            continue
        if posted and commit["date"] and commit["date"] <= posted:
            # Already written when the reviewer wrote, so not a response.
            continue
        touched = commit_ranges(repo, commit["sha"], ranges)
        if touched is None:
            # The commit we could not read might hold the very change this
            # finding is about, so the comparison is incomplete rather than
            # empty. Folding on past it would report "nothing changed".
            cache[key] = (None, UNREADABLE)
            return cache[key]
        fold_ranges(total, touched)
    cache[key] = (total, None)
    return cache[key]


def region_changed(changed, path, start, end):
    """Did the code near this comment change, rather than merely its file?

    A comment can cover a range of lines, not just one. Testing only its last
    line missed a fix made near the start of a long selection and called the
    finding unresolved.
    """
    if changed is None or path not in changed:
        return False
    ranges = changed[path]
    if ranges is None:  # Patch withheld, so file-level is the best available.
        return True
    first = start if start is not None else end
    last = end if end is not None else start
    if first is None:
        return bool(ranges)
    low, high = min(first, last) - LINE_WINDOW, max(first, last) + LINE_WINDOW
    return any(
        low <= hunk_end and hunk_start <= high
        for hunk_start, hunk_end in ranges
    )


def build_threads(comments):
    """Group comments into threads keyed by the top-level comment id."""
    threads = defaultdict(list)
    for comment in comments:
        threads[comment.get("in_reply_to_id") or comment["id"]].append(comment)
    for thread in threads.values():
        thread.sort(key=lambda c: c["created_at"])
    return threads


# Why no comparison could be made. Both leave a finding unresolved, but they
# are different problems and only one of them is worth retrying: a rebased
# branch will read the same way every time, a dropped connection will not.
ORPHANED_ANCHOR = "the comment's commit is no longer in the pull request"
UNREADABLE = "the pull request's commits could not be read"
NO_COMPARISON = (ORPHANED_ANCHOR, UNREADABLE)


def label_thread(head, replies, changed, no_comparison=UNREADABLE):
    """Decide whether the team acted on a finding.

    Takes the already-resolved map of what the pull request's own later
    commits touched, so the decision itself holds no network calls and can be
    tested directly. Returns one of accepted, rejected or unresolved, plus the
    evidence used, so a human reading the pull request can check the call
    rather than trust it.
    """
    # `line` is null on outdated and file-level comments, where falling back
    # to "any change in the file" is exactly the file-level match that used to
    # mislabel dismissals as accepted. `original_line` survives both, so
    # prefer it over giving up the region check.
    end = head.get("line") or head.get("original_line")
    start = (
        head.get("start_line") or head.get("original_start_line") or end
    )
    code_changed = region_changed(changed, head["path"], start, end)

    # Only the team's own replies carry a verdict. An outsider or a bot can
    # open a thread a member engaged with, and without this their own "Fixed"
    # would outrank the member's "Out of scope": self-endorsement, laundered
    # through the one reply that admitted the thread.
    bodies = [
        reply_text(r["body"])
        for r in replies
        if is_trusted(r) and not is_machine(r)
    ]
    # A reply that both acknowledges and declines ("Agreed, but leaving this
    # as is") is a decline. Counting it as a fix let the acknowledgement win
    # and inverted the rule that a decline beats other evidence.
    said_fixed = any(
        ACCEPTED_REPLY.match(b) and not REJECTED_REPLY.search(b[:400])
        for b in bodies
    )
    said_no = any(REJECTED_REPLY.search(b[:400]) for b in bodies)

    # A decline in the thread wins over a nearby edit: the surrounding code
    # moves for all sorts of reasons, and the team's own word is better
    # evidence than a line number that drifted.
    if said_no and not said_fixed:
        return "rejected", "declined in a reply"
    if said_fixed:
        return "accepted", "reply says fixed"
    if code_changed:
        return (
            "accepted",
            "a later commit on this pull request changed the code it "
            "pointed at",
        )
    if changed is None:
        # Saying "nothing changed" here would report a sweep that could not
        # look as a quarter in which the team acted on less, which is the
        # same mistake in a different place: a label the evidence does not
        # support.
        return "unresolved", no_comparison
    return "unresolved", "no later change near the comment and no reply"


# Stage 2 reads the accepted findings and uses the rejected ones as its
# suppression list; the unresolved tail is context only. So when the cap bites
# it has to take the unresolved findings first. Ordering on quality alone let
# an unresolved finding take the slot of an accepted one, which is the
# opposite of what the pack is for.
LABEL_ORDER = {"accepted": 0, "rejected": 1, "unresolved": 2}


def order_findings(findings):
    """Accepted first, then rejected, strongest first within each."""
    return sorted(
        findings,
        key=lambda f: (
            LABEL_ORDER.get(f["label"], len(LABEL_ORDER)),
            -f["quality_score"],
            f["created_at"],
        ),
    )


def apply_cap(findings, cap):
    """Keep the first `cap` findings and report what that cost, by label."""
    if not cap or len(findings) <= cap:
        return findings, {}
    tally = defaultdict(int)
    for finding in findings[cap:]:
        tally[finding["label"]] += 1
    return findings[:cap], dict(tally)


INDEX_SUMMARY_CHARS = 160


def findings_digest(findings):
    """A short fingerprint of exactly these findings.

    Not a security control, only a way for a reviewer to tell that the
    committed index and the pack the proposals were clustered from are the
    same evidence.
    """
    serialized = json.dumps(findings, sort_keys=True).encode("utf-8")
    return hashlib.sha256(serialized, usedforsecurity=False).hexdigest()[:12]


def render_index(pack):
    """A reviewable list of every finding, small enough to commit.

    The pack itself is too large for the repository and lands outside it, so a
    pull request that cites only its path cites evidence no reviewer can open.
    This is the part they need: one row per finding, each linking to the
    comment it came from, plus the exact command that produced it.
    """
    counts = pack["counts"]
    lines = [
        f"# Evidence index: {pack['repo']}",
        "",
        f"- Generated by: `{pack['command']}`",
        f"- Evidence digest: `{pack['findings_digest']}` — must match the "
        f"pack the proposals were clustered from",
        f"- Window: {pack['since']} to {pack['until'] or 'the present'}",
        f"- Comments read: {pack['generated_from_comments']}",
        "- Findings over the window: "
        + ", ".join(f"{label} {n}" for label, n in sorted(counts.items())),
    ]
    for reason, count in sorted(pack.get("no_comparison", {}).items()):
        lines.append(f"- Unresolved because {reason}: {count}")
    if pack["dropped_by_label"]:
        dropped = ", ".join(
            f"{label} {n}"
            for label, n in sorted(pack["dropped_by_label"].items())
        )
        lines.append(f"- Dropped below the cap: {dropped}")
    if pack["window_incomplete"]:
        lines.append(
            "- **Incomplete**: the sweep stopped before reaching the start "
            "of the window, so treat this as partial rather than as coverage."
        )
    lines += [
        "",
        "| PR | Label | Quality | File | Finding | Comment |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for finding in pack["findings"]:
        summary = " ".join(finding["body"].split())[:INDEX_SUMMARY_CHARS]
        summary = summary.replace("|", "\\|")
        lines.append(
            f"| #{finding['pr']} | {finding['label']} | {finding['quality']} "
            f"({finding['quality_score']}) | `{finding['path']}` | {summary} "
            f"| [comment]({finding['url']}) |"
        )
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default="opensupplyhub/open-supply-hub")
    parser.add_argument(
        "--since",
        type=iso_day,
        help="YYYY-MM-DD. Defaults to the ledger watermark, or 90 days back.",
    )
    parser.add_argument(
        "--until",
        type=iso_day,
        help="YYYY-MM-DD. Stop at this date, for backfilling in chunks.",
    )
    parser.add_argument(
        "--max-findings",
        type=int,
        default=250,
        help=(
            "Cap on findings written to the pack. Accepted findings are kept "
            "first, then rejected, then the unresolved tail, so the cap bites "
            "what stage 2 does not read. The default clears a normal 90 days, "
            "which runs to about 210 accepted and 20 rejected. 0 means no cap."
        ),
    )
    parser.add_argument(
        "--out", default="-", help="Evidence pack path, or - for stdout"
    )
    parser.add_argument(
        "--index",
        help=(
            "Write a markdown index of the findings here, small enough to "
            "commit alongside the proposals so a reviewer can open the "
            "evidence."
        ),
    )
    args = parser.parse_args()

    # Always a rolling window, never a watermark carried from the last run.
    # The three-pull-request bar is recomputed from scratch every time, which
    # is what makes a run idempotent and a missed run free. An earlier version
    # let a ledger watermark win here, which quietly shrank the window to
    # "since you last ran" and contradicted every description of it.
    since = args.since
    if not since:
        start = datetime.now(timezone.utc) - timedelta(days=WINDOW_DAYS)
        since = start.strftime("%Y-%m-%d")
    since = f"{since}T00:00:00Z" if len(since) == 10 else since

    comments, reached, truncated = fetch_comments(args.repo, since)
    if args.until:
        until = args.until
        if len(until) == 10:
            until = f"{until}T23:59:59Z"
        comments = [c for c in comments if c["created_at"] <= until]
    threads = build_threads(comments)
    by_id = {c["id"]: c for c in comments}

    # One commit list per pull request, one patch per commit, each fetched
    # once however many comments depend on it.
    pr_commit_cache = {}
    commit_cache = {}
    window_cache = {}
    findings = []
    for root, thread in threads.items():
        # A thread whose root predates the window is only partly visible. Its
        # first *reply* would otherwise be promoted to the finding, attributing
        # the author's own "fixed it" note to them as a review comment and
        # discarding the thread's real verdict. Every window boundary produces
        # these, so skip them rather than mislabel them.
        head = by_id.get(root)
        if head is None:
            continue
        replies = [c for c in thread if c["id"] != head["id"]]
        author = head["user"]["login"]
        machine = is_machine(head)

        # An unanswered CodeRabbit note is not evidence of a team standard,
        # and neither is a stranger's comment on a public repository.
        if not worth_mining(head, replies):
            continue

        body = strip_markup(head["body"])
        if not is_finding(body):
            continue

        changed, no_comparison = changes_after(
            args.repo,
            pr_number(head),
            head["original_commit_id"],
            head["created_at"],
            pr_commit_cache,
            commit_cache,
            window_cache,
        )
        label, evidence = label_thread(
            head, replies, changed, no_comparison or UNREADABLE
        )
        # A model's finding earns no "from a team member" bonus, whichever
        # account it was posted under.
        score, signals, tier = score_finding(
            body,
            replies,
            None if machine else head.get("author_association"),
        )
        findings.append(
            {
                "thread_id": root,
                "pr": pr_number(head),
                "author": author,
                "author_is_machine": machine,
                "path": head["path"],
                "line": head.get("line"),
                "created_at": head["created_at"],
                "label": label,
                "evidence": evidence,
                "quality": tier,
                "quality_score": score,
                "quality_signals": signals,
                "body": excerpt(body, tier, BODY_LIMIT, WEAK_BODY_LIMIT),
                "replies": [
                    {
                        "author": r["user"]["login"],
                        "body": excerpt(
                            strip_markup(r["body"]),
                            tier,
                            REPLY_LIMIT,
                            WEAK_REPLY_LIMIT,
                        ),
                    }
                    for r in replies
                ],
                "url": head["html_url"],
            }
        )

    findings = order_findings(findings)

    # Counted over the whole window, before the cap. Counting the kept
    # findings instead made the pack report the size of its own truncation as
    # though it were the size of the window.
    counts = defaultdict(int)
    quality = defaultdict(int)
    uncompared = defaultdict(int)
    for finding in findings:
        counts[finding["label"]] += 1
        if finding["label"] == "accepted":
            quality[finding["quality"]] += 1
        if finding["evidence"] in NO_COMPARISON:
            uncompared[finding["evidence"]] += 1
    # Read with get, not indexing: a defaultdict lookup would add the key and
    # the pack would then report a reason that never happened, as a zero.
    if uncompared.get(ORPHANED_ANCHOR):
        # Rerunning will never fix these, so say which they are.
        print(
            f"note: {uncompared.get(ORPHANED_ANCHOR)} findings sit on commits "
            f"their pull request no longer has, after a rebase or a force "
            f"push, and stay unresolved however often this is run",
            file=sys.stderr,
        )
    if uncompared.get(UNREADABLE):
        print(
            f"warning: {uncompared.get(UNREADABLE)} findings could not be "
            f"compared because the pull request would not read. They are "
            f"unresolved for that reason alone, not because nothing "
            f"happened, so this window is worth running again.",
            file=sys.stderr,
        )

    # Report what was dropped rather than letting a silent truncation read as
    # full coverage.
    findings, dropped_by_label = apply_cap(findings, args.max_findings)
    dropped = sum(dropped_by_label.values())
    if dropped:
        detail = ", ".join(
            f"{label} {n}" for label, n in sorted(dropped_by_label.items())
        )
        print(
            f"note: kept the {args.max_findings} best findings, "
            f"dropped {dropped} ({detail})",
            file=sys.stderr,
        )
    if dropped_by_label.get("accepted"):
        # Stop rather than warn. A pack written here is usable, and someone
        # would use it: the counts look whole and the bar would be measured
        # against a set this run already knows is short.
        print(
            f"ERROR: the cap dropped {dropped_by_label['accepted']} accepted "
            f"findings, so the three-pull-request bar would be counted from "
            f"a partial set. Nothing written. Raise --max-findings "
            f"(0 removes the cap).",
            file=sys.stderr,
        )
        sys.exit(2)

    pack = {
        "repo": args.repo,
        "since": since,
        # So the pull request can state how the pack was made, and anyone can
        # make it again.
        "command": "python3 " + " ".join(shlex.quote(a) for a in sys.argv),
        # Printed in the index too, so the two can be checked against each
        # other. They are written separately, and a second run in the same
        # month overwrites one of them, which would otherwise leave a
        # reviewer reading an index of evidence the proposal never saw.
        "findings_digest": findings_digest(findings),
        # So a partial sweep cannot be read as full coverage of the window.
        "oldest_comment_reached": reached,
        "window_incomplete": truncated,
        "until": args.until,
        "generated_from_comments": len(comments),
        # Unresolved because the sweep could not look, not because the team
        # did nothing. Only the unreadable ones are worth another run.
        "no_comparison": dict(uncompared),
        "dropped_below_cap": dropped,
        "dropped_by_label": dropped_by_label,
        "counts": dict(counts),
        "accepted_by_quality": dict(quality),
        "findings": findings,
    }

    if args.index:
        with open(args.index, "w", encoding="utf-8") as handle:
            handle.write(render_index(pack))

    output = json.dumps(pack, indent=2)
    if args.out == "-":
        print(output)
    else:
        # Review bodies carry non-ASCII routinely, so do not leave the
        # encoding to the platform default.
        with open(args.out, "w", encoding="utf-8") as handle:
            handle.write(output)
        print(
            f"{len(findings)} findings written of "
            f"{counts['accepted']} accepted, {counts['rejected']} rejected "
            f"and {counts['unresolved']} unresolved over the window "
            f"-> {args.out}",
            file=sys.stderr,
        )
        if args.index:
            print(f"evidence index -> {args.index}", file=sys.stderr)
        print(f"{api_calls} GitHub API calls", file=sys.stderr)


if __name__ == "__main__":
    main()
