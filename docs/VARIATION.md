# A harder test for the new circuit designs

This follow-up asks which structural failures remain unavoidable when the added parts differ from their nominal values. The original [selection](RECHALLENGE.md) and its ten survivors are known. Use those ten without replacement, including Ridge as a pilot. Do not relabel this as a blind evaluation. The [exhaustive catalogue](ENUMERATION.md) contains some of the same designs.

## What varies

Keep the parent network and its output loading fixed. Allow the **new branch** to vary simultaneously and continuously over the following closed intervals. The percentages are study choices, with no claim about a part supplier.

| Quantity | Permitted variation |
| --- | --- |
| Effective series resistance including loss | ±5% |
| Inductance | ±10% |
| Capacitance | ±5% |
| Actual frequency | ±1 Hz from the command |
| Error of measured voltage ratio | Up to the stated reading allowance in either direction |
| Decision interval | One additional allowance on either side of the reading |

Every retained test must still run. A candidate whose previous readings could stop passing can receive a **conditional** recommendation after an observed pass. Report it separately from a design guaranteed to pass the existing tests. Apply the original mask at old band edges as in [the fixed-component study](RESERVE.md). An extra command must stay inside one band over the entire frequency window. It must pass the reference and fail the candidate for every allowed value. A touch is insufficient for a failure. No setting means no unconditional extra rejection within the allowed experiment menu.

## What to measure and publish

Use the original acquisition price with the earlier tie ordering by higher frequency and then profile name. Test every permitted profile. Return all intervals of guaranteed commands, the lowest attainable price or the absence of a test, the installed eligibility check and the outcome under the original minimum command. Preserve the installed suite in any extension. Verify independence of all prior checks from the design identifier.

Do not infer the interior from a sweep of endpoints. Bound the full continuum of resistance, reactance and frequency. Validate the result separately on explicit networks, including corners, interior values and both attachment types. A numerical sample can falsify an asserted guarantee. It cannot prove the guarantee. Stop on an unresolved sign. The work remains a test of a linear model. Tolerances of the existing components, settling, contact resistance outside the stated loss, heating and stray elements still need physical characterization.
