---
name: release-fix-versions
description: >-
    Add a release's Fix Version (e.g. 2.34.0) in Jira to every OSDEV ticket that has
    its own entry under that release in doc/release/RELEASE-NOTES.md. Uses the
    Atlassian MCP; adds the version and never removes existing ones. Use when the
    user asks to set, add or update fix versions for a release, or to tag the
    release's tickets.
---

# Release Fix Versions

Every release, each Jira ticket listed under that release in `doc/release/RELEASE-NOTES.md` must carry the release as a **Fix Version** in OSDEV. This skill reads the release notes, finds the tickets, and adds the fix version through the Atlassian MCP.

**GitHub** `doc/release/RELEASE-NOTES.md` is the source of truth for which tickets belong to a release. Never add tickets from Jira, prior releases or memory.

---

## 1. Get a valid release version

- If the user did not give a version, ask for it (e.g. "Which release should I tag? e.g. 2.34.0"). Do not guess, and do not default to the latest release.
- Normalize what they give: strip a leading `v` and spaces. Versions are `X.Y.Z` (hotfixes too, e.g. `2.31.1`). If they give `X.Y`, check whether `X.Y.0` exists and confirm it with them.
- **Validate** it against the release notes (step 2): the version is valid only if the file has a heading exactly `## Release X.Y.Z`.
- If it is not there, tell the user it isn't in the release notes, list the 5 most recent `## Release` headings in the file as examples, and ask again. Repeat until they give a valid one, or tell you to stop. Never continue with an invalid version.

## 2. Read the release notes

Read `doc/release/RELEASE-NOTES.md` from the current checkout. The newest release's entries may only exist on a release or feature branch, so if the version is missing, check the current branch (`git branch --show-current`) and say the checkout may be behind (e.g. `git fetch` and look at the release branch) before declaring the version invalid.

The file is large; never print it whole. Extract with code, for example:

```python
import re
text = open("doc/release/RELEASE-NOTES.md", encoding="utf-8").read()
v = "2.34.0"
m = re.search(r"^## Release " + re.escape(v) + r"\s*$(.*?)(?=^## Release |\Z)", text, re.M | re.S)
if not m:
    raise SystemExit("not found")
section = m.group(1)

listed = []  # tickets that own an entry: "* [OSDEV-1234](...) - ..."
for line in section.splitlines():
    k = re.match(r"\s*[*-]\s*\[(OSDEV-\d+)\]", line)
    if k and k.group(1) not in listed:
        listed.append(k.group(1))

no_ticket = [l.strip() for l in section.splitlines() if re.match(r"\s*[*-]\s*\[(?!OSDEV-\d)", l)]  # e.g. "[Improvement] ..."
```

- **Only tickets with their own entry get the fix version**: a bullet that starts with `[OSDEV-NNNN](...)`. A ticket that is only mentioned inside another entry's text (a dependency, a follow-up, "as in OSDEV-xxxx") is never tagged, and you don't ask about it.
- **No-ticket** bullets (e.g. `[Improvement] ...`) have nothing to tag; just report them.
- A ticket can appear in several sections of the same release; dedupe. A ticket can also appear in earlier releases; that's fine.

## 3. Check Jira

Use the Atlassian MCP with `cloudId: opensupplyhub.atlassian.net` (if that fails, get it from `getAccessibleAtlassianResources`).

1. **Fix version exists in Jira:** run `project = OSDEV AND fixVersion = "X.Y.Z"` with `searchResultMode: "count"`. If the JQL errors because the version doesn't exist, stop and tell the user to create the `X.Y.Z` version in the OSDEV project (Releases page) first; the MCP can't create versions. Re-check after they confirm.
2. **Fetch the tickets** in one search: `key in (OSDEV-1, OSDEV-2, ...)` with `fields: ["summary", "status", "fixVersions"]` (split into chunks of 50 if needed).
3. Any listed key Jira doesn't return is a typo, deleted, or not visible to the user: report it as an error (step 6), don't fail the run.

## 4. Confirm the plan (one checkpoint)

Show the user, briefly:

- Release `X.Y.Z`: N tickets found in the notes.
- **To update** (count, and the keys).
- **Already tagged** with `X.Y.Z` (skipped).
- No-ticket bullets and keys missing in Jira, if any.

Ask once whether to proceed. If the user invoked the skill saying to go ahead without confirmation, skip the question.

## 5. Update the tickets

For each ticket to update, call `editJiraIssue` with the **full list**: existing fix versions plus the new one, e.g.

```json
{ "fixVersions": [{ "name": "2.33.0" }, { "name": "2.34.0" }] }
```

- **Add, never replace.** Tickets carried over between releases legitimately have several fix versions (e.g. `2.32.0` and `2.33.0`). Keep every existing one.
- Never remove a fix version from any ticket, and never touch tickets that don't have their own entry in the release notes.
- Don't change status, resolution, or any other field.
- If an edit fails, retry it once. If it still fails, record the key and the error, and continue with the rest.

## 6. Verify and report

Run `project = OSDEV AND fixVersion = "X.Y.Z"` and compare with the intended set.

Final report (short):

- Updated: count (keys).
- Already had the version: count.
- **Errors**, if any (see below). If there were none, say so in one line.
- **In Jira with `X.Y.Z` but not in the release notes**: list for the user's attention only (often a ticket that slipped, or whose notes entry is missing). Don't change them.
- No-ticket entries in the notes, if any.

### Summarizing errors

An error is anything that kept a ticket from ending up with the fix version: an edit that still failed after its retry, a key from the notes that Jira doesn't return, or a ticket the verify search shows without the version.

- One line per problem: the key, what went wrong in plain words, and what the user can do. For example: `OSDEV-1234: not found in Jira (typo in the notes, or deleted). Check its release notes entry.`
- Group tickets that failed the same way into one line: `OSDEV-1234, OSDEV-1240: no permission to edit. Ask a Jira admin, or set the fix version by hand.`
- Translate API errors into plain words; never paste raw JSON, stack traces or full error bodies.
- Put errors after the counts, so the user sees the outcome first and then what needs action.
- An error that stops the whole run (fix version missing in Jira, release notes unreadable, Atlassian MCP unavailable) is reported on its own in one or two sentences, with the one next step.
