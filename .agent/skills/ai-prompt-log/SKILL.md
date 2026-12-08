---
name: ai-prompt-log
description: >-
    Write the AI Prompt Log for a pull request — the prompts the user sent in
    this session, each with its outcome — to a Confluence page under
    "PR Prompt Logs", and put a one-line link to it in the PR description. Use
    right after a PR is opened, when the user asks for a prompt log or AI Prompt
    Log, and when the pr-description skill reaches its AI Prompt Log step.
---

# AI Prompt Log

Every PR to this repository has an AI Prompt Log: the prompts the author gave AI tools for the work, so the team can give feedback on how the work was directed, not only on the code it produced.

**The log itself never goes in the repository or on the PR.** The repository is public and the log is for the team only, so it lives in Confluence. The PR's `## AI Prompt Log` section holds only a one-line link to it.

Run this **after** the PR is opened, because the page needs the PR number.

## Confluence layout

All logs live in the **OS Hub Development Home** space (key `SD`), under the page titled **PR Prompt Logs**:

```
PR Prompt Logs
└── Prompt Logs — <developer name>                    (one per developer)
    └── <Jira ticket> · PR #<number> · <PR title>     (one per PR)
```

Use the Atlassian connector of the user running this skill (their own account, set up in their own Claude client). Never put connector settings, tokens, or page IDs in the repository. Find pages by title each time.

## Steps

1. **Collect the PR facts.**
    - `gh pr view --json number,title,url,headRefName` for the current branch's PR. If there is no PR yet, stop and tell the user to open it first.
    - Jira ticket: `git branch --show-current | grep -oE 'OSDEV-[0-9]+'`, falling back to the PR title. Check it exists with the connector's `getJiraIssue`. A missing or unknown ticket never stops the skill: carry on and create the page. If there is no ticket, use `No ticket`; if the ticket can't be found in Jira, keep the id but don't link it.
    - Developer name: the Atlassian display name from the connector's current-user tool (`atlassianUserInfo`).
    - Date: today, as `YYYY-MM-DD`.

2. **Check the code review.** Follow the "Before and after opening a pull request" section of the [oshub-code-review](../oshub-code-review/SKILL.md) skill: if that skill hasn't run in this chat since the last code change, tell the developer, run it, and show the findings in the chat. If findings are still open and the developer doesn't want to fix them now, post the non-sensitive ones to the PR as inline review comments (that skill says how, and skips ones already posted). Sensitive findings (security, privacy, SOC 2) go in the log page's "Open review findings" section, never on the PR.

3. **Write the log** from this conversation, following the accuracy and redaction rules below and the page format at the end.

4. **Show the user the log and the page title, then wait for their go-ahead.** They may want to add prompts from other sessions or remove something.

5. **Find or create the pages** with the Confluence tools (`searchConfluenceUsingCql`, `createConfluencePage`, `updateConfluencePage`; `cloudId` is `opensupplyhub.atlassian.net`):
    1. Parent: `space = SD AND type = page AND title = "PR Prompt Logs"`. If it is missing, stop and tell the user. Do not create it.
    2. Developer page: `space = SD AND type = page AND title = "Prompt Logs — <developer name>"`. If it is missing, create it under the parent with the body: "AI Prompt Logs for <developer name>'s pull requests."
    3. Log page: find it by PR number among the developer's logs, not by exact title, because the Jira ticket or PR title in the title can change between runs. Search `parent = <developer page id> AND type = page AND title ~ "PR #<number>"`, then keep only a result whose title contains ` · PR #<number> · ` exactly (so PR #15 doesn't match PR #1513). If one is found (re-run on the same PR), read it first with `getConfluencePage` and keep what the engineer added since the last run: prompts from other sessions, notes, and the checkbox states in "For the engineer to complete" (a box they ticked stays ticked). Merge in the new prompts, then update both its title and its content to the current values. If their edits can't be merged safely (e.g., they rewrote or reordered prompts), show the user both versions and ask before replacing the page. Create a page under the developer page only when no log for that PR number exists. Create classic pages (no `subtype`), in Markdown.

