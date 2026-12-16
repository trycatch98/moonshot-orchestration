[English](./README.md) | [한국어](./README.ko.md)

# Moonshot orchestration

`moonshot-orchestration` helps coding agents work together across runtimes.
The **coordinator** leads the work and assigns parts to other agents called **workers**.

Before starting a worker, the coordinator asks **“What observable result could
change the decision?”** If no result would matter, it finishes the required
checks directly.

| Route | When to use it |
| --- | --- |
| Direct | Handle a simple or strictly sequential task without workers. |
| Split | Give 2–4 workers independent parts, then test how the parts work together. |
| Compete | Have 1–3 Main workers test different predictions and one **Moonshot** explorer challenge a core assumption. Compare all solutions using the same checks. |
| Conditional Evolve | Allow one more round only if a specific gap remains, evidence points to a fix, and there is time to repeat all checks. |

**Completed ≠ Verified Pass.** The coordinator checks the evidence, including
whether existing data stayed intact. It can reject every candidate.

## How Orca and coding agents use the skill

`sync.py install` copies the skill and its references into the selected coding
agent's configuration directory. Orca itself does not load `SKILL.md`. The
**coordinator coding agent** running inside Orca, such as Antigravity, Codex CLI,
or Claude Code, loads it.

In `auto` mode the coordinator selects one adapter for the active session.
An adapter is a guide to working in a particular environment.

- **Orca** — When orchestration is enabled, the coordinator loads the guide for
  the installed version at runtime with `ORCA skills get orchestration`.
  `ORCA` stands for the executable selected by the adapter.
- **Native subagents** — Outside Orca orchestration, the coordinator uses the
  coding agent's built-in subagents or teams when available.
- **Single agent** — In solo mode or without parallel tools, one agent runs
  separate experiments in sequence and reports how they were run.

## Quick start

Run these commands from the repository root. For a host other than Codex CLI,
replace `codex` with its target name from the table. Use `--dry-run` to review
the changes before installing.

```sh
python3 scripts/sync.py status
python3 scripts/sync.py install --dry-run --target codex
python3 scripts/sync.py install --target codex
python3 scripts/sync.py status --target codex
```

| Host | Target | Installation directory |
| --- | --- | --- |
| Antigravity | `antigravity` | `~/.gemini/config/skills/moonshot-orchestration/` |
| Claude Code | `claude` | `~/.claude/skills/moonshot-orchestration/` |
| Codex CLI | `codex` | `~/.codex/skills/moonshot-orchestration/` |
| Cursor | `cursor` | `~/.cursor/skills/moonshot-orchestration/` |
| Shared `.agents/` | `agents` | `~/.agents/skills/moonshot-orchestration/` |

With no target, `status` and `install` use `auto` to detect existing configuration
directories. When both Codex and shared directories exist, a fresh install uses only
`~/.agents/skills/` to avoid duplicates. A single existing copy stays in place.
Codex can still find a shared copy after you uninstall the `codex` target.
`status` and `uninstall` warn about remaining copies.

Antigravity also receives `~/.gemini/config/rules/moonshot-orchestration.md`.
Use `--no-rule` to skip rule installation. Any existing rule stays in place.

For each home directory, a local lockfile lets only one `sync.py` process write
at a time. For multiple hosts, prefer one command such as
`python3 scripts/sync.py install --targets claude,cursor`.

## Personal worker profile (optional)

The shared skill stays model-neutral. Run this command to set personal defaults
on this machine.

```sh
python3 scripts/sync.py init-profile
```

This copies the [profile template](./profiles/profile.example.md) to
`~/.config/moonshot-orchestration/profile.md`. It preserves an existing profile
by default. Edit only the settings you need. Keep passwords and API keys out of
the file and never sync it into a shared repository.

| Setting | Default | Meaning |
| --- | --- | --- |
| `runtime` | `auto` | Select an available runtime automatically or choose `orca`, `native-subagents`, or `single-agent`. |
| `max_workers` | `4` | Limit concurrent workers. At `1`, the coordinator delegates to at most one worker and handles the rest directly. At `0`, it works solo. |
| `worker_agent` | `inherit` | Use the current agent or specify a supported agent such as `codex`, `claude`, or `antigravity`. |
| `worker_model` | `inherit` | Use the selected agent's model or specify a model ID from its provider. |
| `worker_effort` | `inherit` | Control how deeply the model reasons. Change this only when you explicitly set `worker_model`. |

