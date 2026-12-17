---
name: oshub-code-review
description: Review an OS Hub pull request or local diff against the pitfalls the team has actually hit — races, deploy-window breakage, big-table migrations, query cost, feature-flag gaps, leaky serializers, infra config — and changes that may affect SOC 2 controls. Also run before opening a PR and when writing its AI Prompt Log. Use when reviewing a PR, self-reviewing before opening one, or when asked to "review this".
---

# OS Hub code review

Review for bugs that would reach production, not style. Every pitfall below
has shipped, or nearly shipped, in this repository. It was collected from
pull request reviews and bug tickets, so keep it current: when a review or a
bug finds a new class of problem, add it here.

## How to review

1. Get the diff (`gh pr diff <number>` or `git diff origin/main...HEAD`). Read
   the PR description and the Jira ticket it links.
2. **Size check.** Count added + deleted lines, excluding lockfiles,
   snapshots, fixtures, minified files and `.svg` / `.geojson` / `.csv` data.
   Over **2,000**: say so first and suggest where to split (backend /
   frontend, migration / code, refactor / feature).
3. Walk only the sections below that the diff touches.
4. **Reconcile the description against the diff.** See
   [Does the description still match the branch?](#does-the-description-still-match-the-branch)
   below. Reading the description for context is not the same as checking it
   is still true.
5. **Run Claude Code's built-in review** on the same target: invoke the
   built-in `code-review` skill (`/code-review <PR number or branch>`, or
   `/code-review` alone for the current diff). Don't pass the `max` or
   `ultra` levels, or `--comment` / `--fix`, unless the user asks. It catches
   general correctness bugs this checklist doesn't list. Merge its findings
   with yours: drop duplicates, and hold its findings to the same bar below,
   dropping any without a concrete failure scenario. Outside Claude Code (no
   built-in `/code-review`), skip this step and say so in the report.
6. For every finding, give:
   - the file and line,
   - a **concrete failure scenario** (inputs or sequence → wrong result),
   - the fix, and
   - **the test that would have caught it**.

   No scenario, no finding.
7. Label each finding **blocking** or **nit**, blocking first. Mark a finding
   **sensitive** if it comes from section 9 (security and privacy) or
   section 14 (SOC 2), or if describing it would point at a way to attack or
   misuse the system. Then say what you checked and found sound, and whether
   the built-in `/code-review` ran, so the author knows what was covered, and note the `HEAD` commit you
   reviewed.

## Does the description still match the branch?

Descriptions get written early and drift as the branch changes. The reader
can't see the drift, so they act on the description instead of the code: a
reviewer skips a file the body says is untouched, or an operator runs a test
recipe that silently does nothing. Check the body against the diff, not just
for context.

Walk these, and skip any the body doesn't claim:

- **Files and modules named in the body exist on the branch.** A body that
  describes `foo/bar.py` after a rename or a squash sends the reviewer looking
  for code that isn't there. Check each path with `git ls-tree`.
- **"X is not changed" holds.** Claims like "nothing existing is changed" or
  "the build and the template are untouched" are the easiest to disprove and
  the most costly to get wrong: they tell a reviewer not to look. Check each
  one against `git diff --name-only origin/<base>...HEAD`.
- **Stated test counts match what the suite collects.** Counts usually predate
  a merge from the base branch. Collect and compare rather than trusting the
  number.
- **Commands, payloads and events in a "How to test" section are valid
  against the code they drive.** Check switch names against the code that
  reads them, and value types against how that code parses them. A setting
  read with an `isinstance(value, bool)` guard ignores `"true"` as a string
  and falls back to the deployed default, so the operator exercises the old
  path and gets no signal why.
- **References to other pull requests reflect current merge state.** "Conflicts
  with #43" and "as #43 does" are both stale once #43 is merged into the
  branch.
- **Named classes, functions and endpoints are the ones the code reaches.**
  Naming a lighter serializer than the endpoint actually uses hides the real
  response size from everyone reading the body.

Report these as **nit** by default. Report as **blocking** when acting on the
description would make someone do the wrong thing, such as a test recipe that
no-ops, or an "untouched" claim over a file the diff changes.

The bar is the same as every other finding: quote the line in the body, name
the file or command that disproves it, and say what the reader would do wrong.
No scenario, no finding.

## Is the review current?

The pull request steps below decide from **this chat**, not from any saved
file: Claude can see whether it ran this skill earlier in the conversation and
what has changed since.

- **Missing**: this skill hasn't run on the current branch in this chat.
- **Stale**: it ran, but code has changed since then. Check with
  `git diff <HEAD at the time of that review>` (note `git rev-parse HEAD` when
  you review, so you can compare later), or from the edits made in this chat
  after the review.
- **Current**: it ran in this chat and nothing has changed since.

If the chat was summarized or compacted and you can't tell whether the
review ran, treat it as missing.

## Before and after opening a pull request

The [pr-description](../pr-description/SKILL.md) and
[ai-prompt-log](../ai-prompt-log/SKILL.md) skills call this part. Run it
**before `gh pr create`** and again **when writing the AI Prompt Log**.

1. Check whether the review is current (above). If it is missing or stale,
   tell the developer plainly, e.g. "This branch hasn't been through
   oshub-code-review since its last change." Then run the review on
   `git diff origin/<base>...HEAD` plus any uncommitted changes, and show the
   findings in the chat.
2. If the review has findings, ask the developer whether to fix them first or
   go ahead. Fixing is their choice; offer to make the fixes. After fixes,
   review again.
3. **If they go ahead with findings still open** (before the PR is opened,
   or when the PR is already open), post them to the pull request as below
   once it exists. A finding is open if the latest review still reports it.
   Don't post findings that a later review no longer reports.

### Posting findings to the pull request

The repository is public, so anything posted on the PR is public.

- **Non-sensitive findings** go on the PR as one review with inline comments,
  from the developer's own GitHub account. Post with
  `gh api repos/{owner}/{repo}/pulls/<number>/reviews --method POST --input <file>`,
  where the JSON has `"event": "COMMENT"`, `"commit_id": "<head sha>"`, a
  short `body`, and one entry in `comments` per finding:
  `{"path": ..., "line": ..., "side": "RIGHT", "body": ...}`. Start each
  comment body with `**oshub-code-review (blocking|nit):**` and end it with
  `<!-- oshub-code-review:<id> -->`, where `<id>` is the file plus a short
  name for the problem (e.g. `api/views/foo.py:check-then-act`), so the same
  finding gets the same id on every run. A finding on a line outside the diff
  can't be an inline comment: list it in the review `body` with its file and
  line instead. Never use `REQUEST_CHANGES` or `APPROVE`.
- **Before posting, skip duplicates**: read the PR's existing review comments
  (`gh api repos/{owner}/{repo}/pulls/<number>/comments --paginate`) and drop
  any finding whose `<!-- oshub-code-review:<id> -->` marker is already there.
- **Sensitive findings never go on the PR.** They go on the PR's AI Prompt
  Log page in Confluence (team only), under "Open review findings". The
  public review body says only how many findings were held back for the
  team, e.g. "2 findings are on the AI Prompt Log page (OS Hub team only)."
  Don't name the file, line or kind of problem publicly. If the developer
  prefers, add them as a comment on the PR's Jira ticket instead (the
  connector's `addCommentToJiraIssue`), and say "on the Jira ticket" in the
  public body. If the Atlassian connector isn't available, show the sensitive findings to the developer
  and ask them to add them to the page or ticket by hand.
- Show the developer what will be posted and to which PR before posting.

## 1. Concurrency and stale state (backend)

- **Check-then-act without a lock.** Counting rows and then creating,
  checking a status and then updating, checking "window open" and then
  submitting: under READ COMMITTED, two requests both pass the check. Use
  `select_for_update()`, then **re-read and re-check the state after the lock
  is taken**.
- A later step must not overwrite a finished state: a failure handler must
  not mark a completed run as failed. Lock, reload, then decide.
- **Never hold a row lock across an external call** (email, Lambda, HTTP).
  Make the call first, then lock, re-read and write.
- Data migrations and commands that read and then write a live table can
  overwrite edits committed while they run. Guard the write with
  `WHERE column = <value read>` or lock the table.
- `save(update_fields=...)` overrides: keep `update_fields=[]` a no-op, and
  persist fields the caller already set.

## 2. Stale requests and URL state (frontend)

- **Overlapping requests:** an older response must not overwrite a newer one
  (polling, switching lists or filters, search). Track a request id or abort
  the previous request.
- A disabled button is not the only trigger. Pressing Enter in a text field
  and reopening a dialog need the same guard.
- Show success only after the server confirms it. On failure, keep the error
  and the retry control.
- State that lives in the URL must be read from the URL on every render, not
  copied into `useState` on mount, or Back / Forward leaves the UI and the
  URL disagreeing.
- `encodeURIComponent` any value placed in a URL. Keep unrelated query
  params and the hash when updating one param.
- Don't drop a query param that another code path uses to choose a mode
  (for example `page` alongside `bbox`).
- Store and compare option **values**, not display labels. A copy edit to a
  label silently breaks stored data that matches on it.
- `mapStateToProps` must not build a new object on every call, or the
  component re-renders on every Redux action.
- Large tables need pagination. Don't render thousands of rows of MUI inputs.

## 3. Migrations and big tables

- Any `ALTER TABLE` on a large table (`api_facilitylistitem`,
  `api_facilityindex`, `api_facility`, history tables) needs a **local
  `lock_timeout`**. Even catalog-only changes take ACCESS EXCLUSIVE, queue
  behind long-running queries, and block every read and write behind them.
- **Migrations run in `post_deploy`, after the new code is already live.**
  New code that reads a new table or column fails during that window. Put it
  behind a waffle switch created inactive in the migration.
- `db_index=True` on an `ArrayField` creates **no index**. Declare a GIN index
  in `Meta.indexes`.
- Don't add an index to every new column. Justify each one with the query it
  serves; every index costs disk and write time.
- Functions used in index expressions or restores must be schema-qualified,
  or `pg_restore` fails.
- Check the migration number isn't already taken on `main`, and that
  `makemigrations` produces nothing you didn't intend.

## 4. Query cost and caching

- Public and anonymous endpoints must not allow whole-table scans. Allow-list
  the query params that count as filters; don't deny-list the ones that
  don't, or `?foo=1` passes as a filter.
- Use `.only()` / `.values()` instead of loading full rows (large JSON and
  array columns) to read a few fields. Don't run the same query twice for
  `count()` and the page.
- N+1 queries: use `select_related` / `prefetch_related` in serializers and
  `list_select_related` in admin `list_display`.
- Admin inlines with many rows exceed `DATA_UPLOAD_MAX_NUMBER_FIELDS` (1,000)
  and fail to save.
- **memcached drops items over 1 MB.** `cache_page` on a payload that grows
  with the data (all contributors, all candidates) eventually stops caching
  or errors.
- Cache keys must include everything that changes the output, **including
  waffle switch state**. Invalidate on every field that affects the cached
  value.
- Test list and processing code at production scale (5,000-row lists, the
  largest contributor, the largest country), not only with small fixtures.

## 5. One definition per rule

- When the index side and the query side both normalize a value, they must
  use the same transform.
- Reuse the existing helper or component (address normalization, duplicate
  detection, review-note creation, login dialog, OS ID validation) instead of
  writing a second version that drifts.
- Don't add a second vocabulary next to an existing one (labels, choices,
  `verbose_name`s).

