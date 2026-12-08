---
name: release-qality-tests
description: >-
    Create one QAlity Test ("[Change List]<ticket title> test case") in OSDEV for
    every ticket that has its own entry under a release in
    doc/release/RELEASE-NOTES.md, linked to that ticket with the "QAlity Test" link.
    Skips tickets that already have one. Use when the user asks to create the QA
    items, QAlity tests or change-list test cases for a release.
---

# Release QAlity Tests

Every release, each Jira ticket listed under that release in `doc/release/RELEASE-NOTES.md` gets a **QAlity Test** issue in OSDEV: the change-list test case QA works from in the test cycle. This skill reads the release notes, finds the tickets, and creates and links one QAlity Test per ticket through the Atlassian MCP.

**GitHub** `doc/release/RELEASE-NOTES.md` is the source of truth for which tickets belong to a release. Jira's Fix Version is only a cross-check (step 3): never create a test for a ticket because of its fix version alone.

This skill creates the test case shells only. To write test steps into a QAlity Test, use the [qa-checklist-qality](../qa-checklist-qality/SKILL.md) skill.

---

## 1. Get a valid release version

- If the user did not give a version, ask for it (e.g. "Which release should I create QAlity tests for? e.g. 2.34.0"). Do not guess, and do not default to the latest release.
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

- **Only tickets with their own entry get a QAlity Test**: a bullet that starts with `[OSDEV-NNNN](...)`. A ticket that is only mentioned inside another entry's text (a dependency, a follow-up, "as in OSDEV-xxxx") gets none, and you don't ask about it.
- **No-ticket** bullets (e.g. `[Improvement] ...`) have nothing to test against; just report them.
- A ticket can appear in several sections of the same release; dedupe: one QAlity Test per ticket.

## 3. Check Jira

Use the Atlassian MCP with `cloudId: opensupplyhub.atlassian.net` (if that fails, get it from `getAccessibleAtlassianResources`).

1. **Fetch the tickets** in one search: `key in (OSDEV-1, OSDEV-2, ...)` with `fields: ["summary", "issuelinks"]` (split into chunks of 50 if needed).
2. **Skip tickets that already have a QAlity Test**: any issue link whose type name is `QAlity Test`. Never create a second one.
3. Any listed key Jira doesn't return is a typo, deleted, or not visible to the user: report it as an error (step 6), don't fail the run.
4. **Cross-check the fix version**: run `project = OSDEV AND fixVersion = "X.Y.Z"`. Tickets Jira returns that are not in the release notes get no QAlity Test unless the user chooses to include them at the checkpoint (step 4). Check their links the same way.

## 4. Confirm the plan (one checkpoint)

Creating issues is hard to undo, so show the user, briefly:

- Release `X.Y.Z`: N tickets found in the notes.
- **To create**: count, and the keys.
- **Already have a QAlity Test** (skipped), with the test keys.
- Tickets with the fix version but no release notes entry, if any.
- No-ticket bullets and keys missing in Jira, if any.

Ask once whether to proceed, with these choices: create the tests for the release notes tickets (recommended), also include the fix-version-only tickets (only when there are any), or stop. If the user invoked the skill saying to go ahead without confirmation, create them for the release notes tickets only.

## 5. Create and link the QAlity Tests

For each ticket, in two calls:

**a. Create** with `createJiraIssue`:

| Field | Value |
|---|---|
| `projectKey` | `OSDEV` |
| `issueTypeName` | `QAlity Test` |
| `summary` | `[Change List]` + the ticket's summary, exactly as it is, + ` test case`. No space after `[Change List]`, e.g. `[Change List]Unsplit multi-sector values make facilities invisible to the sector filter test case` or `[Change List][Spotlight] Enable inactive field processing for spotlight list upload test case` |
| `description` (markdown) | `Preconditions:  \n1\. …\n\nPostconditions:  \n2\. …` (QAlity's default outline) |
| `additional_fields` | `{"customfield_10245": [{"value": "General No Donor"}]}`: the required **Funding Mechanism** field. QAlity Tests always use `General No Donor`, whatever the ticket's own funding is. |

Set nothing else: no fix version, labels, assignee or priority (Jira's default applies).

**b. Link** with `createIssueLink`: `type: "QAlity Test"`, `inwardIssue: <new test key>`, `outwardIssue: <ticket key>`. The test **tests** the ticket; the ticket **is tested by** the test.

- **Check the first one before doing the rest**: fetch the new test with `fields: ["issuelinks"]`. Its `QAlity Test` link must show the ticket as `outwardIssue` ("tests"). If it's the other way round, stop and tell the user; don't create more.
- **Never retry a create blindly**: if `createJiraIssue` errors or times out, first search `project = OSDEV AND issuetype = "QAlity Test" AND created >= -1h` for the title. Retry only if it isn't there, and only once.
- If the link fails, retry it once. If it still fails, keep the created test, record it as created but unlinked, and continue.

## 6. Verify and report

Re-fetch the tickets with `fields: ["issuelinks"]` and check that each has exactly one `QAlity Test` link.

Final report (short):

- Created: count, as `ticket → test` pairs (e.g. `OSDEV-3923 → OSDEV-4050`).
- Already had a QAlity Test: count (skipped).
- **Errors**, if any (see below). If there were none, say so in one line.
- **With fix version `X.Y.Z` but not in the release notes**: say whether tests were created for them (the user's choice at the checkpoint), and suggest adding their release notes entry.
- No-ticket entries in the notes, if any.

### Summarizing errors

An error is anything that kept a ticket from ending up with exactly one linked QAlity Test: a create that still failed after its retry, a test created but not linked, a key from the notes that Jira doesn't return, or a ticket the verify step shows with no test or with two.

- One line per problem: the key, what went wrong in plain words, and what the user can do. For example: `OSDEV-1234: test OSDEV-4051 was created but not linked. Link it in Jira as "tests" OSDEV-1234.`
- Group tickets that failed the same way into one line: `OSDEV-1234, OSDEV-1240: no permission to create issues. Ask a Jira admin.`
- Translate API errors into plain words; never paste raw JSON, stack traces or full error bodies.
- Put errors after the counts, so the user sees the outcome first and then what needs action.
- An error that stops the whole run (release notes unreadable, Atlassian MCP unavailable, link direction wrong on the first test) is reported on its own in one or two sentences, with the one next step.
