# Apply a shared test to eight more cells without changing its settings

## Holdout

Use the same [Ames archive](https://data.nasa.gov/dataset/li-ion-battery-aging-datasets) and [catalog](../bench/field-nasa.json) as the [original capacity study](FIELD-CELL-PROTOCOL.md). That study explicitly excluded these cells. Their individual notes, file identities and the catalog of a separate export were previously available. The comparison export's metadata, including capacity fields, was processed for the original cohort only. No raw discharge files for these eight units were obtained for this project before the new lock. The public descriptions warn of low results in some records. The blind boundary concerns unopened measurement files and the program's restricted input. There is no external blinding service.

Use all four elevated-temperature 4 A cells B0029–B0032 and all four cold 2 A cells B0049–B0052. The first series lacks a stated capacity stopping point and the second ended in a software interruption. **Assign application limits** of 1.6 Ah at 4 A and 1.4 Ah at 2 A, transferred from the earlier study. These are neither published stopping criteria for these eight cells nor evidence of a manufacturer's defect. The square-wave series B0025–B0028 remains outside the constant-load contract.

## Decision before opening the outcomes

Use the current sample lists in the [retrospective design](../output/field/cell/portfolio.json), selected on other cells. For each operating point use the one-erasure mask covering every individually coverable prior shortfall, with no startup interlock. A history is individually impossible if even all readings after the screen cannot certify it against the capped-current rule after one loss. Document those development exclusions. Apply the rule unchanged to every new unit. The offsets are one-based after the final early-screen sample. No cell ID, temperature-specific correction or outcome may tune the mask.

Form disjoint blocks of three consecutive discharges in file order. Never skip an unfavorable repeat. Retain an ineligible one- or two-run tail. Require the existing early screen and recorded operating point within two degrees of the study temperature. Compare to 2.7 V allowing 5 mV, with the original clock and current allowances. At the first guarded low sample, charge every unknown current at 105% of nominal. Use the actual early readings from first load onward and the prescribed post-screen slots. In addition to absent slots, erase the **most helpful** selected reading for that trace. Stop at the recorded event. A repeated fault must survive every single selected-slot deletion on every trace.

The underlying MATLAB reader loads a complete file. It reads timing, current and voltage arrays for indexing, charge screening and identity. Only the first discharge of each block reaches the proposal rule. After the early screen only voltages, times and selected currents enter the bound. Do not use the archive capacity, the load current or later discharge results to propose a failure. Commit all eight units' first decisions before comparing any with those fields or examining repeat verdicts.

## Confirmation and exclusions

Require identical recorded ambient and nominal current across the block, three distinct traces, separate preceding charge records and increasing timestamps. Require three robust mask rejections, three full battery-side failures and agreement from the published capacity and separate load-current integrals on all three. Check the observed load profile on the full data as an independent eligibility step. No assumed unseen impulse can be ruled out without a fixture guarantee. Count the [last active charge](../tools/field_endpoint.py) criterion on both sensors as a separate, stricter sensitivity result. Report every unconfirmed first call and each eligible full failure missed by the mask.

The experimental unit is a cell. Repeated blocks help characterize a unit, with no claim that outcomes within a unit are independent. No part of this new result changes the primary 21-cell score. The [adapter](../tools/field_external.py) and the earlier numerical routines are pinned alongside this plan.
