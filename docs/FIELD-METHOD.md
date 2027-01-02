# What makes a test decisive?

A failure statement has three parts. Specify the behavior that matters, give the uncertainty or nuisance parameters the design may choose in its favor, and find an observation that still falsifies the behavior. A repeat is a new physical measurement. A cost proof needs a reason every cheaper test fails.

## Four readings and a missing observation

An affine decoder estimates the sent command by multiplying the measured mean by a gain and adding an offset. The two endpoint measurements determine one such line. Ruling out just that line would leave the possibility of a better adjustment.

For three points, any line predicts a middle response by interpolating the two ends. Suppose the reported input coordinates are x₁, x₂ and x₃ and each can move by u. In order to score a triple the intervals must be strictly ordered. The interpolation weight is the middle distance from the first reading divided by the full span. It changes most when both ends move together in one direction and the middle moves the other way. Its displacement is at most 2u divided by the full span.

Multiply that displacement by the reference span and subtract the result from the absolute discrepancy between the middle reference and its linear interpolation. Divide the remainder by two. This accounts for moving both the middle and the interpolated reference toward each other. Finally subtract the reference error allowance. The result, rounded down, is an error floor for **every** line, including a new line fitted after seeing all measurements.

The [numerical proof](../tools/field_linear.py) also checks candidate intercepts independently. At a nonnegative slope, an uncertain observation permits an interval of intercepts. The largest lower endpoint must not exceed the smallest upper endpoint. Comparing every lower endpoint to every upper one leaves only upper and lower bounds on the slope. Their intersection is checked with exact fractions.

The search chooses the two internal settings that maximize the weakest of the four triple bounds. Each retained triple has to reject. Fitting any pair remains possible. With only one added setting, erasing it would leave the acceptable endpoints. Thus the **two added settings** have minimum count under the one-loss objective. A measurement with a systematic common error outside the assumed boxes is not covered.

## Repair and independent arithmetic

The first repair uses 32 address regions with 128 raw codes per region. It seeks the fewest consecutive groups, fitting each with a separate line. The favorable test above asks if some coordinate in each uncertainty interval could work. The repair must work for **every** coordinate. At a boundary, both intersecting pieces must accommodate that record. This is a conservative design rule because the whole uncertain interval is fitted to each intersected segment.

Feasibility is inherited by subranges. A longest feasible first group can replace the first group of any optimum, absorbing any completely covered groups and leaving a feasible suffix. Repeating gives minimum segment count under that rule. Bisection in thousandths of a command minimizes training radius at this count. Independent lines may jump at an address boundary.

The [monotone follow-up](../tools/field_fixed.py) uses the sum of 64 codes. Let d be that sum minus 196,608. Multiply d by 35 below zero or 22 otherwise, divide by 128 rounding toward negative infinity, add 54,107 and clip to 0 through 65,280. Divide the output by 256 to obtain a command estimate. The common anchor makes downward jumps impossible. Input means in published decimal form are rounded to the nearest sum tick and clipped to the legal domain. The sum is the interface. Archived values need not themselves be exact multiples of 1/64.

For each of 31 possible split addresses, each denominator 2⁰ through 2¹² and integer slope numerators 0 through 4,095, the two sides constrain the allowable shared anchor. Search for an unclipped training error at most 512 output ticks, minimizing the denominator exponent first, then the maximum error, then the split and coefficients. A difference between two constraints on the same side bounds the slope before enumeration. The independent [native check](../tests/field-decoder.cpp) omits that pruning. It found no feasible shape below exponent seven, then one slope pair at slot 24 with an allowed anchor from 54,103 through 54,111. This is an implementation cost model. It does not establish minimum compiled size, execution time or energy.

## Sparse charge test

For a trajectory with rising timestamps and a validated early screen, take the first loaded observation whose terminal voltage plus 5 mV falls strictly below 2.7 V. Count all elapsed time from record start to that event. An upper bound below the required charge is a rejection certificate. An upper bound that overlaps the limit means hold. It cannot establish a pass.

The [original discovery](FIELD-CELL-PROTOCOL.md) used a battery-current integral and a bounded uncertainty in turn-on. The [sparse test](../tools/field_sparse.py) separately assumes a fixture-enforced current ceiling of 105% of nominal. It assigns this ceiling to all time before the first loaded reading and to every unmeasured post-screen current. The installed early observations remain free. Terminal voltage monitoring, timing and the early current measurements are still necessary.