6. **Link it from the PR.** Replace the body of the PR's `## AI Prompt Log` section with a single line, keeping every other section as it is:

    ```markdown
    [AI Prompt Log](<Confluence page URL>) (OS Hub team only)
    ```

    Use `gh pr view --json body` to read the body and `gh pr edit --body-file` to write it. If the section is missing, add it at the end.

7. **Report** the page link and remind the user of the "For the engineer to complete" boxes on the page.

If the Atlassian connector isn't available, do steps 1–4 without it: ask the user for their developer name instead of calling `atlassianUserInfo`, and skip the `getJiraIssue` check (link the ticket id found in the branch or PR title as usual, or write `No Jira ticket` if there is none). Then give the user the page title and content (including any open sensitive review findings) so they can create it by hand under their developer page ("Prompt Logs — <their name>", creating it under PR Prompt Logs if it's missing), and ask them to put the link in the PR's `## AI Prompt Log` section. Never paste the log into the PR instead.

If the user did not use AI for this work, skip Confluence: the PR's section is `No AI assistance used.`

## Accuracy rules

- List only prompts the user actually sent in this conversation. Do not invent, merge, or reconstruct prompts you can't see.
- Quote each prompt verbatim when you can see it. If a prompt is very long (e.g., a pasted file or log), quote the instruction part and summarize the pasted material in brackets, like [pasted 200-line stack trace from the API service].
- If any part of this session is no longer visible to you (it was summarized, compacted, or happened in another chat), say so plainly in the "Gaps" section rather than guessing.

## Redaction rules

The page is internal to the team, but secrets don't belong in any document. Replace credentials, API keys, tokens, passwords, and private keys with [REDACTED]. Customer and partner names, internal hostnames, and other internal context may stay.

## Page format

Start every page with the header line: links to the Jira ticket and the PR that readers can click straight into.

- Jira link: `https://opensupplyhub.atlassian.net/browse/<Jira ticket>`, built from the real ticket id found in step 1. Never use a placeholder. If there is no ticket, write `No Jira ticket`; if the ticket wasn't found in Jira, write the id unlinked followed by `(not found in Jira)`. The same goes for the table row below.
- PR link: the `url` from `gh pr view`, with the PR number and title as the link text.

```markdown
**Jira:** [OSDEV-1234](https://opensupplyhub.atlassian.net/browse/OSDEV-1234) · **Pull request:** [#<number> <PR title>](<PR URL>)

---

| | |
|---|---|
| **Jira ticket** | [OSDEV-1234](https://opensupplyhub.atlassian.net/browse/OSDEV-1234) |
| **Pull request** | [#<number>](<PR URL>) |
| **Developer** | <developer name> |
| **Date** | <YYYY-MM-DD> |
| **Tool / model** | <tool name and model, if known> |

**Session scope:** <one sentence on what this session covered>

## Prompts
1. **Prompt:** "<verbatim or marked-as-summarized prompt>"
   **Outcome:** <one line: what you produced or changed in response, and whether it was kept, modified, or discarded if you know>
2. ...

## AI-generated content in this PR
<Short bullet list of the files, functions, tests, or docs that were primarily AI-generated, as best you can tell from this conversation.>

## Code review
<Whether oshub-code-review ran in this chat on the final commit, and whether Claude Code's built-in /code-review ran with it. How many findings were fixed, how many were posted on the PR, and how many are below.>

## Open review findings
<Sensitive findings (security, privacy, SOC 2) that were still open when the PR was opened, each with file, line, scenario, and fix. SOC 2 ones keep the "may affect SOC 2: confirm with the SOC 2 owner" label. Write "None" if there are none.>

## Gaps
<Anything you couldn't see or aren't sure of. Write "None" if the full session is visible to you.>

## For the engineer to complete
- [ ] Added prompts from other sessions/tools not visible here
- [ ] Checked for and removed credentials
- [ ] Noted significant human edits to AI-generated code
```

Do not check the "For the engineer to complete" boxes; they are for the user.

## Using another AI tool

Tools that can't load this skill (ChatGPT, Copilot chat, etc.): paste the "Accuracy rules", "Redaction rules" and "Page format" sections into the session where you did the work and ask for the log. Then create the page by hand in the layout above and link it from the PR.
