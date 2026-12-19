# Agents Quick Start Guide

## Repository Structure

Those are the main directories in the project, other ones are not relevant for the agents:

- `doc` - all the documentation for the project, including the architecture
- `scripts` - helper scripts to run specific tasks and commands
- `deployment` - infra configuration and deployment scripts
- `src` - source code for the for different services and parts of the system
    - `anon-tools` - anonymization tools used to anonymize the database for testing and development purposes
    - `django` - Django backend, this our main API Gateway and backend for the system
    - `dedupe-hub` - dedupe hub, this is a tool that helps us deduplicate the data, connects with the Django backend and Kafka for matching and deduplication
    - `e2e` - end to end tests for the system, currently NOT being developed in this repo
    - `logstash` - logstash, this is a tool that helps us index the data into OpenSearch
    - `react` - React frontend, this is the main frontend for the system

## Running the system

IMPORTANT: Use docker compose to run the system, don't run the commands directly.

- To run the system in development mode, you can use the following command:

```bash
docker compose up -d
```

## Testing

- Use docker compose to run the tests. For example, to run the UI tests you can use the following command:

```bash
docker compose exec react yarn test --watchAll=false
```

- To run the tests for the Django backend, you can use the following command:

```bash
docker compose exec django python manage.py test
```

## Code review

- To review a pull request or your own diff before opening one, use the [oshub-code-review](.agent/skills/oshub-code-review/SKILL.md) skill (`/oshub-review` in Claude Code). It checks the diff against the pitfalls the team has actually hit in reviews and bug tickets and against SOC 2 controls, also runs Claude Code's built-in `/code-review` and merges its findings, and flags pull requests over 2,000 hand-written lines. When a review or a bug turns up a new class of problem, add it to that skill.

## Keeping these instructions current

- To turn the corrections reviewers keep repeating into proposed updates to this file, the skills and the hooks, use the [mine-reviews](.agent/skills/mine-reviews/SKILL.md) skill (`/mine-reviews` in Claude Code). Run it roughly monthly. It reads the last 90 days of inline review comments, works out which findings the team acted on by checking whether the code a comment pointed at changed afterwards, and proposes a rule only where the same underlying mistake recurs across three or more pull requests. Each rule is routed to the narrowest home that fits: a hook when it is mechanically checkable, otherwise the skill that owns that phase, otherwise a nested `AGENTS.md`, and only then this file. It never edits any of them directly: the output is always a draft pull request citing the comments behind each rule, and `.agent/brain/ledger.jsonl` records what was declined so it is never proposed again.

## Coaching

- For a coaching session on one engineer's recently merged pull requests (their AI Prompt Logs and their code), use the [osdev-mentor](.agent/skills/osdev-mentor/SKILL.md) skill (`/osdev-mentor` in Claude Code). Anyone can run it, on their own work or someone else's. It looks at the last 14 days by default and returns up to 4 top learnings, 4 strengths and 4 areas to improve, prompting tips, and suggested changes to the repository's skills and docs, in the chat.

## Data moderation

- To get a first pass at tagging a ContriBot ~PROCESSED sheet, use the [list-review](.agent/skills/list-review/SKILL.md) skill. It proposes taxonomy tags against the team's moderation bar and produces the tagged rows, the summary and the draft email in one go. Every tag is a **suggestion the moderator reviews and can overrule**; it never sends email and never changes list state.
  - **Accepts** a local CSV path, a Google Drive link or file id, or a bare list id.
  - **Writes** to `<output_dir>/<list id>/`: `tagged.csv` + `tagged.html` (tagged rows only), `summary.md` + `summary.html` (counts, error ratio, scenario recommendation, checklist), `email.md` + `email.html` (draft contributor email).
- To generate a contributor feedback email from tags a moderator has already applied themselves, use the [moderation-email](.agent/skills/moderation-email/SKILL.md) skill. It never adds or changes tags and never sends email.
  - **Accepts** a Google Sheets link to the tagged tab of a ~PROCESSED report, or a local CSV export of that tab.
  - **Writes** to `<output_dir>/<list id>/`: `tagged.csv` (parsed tags), `email.md` + `email.html`.
- Both require the Google Drive integration and the same per-moderator config file at `~/.config/os-hub/moderation-email.json` — copy [`.agent/skills/_shared/config.example.json`](.agent/skills/_shared/config.example.json) and fill it from the internal Data Team Resources page. Every document id, board URL, policy threshold and `output_dir` comes from that file; neither skill has defaults, and both stop rather than guess if it is missing.

## Bug triage

- To find when the code behind a bug was introduced and record it in the ticket's "Defect Introduced (est.)" field, use the [defect-introduced-date](.agent/skills/defect-introduced-date/SKILL.md) skill (`/defect-introduced` in Claude Code). It traces the faulty code through git history, shows the evidence, and writes the date and an evidence comment to the ticket only after confirmation. It never commits to the repository.

## Release notes & PR descriptions

