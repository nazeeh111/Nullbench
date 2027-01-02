# Reproduce Fieldcheck

Run commands at the root of the source checkout. The portable viewer and most calculations use standard-library Python 3.10 or later. The signal-processing replay for the two bearing archives additionally needs NumPy. The reference computations used NumPy 2.3.5 with Python 3.12. The release includes no raw input archives.

## Smallest physical replay

The converter replay reads four [pinned CSVs](../bench/field-adc.json), about 39 kB of distinct input. It regenerates the proposal, the independent repeat check, the integer correction, the endpoint comparison and all 58,009 choices of extra settings with a second rational-arithmetic check. It reports a match only if the serialized decisions agree. The next command uses a small separate export to check the 27-reading B0006 test, removing unrequested current entries in memory.

~~~sh
python3 -m tools.field_replay adc --download
python3 -m tools.field_replay charge --download
~~~

Downloads are explicit and read-only. Multiple passes may reread files. To use a local collection instead, replace `--download` with `--from-dir /path/to/archive`. Provide each file either at its catalog-relative path or at the top level by its original filename, just once. Ambiguous duplicates, changed Git blob identities, symlinks at the file and missing originals are rejected. A browser's rendered download page and a Git large-file pointer are not measurement files. Keep locally acquired originals private and outside the checkout.

## Reproduce the intervention

~~~sh
python3 -m tools.field_replay timing --download
python3 -m tools.field_replay contrast --download
python3 -m tools.field_replay phase --download
python3 -m tests.test_field_phasecheck --download
~~~

Together these check the two sides of a documented repair, a separate configuration change, the additional byte, jitter sensitivity, trigger alignment and the unresolved repeats. Each group is self-contained. For a local copy use the catalog path, or prefix the duplicated filenames with `timing-before-` and `timing-after-` as described in the [record correction](FIELD-REPAIR.md). Leave the archives compressed. The commands check the original locked proposals and use the [amended phase reader](FIELD-PHASECHECK.md) for the two-lane records.

## Offline check

~~~sh
python3 -m tools.field_review
python3 -m tools.field_figure --check
python3 -m tools.field_cover --check
python3 -m tools.fieldcheck
node tests/fieldcheck.mjs build/fieldcheck/Fieldcheck.html
node tests/field-calendar.mjs
python3 -m unittest discover -s tests -p 'test_field*.py' -v
~~~

The offline review checks 48 derived receipts plus the summary, protocol identities, exact calibration choices, disjoint acquisitions, zero votes for gaps, comparisons, deletion witnesses, agent replay and missing-outcome bounds. [Base index](../bench/field-evidence.json) · [Additional readouts](../bench/field-witnesses.json) · [Transfer and repair checks](../bench/field-promotions.json). It does not ingest the original waveforms. Node checks exercise the embedded program in a DOM test double, including the chart coordinate ranges, two widths and JSON exports. They do not prove browser layout. The rolling-window test is skipped if NumPy is absent.

## Raw measurement replays

Use one group at a time, or `python3 -m tools.field_replay all --from-dir /path/to/archive` for everything. A full network replay makes thousands of file requests and transfers multiple gigabytes. The source catalogs give each file size. Prefer a local mirror for repeated checks. Replays compare the existing results and never replace them.

