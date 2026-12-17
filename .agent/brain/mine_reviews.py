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
import json
import re
import subprocess
import sys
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
    (re.compile(r"<[^>]+>"), " "),
    (re.compile(r"https://storage\.googleapis\.com/\S+"), " "),
    (re.compile(r"[ \t]+"), " "),
    (re.compile(r"\n{3,}"), "\n\n"),
]
BODY_LIMIT = 2000


def strip_markup(body):
    text = body or ""
    for pattern, replacement in MARKUP:
        text = pattern.sub(replacement, text)
    return text.strip()


# Quality signals. Scored here, deterministically, rather than left to the
# model, so the ranking can be argued with. The score ranks findings and never
# drops them: a nit repeated in five pull requests is still a real standard,
# it just should not outrank a correctness finding when space is scarce.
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
    if association in ("MEMBER", "OWNER"):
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


def gh_api(path):
    """Call the GitHub REST API through the gh CLI and return parsed JSON."""
    cmd = ["gh", "api", "-H", "Accept: application/vnd.github+json", path]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"gh api {path} failed: {result.stderr.strip()}")
    return json.loads(result.stdout or "[]")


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


HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", re.M)

# Comment line numbers are anchored to the commit under review, while the hunks
# come from the comparison against the head, so the two drift as edits land
# above them. A window absorbs that drift and still keeps the signal tied to a
# region rather than to a whole file.
LINE_WINDOW = 25


def changed_ranges(patch):
    """New-side line ranges touched by a unified diff."""
    ranges = []
    for match in HUNK.finditer(patch or ""):
        start = int(match.group(1))
        length = int(match.group(2) or 1)
        ranges.append((start, start + max(length, 1) - 1))
    return ranges


def changes_since(repo, base, head, cache):
    """Map of filename to touched line ranges between two commits.

    A value of None for the whole map means the comparison could not be made,
    which is kept distinct from "nothing changed" so a finding is never
    labelled on the strength of a failed call.
    """
    key = (base, head)
    if key in cache:
        return cache[key]
    if not head:
        # An unreadable pull request head is a failed comparison, not an
        # empty one. Caching it as "nothing changed" would label findings on
        # the strength of a call that never succeeded.
        cache[key] = None
        return cache[key]
    if base == head:
        cache[key] = {}
        return cache[key]
    try:
        data = gh_api(f"repos/{repo}/compare/{base}...{head}")
        changed = {}
        for entry in data.get("files", []):
            # Very large diffs come back without a patch. Fall back to marking
            # the file as touched everywhere rather than dropping it.
            patch = entry.get("patch")
            name = entry["filename"]
            changed[name] = changed_ranges(patch) if patch else None
    except RuntimeError as exc:
        # A force-push can orphan the commit a comment was anchored to.
        print(
            f"warning: compare {base[:7]}...{head[:7]} failed: {exc}",
            file=sys.stderr,
        )
        changed = None
    cache[key] = changed
    return changed


def region_changed(changed, path, line):
    """Did the code near this comment change, rather than merely its file?"""
    if changed is None or path not in changed:
        return False
    ranges = changed[path]
    if ranges is None:  # Patch withheld, so file-level is the best available.
        return True
    if line is None:
        return bool(ranges)
    return any(
        start - LINE_WINDOW <= line <= end + LINE_WINDOW
        for start, end in ranges
    )


def build_threads(comments):
    """Group comments into threads keyed by the top-level comment id."""
    threads = defaultdict(list)
    for comment in comments:
        threads[comment.get("in_reply_to_id") or comment["id"]].append(comment)
    for thread in threads.values():
        thread.sort(key=lambda c: c["created_at"])
    return threads


