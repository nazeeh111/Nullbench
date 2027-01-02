# Locate a damaged position with two perpendicular sensors

The original transferred rule produced no confirmed surface diagnosis on the eight-channel run. The [earlier analysis](FIELD-TRANSFER.md) saw every sixth recording, including both orientations, the RMS comparison alarms and the source labels. After this miss we examined spectra of a subset of those same records. The [published analysis of the first experiment](https://www.preprints.org/manuscript/202304.0128) also describes difficulties separating damage frequencies and shaft harmonics. An amplitude increase alone cannot distinguish the inner race from a rolling element. Ask the narrower question of **location** on unused recordings.

## Holdout after the miss

Freeze this rule on the existing project before retrieving any of the 180 new discovery files or subsequent check files. Use indices 1, 13, 25 and so on, strictly less than 2,156. No file from the every-sixth search may be reused. Channels 1, 3, 5, 7 form the first orientation. Channels 2, 4, 6, 8 are perpendicular. Use the first 21 scheduled observations to establish a median of within-record variance per sensor. Use only the first orientation after calibration for proposal and aperture selection. Compare with the same [source report](../bench/field-inspections.json) only after decisions. This is an explicitly exploratory follow-up with fresh waveforms, known failure labels and known development histories.

## What must be true

For each proposed position, require a rise in standard deviation to more than 1.5 times its starting level. Also require its rise factor to exceed those of **each of two distinct simultaneous control positions** by a factor greater than 1.25. Require both comparisons even under independent 3% amplitude errors at calibration and observation on all channels. Test all positions identically. Three consecutive full records must clear the requirements with the same two controls. Stop at the first such proposal per position. Silence on a control is not evidence of a healthy bearing.

Choose the cheapest exposure for that three-record history in the menu of 320, 640, 1,280, 2,560, 5,120, 10,240 or 20,480 samples per channel. Require a common pair of controls and success for **every integer start offset that fits the exposure in each full record**, even with the trigger offset chosen separately per channel. Search in ascending length, then ascending control indices. The sensor count is fixed at three per orientation. Report the least favorable target and control factors at every tested length. A shorter length is excluded only if every available control pair fails. This guarantee is about subwindows of those three waveforms.

Normalize with the median variance of the full records. With n digitized samples, n times their sum of squares minus their sum squared is exactly n squared times their population variance. Take the minimum over offsets for the target and maximum for each control. Use the square root of the variance ratio multiplied by 97/103 for the target and by 103/97 for each control. Round target down and controls up to parts per million. Use these integers for strict comparisons. The 3% setting is a sensitivity analysis. The acquisition clock assumption is the same as in the original study.

## Ask both sensors

Save the [proposed measurements](../tools/field_twin.py) before obtaining the immediate next three files after a proposal. Use its chosen length, position and controls without further search. Evaluate only the prefix of each new file. Count confirmation only if **both orientations agree in the same file on at least two of the three trials** with their own calibration. Score every attempted position. An incomplete block cannot confirm. Credit only a location also named in the source report. Orthogonal transducers record the same assembly, so the experiment adds a different sensor and separate times, with no inference of independent site, origin or causal mechanism.

These results will not change any earlier surface score. Use the new method only as a reason to inspect a position. Lack of an amplitude rise cannot clear a part.