| Group | What is recomputed | Source index |
| --- | --- | --- |
| timing | Event routing, four-byte proof, supplemental configuration, repaired returns | [Timing](../bench/field-timing.json) |
| contrast | Two-command response, held configuration pair, extra word and jitter counterexamples | [Timing](../bench/field-timing.json) |
| phase | Movement relative to simultaneous controls, conditional timing in the short repeats | [Timing](../bench/field-timing.json) |
| rings | Untuned transfer to four new bearings at reduced torque | [Additional bearings](../bench/field-rings.json) |
| adc | Linear impossibility, piecewise repair, fixed arithmetic, link replay and agent comparison | [ADC](../bench/field-adc.json) |
| charge | The smallest masked discharge example | [Four files](../bench/field-charge.json) |
| cell | First 21 cells, sparse test, separate CSV reading and all cost curves | [MATLAB](../bench/field-nasa.json), [CSV](../bench/field-export.json) |
| extensions | Active charge endpoint and missing-current schedules | [MATLAB](../bench/field-nasa.json) |
| external | Unchanged schedules on eight additional cells | [MATLAB](../bench/field-nasa.json) |
| pair | Pilot search with a second enumeration and room-temperature repeat | [CA](../bench/field-impedance.json) |
| cold | Training on CA and the separate cold study | [CA](../bench/field-impedance.json), [CB](../bench/field-cold.json) |
| episodes | Ordinal agent histories and signal checks | [CA](../bench/field-impedance.json), [CB](../bench/field-cold.json) |
| pader | Resampled discovery and held operating conditions, including two clock gaps | [KAt](../bench/field-pader.json) |
| ims | Cincinnati set 2 search, reproduction and streaming replay | [Set 2](../bench/field-ims.json) |
| transfer | Every sixth record of other runs and disjoint check | [Other runs](../bench/field-transfer.json) |
| twin | First location analysis with independent alignment and orthogonal validation | [Other runs](../bench/field-transfer.json) |
| reserve | Single exploratory retry after a failed orientation check | [Other runs](../bench/field-transfer.json) |
| drive | Seven-day screen and follow-up on all 30 days of June | [Backblaze](../bench/field-bb.json) |

NumPy builds and CPU math libraries can differ near floating-point ties. A different result is a mismatch requiring inspection. Do not edit the expected data to pass. Re-running the original Paderborn loader directly reproduces a timebase failure. The grouped commands intentionally use the documented [clock](FIELD-CLOCK.md) and [gap](FIELD-GAPS.md) amendments.

## Native cross-checks

With a local Clang or GCC C++17 compiler, build the source in this checkout. The separate meter uses a compiler with a 128-bit integer type. Run its small replay on nine fresh two-axis records. The converter test re-enumerates slope choices without the Python search bounds. The final command tests the Python CSV adapter on all 15 impedance histories.

~~~sh
mkdir -p build
c++ -std=c++17 -O2 -Wall -Wextra -Werror instruments/field_gate.cpp tests/field-gate.cpp -o build/check-gate
build/check-gate
python3 -m tools.field_readback --engine build/check-gate --download --check
c++ -std=c++17 -O2 -Wall -Wextra -Werror instruments/field_decoder.cpp tests/field-decoder.cpp -o build/check-decoder
python3 -m tools.field_native --engine build/check-decoder --download
c++ -std=c++17 -O2 -Wall -Wextra -Werror instruments/field_meter.cpp -o build/field-meter
python3 -m tools.field_meter --engine build/field-meter --download --check
python3 -m tools.field_adapter --download
~~~

Use only your locally built executable as **engine**. The meter reads one whitespace-delimited capture on standard input. First give the number of samples per channel, then six positive reference variance numerators established on full 20,480-sample frames. Supply six signed integer ticks per sample, target and two controls on one axis followed by the same order on the other axis. A full-window reference numerator is the frame length times the sum of squared ticks, minus the squared sum of ticks. Choose a power-of-two subdivision from 320 to 20,480 samples. The implementation requires ticks from −32,000 through 32,000. It computes two conservative clearances and a joint pass bit. A single record cannot supply the two-of-three repetition requirement.

## Reproduction boundaries

Each pilot, decision, later outcome and post-hoc extension is labeled in [the study results](FIELD-RESULTS.md). Digests in this repository make the code and tested bytes inspectable. There was no external timestamp authority, secret test set or fresh third-party lab engagement. Replaying a public run does not create another independent failure. A source owner can change availability. A missing input must yield an unresolved replay. See [attribution, source links and use conditions](FIELD-SOURCES.md).
