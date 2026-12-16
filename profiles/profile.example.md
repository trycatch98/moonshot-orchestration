# Personal worker profile

Keep your copy at `~/.config/moonshot-orchestration/profile.md` on this machine.
Never sync it into a shared repository or store secrets here.

```yaml
# Precedence: User prompt override > ~/.config/moonshot-orchestration/profile.md > Host default
runtime: auto
max_workers: 4
worker_agent: inherit
worker_model: inherit
worker_effort: inherit

# Optional overrides for the Moonshot explorer only
moonshot_agent: inherit
moonshot_model: inherit
moonshot_effort: inherit
```

The coordinator reads this file once, only after passing the recursion guard
and choosing a non-Direct route. If absent, silently inherit host defaults.
If the file is unreadable, empty, or malformed, report the issue in one line.
Honor prompt overrides. Run solo unless the prompt explicitly requests workers.

## Runtime and worker limit

- `runtime: auto` chooses an available adapter. You can also specify `orca`,
  `native-subagents`, or `single-agent`. If the prompt requires an unavailable
  runtime, report it without switching. If only this profile requests it,
  report it in one line and fall back to `auto`.
- `max_workers` caps concurrent workers. With `max_workers: 1`, delegate to at
  most one worker and handle the rest directly. With `max_workers: 0`, run solo.

## Agent, model, and effort

Workers inherit host settings by default. Choose a supported `worker_agent` such
as `codex`, `claude`, or `antigravity`. Use the provider's model ID for
`worker_model`. Set `worker_effort` only with an explicit `worker_model`.
The same rule applies to `moonshot_effort` and `moonshot_model`.

- For the same agent, `moonshot_model: inherit` and `moonshot_effort: inherit`
  use `worker_model` and `worker_effort`, respectively.
- On any agent change, clear the previous agent's model and effort. For example,
  if the prompt changes agents without naming a model, or `moonshot_agent` differs
  from `worker_agent` with `moonshot_model: inherit`, use the new agent's defaults.
  Only apply a model and optional effort explicitly specified for the new agent.

Ignore unknown or unsupported fields. If a requested model is unavailable,
report it. Never silently substitute a guessed model.
