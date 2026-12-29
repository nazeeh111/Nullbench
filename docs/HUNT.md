# Start with a requirement and one reference

Nullbench can add a circuit branch, look for a design that passes the installed checks, find the lowest-cost experiment exposing it, store a new assertion and try again against the stronger suite. It needs a stated requirement. Examples below model the ratio between two terminal voltages over a specified set of frequency bands.

## Run it

From the source root, use Python 3.10 or later. These commands perform a search in a new local folder, extend it to three discoveries, and then replay the evidence. They do not connect to a device.

~~~sh
python3 -m tools.hunt examples/spice/spec.json examples/spice/nominal.cir build/search --rounds 1
python3 -m tools.hunt examples/spice/spec.json examples/spice/nominal.cir build/search --rounds 3
python3 -m tools.hunt examples/spice/spec.json examples/spice/nominal.cir build/search --rounds 3 --check
python3 -m nullbench history build/search/history
~~~

The rounds argument is the target total, from one through eight. Repeating a completed request verifies its recorded input, experiments, suite generations and saved files. Increasing the target starts with the installed suite. Use a new folder after changing a contract or control. A completed loop may stop early when the proposal filter runs out of candidates.

Supply a trusted ngspice executable on the **first** run to require additional external circuit verification. Use that executable for extensions to the same study. The simulator receives fresh passive decks after [strict input parsing](INPUT.md). Study data never go directly to the simulator as executable instructions. This source edition includes the reduced results. Run a new simulation in a fresh directory to create logs.

~~~sh
python3 -m tools.hunt examples/spice/rc-stop.json examples/spice/rc-control.cir build/rc --rounds 3 --ngspice /path/to/ngspice
python3 -m tools.hunt examples/spice/rc-stop.json examples/spice/rc-control.cir build/rc --check
~~~

## What happened in two searches

The [Ridge control](../examples/spice/nominal.cir) must keep its gain between 0.93 and 1.04. A shunt draws current away from the output near its resonance. The [low-pass control](../examples/spice/rc-control.cir) must stay below 0.35 above 5 kHz through 30 kHz. A bridge to the input bypasses part of the low-pass network. The reference keeps every original component and connection.

| Reference | Round | Tests already passed | Qualifying forecasts | Added setting | Gain in V/V | Extra time |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Ridge | 1 | 4 | 239 | 4,165 Hz | 0.917955 | 115.986 ms |
| Ridge | 2 | 5 | 198 | 2,870 Hz | 0.917840 | 124.653 ms |
| Ridge | 3 | 6 | 176 | 2,252 Hz | 0.917726 | 149.080 ms |
| Low-pass | 1 | 2 | 85 | 27,318 Hz | 0.362046 | 85.027 ms |
| Low-pass | 2 | 3 | 81 | 21,704 Hz | 0.362187 | 87.882 ms |
| Low-pass | 3 | 4 | 71 | 14,698 Hz | 0.362086 | 89.639 ms |

All six commands use the quick profile. Each reported violation lies beyond a single allowance of 0.012. These are the cheapest nominal settings in the declared menu. The gains are close to the decision boundary. A more conservative [continuous component analysis](BRANCH-PROOF.md) considers error in parts, frequency and the readings themselves.

Open the Lab.html path printed by a new run. In each run, the standalone report asks which tests would suffice if all three builds arrived at once. The installed plan keeps earlier tests. These decisions differ.

| Reference | Cheaper retrospective selection | Cost if pooled | Cost retaining each upgrade |
| --- | --- | ---: | ---: |
| Ridge | 2,252 Hz | 149.080 ms | 389.719 ms |
| Low-pass | 21,704 and 14,698 Hz | 177.521 ms | 262.548 ms |

This is one reason to price the experiment that matters to the engineer. A single probe, a batch chosen with advance knowledge and an extension of a versioned suite have different objectives. Acquisition during discovery is extra.

## Read the evidence

1. The [Ridge record](../output/hunt/ridge/reports/003.json) and [low-pass record](../output/hunt/rc/reports/003.json) give the full decisions, part values, previous check counts, price and final history identifier.
2. Each numbered file under rounds contains the search result, proposed measurement, generated simulator requests and replies where enabled. The history contains the full case and accepted suite for that generation. Run the history check with the expected head stored separately to detect rollback.
3. The final run includes accepted.plan.json for the installed checks, the circuit cases and a receipt identifying the saved files. The [single-control experiment](../output/hunt/rc/reports/001.json) was extended in place and remains reproducible. Armed operation requires separate [site preparation](BENCH.md).

## Where the search fails

The small proposal generator has 1,904 choices per reference. It computes the loaded output using the original voltage and the impedance looking back from the output. It quickly rejects cases that miss the existing checks, resonate outside the bands or have too little separation around the nominal center. Selection favors separation on both the old and new measurements. Only then does the compiler check the full model and choose an experiment. See the [recorded design rules](RECHALLENGE.md).

The second study started from the original eleven parent circuits after the 32 stored additions. Ridge was a pilot. Of the other ten families the search returned a certified new topology in nine. Across those ten the screen went from 1,322 qualifying proposals before the 32 additions to 805 after them and 593 after the nine extensions. All previous rejections remained rejected. The saved numerical agent found the selected nine out of nine with exact observations and 24 of 27 under three perturbations. The edge policy found 21 of 27. This small test selected strongly separated designs. Its results do not describe the whole population.

Sense gave no proposal. The [exhaustive follow-up](CENSUS.md) found nine genuine model failures in that same family. Treat a negative search as a reason to examine coverage. It cannot certify compliance. The [offline Design view](../README.md#try-the-lab) exposes the entire menu and lets you test the effect of one new setting on other builds.
