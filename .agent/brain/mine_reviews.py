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
laptop and in Actions, where GH_TOKEN is set.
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
    r"(not worried|not concerned|keeping (this|it)|leaving (this|it)|as is|"
    r"by design|wont fix|won'?t fix|not critical|intentional|out of scope|"
    r"follow[- ]up ticket|separate ticket)",
    re.I,
)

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


def gh_api(path, paginate=False):
    """Call the GitHub REST API through the gh CLI and return parsed JSON."""
    cmd = ["gh", "api", "-H", "Accept: application/vnd.github+json"]
    if paginate:
        cmd.append("--paginate")
        cmd.append("--slurp")
    cmd.append(path)
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"gh api {path} failed: {result.stderr.strip()}")
    payload = json.loads(result.stdout or "[]")
    # --slurp wraps each page in a list, so flatten one level.
    if paginate and payload and isinstance(payload[0], list):
        return [item for page in payload for item in page]
    return payload


def pr_number(comment):
    return int(comment["pull_request_url"].rsplit("/", 1)[-1])


def fetch_comments(repo, since):
    """Pull inline review comments created on or after `since`."""
    comments = []
    page = 1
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
        if page > 50:  # Backstop against an unbounded sweep.
            print("warning: stopped paginating at 50 pages", file=sys.stderr)
            break
    return [c for c in comments if c["created_at"] >= since]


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
    if not head or base == head:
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
    code_changed = region_changed(changed, head["path"], head.get("line"))

    said_fixed = any(ACCEPTED_REPLY.match(r["body"]) for r in replies)
    said_no = any(REJECTED_REPLY.search(r["body"][:400]) for r in replies)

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
        help="ISO date. Defaults to the ledger watermark, or 35 days back.",
    )
    parser.add_argument("--ledger", default=".agent/brain/ledger.jsonl")
    parser.add_argument(
        "--out", default="-", help="Evidence pack path, or - for stdout"
    )
    args = parser.parse_args()

    since = args.since or read_watermark(args.ledger)
    if not since:
        start = datetime.now(timezone.utc) - timedelta(days=35)
        since = start.strftime("%Y-%m-%d")
    since = f"{since}T00:00:00Z" if len(since) == 10 else since

    comments = fetch_comments(args.repo, since)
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
        head = by_id.get(root) or thread[0]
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

    findings.sort(key=lambda f: f["created_at"])
    counts = defaultdict(int)
    for finding in findings:
        counts[finding["label"]] += 1

    pack = {
        "repo": args.repo,
        "since": since,
        "generated_from_comments": len(comments),
        "counts": dict(counts),
        "findings": findings,
    }

    output = json.dumps(pack, indent=2)
    if args.out == "-":
        print(output)
    else:
        with open(args.out, "w") as handle:
            handle.write(output)
        print(
            f"{len(findings)} findings "
            f"({counts['accepted']} accepted, {counts['rejected']} rejected, "
            f"{counts['unresolved']} unresolved) -> {args.out}",
            file=sys.stderr,
        )


def read_watermark(path):
    """Latest `until` recorded in the ledger, so runs do not overlap."""
    try:
        with open(path) as handle:
            entries = [json.loads(line) for line in handle if line.strip()]
    except FileNotFoundError:
        return None
    stamps = [e["until"] for e in entries if "until" in e]
    return max(stamps) if stamps else None


if __name__ == "__main__":
    main()
