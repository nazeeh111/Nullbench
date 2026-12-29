# One ADC test across two published experiments

A code bin is the input interval producing one converter output code. A wide bin can hide a change in input. This retrospective application test requires that an inspected code be at most four times the average width of its 128-code neighborhood.

The original five checks, at codes 256, 1,024, 2,048, 3,072 and 3,840, passed on all the records. Two measured RP2040 ramps selected one more code among 3,963 possibilities. Four alternatives met the rule on both ramps. The largest weaker lower bound belonged to **511**.

| Measurement | Selected width relative to the local mean | Bound nearest the limit |
| --- | ---: | ---: |
| Two discovery ramps | 9.18–9.52 | At least 7.61 |
| Three transfer ramps | 9.35–10.21 | At least 7.74 |
| Independently published sine measurement | 9.29 | At least 7.70 |
| Five RP2350 comparisons | 0.12–0.94 | At most 1.15 |

The [ten published ramps](https://github.com/kitanokitsune/rp2040adc_correction/tree/5bcc701254b4bac8d68173ec598c5dc6a48e2262/actual_adc_data) count outputs for 32,768 settings with twelve readings each. Counts approximate widths under the local uniform-drive assumption. [The separate sine study](https://pico-adc.markomo.me/INL-DNL/) corrects for a different input distribution and provides measured differential nonlinearity. Adding one converts it to widths in ideal steps. The two methods and [the existing erratum](https://pip-assets.raspberrypi.com/categories/814-rp2040/documents/RP-008371-DS-2-rp2040-datasheet.pdf#page=606) were known before this retrospective comparison.

The [protocol](WIDTH-TRIAL.md) lets each code width move independently by 10%. It bounds sensitivity without assuming a confidence distribution. For the smallest ratio put the central value at 90% and the 127 others at 110%. Include the changed center in both numerator and denominator. Reverse those changes for the upper bound. The [released aggregates](../output/width/observations.json) contain only the six center and neighborhood totals for each record and the two half-ramps. They reproduce the decisions without redistributing the source samples.

~~~sh
python3 -m tools.width
python3 -m tools.width --ramp build/sample.csv
~~~

For the second command, supply your own 32,768-row CSV with no header. Put the increasing duty index in the first column starting at zero, followed by twelve unsigned integer readings in the range 0 through 4,095. A ramp must meet the setup and stimulus assumptions. File validation alone cannot establish that. This command checks a local file without communicating with any board.

## Recompute the measurements

The optional download reads ten pinned CSVs from GitHub into memory, checks their hashes and reconstructs 3,932,160 conversions. Selection uses only the first two RP2040 data sets. The effect of using other calibration pairs is evaluated separately for the two-level experiment. The independent sine result uses the six saved totals unless you supply the article.

~~~sh
python3 -m tools.converter --download-ramps
python3 -m tools.converter --download-ramps --listing build/widths.txt
~~~

To check the sine result from its source, save the [article](https://pico-adc.markomo.me/INL-DNL/) as HTML or copy the 4,095 measured numbers in its real_dnl listing, one per line. Pass the resulting path to --listing. Only the numbers are read. Nullbench checks their digest before accepting the result. It reports the basis and the number of original sine values used.

For the offline check below put the ten unmodified CSVs in build/raw-adc with their original names. The optional second reader needs NumPy and a text file of the 4,095 numbers.

~~~sh
python3 -m tools.converter --raw build/raw-adc --listing build/widths.txt
python3 -m tools.width_audit --raw build/raw-adc --listing build/widths.txt
~~~

The [independent implementation](../tools/width_audit.py) uses convolution and floating-point arithmetic from the unrounded source, with integrity checks on every input. Its [receipt](../output/width/audit.json) covers all 186 code decisions and all 558 bounds and ratios. Splitting the ten ramps into groups of six conversions per level preserved every decision.

This result establishes agreement across existing measurements. The authors did not run this new suite. No fresh two-site confirmation, absolute error specification or manufacturing failure rate follows. The separate Pico two-level experiment uses a different assertion.

## Other physical evidence

[Bernardo and colleagues’ programmable-impedance archive](https://github.com/frantic0/dafx25/tree/36c9cf56381c86d862fab640ee6b6005cb965863) supplied paired physical diode traces and separate spectrum acquisitions. The [derived grades](../output/diodes.json) and [spectrum comparisons](../output/spectrum.json) keep unavailable and duplicated observations separate. The sine-level check can pass while the harmonic-shape check fails. A separate acquisition on one apparatus is weaker evidence than another laboratory's replication.

[LibreVNA](https://github.com/jankae/LibreVNA/tree/c813f1c193f40e271c90a1124acc6b20f6c529ef/Documentation/Measurements) and the separate [microstrip measurement archive](https://github.com/ZiadHatab/srm-calibration/tree/0141813e80e4376f3129e9cd9efb169f536cc944/Microstrip_measurements) supplied RF traces. The microstrip policy missed both positive cases. The comparison uses receiver-specific substitution masks. Source files, raw analyzer sweeps and acquisition streams are absent from this source distribution.