## 6. Feature flags

- Enforce the switch on **write** paths (services and viewset actions), not
  only in the UI or on reads.
- With the switch off, behavior must be exactly as before the PR. Check what
  the client actually sends in that state (empty strings, not only `null`).
- New frontend flags go in the `featureFlagPropType` list.

## 7. Input and validation

- Parse booleans strictly: the string `"false"` is truthy. Reject falsy
  non-values (`0`, `[]`, `{}`) where a choice is required.
- Frontend validation must accept exactly what the API accepts (signs,
  whitespace, `.xls` vs `.xlsx`, two-letter country codes).
- Decide what blank, `null` and missing each mean, and treat them the same
  way everywhere.
- Status values and codes get choices or enums and a format check. No magic
  strings or numbers: use named constants.
- Contributor files contain control characters, title banners, images
  renamed as spreadsheets and placeholder text ("N/A"). Handle them without
  failing the whole list.
- In JavaScript, use `Object.hasOwn` for lookups keyed by data, so keys like
  `constructor` don't read inherited properties.

## 8. Errors and failure signals

- One bad item must not abort a batch, or be silently committed past (queue
  offsets, list rows, sheet loads). Catch it, log the id, and continue.
- "Failed" and "found nothing" must look different in logs and in the UI.
- A failed step must fail its job. No deploy or CI step may report success
  after a migration or an analyzer fails.
