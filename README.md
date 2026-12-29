# Nullbench

**Find a circuit that passes its acceptance tests and fails its specification. Choose the least expensive measurement that proves it, then make the failure a regression test.**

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
