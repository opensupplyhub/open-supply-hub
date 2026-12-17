---
description: Run right after opening a PR — writes this session's prompts and their outcomes to a Confluence page under PR Prompt Logs and links it from the PR.
argument-hint: (optional) anything to add, e.g. prompts from other sessions
---

Invoke the [`ai-prompt-log` skill](../../.agent/skills/ai-prompt-log/SKILL.md) with arguments: $ARGUMENTS

The skill is the source of truth. This command is a thin wrapper so Claude Code users can trigger it via `/ai-prompt-log`.
