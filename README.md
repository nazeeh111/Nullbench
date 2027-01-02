# Nullbench

**Find the test a passing design still needs.** Nullbench searches for acceptance gaps in analog hardware, prices an experiment, checks it against a separate measurement and saves the new test for later builds.

## Fieldcheck · measured hardware

**12,800 timing events arrived correctly. Two returns never switched.** A separate 32-byte check identified both paths in a [recorded electronics bench](docs/FIELD-SOURCES.md#timing-bench). After the fixture owner reported repairing two shorts, the same check found activity on all eight paths. A third silent return in a different scan challenged the prediction. It was intentionally disabled.

A second question took **one more byte**. On a different, already active return, the first 96 bytes allowed both five and fifteen samples of motion. The next byte ruled out the smaller change under exact pulse repetition. One sample of jitter reopens the question. [Read the two competing explanations and the repair evidence](docs/FIELD-RESEARCH.md).

### An analog link that passes at both ends

A board sends commands through an analog output and reads them back. A correction fitted to the two endpoints passes both on a different sweep. It misses **246 of 256 commands** across the range.

Nullbench chose two more commands, **120 and 238**, before reading the second sweep. Together with the endpoints, they rule out every gain-and-offset correction within the study limit, even if any one measurement is discarded. A two-segment correction designed on the first sweep then passed all 256 settings in the second. A later integer implementation also passed and has no reversals across 262,081 possible input sums.

![The second sweep shows a large interior error under the endpoint trim. The integer decoder stays inside the two-command band.](docs/field-link.svg)

These are [recorded ESP32 measurements](https://github.com/GuyBenda3/esp32-adc-characterization/tree/030f00a3c2ba06c1c36849769acab2da632f12c4). The endpoint screen and two-command application limit are benchmark choices. The result covers the output and input together. It identifies no vendor defect. [See the assumptions, failures and independent checks](docs/FIELD-RESULTS.md).

### Try the experiment

From a checkout, with Python 3.10 or later and no packages, run

~~~sh
python3 -m tools.fieldcheck
~~~

Open **build/fieldcheck/Fieldcheck.html**. Choose **Gate returns** to buy the 97th byte. In **Analog link**, discard a measurement, try the integer repair and raise the uncertainty. At ±9 counts the repair starts missing commands. The page runs offline.

| Goal | Start here |
| --- | --- |
| Compile the shortest fixed byte test for a different clock | [Price proofs and counterexamples](docs/FIELD-SCHEDULE.md) |
| Recheck the repair and the timing anomaly | [Bench replay](docs/FIELD-REPLAY.md#reproduce-the-intervention) |
| Replay the real converter sweeps from the four pinned CSVs | [Reproduction guide](docs/FIELD-REPLAY.md#smallest-physical-replay) |
| Fit a new board, import a cell or use the native reader | [Passive measurement workflow](docs/FIELD-BENCH.md) |
| Check the mathematical guarantees and cost units | [Minimal tests and repairs](docs/FIELD-METHOD.md) |
| Ask an agent to choose two settings or monitor 15 cell histories | [Agent interface, budgets and baselines](docs/FIELD-AGENT.md) |
| Inspect all results, including the misses | [Results](docs/FIELD-RESULTS.md) · [Sources and licenses](docs/FIELD-SOURCES.md) |

The same lab follows repeated capacity shortfalls on **18 of 21** previously unopened NASA cells and confirms the documented surface on **three of four** naturally damaged Paderborn bearings after a speed change. A second collection included [one further naturally damaged bearing that the method missed](docs/FIELD-RESULTS.md#four-additional-units). The [charge audit](docs/FIELD-RESULTS.md#charge-completion) narrows the cell result when both current channels must independently show the charge endpoint. The [transfer study](docs/FIELD-RESULTS.md#three-cincinnati-runs) includes two missed bearing diagnoses. All studies use existing physical recordings. No equipment was operated for this release.

## Nullbench Loadline

A receiver needs to suppress an unwanted signal to **1% of the desired amplitude**. It passes at 1,200 and 1,800 MHz. Nullbench Loadline chose **1,512 MHz** using a manufacturer's measured network. In a separate NanoVNA recording, the unwanted amplitude at that frequency was **at least 2.8797%** under the stated error allowance. The three readings rule out every fixed balance adjustment.

![The unwanted signal exceeds the 1% application limit inside the band in both archives. Five switched settings fitted to the NanoVNA grid bring all 601 measured points within the limit.](docs/loadline.svg)

[Four power readings also rule out a fixed gain](docs/LOAD-RESULTS.md#four-power-readings) even with a separate phase adjustment at every frequency.

The measurements are real. The receiver and its 40 dB requirement are an application study. The result concerns a receiver using a fixed correction. It establishes no defect in the splitter and no new laboratory capture. [Read the measurement record and limits](docs/LOAD-RESULTS.md#the-test-that-transferred).

## Try Loadline

Run this from the checkout with Python 3.10 or later. The offline lab needs only the standard library.

~~~sh
python3 -m tools.loadline
~~~

Open **build/loadline/Loadline.html**. Compare the two instruments. Try the three-point repair that worked in the first archive and fell short in the second. Then try **Switched** to see how five digital settings cover the second measured grid.

In **Drift test**, shift the simulated resonance by 4%. The cheapest single test can miss it. **Cover ±4%** buys two tests with a proof across the continuous shift range. In **Load window**, move the resistor one ohm past the boundary to see a competing circuit that fits all four readings.

| Goal | Start here |
| --- | --- |
| Work from a circuit, measurement table or local I/Q sweep | [Input guide and one-command examples](docs/LOADLINE.md) |
| Understand the guarantee, cost and counterexamples | [Proof and assumptions](docs/LOAD-METHOD.md) |
| Review instrument settings or append a regression | [Disarmed bench workflow](docs/LOAD-BENCH.md) |
| Reproduce the studies and inspect failures | [Results, negative findings and data sources](docs/LOAD-RESULTS.md) |
| Test a hardware agent without revealing the circuit | [Load challenge and scoring](docs/LOAD-AGENT.md) |

The new graph study contains 256 simulated episodes across 32 previously unused circuit graphs. With one extra frequency, the method exposed **29 of 29** single-resonance and **21 of 22** two-resonance failures that passed the old checks and met the load limit at all four sampled tones. With larger reading errors, recovery fell to **18 of 29**. These are related stress cases. Their counts cannot estimate population failure rates.

## Nullbench Trace

Eight gain measurements pass. Two different circuits fit every reading, yet their rejection ranges do not overlap. Nullbench Trace proves that **no single new setting can catch both**. It finds a minimum-cost fixed pair at **16,000 and 15,886 Hz** for every compatible circuit in the specified single-resonator model.

![Two possible notch responses. The simulated unit is uncertain at 16,000 Hz and fails the 0.930 lower limit at 15,886 Hz. Added time is 178.428 milliseconds.](docs/trace.svg)

## Try Trace

Run from the checkout with Python 3.10 or later. The main solver and offline viewer use the standard library.

~~~sh
python3 -m tools.locate
~~~

Open **build/trace-demo/Trace.html**. Simulate the first probe, then the second. Replay the strengthened suite. **Calibration** shows how validating just one earlier reading can remove a probe. **Repeatability** takes a marginal failure and finds a test that still rejects under adverse measurement error. **Recorded runs** replays a published loudspeaker experiment one purchase at a time.

| Start here | What you get |
| --- | --- |
| [Use your own circuit](docs/TRACE.md#use-a-new-circuit) | A reference deck and a CSV become a checked plan, circuit examples and a price proof |
| [Run the controller](docs/TRACE-BENCH.md) | Closed-loop waveform emulation, disarmed instrument settings and a separate confirmation path |
| [Evaluate an agent](docs/TRACE-ARENA.md) | A one-command-at-a-time protocol with charged measurements and replayable verdicts |
| [Check a real converter anomaly](docs/CONVERTER.md) | A code-width screen that transfers from measured ramps to an independent sine experiment |
| [Inspect the experiments](docs/TRACE-RESULTS.md) | Trials on unseen topologies, unsuccessful decisions, simulator checks and archived voltage and current |
| [Check the mathematics](docs/TRACE-METHOD.md) | Continuous component bounds, explicit competing circuits and the minimum-cost argument |

**Evidence boundary.** The circuit results are simulated. The measured screens use archived data and retrospective application limits. The controller has been exercised against generated digitized waveforms. No new physical board or independent two-lab confirmation is claimed. Instrument operation requires separate commissioning and explicit local approval.

## Earlier design lab

A matching network passes ten checks, including four selected from the extremes of component tolerances. A measurement at **13,263 Hz** exposes a simulated gain of **0.68490 V/V** where at most **0.600** is allowed. The original control passes. Six extra probes cover every allowed value of the three new parts in the stated model.

![The same matching unit passes four added checks. The six-probe sequence samples above the upper limit at 13,263 Hz.](docs/match.svg)

[Try the lab](#try-the-lab) · [Search from one schematic](#start-with-one-reference-circuit) · [Evaluate an agent](#evaluate-a-hardware-agent) · [Recheck the evidence](docs/REPLAY.md) · [Bench guide](docs/BENCH.md)

The examples are linear circuit simulations. A separate measured converter test replays two published experiments. **No new physical device or paired laboratory replication is claimed.** The driver defaults to disconnected operation. The board layout is unfabricated.

## Try the lab

From the repository root, use Python 3.10 or later. The offline app needs only the standard library. Nothing is installed. The command creates a local HTML file and prints its location.

~~~sh
python3 -m tools.showcase
~~~

Open **build/Nullbench.html** in a browser. Select **Apply six-test check**, change the inductance and capacitance, and click a cell on the map. The four-probe result changes as the resonance moves. The certified sequence keeps a decisive rejection. Under **Design search**, change the parts, move the probe, compare the cheapest nominal setting with the tolerance-aware setting, and save a suite.

To run the same case directly, use these three commands. The second deliberately returns exit code 1.

~~~sh
python3 -m nullbench check output/sequence/interior/case.json interior --suite output/sequence/interior/four.suite.json
python3 -m nullbench check output/sequence/interior/case.json interior --suite output/sequence/interior/six.suite.json
python3 -m nullbench check output/sequence/interior/case.json reference --suite output/sequence/interior/six.suite.json
~~~

## Start with one reference circuit

The search starts with a [mask and existing tests](examples/spice/spec.json) and a [passive reference](examples/spice/nominal.cir). No list of faulty alternatives is required.

~~~sh
python3 -m tools.hunt examples/spice/spec.json examples/spice/nominal.cir build/hunt --rounds 3
python3 -m tools.hunt examples/spice/spec.json examples/spice/nominal.cir build/hunt --rounds 3 --check
python3 -m nullbench history build/hunt/history
~~~

Each round adds a series RLC branch, checks the existing suite and solves for the cheapest decisive command in the legal menu. It keeps earlier assertions and challenges them with another design. Inspect the printed lab path, generated SPICE decks and disarmed plans. The three displayed frequencies in the example are **4,165**, **2,870** and **2,252 Hz**. The output directory is resumable. Changed input or conflicting evidence stops the run.

[Search algorithm and failure cases](docs/HUNT.md) · [Import your circuit](docs/INPUT.md) · [Prove a tolerance guarantee](docs/BRANCH-PROOF.md)

## What the study found

| Experiment | Result | How to examine it |
| --- | --- | --- |
| Existing checks | A candidate passes two published low-pass screens. A new 1,308 Hz sample changes both decisions. | [Bandwidth example](docs/REPLAY.md#published-bandwidth-screens) |
| Component substitutions | 355 simulated misses in 807 alternatives. The minimum shared upgrade uses 32 settings. | [Case summaries](results/summary.json) |
| Structural changes after that upgrade | 2,076 more misses in 20,944 generated variants. Two methods agreed on 1,697,872,960 decisions. ngspice reproduced the selected failures. | [All variants](output/enumeration/index.csv) · [Cost proofs](docs/CENSUS.md) |
| Part and measurement errors | A single robust probe exists for 1,227 of those 2,076. A joint schedule keeps every nominal detection and adds each attainable single-probe guarantee. | [153 settings and 17 capture files](output/schedule/summary.json) |
| Moving resonance | For both Match and Tank, six extra probes achieve the minimum fixed cost. Each sequence covers the entire component box. | [Bounds and checks](docs/BRANCH-PROOF.md) |
| Measured converter data | A width check selected on two ramps caught three further ramps and the separate sine result. Five comparisons passed. | [Evidence and sources](docs/CONVERTER.md) |

The populations overlap. Counts refer to variants and measurement trials. Related designs can share one failure mechanism. Costs refer to a discrete instrument menu and modeled acquisition time. Physical settling, losses, loading, temperature and calibration need separate verification. A negative finite search cannot establish arbitrary continuous behavior.

## Replay the measured result

Run the optional command below to read the ten [published ramp files](https://github.com/kitanokitsune/rp2040adc_correction/tree/5bcc701254b4bac8d68173ec598c5dc6a48e2262/actual_adc_data) into memory. It checks the source hashes, selects a new assertion on two devices and grades the remaining eight. It also checks the original two-level experiment with all ten choices of calibration pair. No measurement file is written.

~~~sh
python3 -m tools.converter --download-ramps
~~~

The sine result uses six saved window totals unless you supply the [separate measured listing](docs/CONVERTER.md). Code 511 is **9.29 times** the local mean in that study. The application limit here is four. The underlying behavior was already documented.

## Evaluate a hardware agent

The host reveals the current measurements, allowed bands, uncertainty and price. The policy has at most eight additional purchases and three seconds of modeled acquisition time. A failure counts only at a purchased setting with independent support. Try the example client on three tracks.

~~~sh
python3 bench/agents/endpoint.py --count 12 --noise
python3 bench/agents/endpoint.py --active --count 12 --noise
python3 bench/agents/endpoint.py --branches --count 12 --noise
~~~

The original policy verified 237 of 237 positive designs under ideal readings on seven held-out passive families and 691 of 711 trials under three perturbations. It also verified 340 of 342 perturbed positive trials on five active families, compared with 338 for the simpler edge policy. In a separate archived microstrip study it found neither of two rare misses.

On new branches attached to the eleven known parents, the adaptive fit found **1,971 of 2,076** failures with perturbed readings. Sampling edges and gaps found **1,237**. Both had zero alarms on the 6,225 fully passing controls. Another 26 adaptive and 23 edge proposals lacked support and earned no credit. These are deterministic policies tested with one perturbation per design.

Replay the only ideal-reading failure the adaptive policy missed. Its eight probes fell below a narrow resonance. The circuit model finds a decisive measurement at 15,994 Hz.

~~~sh
python3 -m tools.paired --replay ridge d18def09bc08a
~~~

[Write an agent](docs/REPLAY.md#agent-protocol) · [Original split](docs/CHALLENGE.md) · [Structural contest](docs/BRANCH-CONTEST.md) · [Paired scores](output/branch-contest/summary.json)

## Verify and export

~~~sh
python3 -m tools.source_check
python3 -B -m unittest discover -v
python3 -m tools.source_check --plans build/instruments
~~~

The last command expands every structural case into the matching circuit, decision and instrument files. All output stays local. The [reproduction guide](docs/REPLAY.md) distinguishes independent solver checks from stored aggregates, and lists the optional C++17, Node and ngspice steps.

This public source edition includes project-authored models, source code, test definitions, derived tables, price certificates, reviewed instrument instructions and the editable [passive fixture](instruments/fixture/README.md). It excludes original measurement files, private site profiles, capture streams, third-party software, binaries and generated archives. The measurement code can grade a local ramp without sending it anywhere.