- Retries must tell permanent failures from transient ones.
- Log the identifier needed to recover later (the storage key, not only the
  id of a row that is already deleted).

## 9. Security and privacy (this repository is public)

- **A serializer used by more than one audience leaks fields.** Check what
  claimants, anonymous visitors and API users each receive.
- No credentials, tokens or working passwords in fixtures or seed commands.
  Pass secrets to tasks by ARN, never as resolved values in Terraform.
- Plain-text email templates need autoescape turned off. User text shown in
  branded emails or banners needs a format and length check and must not be
  able to carry links.
- Build download filenames with `content_disposition_header`.
- Don't trust localStorage or caller-supplied headers (`X-Forwarded-For`) for
  identity or limits.
- Endpoints that clients retry need `DuplicateThrottle` alongside
  `DataUploadThrottle`.
- A UI gate is not access control. Say which one the code is.

## 10. Infra, Terraform and Lambda

- Use `var.environment`, never a hardcoded environment name.
- An environment variable set to `""` defeats an `os.getenv(name, default)`
  default. Omit the variable instead.
- Apply new settings to the RBA instance too, or say why not.
- Add `validation` blocks to typed variables. Check WAF rule priority: an
  Allow rule ends evaluation before later rate rules count the request.
- Lambda zips must include non-import files the code reads at runtime. Put an
  upper bound on major versions of fast-moving dependencies.
