# A decisive test with frequency and reading error

The first minimum answers what to measure on an exact model with a decision allowance. A lab has a second question. If the reading itself can move by that much, will the experiment still give the same decision? This additional analysis keeps the original circuits, thresholds, test prices and 355 nominal findings. It addresses a stronger question after the original evaluation. It does not change the blind scores.

## Experiment

Use an independent absolute error in transfer magnitude of at most the recipe allowance u at every reading, followed by a decision interval of radius u. The calibrated frequency can differ from the command by any real amount in [−1,1] Hz. The components are held at their listed values. The [separate Ridge proof](PROOF.md) adds component variation for one design.

For each eligible build, search for an integer command whose entire frequency window stays in the specified band. Require the reference to pass throughout the window, and require the candidate to fail on one side of the band throughout the window. This should hold for every allowed error, including an error that moves a reading toward the specification. Find the cheapest such individual setting and the cheapest shared set that covers all feasible builds. Use the scheduling prices and tie rule of the delivered nominal solver. Exclude candidates with no such setting from the coverage target and count them explicitly.

Retain the original commands unchanged, including band-edge commands. Separately check whether those original readings would still pass under the same error model. At an original band edge use the programmed limit even if the actual frequency is one hertz outside. This is an eligibility test, not evidence of a violation beyond a specified boundary. A new probe can be guaranteed after observing an original pass even if a future unit could be blocked by an original check. Count these conditional cases separately.

## Arithmetic

Let g be the model gain. The lowest possible lower edge of the reported interval is max(0, g − 2u) and the highest possible upper edge is g + 2u. For a range from L to U, a robust low failure needs g + 2u < L. A high failure needs g − 2u > U. Passing needs both edges inside [L,U]. Touching a limit cannot prove failure.

First compute an optimistic menu. Any guaranteed probe at h must work at h−1, h and h+1 with twice the guard. A contiguous valid integer run therefore loses one command at each end. Intersection with the reference menu enforces its pass. Compress by coverage and choose the minimum weighted cover. These necessary conditions give a lower bound. A direct star-mesh sweep, a separate price calculation and a separate union optimizer check this bound.

Check each recommended setting on the whole closed interval by polynomial sign bounds. Multiply the squared magnitude comparison by the positive squared denominator. Substitute squared frequency into the resulting polynomial and transform it to the positive half-line as in [the nominal proof](PROOF.md). A sign certificate for the transformed coefficients proves the bound throughout the interval. When inconclusive, split the interval with rational endpoints. Keep a counterexample only at an explicitly evaluated real frequency. Delete a disproved candidate or control setting and solve again. Stop on an unresolved sign check. Matching a feasible upper bound to the menu lower bound proves the reported minimum.

## Scope

The two uncertainty allowances and source stability are assumptions, not a calibration. The standard hardware runner recomputes an effective guard from the capture. A larger effective guard voids the guarantee. Observed pass, failure and uncertainty still use the actual reading and effective guard. The runner neither substitutes an expected verdict for a reading nor changes the thresholds. Unknown layout, temperature, loading, settling, nonlinear behavior and unmodeled component variation remain outside these certificates.
