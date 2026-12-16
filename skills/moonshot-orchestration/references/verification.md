# Verification and selection

**Completed** means the worker finished the assignment. A completed investigation
can expose a bug. **Verified Pass** requires evidence that every mandatory check
passed on the candidate and all preservation requirements held. Mark missing or
blocked checks as unverified. A test count alone cannot establish a pass.

## Set a common baseline

- Use the same inputs, environment, commands, and success thresholds for each
  candidate. Record pre-existing failures. Never weaken or skip existing tests,
  relax configuration, or replace expected results to make a candidate pass.
- For a fix, reproduce the failure before the change and pass the same check
  afterward where feasible. Explain any missing half of that comparison.
- Compare existing files, settings, and data before and after. If server behavior
  matters, check that mocks match it and compare actual contents in an authorized
  environment. Say what remains unverified if only a simulation was possible.

## Capture four fields per candidate

| Approach & Hypothesis | Verification Evidence (Before/After) | Counterexamples & Risks | Write Scope / Diff |
| --- | --- | --- | --- |
| Prediction and mechanism | Command or input, observed change, preservation result | Failure case, trade-off, unknowns | Files changed and essential edits |

Keep one short row per candidate. Use anonymous labels when author or role could
bias the comparison. Inspect the diff against the agreed boundaries.

## Find the smallest decisive test

1. For conflicting predictions, derive 1–3 checks where outcomes should differ.
   Record each prediction before running the same checks on all contenders.
2. Include a positive control that should succeed. A failed control makes the
   experiment inconclusive. Keep the full regression suite separate.
3. Retain the **minimal separating evidence set** — the fewest observations that
   explain the choice. Repeat noisy measurements under matched conditions.

For example, two filename allocators both pick 3 after files 1 and 2. If the
requirement is the first free number, files 1 and 3 separate the predictions
of 2 and 4. Also check case, extensions, same-name directories, and whether
earlier files kept their exact contents.

**Optional tie-breaker.** If high-stakes candidates tie suspiciously, try a
plausible but intentionally wrong variant in isolation. If it passes, improve
the check before trusting the tie. Never ship the decoy.

## Decide and verify the result

- **Split** — Require each module's checks and an integration test across the
  shared interface. A passing module alone says nothing about compatibility.
- **Compete** — Exclude candidates that fail or lack mandatory evidence. Pick the
  simplest passing solution within measurement noise of the best. Reject all
  if none qualifies. Treat any combination of edits as a new candidate.
- **Conditional Evolve** — Allow at most one extra round, only when a specific
  requirement or weakness remains, a measured result or counterexample points
  to an actionable fix, and time covers full re-verification. Test the revision
  as a fresh candidate against the baseline and the full regression suite.

Verify the selected result in its final location. Report the decision, the
smallest set of checks that explains it, the positive control, what stayed
intact, and unverified gaps. Separate counts from the behaviors actually tested.
