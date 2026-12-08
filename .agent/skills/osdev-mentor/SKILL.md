---
name: osdev-mentor
description: >-
    Coaching session on one engineer's recently merged pull requests: how they
    directed AI tools (from their AI Prompt Logs) and the code they shipped.
    Returns the top 4 learnings, 4 strengths, 4 areas to improve, prompting
    tips with rewritten prompts, and suggested changes to the repository's
    skills and docs. Use for a one-on-one, or when an engineer wants feedback
    on their own recent work.
---

# OS Dev Mentor

Code review used to be where engineers learned the most: someone picked their
pull request apart and they learned from it. With Claude doing more of the
writing and reviewing, that feedback is easy to lose. This skill brings it
back. It reads one engineer's recent merged PRs, their prompts and their code,
and turns them into a short coaching session.

Anyone can run it, at any time: an engineer on their own work, or a lead
before or during a one-on-one. The output is the same either way.

This is coaching, not a performance review. Don't score or rank the engineer,
and don't compare them with anyone else.

## Steps

1. **Set the scope.**
    - Engineer: the GitHub login the user gives. If none, the person running
      the skill (`gh api user --jq .login`).
    - Window: PRs **merged** in the last 14 days, unless the user gives a
      different window or a list of PRs. Only merged PRs; skip open and
      closed-unmerged ones.
    - List them:
      `gh pr list --repo opensupplyhub/open-supply-hub --state merged --author <login> --search "merged:>=<YYYY-MM-DD>" --json number,title,url,mergedAt --limit 100`.
    - If there are none, say so and offer a wider window. Tell the user which
      PRs are in scope before going further.

2. **Gather each PR in scope.** Cover every PR in the window, not a sample.
    - Description and diff: `gh pr view <n> --json title,body,url` and
      `gh pr diff <n>`. Skip lockfiles, snapshots, fixtures, minified files
      and data files; read the hand-written code.
    - Review comments from people, CodeRabbit and `oshub-code-review`:
      `gh api repos/opensupplyhub/open-supply-hub/pulls/<n>/comments --paginate`
      and `.../pulls/<n>/reviews`. Use them as evidence of what the code got
      wrong or right. Don't assess how the engineer responded to them.
    - AI Prompt Log: the Confluence link in the PR's `## AI Prompt Log`
      section. Read it with the Atlassian connector (`getConfluencePage`).
      If the section says `No AI assistance used.`, has no link, or the
      connector isn't available, still review the code, and say in the
      output that prompting couldn't be assessed for that PR.

3. **Look at how they prompted.** From the Prompt Logs:
    - Context given: the Jira ticket, the failing case or error, constraints,
      the files or patterns to follow.
    - Scoping: one clear task per prompt, or vague asks ("fix it") that took
      several follow-ups to correct.
    - Planning and verification: whether they asked for a plan or tests
      first, and whether they checked what the AI produced before keeping it.
    - Use of the repository's skills and agents (`.agent/skills/`,
      `.agent/agents/`), e.g. `plan-ticket`, `oshub-code-review`,
      `oshub-test-writer`, where one would have helped.

4. **Look at the code.** Across all the PRs, not one at a time:
    - Patterns that repeat in two or more PRs, good or bad. Use the
      [oshub-code-review](../oshub-code-review/SKILL.md) checklist as the
      reference for the pitfalls this team has hit.
    - Design and readability: naming, structure, reuse of existing helpers.
    - Tests: whether they would fail if the bug came back.
    - PR shape: size, and whether the description explains the why.

5. **Choose what to say.**
    - **Top 4 learnings**: the four things most worth talking about, from
      the code or the prompting. These lead the session.
    - **4 strengths** and **4 areas to improve**.
    - Every item cites evidence: a PR number with a file and line, or a
      quoted prompt. Prefer patterns seen in more than one PR, and say so
      when something happened only once.
    - If the evidence supports fewer than four, give fewer. Don't pad.

6. **Suggest changes to the Dev Brain.** The repository is the Dev Brain:
   `AGENTS.md`, `.agent/skills/`, `.agent/agents/` and `doc/`. Don't use the
   Confluence Dev Brain; it is out of date. For each learning the team's
   tooling should carry, name the file and the change, e.g. "add this
   pitfall to section 1 of `oshub-code-review`" or "add this prompt pattern
   to `plan-ticket`". The engineer owns these; offer to make the change for
   them. If they accept, use a new branch and the normal PR flow. Follow
   "Public repository hygiene" in `AGENTS.md`: the change must not name the
   engineer or mention the coaching session.

7. **Return it in the chat.** Don't create a Confluence page or any file
   unless the user asks; if they do, ask where it should go. Don't save
   anything between sessions and don't compare with earlier sessions: each
   run looks only at its own window.

## Tone

Write it so it can be read aloud with the engineer in the room. Be specific
and direct, and kind. Name the habit, show the example, show the better
version. Praise is as specific as criticism.

## Output format

```markdown
# OS Dev Mentor: <login>, PRs merged <start date> to <end date>

**In scope:** #<n> <title>, #<n> <title>, ...
**Prompting not assessed for:** #<n> (no Prompt Log), ... — or "None"

## Top 4 learnings
1. **<one-line learning>**
   <what happened, with evidence: PR, file:line or quoted prompt>
   **Next time:** <the concrete habit or fix>

## Strengths
1. **<strength>**: <evidence>

## Areas to improve
1. **<area>**: <evidence>. **Try:** <concrete suggestion>

## Prompting tips
- **Before** (#<n>): "<their prompt>"
  **After:** "<rewritten prompt>"
  **Why:** <what the rewrite adds>

## Dev Brain action items
- [ ] <file>: <change>. Want me to make this change?

## Questions to talk through
- <open questions that ask the engineer to explain their choices>
```
