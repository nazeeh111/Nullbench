# Reproduce and extend the study

This repository is the public source edition. It contains the circuit definitions, the benchmark policies, numerical reductions and checkable decisions. It does not contain source measurement files, lab identities, full waveform streams, simulator logs, compiled executables, caches or a deployed service. No device is needed to reproduce the model tests.

## First checks

Use Python 3.10 or later, from the repository root.

~~~sh
python3 -m tools.source_check
python3 -m tools.showcase
python3 -m unittest discover -v
~~~

The source checker validates the listed files, the five classifications of all 20,944 branch variants, the two sets of agent totals, the converter width decisions and the complete acquisition schedule. It also reconstructs the lower bounds for the ten fixed sequences. Add --deep to recompute all individual and shared prices, the full tolerance intervals and the continuous sequence certificates. The detailed check is substantially slower. It reads or recomputes model evidence and never calls a bench.

The app is self-contained at build/Nullbench.html. The template and scripts use system fonts and make no network requests. If a file already exists it must be byte-identical. After a source change use a new --out path. The optional UI logic checks need Node.

~~~sh
node tests/showcase.mjs build/Nullbench.html
~~~

The test executes the application's JavaScript with an isolated document double, including downloads. A rendered browser layout and a physical bench are separate tests.

## Search from a reference and save an assertion

Follow [the walkthrough](HUNT.md) for two example searches. To study a particular recorded alternative, extract it and inspect the two different prices. Each extraction keeps the original checks.

~~~sh
python3 -m tools.closure --family ridge --case d9e71fb9c77e6 --extract build/ridge
python3 -m nullbench plan build/ridge/individual.plan.json
python3 -m nullbench plan build/ridge/tolerance.plan.json
python3 -m nullbench.batches compile build/ridge/case.json build/ridge/combined.suite.json build/combined
python3 -m nullbench.batches inspect build/combined/fixed-batches.json
~~~

The selected commands are 4,165 Hz at nominal values and 3,692 Hz when the three added parts and measurements can vary. The new assertions are limits on gain. Component identifiers play no role in grading a future build. The [price derivation](PROOF.md) and [continuous proof](BRANCH-PROOF.md) describe the uncertainty budgets.

## Rebuild every structural result

