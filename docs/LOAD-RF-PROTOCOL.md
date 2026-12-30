# Test a calibration against a standard it never saw

This protocol covers the calibration experiment only. It was pinned locally after development on plane 1 and before retrieving the five measured responses for plane 2. Both sets of ideal responses and the list of source file identifiers were available. The public dataset is open. The local lock documents a development split and lets others replay the code. It provides no external timestamp or guarantee against prior access.

## Material

Use [scikit-rf's tiered one-port example](https://scikit-rf.readthedocs.io/en/latest/examples/metrology/One%20Port%20Tiered%20Calibration.html) and [its data at the chosen revision](https://github.com/scikit-rf/scikit-rf/tree/280c1eed543b533537c0e7e7d3aba9b43590dee3/doc/source/examples/metrology/oneport_tiered_calibration). The notebook describes a waveguide to coplanar waveguide probe, measured first at the waveguide interface and then at the far end. Use each plane separately. Take all 401 rows, 500 to 750 GHz at 0.625 GHz spacing. Read the real and imaginary components of the complex reflection coefficient and keep the paired ideal and measured records in the source order below.

| Plane | Standards | Use |
| --- | --- | --- |
| 1 | ds, load, ro, short | Development, four standards |
| 2 | ds1 through ds5, measured file suffix comma zero | Held out, five standards |

Treat the supplied ideals as exact inputs for this application model. A single unknown fractional linear function maps ideal to observed reflection at each frequency. This is the algebra of the [three-term one-port model](https://scikit-rf.readthedocs.io/en/latest/api/calibration/generated/skrf.calibration.calibration.OnePort.html). Keep each complex output in a closed disk. Ignore cross-frequency constraints. A discrepancy could arise from the ideals, probe repeatability, noise, or the model. The assumed disk sizes below are sensitivity settings. Do not infer the instrument's rated uncertainty, assign physical blame or count frequency points as independent devices.

## Primary comparisons

1. For each plane 2 frequency and each of its five standards, hide that output. Compare three strategies for choosing three of the other four. Use the first three in order, every possible triple with equal weight, and the triple minimizing the sum of the absolute quadratic Lagrange weights at the target, using only ideals. This last rule minimizes first-order amplification for an identity map. It need not do so for the fitted map. Fit by preserving the complex cross ratio. Report absolute prediction error on exactly the same targets. Primary score is median error over 2,005 targets on plane 2. Report the 95th percentile, maximum, wins and ties as well. Round individual errors upward to millionths of absolute reflection and use nearest-rank quantiles.
2. For each of 401 plane 2 rows, bound the least common radius permitting a *single* map consistent with all five standards. Classify feasibility at 0.010 absolute reflection. Also report 0.0001, 0.001, 0.005, 0.025 and 0.050. Preserve every open decision and the widths of the integer brackets. Report median endpoints in consecutive groups of 20 rows, including the final row in the last group.
3. As a separate design comparison, select a single triple per row by minimizing worst predicted amplification across the remaining standards. Compare against using the first three. The targets may change under this design. Keep those scores distinct from the primary comparison.

## Bounds

Each quartet gives a quadratic equation in the four measured complex reflections. Evaluate the magnitude of its residual at the centers. An upper bound on the change at common radius r is the sum of derivative magnitudes times r plus the sum of absolute quadratic coefficients times r squared. If that bound is strictly smaller than the residual, no map can fit. Apply this to all quartets and one weighted combination of the two equations relative to the chosen base. Use integer bisection for the first radius in millionths left open by each test.

For the other direction, interpolate three distinct adjusted outputs and evaluate every measured error, including the anchors. Propose adjustments and equation weights by three local linearizations with 24 iteratively reweighted steps each. Round proposals to a rational grid. Verify both sides using rational arithmetic, rounding square roots outward. Solver convergence is unnecessary for validity. Large residuals or weak proposals can leave a wide interval.

## Artificial fault localization

Use row indices 0, 10, ..., 400. Consider each of the five positions in turn. Add a reflection of magnitude 0.125 along the real or imaginary axis according to the parity of position plus row index divided by ten, reversing sign at odd positions. At each of 0.005, 0.010 and 0.025, include a measured row only when a compatible common map was exhibited before the injection. Repeat the same intervention on a synthetic fractional linear response using the actual ideals at all 41 rows. Coefficients and tie breaks are in the locked code.

Delete one standard at a time. Name a position only if removing it permits a demonstrated fit to the other four, and removing any other one is provably insufficient. Compare with assigning blame to the largest leave-one-out prediction error. Report trial counts, correct, incorrect and ambiguous cases including empty denominators. A correct localization is an injected error recovered in a replay. No historical calibration fault is presumed.

## Replay

Run the following from the source root. Only the optional download reads the pinned public data. The comparison uses derived metrics in the checkout.

~~~sh
python3 -m tools.load_rf --download
~~~

For local files, pass the directory containing the original tier1 and tier2 folders to --from-dir instead. The catalog pins file sizes and Git blob identifiers. No raw calibration traces are included here.
