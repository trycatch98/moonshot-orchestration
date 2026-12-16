# Native subagents and teams

Use the host's enabled tools and the settings already resolved in `SKILL.md`.
Apply prompt > personal profile > host. Ignore unsupported keys.

- For the same agent, `moonshot_model: inherit` and `moonshot_effort: inherit`
  use `worker_model` and `worker_effort`, respectively.
- On any agent change, clear the previous model and effort. If the prompt
  switches agents without a model, or `moonshot_agent` differs from `worker_agent`
  with `moonshot_model: inherit`, use the new agent's defaults. Only pass a model
  and optional effort explicitly specified for that agent.
- If the host rejects a requested model or effort, report it. Never guess a model.

Start every initial and follow-up worker assignment with this line, even when
workers inherit global rules. Disable worker delegation tools when supported.

> `[MOONSHOT_WORKER]` Do only this assignment. Do not delegate. Return evidence to your parent.

## Dispatch in one turn

Send independent assignments together where supported. Give each worker its own
brief, baseline, allowed paths, checks, and deadline. Record the worker ID and
workspace for each. Use the host's completion event or blocking wait. Avoid
polling when the host can wake you.

| Host | How to delegate |
| --- | --- |
| [Antigravity](https://antigravity.google/docs/subagents/) | Use `invoke_subagent` for distinct roles or [`run_workflow`](https://antigravity.google/docs/sdk/workflows/) for a repeatable batch when available. Choose `branch` for isolated Git edits. |
| [Claude Code](https://code.claude.com/docs/en/sub-agents) | Use Subagents for independent reports or [Agent Teams](https://code.claude.com/docs/en/agent-teams) when enabled and peers need to coordinate. Keep competing hypotheses private initially. |
| [Codex CLI](https://developers.openai.com/codex/subagents/) | Request one subagent per brief. Collect results by agent ID and give each writer an explicit working directory. |
| [Cursor](https://cursor.com/docs/context/subagents) | Assign independent subagents for analysis. For parallel edits, give each writing agent its own worktree and inspect its diff before integration. |

## Isolate writes

Read-only workers can share a workspace. In a non-Git folder use one writer at
a time with read-only peers. Review tests for side effects before sharing a folder.

For concurrent Git edits, prefer isolated host workspaces. Otherwise run
`git worktree add -b <temporary-branch> <unused-path> <baseline-commit>` per writer.
Use unique branches and paths outside the working tree. A commit omits uncommitted
edits, untracked files, and local build caches, so verify isolated writable paths
and matching inputs after setup. Never stash, switch the user's checkout, or copy
secrets to prepare a worker. If `git worktree add -b` fails, inspect whether a
partial branch or directory was created before retrying—never force-delete.
If isolation or input parity is uncertain, collect read-only proposals first and
apply edits with one writer.

## Share evidence and close

After independent predictions, turn early Moonshot findings into a follow-up
on the next turn. Send the input, expected behavior, observed failure, and
reproduction command. Avoid interrupting active work to suggest a solution.

Review results, merge only selected changes, and verify the integrated result.
Close temporary agents. For worktrees you created, confirm no needed edits remain,
then use `git worktree remove <path>` and `git branch -d <temporary-branch>`.
Preserve unmerged work if cleanup is refused. Never force deletion.