The source data include lossless classifications in plain JSON. The following sequence writes new outputs under build. It requires a C++17 compiler for the star-mesh cross-check. The final command additionally needs an independently trusted [ngspice](https://ngspice.sourceforge.io/) executable. Simulation sees validated generated decks. All computation can be stopped and resumed using the same destinations.

~~~sh
python3 -u -m tools.population --out build/grid --cache build/grid-batches --workers 2
python3 -u -m tools.portproof --out build/grid --cache build/polynomial
python3 -u -m tools.closure --out build/grid
python3 -u -m tools.population_spice --out build/grid --cache build/solver-batches --ngspice /path/to/ngspice
~~~

Compare build/grid/grid-summary.json, polynomial-audit.json and summary.json against the corresponding files under output/enumeration. Identical constants, model revisions and decisions should produce identical hashes over the numerical objects. Separate simulator versions can have different executable and output digests. The [ngspice 46 summary](../output/enumeration/ngspice-summary.json) has 2,076 confirmed misses, 2,119 generated decks and 18,404 sampled frequencies counted per deck. Independent solvers of the same model do not establish physical replication.

The [additional study](VARIATION.md) expands one branch at a time into a continuous tolerance range. Its numeric cross-check computes complex stationary points at the two frequency offsets and the commanded frequency. Keep the published reductions as the original inputs to these independent regeneration steps.

~~~sh
python3 -u -m tools.variation --out build/tolerance --cache build/tolerance-batches
python3 -u -m tools.variation_audit --out build/tolerance
python3 -u -m tools.schedule --out build/scheduled
python3 -u -m tools.portfolio --cohort --out build/sequences
python3 -u -m tools.portfolio_spice --out build/sequences --ngspice /path/to/ngspice
~~~

A single command cannot force a violation on 849 designs. A follow-up [negative test](LIMIT-STUDY.md) found 38 cases where an allowed unit can return inside the entire nominal mask and 69 more where every mandatory rejection can be avoided under the allowed error. In the other 742 cases its limited set of obstruction points was inconclusive. The [summary](../output/limit/summary.json) keeps every case in the count. Failure to find an obstruction does not prove that a finite combination exists.

## Agent protocol

A JSON-lines host accepts one action only in an open state. It reports legal frequency bands, measurement recipes, price terms, original measurements, purchased observations and the remaining call and time budgets. Supply one integer frequency and a recipe or stop. The host charges the declared price, rejects repeated settings and returns a new state. A terminal result needs no response.

~~~sh
printf '%s\n' '{"hz":17696,"recipe":"quick"}' | python3 -m nullbench arena examples/ridge.json d0ecc83aa7f77
python3 bench/agents/endpoint.py --count 12 --noise
python3 bench/agents/endpoint.py --active --count 12 --noise
python3 bench/agents/endpoint.py --branches --count 12 --noise
~~~

Use the [client](../bench/agents/endpoint.py) as an example. To connect an external policy, run one of the hosts directly and pass the messages through standard input and output.

~~~sh
python3 -m tools.contest --split heldout --seed 17 --count 20
python3 -m tools.active arena --count 20
python3 -m tools.branch_contest arena --count 20 --noise --record build/trial.json
~~~

A new observation must fail with its guard and the unperturbed grid must confirm that same purchase. Overlapping intervals and failures already present in the installed tests cannot earn a hit. The host never executes contestant code. It cannot prevent a contestant running on the same host from opening the public answer files. Isolate the evaluator and rotate private cases when using the scores externally. These experiments score numerical policies, with no external language model in the loop.

### The case both policies missed

The [Ridge score table](../output/derived/paired/ridge.csv) records each policy’s grade, number of purchases and modeled microseconds per design. Recompute the table totals or run all four trials for one design.

~~~sh
python3 -m tools.paired
python3 -m tools.paired --replay ridge d18def09bc08a
~~~

For this design, the quick recipe can prove a failure from 15,836 through 15,996 Hz. The fine recipe extends that range to 15,830 through 16,001 Hz. With ideal readings all eight adaptive probes were below that range. The cheapest decisive command costs 89,198 microseconds at 15,994 Hz. The price proof rules out 26,004 cheaper commands.

Across the full structural population, the adaptive fit verified 2,075 of 2,076 ideal cases and the edge policy verified 1,259. With matched perturbations both caught 1,235, only the fit caught 736, only edges caught two and both missed 103. Charging exploration on controls and unresolved designs too, the total cost per verified perturbed result was 5.820 modeled seconds for the fit and 10.204 for edges. This population reuses the eleven parent circuits. Only the original topology split tests held-out parents.

To regenerate the complete 83,776-trial comparison and replay its purchase records, run the following. The second command recomputes measurements, stop conditions and scores. Add --full to repeat the decisions as well.

~~~sh
python3 -u -m tools.branch_contest score --out build/agents --cache build/agent-batches
python3 -u -m tools.branch_contest score --out build/agents --check
python3 -m tools.paired --derive build/agents --tables build/paired
~~~

## Published bandwidth screens

The [Circuit Weaver example](https://github.com/mattpainter701/circuit-weaver/blob/6ae2043fff109959cd4aa591ae2b30bc550e4fd3/docs/project-workflows.md#explicit-spice-testbenches) and [CircuitCI example](https://github.com/lzbgt/circuitci/blob/d98ad8a1a045ecb231932c96c35e1278e7cac210/examples/good_generated_rc_lowpass_bode_observation/project.yaml) supply existing grids and thresholds. Among 588 alternative low-pass models, 544 passed both screens. Of those, 265 had an earlier modeled crossing. The selected design yields estimates near 1,580.05 and 1,575.09 Hz. The first crossings lie near 1,303 Hz. Switch from original to nominal in the Sweep view. One extra sample at 1,308 Hz changes both grades and preserves the original control.

The project ran four pinned Circuit Weaver numerical helpers. The Rust comparison implements the published conditions independently. No claim is made about running the original CircuitCI binary. The archive retains numerical reductions and code for regenerating [the study](CROSSING.md). Neither example promised to validate every new topology. The joint interpretation and error budget belong to this benchmark.

## Evidence boundaries

[The converter comparison](CONVERTER.md) describes the measured reductions and their limits. The public app can grade another locally supplied converter CSV, and the scripts can check a new pair of oscilloscope files. [The instrument instructions](BENCH.md) require a separate commissioning process. The fixture is a design for review and has no native DRC, fabrication or hardware validation. A generated plan or emulator receipt has no standing as an independently confirmed hardware failure.

The recorded targets and proof inputs are local reproducibility locks. The file hashes detect changes against a known version. Their presence alone cannot prove that a study was blinded or that a physical instrument was present.
