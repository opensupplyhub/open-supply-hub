---
name: oshub-code-review
description: Review an OS Hub pull request or local diff against the pitfalls the team has actually hit — races, deploy-window breakage, big-table migrations, query cost, feature-flag gaps, leaky serializers, infra config. Use when reviewing a PR, self-reviewing before opening one, or when asked to "review this".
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
4. **Run Claude Code's built-in review** on the same target: invoke the
   built-in `code-review` skill (`/code-review <PR number or branch>`, or
   `/code-review` alone for the current diff). Don't pass the `max` or
   `ultra` levels, or `--comment` / `--fix`, unless the user asks. It catches
   general correctness bugs this checklist doesn't list. Merge its findings
   with yours: drop duplicates, and hold its findings to the same bar below,
   dropping any without a concrete failure scenario. Outside Claude Code (no
   built-in `/code-review`), skip this step and say so in the report.
5. For every finding, give:
   - the file and line,
   - a **concrete failure scenario** (inputs or sequence → wrong result),
   - the fix, and
   - **the test that would have caught it**.

   No scenario, no finding.
6. Label each finding **blocking** or **nit**, blocking first. Then say what
   you checked and found sound, and whether the built-in `/code-review` ran,
   so the author knows what was covered.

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
