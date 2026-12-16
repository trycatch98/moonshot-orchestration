# Single-agent fallback

Use this when the user wants solo work or parallel tools are unavailable.
Keep Direct tasks direct. For Split, finish each part in sequence and check
the interface. For Compete, set one deadline and run three separate passes.

1. **Baseline.** Record the starting state, predict a failure, and test the
   simplest plausible approach. Save the evidence and diff.
2. **Moonshot.** Return to the same inputs. Challenge one core assumption.
   Timebox the cheapest experiment that could disprove the alternative.
3. **Compare.** Run a counterexample that separates the predictions and a
   positive control on both. Apply the [verification rules](../verification.md)
   to the selected result. Reject both if neither passes.

Keep competing edits on separate temporary Git branches only when the checkout
is clean. Never stash, switch a dirty user checkout, or copy secrets. When the
working tree is dirty or non-Git, collect read-only comparisons first or use
disposable copies of allowed files with a single writer. Keep only the verified
change in the target. Report the work as sequential passes by one agent. Do not
claim independent review.