To customize the Moonshot explorer, set `moonshot_agent`, `moonshot_model`, or
`moonshot_effort`. All three default to `inherit`. For the same agent, they use
the worker settings. Set effort only with a model. If the prompt or profile
changes the agent, the coordinator clears the previous model and effort. It uses
the new agent's defaults unless you specify a model and optional effort for it.

Each setting follows **user prompt > personal profile > host default**.
For example, asking for solo mode takes priority over a profile that allows
four workers. The coordinator ignores unsupported fields. If a requested model
is unavailable, it reports the problem and never silently substitutes another model.

The coordinator reads the profile once, only after passing the recursion guard
and selecting a route other than Direct.

- **Missing file** — Use the host defaults without a notice.
- **Unreadable, empty, or malformed file** — Report the problem in one line.
  Honor prompt overrides. Work solo unless the prompt explicitly requests workers.
- **Unavailable runtime** — If the prompt requires it, report the problem without
  switching. If only the profile requests it, report it in one line and use `auto`.

## Invoking the skill and enabling automatic routing

In Antigravity, keep the installed `always_on` rule enabled for automatic routing.
Invoke the skill explicitly (`$moonshot-orchestration` or `/moonshot-orchestration`)
when your host hides skill descriptions, for example when Codex CLI uses
`omit_skill_descriptions=true` or Claude Code truncates a long skill list.
Try a request with a measurable outcome.

> Use moonshot-orchestration to compare ways to speed up CSV imports. Keep the
> same rows and error messages. Measure both approaches on the same input.

For project-level routing across languages, add the following to `AGENTS.md`
or `CLAUDE.md`. Feel free to translate it for your team.

```md
Use the moonshot-orchestration skill for design, implementation, complex debugging,
deep review, or optimization when independent deliverables or competing hypotheses
could change the decision. Handle simple questions, concept-only comparisons, and
sequential work directly. Honor the user's choice of solo mode, worker count,
runtime, agent, model, and effort. Treat active worker, teammate, or subagent assignments
as execute-only—never delegate again unless explicitly granted a bounded child budget.
Communicate with and report to the user in the user's language.
```

## Update or restore

Run `python3 scripts/sync.py status --diff` to inspect changes before repeating
the install command. If local edits conflict, review them before using `--force`.
Backups live under `~/.config/moonshot-orchestration/backups/`.

### Restore or uninstall a host installation

Both `restore` and `uninstall` require explicit hosts via `--target` or `--targets`.
They reject `auto` to avoid removing the wrong installation or restoring another
host's backup by accident. To restore the latest Codex CLI backup, run this command.

```sh
python3 scripts/sync.py restore --target codex
```

To restore only the skill for Antigravity without modifying its rule file, pass
`--no-rule` (as long as the backup includes the skill):
`python3 scripts/sync.py restore --target antigravity --no-rule`.

### Recover a personal profile

`init-profile --force` backs up an existing profile before resetting it.
Host `restore` commands leave personal profiles alone. Open
`~/.config/moonshot-orchestration/backups/<timestamp>/profile/profile.md`
and check its contents. Replace `<timestamp>` with the backup folder name.
Save a copy of your current profile if needed, then copy the chosen backup
back to `~/.config/moonshot-orchestration/profile.md`. The command asks before
overwriting an existing file.

```sh
cp -i "$HOME/.config/moonshot-orchestration/backups/<timestamp>/profile/profile.md" "$HOME/.config/moonshot-orchestration/profile.md"
```

## Repository layout

- [README.ko.md](./README.ko.md) is the Korean guide.
- [profiles/profile.example.md](./profiles/profile.example.md) is the template for machine-local settings.
- [skills/moonshot-orchestration/SKILL.md](./skills/moonshot-orchestration/SKILL.md) defines routing, ownership, and worker roles.
- [Verification](./skills/moonshot-orchestration/references/verification.md) explains how to compare results and protect existing data.
- The skill loads one adapter for [Orca](./skills/moonshot-orchestration/references/adapters/orca.md), [native subagents](./skills/moonshot-orchestration/references/adapters/native-subagents.md), or [a single agent](./skills/moonshot-orchestration/references/adapters/single-agent-fallback.md).
- [rules/moonshot-orchestration.md](./rules/moonshot-orchestration.md) is the Antigravity always-on rule.
- [scripts/sync.py](./scripts/sync.py) manages installation, backups, and recovery.
- [evals/validate_repo.py](./evals/validate_repo.py) checks the instructions, links, and [trigger cases](./evals/trigger-cases.json).
- [evals/test_sync.py](./evals/test_sync.py) tests the installer.

## Validate the repository

Run both commands from the repository root.

```sh
python3 evals/validate_repo.py
python3 -m unittest evals/test_sync.py
```