- To write the description for each PR, use the [pr-description](.agent/skills/pr-description/SKILL.md) skill.
- To write a PR's AI Prompt Log (a Confluence page, linked from the PR), use the [ai-prompt-log](.agent/skills/ai-prompt-log/SKILL.md) skill.
- To update the GitHub engineering release notes, use the [release-notes](.agent/skills/release-notes/SKILL.md) skill.
- To create Confluence release notes and a Slack post draft, use the [confluence-release-notes](.agent/skills/confluence-release-notes/SKILL.md) skill.

### Pull request template

IMPORTANT: Every PR body must follow the repository template at [pull_request_template.md](pull_request_template.md). Read that file before drafting a PR description, and reproduce its sections in order with the guidance HTML comments removed:

1. `## Checklist` — keep the Implementation / Testing & Validation / Documentation & Communication / Final Review subsections. It comes first so reviewers see its state at a glance.
2. `## Jira Ticket` — link as `[OSDEV-123](https://opensupplyhub.atlassian.net/browse/OSDEV-123)`, derived from the branch name when possible.
3. `## Summary of Changes` — what changed and why, including the root cause found and the approach taken.
4. `## Type of Change` — check every box that applies.
5. `## Testing` — how the change was verified; screenshots or a recording for UI changes, requests/queries for backend changes.
6. `## Known TODO Items` — deferred work, follow-up tickets, known limitations, or `None`.
7. `## AI Prompt Log` — a one-line link to the PR's AI Prompt Log page in Confluence, or `No AI assistance used.` Required on every PR. Never paste prompts into the PR or the repository: it is public. Right after opening the PR, run the [ai-prompt-log](.agent/skills/ai-prompt-log/SKILL.md) skill, which writes the page and adds the link.

Do not invent, drop, or reorder sections. Leave a section as `N/A` only when it genuinely does not apply. Never check a checklist box on the user's behalf unless the work was actually verified — leave it unchecked and flag it instead.

`pull_request_template.md` is the single source of truth: if it changes, follow the file rather than the summary above.

IMPORTANT: Before creating a PR, always check whether `doc/release/RELEASE-NOTES.md` has been updated on the current branch. If it has not been updated, prompt the user to update it before opening the PR.

IMPORTANT: Before creating a PR, check whether the [oshub-code-review](.agent/skills/oshub-code-review/SKILL.md) skill has run in this chat since the last code change. If it hasn't, tell the user, run it, show the findings in the chat, and ask whether to fix them first. If they open the PR with findings still open, post them to the PR as inline review comments right after `gh pr create`, except security and SOC 2 findings, which go only on the PR's AI Prompt Log page in Confluence. The skill's "Before and after opening a pull request" section has the steps.

IMPORTANT: Every PR needs a status label so reviewers know whether it is ready for them. Before creating a PR, ask the user which of these labels applies:

- `In Development` — work is still in progress (also use this for draft PRs).
- `Ready for Review` — the work is done and the PR is waiting for a reviewer.
- `ICE BOX` — a big idea or exploration that isn't ready to enter review cycles.

Add it right after `gh pr create`, as its own step: `gh pr edit <number> --add-label "<label>"`. Don't pass `--label` to `gh pr create`: if the label step fails there, the command reports an error even though the PR was opened. If adding the label fails (for example, the user has no triage access to the repository), don't retry: tell the user which label to ask a maintainer to add, and carry on with the other steps that follow `gh pr create`.

Reviewers add `Ready to MERGE` once a PR is approved. Never add or remove it yourself, and count it as a valid status. Otherwise a PR carries exactly one of the labels above: when its status changes, remove the old label (`--remove-label`) as you add the new one. To check a PR's status, read its labels with `gh pr view <number> --json labels`:

- When the user says a PR is finished or asks for a review, and it has neither `Ready for Review` nor `Ready to MERGE`, remind them to add `Ready for Review`.
- When a PR with `Ready to MERGE` goes back to `In Development` or `ICE BOX` (for example, to push more changes), tell the user to ask the reviewer to remove `Ready to MERGE`, so new commits don't look approved.
- If a PR has none of these four labels, tell the user and ask which of `In Development`, `Ready for Review` or `ICE BOX` to add. Never offer `Ready to MERGE`.

IMPORTANT: When the user asks to add, update, or write a release notes entry, always use the [release-notes](.agent/skills/release-notes/SKILL.md) skill.

## Public repository hygiene

This repository is public. Before committing, verify the diff contains no:

- secrets, tokens, or credentials of any kind;
- internal document, spreadsheet, or shared-drive folder identifiers
  (publishing an ID can make a link-shared document effectively public);
- internal project-management identifiers (board or channel names/IDs);
- internal policy thresholds or escalation/routing rules;
- staff names or contact details in code, configuration, or comments.

When a change needs such a value at runtime, externalize it: read it from
an uncommitted per-user configuration file or environment variable, commit
a placeholder `config.example`, and document where teammates obtain the
real values internally. Prefer fetching internal content (e.g. document
text) at runtime over embedding it. When unsure whether something is safe
to publish, ask before committing.
