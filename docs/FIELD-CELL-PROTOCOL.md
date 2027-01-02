# Can a cell that looks charged still fail its documented capacity criterion?

## Before opening the test records

Use the [NASA Ames Li-ion Battery Aging Datasets](https://data.nasa.gov/dataset/li-ion-battery-aging-datasets). The source describes a testbed measuring voltage, current, temperature and impedance on commercial cells. A [pinned mirror of the level-5 files and series notes](https://github.com/devhaaana/nasa-battery-aging-dataset/tree/c881323a09dfa4c8f7405945ac7c81480b5f4307/data) supplies the measurement data. [File identities](../bench/field-nasa.json) cover the whole mirror's data and notes. They verify bytes against the named mirror. They do not authenticate the archive's chain of custody.

Only B0005 was opened for development. All per-series notes and the file catalog were available. The test set consists of the other 21 cells with an explicit capacity stopping criterion in those notes. Use 1.4 Ah for 6, 7, 18, 41–48 and 53–56. Use 1.6 Ah for 33, 34, 36 and 38–40. Leave out 25–32 because their individual series descriptions do not state a capacity stopping rule. Leave out 49–52 because the experiment was interrupted. These exclusions were fixed using documentation alone.

This is a local precommit before opening the other measurement files. Both the analyst and software can see the public catalog. The data are historical and some records are widely studied. This procedure gives a reproducible project holdout. It is not an external preregistration, a guarantee of novelty or a claim that nobody has previously seen these cells.

## Unit of analysis

Use each discharge in acquisition order. Keep physically different discharges separate. Assign by cell, recorded ambient temperature and nominal current inferred from the first loaded battery-current sample within 140 mA of 1, 2 or 4 A. Unrecognized currents stay in an ineligible group. Within each group form consecutive, nonoverlapping triples. The first discharge is the discovery run. Reserve the next two as fresh repeats irrespective of their outcomes. A trailing one or two runs are ineligible. Do not move a failed confirmation to another block or skip a bad measurement.

The file bundles all runs. The reader parses them together to determine grouping, duplicate identity, charge history and ordering. The discovery decision function receives one battery-side time, voltage and current trace at a time. It receives neither of the following discharges, the load-side current nor the archive's Capacity field. Store and freeze all discovery choices before grading repeats or using the archive capacities. Counts by cell are primary. Never treat repeated blocks from the same cell as independent hardware.

## Early screen and actual criterion

The early screen is an explicit benchmark proxy. NASA did not report these checks as a production acceptance suite. Require a distinct preceding charge record with increasing operation start times, at least 600 seconds of acquisition, peak voltage of at least 4.18 V, final voltage from 4.10 to 4.30 V and final current magnitude at most 60 mA. Require evidence of a charge current at least 1.2 A. Keep the gross sanity bounds in code. A brief negative current is present in the development charge trace. Final conditions and the separate discharge are what matter here. These observations support a completed charge protocol. They cannot establish identical initial state of charge.

Require an initially unloaded record with voltage from 4.00 to 4.32 V, then 30 seconds after the first loaded sample with terminal voltage at least 3 V and load within 85 mA of nominal. The first loaded point must be among indices 1 through 8 and occur by 65 seconds. A failed initial check is a hold, never a newly discovered acceptance escape.

The quantity tested is capacity under that recorded load and environment, referenced to 2.7 V as specified in the source's Capacity field description. The experiment sometimes discharged farther. Require a recorded under-load voltage strictly below 2.7 V even after adding a 5 mV allowance. At the earliest such sample, an upper bound on delivered charge must still be strictly below the series limit. If a lower bound reaches the limit before any ambiguous or definite crossing, record a pass on the sampled trace. Gaps greater than 45 seconds, changed loads or uncertain crossings cannot support a pass. Grade both outcomes only after the early screen. This is a retrospective analysis, not a protocol for driving cells.

Integrate the battery-current samples by trapezoids at their measured times, rounding inputs to microvolts, microamps and milliseconds. Allow an adverse 20 mA current error, 500 parts per million clock error and the entire uncertain turn-on interval. Round capacity limits outward to whole milliamp-hours. The claim concerns this sampled integration model. It assumes no additional unobserved between-sample current or voltage excursions. The allowances are sensitivity settings, not traceable instrument specifications. Repeat with 15 mV, 40 mA and 2,000 parts per million for a predeclared stress check.

## What counts as a repeat

1. On each of the three runs require a distinct preceding recharge and distinct discharge samples. Their operation start times must be strictly increasing within the triple.
2. Apply the same screen and guarded decision independently on all three runs. Each must give the same definite verdict.
3. Reintegrate the separate load current, using magnitudes and floating-point summation. It must be within 45 mAh of the midpoint of the battery-side interval at the decision point. Require agreement with the archived capacity on the side of the limit. For a failure also require the load-side integral below the limit. Missing or invalid comparison fields block confirmation.
4. Report a **transition** only with an earlier fully passing triple on the same cell at the same recorded ambient and nominal current. Keep repeated shortfalls without such a baseline separate. The file notes warn of unusually low results in cold runs. A shortfall at that operating point does not establish irreversible degradation.
5. Retain every unconfirmed candidate. Also report an auxiliary bound that assigns the entire elapsed time, including initial idle, a constant current 5% above nominal and inflates time by 0.2%. This duration-only check is conditional and does not change the primary verdict.

The source's Capacity field and the load-side integral are within-run corroboration. The separate subsequent discharges are independent acquisitions on the same experimental rig. Neither provides independent laboratory custody. The [decision code](../tools/field_cell.py) and [bounded reader](../tools/field_mat.py) are part of the lock.