Under piecewise-linear interpolation, twice the trapezoidal area is a weighted sum of the sampled currents. Each interior weight is the sum of its adjacent durations. At the edge count just the included interval. Replacing a missing current with a measured one saves its weight multiplied by the gap from the ceiling to the smaller of that ceiling and the measurement plus 20 mA. These gains are nonnegative and additive. No choice of k readings saves more than the sum of the k largest gains.

The program uses integer microamps and milliseconds. Divide twice the area by 7,200,000 to obtain microamp-hours, scale time by 1.0005, and round the upper bound upward. The test requires strict inequality even after rounding. A [second algorithm](../tools/field_budget.py) distributes each interval's duration to the endpoints, forming the entire price curve. The minimum and the best cheaper bound must match. The guarantee is for this interpolation and ceiling model at the measured crossing. Choosing a sample list using the full trace is retrospective. Only replay on later traces tests transfer of the list.

## Shared masks and missing readings

The [retrofit](../tools/field_portfolio.py) numbers offsets after the last early-screen sample, starting at one. An offset after the actual crossing costs no measurement on that run. List length prices the configured schedule, even when a particular trace stops early. For a single run, allowing one post-screen current to disappear removes the largest selected gain. For any fixed list length, the sorted list of the largest gains still maximizes the guaranteed sum after that deletion.

Take the largest of the individual minimum lengths as a lower bound on a shared list. Try lists based on difficult runs, including ranks by a weighted sum of the two most constraining runs. When necessary add a reading directed at a still-failing run, then eliminate unnecessary choices. Independently check the actual resulting list against **every** allowed deletion on each run. The lower bound certifies minimality only when the constructed length matches it. A larger list must be reported as bounded. Impossibility requires a specific trace on which even all readings fail. This method found matching bounds on the following known traces.

| Limit | Current | Discharges | Minimum | With one loss | With idle record | Idle record and one loss |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1.4 Ah | 1 A | 87 | 124 | 125 | 103 | 104 |
| 1.4 Ah | 2 A | 309 | 239 | 240 | 209 | 210 |
| 1.4 Ah | 4 A | 30 | 0 | 0 | 0 | 0 |
| 1.6 Ah | 2 A | 3 | Infeasible | Infeasible | 172 | 174 |
| 1.6 Ah | 4 A | 330 | Infeasible | Infeasible | 102 | 103 |

The extra idle assumption requires independent evidence that current was at most 70 mA up to the last unloaded sample. No such continuous bound is supplied by the archive. This is a conditional value-of-information calculation. Across the five idle-record schedules the code explicitly checked 76,354 possible single losses. A zero indicates no additional current after the early screen.

Without that extra information, discarding individually impossible traces leaves 756 of 759 coverable histories at one loss. The discarded cases are B0036 discharges 190 and 192, and B0033 discharge 63. They remain in every denominator. The [separate test cohort](FIELD-EXTERNAL.md) used the appropriate partial schedules. The [original fixed-list study](FIELD-RESULTS.md#a-smaller-test) chose the first trace's mask in each block without refitting on its two repeats. Do not mix these costs.

## Other experiment menus

* [Two-tone policy](FIELD-PAIR.md). One positive frequency leaves two unconstrained series-fixture terms. Contrasting two frequencies cancels both under the specified model. Exact rational sums compare three periods per tone. A [second enumeration](../tools/field_frontier.py) reproduces the entire price frontier.
* [Impact detector](FIELD-SPIN-PROTOCOL.md). A frequency is a conditional indication. High response on neighboring sensors can contradict localization. The [streaming policy](FIELD-WATCH.md) buys the shortest successful prefix in its finite menu.
* [Orthogonal sensors](FIELD-TWIN.md). For each proposed length, evaluate the least favorable target window against the most favorable window on each control, allowing independent offsets. This excludes every shorter menu entry on the chosen three-record history. On a later file, test the original planned prefix and both axes without retuning. [The retry](FIELD-RESERVE.md) has a separate design margin and confirmation.
* [Agent deadlines](FIELD-AGENT.md). Assay count and modeled sinusoid exposure are separate. Comparing policies by assay count alone gives the fixed schedule the benefit of free timing and ignores the feedback policy's tone cost.