def label_thread(repo, head, replies, pr_heads, cache):
    """Decide whether the team acted on a finding.

    Returns one of accepted, rejected or unresolved, plus the evidence used, so
    a human reading the pull request can check the call rather than trust it.
    """
    changed = changes_since(
        repo, head["original_commit_id"], pr_heads.get(pr_number(head)), cache
    )
    # `line` is null on outdated and file-level comments, where falling back
    # to "any change in the file" is exactly the file-level match that used to
    # mislabel dismissals as accepted. `original_line` survives both, so
    # prefer it over giving up the region check.
    anchor = head.get("line") or head.get("original_line")
    code_changed = region_changed(changed, head["path"], anchor)

    bodies = [reply_text(r["body"]) for r in replies]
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
        return "accepted", "the code it pointed at changed afterwards"
    return "unresolved", "no later change near the comment and no reply"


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
        default=150,
        help=(
            "Cap on findings written to the pack, best first. Stage 2 pays "
            "for every one of these, so the tail of weak findings is where "
            "the money goes. 0 means no cap."
        ),
    )
    parser.add_argument(
        "--out", default="-", help="Evidence pack path, or - for stdout"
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

    # One call per pull request gives the head commit every comment on it is
    # compared against.
    pr_heads = {}
    for number in sorted({pr_number(c) for c in comments}):
        try:
            pull = gh_api(f"repos/{args.repo}/pulls/{number}")
            pr_heads[number] = pull["head"]["sha"]
        except (RuntimeError, KeyError) as exc:
            print(
                f"warning: could not read head of #{number}: {exc}",
                file=sys.stderr,
            )

    cache = {}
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

        # Bot findings only count when a human engaged with them. An unanswered
        # CodeRabbit note is not evidence of a team standard.
        human_replies = [
            r for r in replies if not BOT.search(r["user"]["login"])
        ]
        if BOT.search(author) and not human_replies:
            continue

        body = strip_markup(head["body"])
        if not is_finding(body):
            continue

        label, evidence = label_thread(
            args.repo, head, replies, pr_heads, cache
        )
        score, signals, tier = score_finding(
            body, replies, head.get("author_association")
        )
        findings.append(
            {
                "thread_id": root,
                "pr": pr_number(head),
                "author": author,
                "author_is_bot": bool(BOT.search(author)),
                "path": head["path"],
                "line": head.get("line"),
                "created_at": head["created_at"],
                "label": label,
                "evidence": evidence,
                "quality": tier,
                "quality_score": score,
                "quality_signals": signals,
                "body": body[:BODY_LIMIT],
                "replies": [
                    {
                        "author": r["user"]["login"],
                        "body": strip_markup(r["body"])[:600],
                    }
                    for r in replies
                ],
                "url": head["html_url"],
            }
        )

    # Best findings first: stage 2 reads from the top, so if anything has to be
    # left out it should be the weakest rather than the oldest.
    findings.sort(key=lambda f: (-f["quality_score"], f["created_at"]))

    # Report what was dropped rather than letting a silent truncation read as
    # full coverage.
    dropped = 0
    if args.max_findings and len(findings) > args.max_findings:
        dropped = len(findings) - args.max_findings
        findings = findings[: args.max_findings]
        print(
            f"note: kept the {args.max_findings} best findings, "
            f"dropped {dropped} weaker ones",
            file=sys.stderr,
        )

    counts = defaultdict(int)
    quality = defaultdict(int)
    for finding in findings:
        counts[finding["label"]] += 1
        if finding["label"] == "accepted":
            quality[finding["quality"]] += 1

    pack = {
        "repo": args.repo,
        "since": since,
        # So a partial sweep cannot be read as full coverage of the window.
        "oldest_comment_reached": reached,
        "window_incomplete": truncated,
        "until": args.until,
        "generated_from_comments": len(comments),
        "dropped_below_cap": dropped,
        "counts": dict(counts),
        "accepted_by_quality": dict(quality),
        "findings": findings,
    }

    output = json.dumps(pack, indent=2)
    if args.out == "-":
        print(output)
    else:
        # Review bodies carry non-ASCII routinely, so do not leave the
        # encoding to the platform default.
        with open(args.out, "w", encoding="utf-8") as handle:
            handle.write(output)
        print(
            f"{len(findings)} findings "
            f"({counts['accepted']} accepted, {counts['rejected']} rejected, "
            f"{counts['unresolved']} unresolved) -> {args.out}",
            file=sys.stderr,
        )


if __name__ == "__main__":
    main()
