# One shared decision on two physical measurement methods

The [converter comparison](CONVERTER.md) already used the locations of broad bins and correlations on the same inputs. This follow-up is retrospective. The erratum and every data source were visible before this protocol. Freeze the rule before computing the cross-method verdicts. A success demonstrates reuse on existing measurements. It cannot establish prospective discovery or verify a particular stimulus from the earlier pair experiment.

## Application requirement

A 12-bit channel should resolve a local 10-bit step. Use one specific necessary screen. No single output bin may occupy more than four times the local average effective width. An instance with this defect loses that resolution locally. Passing this screen does not imply 10 effective bits. The limit is a Nullbench application choice.

Compute the fraction of the total effective width in a 128-code window attributable to its center code. At a center k use codes k−64 through k+63 inclusive. Multiply the fraction by 128 so a uniform code reads one. Inspect centers 64 through 4,031 inclusive, as in the comparison. Use the same five fractional positions as the ramp benchmark, expressed as nominal output codes 256, 1,024, 2,048, 3,072 and 3,840. These checks define the starting suite for this follow-up. Existing calibration data include a full sweep. Buying another assertion costs one additional code comparison and zero additional instrument acquisitions.

The ramp input uses observed counts per code. This is a width proxy under a locally uniform stimulus. The sine input uses one plus the author's measured differential nonlinearity per code in ideal steps. This input already accounts for the stimulus distribution. Raw sine counts would be inappropriate. Keep the distinction between a ratio of observed counts and calibrated voltage width.

## Selection rules

Let each nonnegative effective width move independently by up to ten percent in either direction. This is a declared sensitivity test, with no statistical interpretation. The least possible ratio sets the center low and every other bin high. The greatest ratio does the opposite. Accept if the entire interval is no greater than four. Reject only if its lower endpoint is greater than four. Otherwise report overlap. Require strictly positive total weight in the window.

Only the first two RP2040 ramps may select a code. Require their original tests to pass. Enumerate every untested center. Among all centers with decisive failures on both, choose the one with the greatest smaller lower endpoint. In a tie prefer the lower center. With no successful center, stop and report that. Do not use the independent sine data, the three other RP2040 ramps or any of the five RP2350 comparison ramps to choose a center or change a rule.

Freeze the selected code. Apply the same initial and augmented checks on all sources. Report all outcomes, including any overlap and comparison failures. Repeat each ramp grade on the first and last six readings per setting separately. A separate numerical reader must reconstruct the outcomes directly from the CSV files and the published sine vector. These repeats are checks on the original records, not new experiments or independent devices.
