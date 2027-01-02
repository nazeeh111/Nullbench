# A jump against which clock?

The [original phase study](FIELD-PHASE.md) compared movement on one pair of gates with six other simultaneous returns. The fixed repeat loader stopped at the first local follow-up. All eight returns are required for that protocol. The follow-ups supply only the two addressed returns, logical lanes 12 and 13. **Every primary repeat comparison remains unresolved.** Missing controls cannot be called stationary.

This amendment retains the [original decisions](../output/field/phase/discovery.json) and analyzes two sensitivities. The earlier reported jump and the authors' interpretation were known. The full scan suggested a half-cycle change in the capture origin. We inspected the extra packet layout, including sample counters, before this amendment. This is exploratory reanalysis of the same [acquisition](FIELD-SOURCES.md), without an independent time standard.

## Competing explanations

A phase is a location on a 48-sample circle. The first captured sample can move between packets. The same physical signal may therefore appear to jump. Compare all 400 adjacent command pairs on the main sweeps. Calculations use integer thousandths of a sample, which specify arithmetic resolution only.

* **Recorded origin.** Add the change in the recorded starting sample to every displacement, then wrap it onto the signed circle. Require the same start on all available lanes within each packet. The consistency check that the starting sample is eight times the trigger cycle minus 456 checks the metadata convention. Both numbers come from the same instrument. Neither is calibrated here.
* **Any compatible origin.** Ignore the counter and consider all 48,000 possible common offsets at the working resolution. Keep only offsets for which at least five of six control lanes move by at most two bins on both edges. On the addressed pair require all four corrected displacements to be at least eight bins in magnitude with a common sign and a range at most three bins. Report a step as **forced** if every compatible offset passes, **excluded** if none passes, **ambiguous** if both are possible, and **inconsistent** when no offset satisfies the controls. The condition assumes that five controls really are stable. Counts of candidate offsets have no probability interpretation.
* **Computation.** Each edge moves by the same additive amount between signed wraps. The range of four unwrapped displacements stays constant within such an interval. Split at each wrap, the two target thresholds and the entry or exit from each control band. One check per integer interval covers every offset. Tests also enumerate individual offsets on adversarial examples.

For the three local up/down runs, examine both directions on all three adjacent command pairs. Use only the sensitivity based on the recorded origin. Reverse descending comparisons before applying the same step rule. Keep all 18 comparisons, highlighting the six at commands 655 and 1,311. Each pair shares observations with other intervals. No participant or trial counts increase by splitting one scan.

A second numerical path expands each byte in time order, searches directly for both transition types, then unwraps around the shortest covering arc. Require exact agreement with the [original bitwise calculation](../tools/field_phase.py), including the four-bin spread rule. Compare the reconstructed primary decisions against the entire original scan digest. A count disagreement or an unrecognized channel set must stop the replay. The reported timing is relative and cannot establish a hardware cause, glitch rate or absence of other discontinuities.

## Reproduce

Run the [corrected analysis](../tools/field_phasecheck.py) with the original measurement bundle. Keep the [initial analysis](FIELD-PHASE.md) unchanged for the discovery record. Its original repeat reader intentionally remains reproducible as a failed check.

~~~sh
python3 -m tools.field_phasecheck --download
~~~

For local replay replace the last option with `--from-dir /path/to/archive`. Use the [timing file layout](FIELD-REPAIR.md). The [amended result](../output/field/phase/verification.json) retains the original trigger-relative classification, the recorded-origin calculation, the conditional range of decisions and the unresolved repeat status.
