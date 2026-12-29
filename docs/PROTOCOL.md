# Nullbench evaluation plan

A discovery needs all of the following evidence.

1. The unmodified candidate passes every legacy test. No skipped measurements, exceptions or uncertainty overlaps count as passes.
2. A new, legal experiment violates a stated requirement. The complete measurement interval must lie outside the allowed range. The limit, fixture, cost schedule and uncertainty rule are fixed before searching.
3. A separately implemented analysis repeats the decision. Model agreement, archival observations and independent physical replications have different labels. No simulated trace or user-supplied boolean qualifies as an instrument reading.
4. The added assertion checks the requirement, preserves every legacy assertion and accepts its conforming reference. Replaying the original failure must fail. Changing the contract must invalidate the patch.

## Experiments

* Enumerate a bounded catalogue of instrument settings. Minimize declared repeat cost, break ties by decision clearance and report cheaper experiments. For a shared suite minimize total cost across failures with a coverage certificate. Charge discovery separately. No claim about the cheapest point in a continuum.
* Freeze policy inputs and split by circuit topology before evaluating the challenge. The adaptive agent receives only the public contract, legacy observations and its purchased readings. Compare equal query budgets with simple deterministic and random policies. Show all cases, including already rejected builds, abstentions, controls and misses. Judge with an exhaustive sweep independent of the policy. Report design counts separately from distinct topologies.
* Include at least one externally measured archive, keep its provenance and separate application requirements from vendor guarantees. Count replications only with evidence of distinct acquisitions. Track unavailable and out-of-scope observations explicitly.
* Test the hardware path with simulated instrument exchanges, unsuccessful identity and state checks, bad or missing samples, loss of signal and output shutdown. No live actuation without a named target, a reviewed passive fixture and explicit local arming. Preserve raw acquisitions so another implementation can re-evaluate the decision.

## Release checks

A clean offline rerun should reproduce the machine-readable results. Check the CLI on a new design, the exported tests on passing and failing inputs, the independent numerical results, suite persistence after interruption, the agent protocol, the reader-facing report, and failure behavior for damaged or out-of-scope evidence. Publish the limitations next to the scores.
