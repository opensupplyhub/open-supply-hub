## Checklist

<!--
  Check the items that apply. Uncheck (or remove) any item that is not
  applicable to this PR and briefly explain why in the Summary if needed.
  The checklist sits at the top so reviewers see its state first.
-->

### Implementation

- [ ] My code follows the project's style guidelines and naming conventions.
- [ ] I have removed debug logs, commented-out code, and unused imports.
- [ ] Any AI-assisted code (e.g., Claude) has been reviewed, understood, and adapted to fit our codebase.
- [ ] I have linked my AI Prompt Log page in Confluence below (or written "No AI assistance used.").
- [ ] I have considered backward compatibility and migrations where applicable.
- [ ] The diff contains no secrets, internal document/spreadsheet/folder IDs, internal board or channel identifiers, internal policy thresholds, or staff contact details — internal values are externalized to runtime configuration (see "Public repository hygiene" in AGENTS.md).

### Testing & Validation

- [ ] I have manually tested the change in a local/dev environment.
- [ ] I have added or updated unit tests for the new/changed behavior.
- [ ] All existing tests pass locally.
- [ ] For UI changes: I have included screenshots or a recording, and verified responsive/cross-browser behavior.
- [ ] For backend changes: I have validated API contracts, error handling, and edge cases.
- [ ] For architectural changes: I have documented the design decision and notified affected teams.

### Documentation & Communication

- [ ] I have updated relevant documentation (README, ADRs, inline comments, API docs).
- [ ] I have updated the Jira ticket status and added any relevant notes.

### Final Review

- [ ] I have performed a self-review on my PR and I am presenting my best work for my peers to review.
- [ ] I have added one status label: `In Development`, `Ready for Review` (when the PR is ready for a reviewer) or `ICE BOX` (a big idea not ready for review). Reviewers add `Ready to MERGE`.

---

## Jira Ticket

<!--
  Link the Jira ticket this PR addresses. This gives reviewers the full
  business context, acceptance criteria, and any prior discussion.
  Format: [OSDEV-123](https://opensupplyhub.atlassian.net/browse/OSDEV-123)
-->

N/A

---

## Summary of Changes

<!--
  Briefly explain WHAT changed and WHY. Focus on intent, not a file-by-file
  diff (reviewers can see the diff). Mention the root cause you found in
  the codebase and the approach you took to fix it.
-->

N/A

---

## Type of Change

<!--
  Check all that apply. This helps reviewers focus on the right risks
  (e.g., a UI change needs visual review, an architectural change needs
  design review).
-->

- [ ] Bug fix (non-breaking change that fixes an issue)
- [ ] New feature (non-breaking change that adds functionality)
- [ ] Backend change (API, database, business logic)
- [ ] UI / frontend change
- [ ] Architectural change (affects structure, contracts, or shared modules)
- [ ] Refactor (no functional change)
- [ ] Breaking change (existing functionality may not work as before)
- [ ] Documentation / tooling only

---

## Testing

<!--
  Describe HOW you verified the fix. Include the scenarios you covered
  (happy path, edge cases, regressions). For UI changes, attach
  screenshots or a short screen recording. For backend changes, note
  the requests/queries you ran. For architectural changes, describe
  the manual or integration tests performed.
-->

N/A

---

## Known TODO Items

<!--
  List anything intentionally left out of this PR: follow-up tickets,
  known limitations, technical debt introduced, or items deferred to
  a future iteration. Write "None" if everything is included.
-->

N/A

---

## AI Prompt Log

<!--
  A link to the Confluence page summarizing the prompts you gave AI tools
  for this work. Do not paste the prompts here: this repository is public.
  How: right after opening the PR, run /ai-prompt-log in the Claude Code
  session where you did the work. It creates the page under "PR Prompt Logs"
  in Confluence and replaces this section with a link. Other AI tools: see
  .agent/skills/ai-prompt-log/SKILL.md.
  If you did not use AI, write "No AI assistance used."
-->

N/A
