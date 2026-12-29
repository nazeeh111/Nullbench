# Designing for a moving resonance

A cheap experiment can be a poor bench choice. For all 2,076 structural failures, **none of the cheapest individual nominal settings** remains guaranteed with the additional errors in the [tolerance study](VARIATION.md). That result concerns the particular minimum for each model. A shared setting bought for a different purpose may be better placed.

## An example where four checks miss a real design point in the model

[Open the interactive example](../README.md#try-the-lab). The matching circuit has three original and three previously added checks. Add a series branch from the output to the input, nominally 220 Ω, 100 mH and 1.5 nF. Allow ±5% effective resistance, ±10% inductance and ±5% capacitance independently. Hold the rest of the circuit fixed. The first experiment chooses the cheapest fixed set that catches the eight extreme combinations and the nominal point. It needs four additional probes.

Now set the three parts to 216.92 Ω, 97.2 mH and 1.479 nF. All ten checks pass. The branch peaks between probes in a band that permits 0.340 to 0.600 V/V.

| Four-test proposal | Measured in simulation | Six-test proposal | Measured in simulation |
| ---: | ---: | ---: | ---: |
| 14,246 Hz | 0.45272 | 14,107 Hz | 0.45711 |
| 13,534 Hz | 0.57197 | 13,669 Hz | 0.51754 |
| 12,828 Hz | 0.56954 | **13,263 Hz** | **0.68490** |
| 12,190 Hz | 0.48643 | 12,885 Hz | 0.58453 |
| | | 12,533 Hz | 0.51751 |
| | | 12,190 Hz | 0.48643 |

The quick allowance is 0.012 V/V. The failure is clear even at the lower endpoint of the reading. The four and six are competing proposals from the same installed six checks. If the four have already been deployed, keep them. The [adaptive rehearsal](../output/installed/summary.json) does exactly that.

~~~sh
python3 -m nullbench check output/sequence/interior/case.json interior --suite output/sequence/interior/four.suite.json
python3 -m nullbench check output/sequence/interior/case.json interior --suite output/sequence/interior/six.suite.json
python3 -m nullbench check output/sequence/interior/case.json reference --suite output/sequence/interior/six.suite.json
~~~

The expected exit codes are 0, 1 and 0. To synthesize a sequence for a case with an added R, L and C, use the following command from the source root. The second invocation verifies the recorded proof and exports.

~~~sh
python3 -m tools.portfolio output/sequence/match/case.json --suite output/sequence/match/before.json --out build/match
python3 -m tools.portfolio output/sequence/match/case.json --suite output/sequence/match/before.json --out build/match --check
~~~

Use the case of the nominal branch when asking about a production tolerance box. Starting with an interior unit instead would center the tolerance box on that unit. A new case must have the original circuit followed by a series R, L and C, in that order, on two fresh internal nodes. The public command accepts integer percentage half-widths with --r-pct, --l-pct and --c-pct and a nonnegative integer --source-hz radius. The proof method can stop on a hard case. A stopped search certifies nothing. Only a verified obstruction marks a task infeasible.

## What a guaranteed single setting means

The [complete study](../output/variation/index.csv) uses every nominal structural miss. Each command must stay within one legal band as its true frequency varies continuously by ±1 Hz. The measured magnitude may differ by up to the acquisition allowance. Grading it then uses the same allowance again. This requires twice the allowance of separation. The control must pass throughout that window. For old tests at a band edge we use the programmed threshold as in the [error study](RESERVE.md).

| Group | Designs | Interpretation |
| --- | ---: | --- |
| Guaranteed | 524 | Every installed check passes throughout the component box. A fixed additional command forces rejection. |
| Conditional | 703 | A fixed command forces rejection. An original pass must be observed because it is not assured across the entire box. |
| No such command | 849 | Every one-setting proposal can miss somewhere. Multiple settings may still work. |

Among 1,227 feasible single tests, the extra expense over the individual nominal minimum ranges from 25 to 380,789 microseconds. The median increase is 998 microseconds. Errors larger than assumed in this model can change the result. The instrument software uses the observed effective guard. It never substitutes the modeled classification.

## Why a single command covers the full box

Use the [port identity](CENSUS.md). Write j for the imaginary unit and let ω denote angular frequency. The added impedance is W = R + jX, where X = ωL − 1/(ωC). At a fixed positive frequency, X increases with both L and C. Therefore R and X independently occupy an exact rectangle. Its endpoints come from the component limits.

For a gain threshold g, compare |NW + eZ|² with g²|DW + Z|². A positive squared denominator follows from the verified nonzero D, nonnegative real output impedance and positive R. Flip the sign if a lower gain is desired. The difference is a quadratic of the form

~~~text
A (R² + X²) + B R + E ω X + D₀
~~~

The coefficients depend polynomially on ω². There is no term in RX. Consequently the minimum in each coordinate occurs at an endpoint or, when the parabola opens upward, an interior zero of the derivative. Checking corners alone can miss the minimum. Use the derivative signs at each end to select the extra comparisons. Repeated comparison polynomials can be discarded. When the extremum lands on a boundary, the boundary comparison already covers it.

Multiply the inequality by ω² and use the coordinate Y = ωX = ω²L − 1/C. Its bounds are linear in ω². Clearing the positive denominators reduces each comparison and its derivative guards to polynomial signs in squared frequency. The [implementation](../tools/branch_box.py) uses integer arithmetic with the [declared angular constant](../nullbench/forest.py). It proves whole frequency intervals when possible and otherwise subdivides. A touch cannot prove a failure. A claimed range of commands covers all the intervening actual frequencies in each command window. Strong failure must be on a consistent side by continuity.

The [independent C++ calculation](../tools/tolerance.cpp) uses complex nodal equations and differentiates the squared gain along four rectangle edges. It also tests for an interior zero of the numerator. For fixed frequency the transfer is a fractional linear map of W. A nonconstant analytic map with no poles cannot have a strict interior maximum of its magnitude or a positive interior minimum. The separate code tests offsets −1, 0 and +1 Hz. On this population its necessary conditions gave the same command intervals and earlier eligibility flags as the full polynomial proofs. There were 165,070,276 profile evaluations. Sampling those three frequencies alone would not prove anything between them. See the [numeric comparison](../output/variation/numeric-summary.json).

## Why six suffice, and why cheaper combinations fail

Resistance, inductance and capacitance belong to one fixed unit for all probes. Frequency and observation errors can differ per measurement. It is enough to prove that for each possible unit at least one command must reject it. If a particular unit has no unavoidable rejection in a proposed list, independent offsets can leave every reading inconclusive or passing.

1. For each of nine initial units, find all commands forcing a failure over the closed source window. Optimize a minimum-price shared set on that finite sample.
2. Use changes in complex voltage along edges of the component domain to suggest units the schedule misses. Accept a new unit into the proof only after exact verification. Reoptimize. Every solution over the full domain must also solve this finite problem. Its minimum gives a lower bound.
3. Cover the rectangle in inductance and reciprocal capacitance by splitting along lines of constant resonant frequency. The splitter uses both closed sides of each line, so it leaves no holes. The resistance interval stays complete. At fixed squared angular frequency y, the quantity yL − 1/C reaches its endpoints at vertices of each polygon. The minimum of those linear functions is concave in y and the maximum convex. The chords between the endpoints of a command window enclose every value throughout that window.
4. Prove one selected command on each entire subregion with the quadratic test above. A candidate is certified only when this feasible schedule and the finite lower bound have exactly the same charge. This proves minimum cost among fixed commands. It does not optimize a decision tree that changes its next query after seeing the result.

| Network | Units forcing the price bound | Regions checked | New probes | Additional time |
| --- | ---: | ---: | ---: | ---: |
| [Match](../output/sequence/match/cover.json) | 73 | 52 | 6 | 541.888 ms |
| [Tank](../output/sequence/tank/cover.json) | 73 | 53 | 6 | 506.656 ms |

The proof covers both of the preliminary designs where no single setting worked. Across the [ten selected designs](../output/sequence/summary.json), eight have guaranteed prior passes and two require an observed pass. The total is 20 new settings. At 400 explicit realizations plus controls, ngspice replayed 13,353 frequencies across 410 decks. All 400 had a decisive covered setting across the three sampled offsets, while only 391 had assured installed passes at those samples. The proposals optimized on the original nine points lacked that decisive failure on 94 of the 400 units. In five of those cases all additional corner probes passed at nominal frequency without reading error. The 400 units were chosen to stress the proof, so these figures are not field probabilities. [Validation record](../output/sequence/validation/summary.json).

## Which upgrade to install

The [combined scheduler](../tools/schedule.py) addresses the entire structural catalogue using **single-setting guarantees per design**. It requires a nominal detection on each of the 849 remaining cases. It requires a stronger detection on every one of the other 1,227. It does not assume that one setting works for all 1,227 designs, or require the costlier multi-setting proofs from the separate ten-design study.

The minimum-price cover is first computed in microseconds. A second cover is solved with record count as the price. Each capture has 80 records of capacity, reduced by all original measurements that must be repeated. Add the unchanged installed records to the minimum extra record count, divide by remaining capacity and round up to get a lower bound on capture files. The actual schedules attain the minimum bill and that lower bound in every family. This certifies the price with repeated startup measurements included. For a catalogue where those bounds do not coincide the code stops without claiming an optimum.

| Choice from the first 32 saved additions | New settings | Total scheduled time across families |
| --- | ---: | ---: |
| Nominal obligations only | 123 | 35.827859 s |
| First install the nominal 123 and then cover attainable tolerances | 206 | 57.222866 s |
| Solve both obligations together before extending | 153 | 48.791575 s |

The [combined plan](../output/schedule/summary.json) uses 598 additional records and 826 including original checks and earlier additions across 17 files. Its incremental measurement charge is 29.323413 seconds. Planning the two objectives together saves 8.431291 seconds. If the 123 additions have already been adopted, retain them and use the extension. All times here use the scheduling model. No wall time was measured on a physical bench.
