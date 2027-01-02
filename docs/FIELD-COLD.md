# Cold transfer without seeing the new capacities

The [two-tone study](FIELD-PAIR.md) compared two rules learned on CA1. Keep both unchanged. A third rule may now learn from all eight CA histories, including the seven that were previously unseen. Consequently those eight are training data for this follow-up. The targets are the eight [processed CB series](https://github.com/rolston-lab-asu/LIB-EIS-ML/tree/6cfa69a89673fa9f23cb384a396a167fea0c1a37/battery_gpytorch_rtx4060/battery_gpytorch/data/multitemp_dataset) at −10 and −20 degrees Celsius from Rolston Lab. Their [preprocessing description](https://github.com/rolston-lab-asu/LIB-EIS-ML/blob/6cfa69a89673fa9f23cb384a396a167fea0c1a37/battery_gpytorch_rtx4060/battery_gpytorch/preprocess_multitemp_dataset.py) identifies the chemistry, nominal grid, post-charge impedance and discharge step. The repository describes the outcomes in broad terms. No numerical measurement file for these eight series had been retrieved for the project before this lock.

## The new comparison

Temperature can change the magnitude of an impedance contrast. Ask if a fractional change from the specimen's own initial median is more transferable. Use the same 2,112 signed projections and input error as before. For each feature let x be its present value, m its median over the first five observations, and b its single-visit error. Only consider medians with absolute value greater than b.

* Lower bound the positive relative change by the positive part of x minus m minus 2b, divided by the absolute median plus b.
* Upper bound it by the positive part of x minus m plus 2b, divided by the absolute median minus b.

Round outward to integer parts per million. This bounds measurement error under the earlier model. It offers no general invariance to temperature. The [implementation](../tools/field_ratio.py) takes both bounds from integer input and does not use test statistics from any other cell.

For each candidate, exclude any training case with an ambiguous median by removing that candidate entirely. Enumerate all three-row windows after the first five records of each training series. A negative window is one whose following three retained capacities cannot all confirm, including an unavailable follow-up. For each negative window take the smallest of its three upper bounds. Set the threshold to the largest such value or zero. Thus no negative training window clears the limit even on these optimistic bounds. Test whether all three **lower** bounds strictly exceed this threshold. Keep only the first alarm per series.

Rank by most confirmed training alarms within 60 rows of the start of the first three low capacities, then most confirmed, least exposure and least total signed delay, with fixed enumeration order last. Preserve the winning [training receipt](../output/field/cold/pilot.json). This selection favors performance on the CA series. Its guarantee on those data does not transfer to a new cell.

## Fixed evaluation

Before retrieving any CB spectra, lock this protocol, the selected training receipt and [scoring adapter](../tools/field_cold.py). Commit all three policies' first alerts before retrieving **any** CB capacity or cycle array. Retain all series, premature calls, abstentions and misses. Compare the two temperature groups separately. Count series rather than assuming independence of similarly numbered specimens at different temperatures. Keep the original 80% criterion, 20 mAh allowances and three following discharges.

The lab's two preprocessing scripts append aligned impedance and capacity pairs together. Where an impedance sweep lacks enough frequencies it may be skipped. The cycle-number export takes a prefix of the original shared index. For that reason the strict exported-number check is necessary here but insufficient to prove physical adjacency. Interpret every three-row check as **three successive retained observations**, including in the CA study. Only the original laboratory records could rule out further upstream omissions.
