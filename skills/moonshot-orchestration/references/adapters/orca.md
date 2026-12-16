# Orca adapter

Works with any Orca version that supports orchestration (verified on Orca 1.4.311).
Always load the version-matched guide via `ORCA skills get orchestration`.

Select this adapter only when the active session supports Orca orchestration.
An `orca` binary on `PATH` alone is insufficient. A dispatched worker follows its
preamble and finishes with one `worker_done`. The steps below are for the coordinator.

## Use the resolved settings

Reuse the settings resolved in `SKILL.md` for every start. The coordinator reads
`~/.config/moonshot-orchestration/profile.md` once, only after passing the
recursion guard and selecting a non-Direct route. If absent, silently inherit
host defaults.

- If the profile is unreadable, empty, or malformed, report it in one line.
  Honor prompt overrides. Run solo unless the prompt explicitly requests workers.
- If the prompt requires an unavailable `runtime`, report it without switching.
  If only the profile requests it, report it in one line and use `auto` to
  select an available adapter. For example, a plain terminal may lack Orca.
- `max_workers` caps concurrent workers. With `max_workers: 1`, delegate to at most
  one worker and handle the rest directly. With `max_workers: 0`, run solo.
  Skip all starts in solo mode.

## Resolve once

Replace `ORCA` in every command with the first applicable executable. Quote
paths with spaces. Never fall through to another build after an error.

1. The value of `ORCA_CLI_COMMAND` when set.
2. `orca-dev` in a development checkout with `ORCA_DEV_REPO_ROOT`.
3. `orca-ide` on Linux outside Orca-managed terminals. Bare `orca` can launch a screen reader.
4. `orca` elsewhere.

Fetch the matching guide once and load its parallel launch patterns for POSIX
and PowerShell. Pin every local start, list, Run, and Task creation to
`--environment local` so a paired server cannot become the accidental target.

```text
ORCA skills get orchestration
ORCA skills get orchestration --reference references/parallel-start.md
ORCA project setups --environment local --json
git rev-parse --is-inside-work-tree --show-toplevel
```

## Prepare each start

Match the project path to the Git root before choosing a workspace.

- **Shared reads or a non-Git folder** — Use `--worktree current`. Allow at
  most one writer with read-only peers. Never add creation flags such as
  `--name`, `--base-branch`, `--repo`, `--setup`, `--display-name`, or `--comment`.
- **Concurrent Git writers** — Use `--worktree new-child --name <short>` per
  writer in a confirmed Git repository. Let Orca create the worktrees. Because
  repo setup hooks may run alongside agent startup, verify matching inputs after
  setup completes. Never stash, switch the user's checkout, or copy secrets.
- **Agent** — Apply prompt > personal profile > host. For the same agent,
  `moonshot_model: inherit` and `moonshot_effort: inherit` use `worker_model`
  and `worker_effort`. On any agent change, clear the previous model and effort.
  If the prompt changes agents without a model, or `moonshot_agent` differs
  from `worker_agent` with `moonshot_model: inherit`, use the new agent's defaults.
- **Model and effort** — The prompt and user-authored `profile.md` count as
  explicit user configuration for `--model` and `--effort`. Pass only values
  explicitly set for the selected agent, including same-agent worker settings
  inherited by Moonshot. Omit host defaults. `--effort` requires `--model`.
  If Orca or the target agent rejects the model or effort, report the rejection.
  Never guess a model or silently substitute one. When reusing `--terminal`,
  omit `--agent`, `--model`, and `--effort`.
- **Spec** — Use a file tool to write one UTF-8 spec per worker in a private
  temporary directory outside the repo. Start every spec with
  `[MOONSHOT_WORKER] Do only this assignment. Do not delegate. Return evidence to your parent.`
  (Orca's injected preamble still governs worker reporting). Pass `--spec-file`
  and a short `--task-title`. Use `--body-file` for long messages. Never use
  heredocs (`<<`) or here-strings (`<<<`).

Adapt this local start to the workspace and shell pattern above.

```text
ORCA orchestration worker-start --environment local --agent <agent> --worktree current --task-title "<title>" --spec-file "<absolute-path>" --json
```

## Launch together and yield

Start the group in **one shell command**. Capture stdout, stderr, and the exit
code separately for each start. Wait for the launch commands to return. Read
every receipt, even on failure. Record `runId`, `taskId`, and `dispatchId`.
Follow `next` and inspect `failedStage`. For a missing or truncated receipt,
first run `ORCA orchestration worker-list --environment local`. Never restart blindly.

After handling receipts, **end your turn**. Orca wakes you. Never poll or run
watch or check loops. Run a one-off `check` only when the wake message requests it.

## Send deliberately

Address a worker with `ORCA orchestration send --to dispatch:<id> --subject "<topic>" --body "<message>"`.
The defaults are `--type status` and `--delivery queue`. A queued send to a
settled worker reopens it as a follow-up Task. Check the receipt for the new IDs.
Plain unthreaded worker status and `task-update --note` never wake the coordinator.

| Intent | Action |
| --- | --- |
| Reach an idle local worker only | Add `--type handoff --delivery immediate`. Busy, held, or settled workers refuse it. Never fall back to queue automatically. |
| Urgently redirect a busy worker | Add `--type handoff --interrupt`. Check whether it interrupted or delivered ordinary mail. Never combine with `--delivery immediate`. |
| Accept a queued follow-up | Add `--type handoff`. Count a reopened Task against the budget and track it through completion. |
| Answer a worker question | Use `ORCA orchestration reply --id <msg_id> --body "<answer>"`. If waiting on the user, first send a holding message with `--thread-id <msg_id>` to that worker. |

## Recover and close

- If a start, send, or reply fails, preserve its input and follow the printed
  recovery instructions. For failed starts load `ORCA skills get orchestration --reference references/recovery-and-cleanup.md`.
- On `stopReason=lost`, inspect `ORCA orchestration worker-show --dispatch <id>`.
  If `liveness=unverifiable`, stop autonomous recovery, messaging, retry, and
  release. Report the uncertainty. Silence or a timeout cannot prove exit.
- Three consecutive Dispatch failures in one retry chain trigger `circuit_broken`.
  Stop automatic retries and report it. Never bypass it with a new Task or Run.
- `worker_done --outcome succeeded` includes completed investigations that found
  bugs. Inspect evidence before accepting work. A worker's own failed report
  does not advance the breaker.
- `worker-show --full --json` lacks token and cost counts. Cap worker count,
  rounds, elapsed time, and summary length.
- After selection, respect `keepOpenByDefault`, `autoReleaseAt`, and chats the
  user kept. Let automatic release run. For unneeded, settled, managed workers
  only, use `ORCA orchestration worker-release --dispatch <id>` when needed.
  Never blindly delete worktrees or kill arbitrary terminals.
