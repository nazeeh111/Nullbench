# Can two impedance readings tell us when to order a capacity test?

Use the [Rolston Lab CA series](https://github.com/rolston-lab-asu/LIB-EIS-ML/tree/6cfa69a89673fa9f23cb384a396a167fea0c1a37/battery_gpytorch_rtx4060/battery_gpytorch/data/ca_dataset) under the project's [published terms](https://github.com/rolston-lab-asu/LIB-EIS-ML/blob/6cfa69a89673fa9f23cb384a396a167fea0c1a37/LICENSE). The lab's [acquisition and preprocessing code](https://github.com/rolston-lab-asu/LIB-EIS-ML/blob/6cfa69a89673fa9f23cb384a396a167fea0c1a37/battery_gpytorch_rtx4060/battery_gpytorch/preprocess_ca_dataset.py) describes impedance after charge, then separate constant-current discharge readings. It aligns cycles that have both observations. These are processed, aligned measurements. Missing cycles may have been dropped upstream. Files are listed in the [index](../bench/field-impedance.json).

## Holdout boundary

CA1 is the only numerical pilot. Use it for the entire search. During this search CA2 through CA8 had not been downloaded or examined for this project. The authors' descriptions of the cells, earlier study results and the file catalog are public, including the information that one run did not reach its end-of-life threshold. This is a chronological and cross-device **measurement** holdout. It cannot establish secrecy of cell labels.

Lock this text, input identities, [search code](../tools/field_pair.py), [adapter](../tools/field_impedance.py) and [pilot result](../output/field/pair/pilot.json) before obtaining the seven impedance matrices. For each, read in order and stop the alarm at the first qualifying run. The adapter checks structure and file length. Neither length nor cell identity enters the detector. Record all decisions for both fixed rules **before obtaining any held-out capacity or cycle files**. No substitutions or recalibration against the held-out capacities.

## Contact and lead drift

Model the fixture as adding an unknown series resistance to the real part and a term proportional to frequency to the imaginary part. Allow both coefficients to change on every visit. At one positive frequency either of two underlying impedances can be mapped to the same reading by a choice of these two signed offsets. A one-tone measurement cannot distinguish all such pairs. Even nonnegative offsets admit indistinguishable pairs by choosing a sufficiently large common offset.

At two frequencies H and L with H greater than L, subtract the high-tone real component from the low-tone one. Alternatively subtract L/H times the high-tone quadrature component from the low-tone one. The stored quadrature convention is **minus** the imaginary part. Either feature removes both nuisance terms exactly on the specified grid. This argument needs the same offsets at both tones in one visit. It gives no protection against changing contacts within a visit, frequency-dependent loss, calibration gain, parallel leakage, cell temperature, state of charge or an incorrect grid.

Use the published nominal 33 frequencies, descending, and round input ohms to nanohms. Allow 25 microohms per component, a sensitivity assumption including digitization. Take the median of the first five features as the cell's own reference. A median shifts by no more than the maximum input error. For the real difference allow four times the per-component error for change from baseline. For the quadrature difference allow twice the error times (1 + L/H). All threshold comparisons use scaled integers. Frequency is in millihertz. The code multiplies the feature, guard and threshold by H to avoid division.

## Experiment design

Use 80% of the median of the first five discharge capacities, allowing 20 mAh error on both baseline and later readings. This is a study criterion. Require the later value plus 20 mAh to be strictly below 80% of the early median minus 20 mAh. Use the first three consecutive low values after calibration to locate the pilot change, starting at row 184, indexed from zero. Require that low state to persist through the evaluation window and three subsequent readings.

Try every frequency pair, both components and both directions, 2,112 rules. Set each threshold to the largest signed feature change before that change point, floored at zero, plus its guard. The online rule requires three consecutive observed rows whose guarded lower bound strictly exceeds the threshold. Accept a pilot rule only if it alarms by row 214. There are 522 feasible rules.

1. The primary policy minimizes the exact sum of three sinusoid periods per tone. Break ties by greater worst-sample separation in the best three-row window, then earlier detection, then enumeration order. It chose 10,000 Hz and 31.6 Hz on quadrature. None of the 187 cheaper pairs in the menu met the pilot condition.
2. The secondary policy maximizes that separation, breaking ties by lower price, earlier detection and enumeration order. It chose 7,500 Hz and 0.999 Hz on the real component. Keep both even if the secondary policy turns out to be better.

The menu proves the minimum within these two-tone rules on CA1. Three periods is a cost model, with zero switching and settling costs. The recorded data were full sweeps. Measuring only the chosen pair on a bench could behave differently. A proposed alarm is a request to check capacity, never by itself a rejection.

## Confirmation

For each first alarm, reserve the **following** three discharge capacities. Ignore the capacity of the alarm row. Require their cycle numbers to advance by exactly one each time and all three to clear the same guarded low threshold independently. Report short or interrupted confirmations as incomplete. Retain premature triggers. A later successful trigger cannot replace an unconfirmed first call. For a cell without an alarm, distinguish a missed three-reading low block from no such observed block. Report the location of each alarm relative to the first run of low readings. This tests a diagnostic policy and gives no guaranteed advance warning.

Cycle quality, error allowances and these two policies were fixed before opening the test spectra. Separate cells, modalities and later cycles provide distinct evidence. They do not imply external custody, independently calibrated instruments or independent repetitions of an identical physical state.
