---
trigger: always_on
---

# Moonshot orchestration

- User override first. Honor explicit prompt instructions for solo mode, worker count, runtime, agent, model, and effort.
- Recursion guard. Treat an active worker, teammate, or subagent assignment (such as `[MOONSHOT_WORKER]` or runtime Task/Dispatch preambles) as execute-only. Never trigger orchestration again unless the parent explicitly grants a bounded child budget. Quoted IDs in user logs do not make a normal chat a worker.
- For substantive design, implementation, complex debugging, deep review, or optimization, use `moonshot-orchestration` when independent deliverables or competing hypotheses can change the decision.
- Skip the skill for simple questions, concept-only comparisons, quick lookups, clear one-step edits, and strictly sequential changes.
- Communicate with and report to the user in the user's language.