- Frontend deploys must not delete the previous build's hashed assets, and
  must set Cache-Control on `index.html`.

## 11. Tests

- Ask: **would this test fail if the bug came back?** Anchor regexes, assert
  the exact case, and mentally revert the fix to check.
- `APITestCase` runs each test in one transaction, so it cannot see ordering
  around a commit. Use `TransactionTestCase` or `captureOnCommitCallbacks`.
- Restore global signal receivers, use temporary directories, and don't leave
  unused helpers behind.

## 12. Accessibility

- An `aria-label` must contain the visible label text (WCAG 2.5.3).
- New popovers and tooltips need a keyboard and screen-reader pass.

## 13. Release notes

Follow the [release-notes](../release-notes/SKILL.md) skill. Check that
migration numbers match the files, and that a rebase didn't bring in conflict
markers or drop other PRs' entries.

Also check the entry against what the branch does, the same way as the PR
body above: an entry written at the start of the work describes the first
approach, not the one that shipped. If the branch gained or dropped
user-visible behavior after the entry was written, the entry is wrong in the
release notes, where it outlives the pull request.

## 14. SOC 2 compliance

Flag any change that might weaken a control a SOC 2 audit relies on. You are
not the auditor: label each one **"may affect SOC 2: confirm with the SOC 2
owner"**, never "violates SOC 2". These findings are always **sensitive**.
For these, the failure scenario is the control gap (what an auditor, or an
incident, would no longer be able to show), and the "test" can be a check or
piece of evidence rather than a unit test. Walk this section for every diff,
not only the ones that touch the areas below, because a small change can
switch a control off.

- **Access control.** New or changed roles, permissions, `is_staff` /
  `is_superuser` checks, permission classes, admin actions, API token scopes,
  IAM policies, security groups, or anything that widens who can read or
  change data. Removing an authentication or authorization check, even
  "temporarily".
- **Audit trail.** Removing or weakening logging of who changed what and
  when: history tables, admin log entries, moderation and claim records,
  login and token events. Logs must keep the actor, the action and the
  object, and must not hold secrets or personal data beyond what's needed.
- **Change management.** Changes that let code reach production without
  review or passing checks: CI jobs made optional or skipped, `continue-on-error`,
  branch protection or CODEOWNERS changes, deploy scripts that bypass the
  pipeline, manual production steps without a record.
- **Encryption and secrets.** Turning off TLS or certificate checks,
  unencrypted storage or backups (S3, RDS, EBS), weaker ciphers or hashing,
  secrets in code, logs, environment dumps or build output.
- **Data handling.** New personal or confidential data collected, stored,
  exported or sent to a new place; longer retention or skipped deletion;
  data copied to lower environments without masking.
- **Third parties.** A new external service, SaaS API, or data processor that
  receives our data. These usually need a vendor review before use.
- **Monitoring and availability.** Removed or muted alarms, health checks,
  WAF rules or rate limits; changes to backups, retention of backups,
  multi-AZ, or disaster-recovery setup in Terraform.

Don't write internal control IDs, policy thresholds, or the names of the
people who own them in the finding: they would end up in the public
repository's history if anyone copies the finding into a commit or PR.
