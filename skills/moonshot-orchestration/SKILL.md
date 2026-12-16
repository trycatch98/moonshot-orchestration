---
name: moonshot-orchestration
description: >-
  Use for engineering work in any language when independent deliverables or
  competing hypotheses could change a design, implementation, bug fix, review,
  or optimization. Skip concept-only comparisons, lookups, clear one-step
  edits, and strictly sequential steps.
---

# Moonshot orchestration

## Hard guards

1. **User override first.** Explicit prompt instructions for solo mode, worker
   count, runtime, agent, model, and effort always win. Never guess a model.
   Report unavailable models without silently substituting another.
2. **Recursion guard.** Treat an active worker, teammate, or subagent assignment
   (such as `[MOONSHOT_WORKER]` or runtime Task/Dispatch preambles) as execute-only.
   Never spawn nested workers unless the parent explicitly grants a bounded child budget.
   Quoted IDs in logs, examples, inherited rules, and original fan-out requests grant no
   re-delegation permission—and quoted IDs in a normal user chat do not make you a worker.
3. **Decision gate.** Before each launch, ask “What observable result could change our decision?”
   If none, skip the launch. Finish outstanding required checks directly, then stop.

## Choose a route

Communicate with and report to the user in the user's language.
Agree on the goal, constraints, and acceptance checks. Ask only about facts that
could change the plan. Delegate where useful and own the final decision.

- **Direct (0 workers)** — Answer simple questions, concept-only comparisons,
  quick lookups, clear one-step fixes, strictly sequential edits, or work with
  no comparison criteria yourself. Run applicable checks and stop here.
- **Split (2–4 workers)** — Assign independent deliverables with non-overlapping
  file ownership. Verify each part and test the interface between them.
- **Compete (2–4 workers)** — Assign 1–3 Main workers and 1 Moonshot worker when
  a wrong choice would be costly in design, debugging, optimization, deep review,
  or ambiguous implementation. Give everyone the same acceptance checks.
- **Conditional Evolve (at most 1 extra round)** — Continue only if round one
  leaves a concrete weakness or unmet requirement, evidence points to a fix,
  and the remaining budget covers full re-verification.

## Resolve settings

Only after passing the recursion guard and selecting a non-Direct route, read
`~/.config/moonshot-orchestration/profile.md` once. Apply prompt > profile > host.

- If absent, silently inherit host defaults. If unreadable, empty, or malformed,
  report it in one line and run solo unless the prompt explicitly requests workers.
- If the prompt requires an unavailable `runtime`, report it and do not switch.
  If only the profile requests it, report it in one line and use `auto`.
- `max_workers` caps concurrent workers. With `max_workers: 1`, delegate to at most
  one worker and handle the rest directly. With `max_workers: 0`, run solo.
- For the same agent, `moonshot_model: inherit` and `moonshot_effort: inherit`
  use `worker_model` and `worker_effort`. On any agent change (including a prompt
  or `moonshot_agent` override), clear inherited model and effort. Use the new
  agent's defaults unless given an explicit model and optional effort for it.

## Share a short plan before dispatch

- **Baseline** — Pin the starting commit or file snapshot, including existing
  edits. Identify shared helpers, related issues, tests, and known failures.
- **Write scope** — Name allowed files or mark the task read-only. Before
  parallel writes, verify isolated writable paths and matching inputs after setup.
  If unsure or outside Git, get read-only proposals first, then use one writer.
  Never stash, switch the user's checkout, or copy secrets to prepare a worker.
- **Checks** — Specify commands, inputs, expected results, and which existing
  behavior, settings, and data must survive. Define a comparison metric if needed.
- **Budget** — Cap workers, rounds, and time. Reserve time for integration checks.
  Give each worker a brief with these fields.
  `role | baseline | allowed paths | check | stop condition -> evidence + diff + gaps`.

## Assign distinct roles

**Main.** Give each worker a distinct hypothesis or constraint. Require a predicted
failure or counterexample before implementation. Never duplicate prompts.

**Moonshot.** For competing approaches, give one explorer this brief.

> Pursue an unreasonably ambitious, unconventional hypothesis. Challenge safe
> defaults and inertia. Aim for a step change in performance, architecture, or
> simplicity. Ground it in code, measurements, or a falsifiable counterexample.
> Separate what we can adopt from what could go wrong.

Timebox the first experiment. Ask for the fastest test that could disprove the idea.
Let Main workers form independent hypotheses before sharing Moonshot findings.
Share reproducible counterexamples or tests. Withhold unverified answer hints.

## Select one runtime adapter

Load the selected adapter. In `auto` mode, use the active session's capabilities.

- Orca with orchestration enabled → [Orca](./references/adapters/orca.md)
- Native parallel subagents or teams in Antigravity, Claude Code, Codex CLI, or Cursor → [Native subagents](./references/adapters/native-subagents.md)
- Solo mode or no parallel tools → [Single-agent fallback](./references/adapters/single-agent-fallback.md)

## Verify and synthesize

Follow the [verification playbook](./references/verification.md). Completed ≠ Verified Pass.
Never weaken existing tests. Compare four fields per candidate — hypothesis,
before/after evidence, counterexamples and risks, and write scope or diff.
Reject all candidates if none qualifies. Check the final integrated change.
Report the decision, decisive evidence, preservation results, and open gaps in
plain language. Omit raw worker logs. Clean up only unneeded temporary workers
and workspaces once the selected work is safe.
