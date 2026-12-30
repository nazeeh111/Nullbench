# Test a measurement policy

The evaluator owns the hidden unit. A policy receives its specification, healthy loaded reference, the measurements it is allowed to see and its remaining budget. A successful transfer episode must start with all installed checks passing, produce a guarded measured failure, and independently fail the same guard on the hidden circuit. Each purchase is charged even when it fails to decide anything.

## Run a baseline

~~~sh
python3 -m tools.arena --policy rational --out build/rational.json
python3 -m tools.arena --check build/rational.json
python3 -m tools.arena --policy inverse --out build/inverse.json
python3 -m tools.arena --check build/inverse.json
~~~

There are 36 simulated episodes per seed, subject to the generator's availability cap. Each starts with seven installed readings. Up to four additional purchases are allowed. The standard radius is 0.012 V/V. The calibrated condition uses 0.0003 V/V. Change `--seed` to generate another suite and `--order` to permute it. Use `--limit 1` for a smoke test. A limited prefix is unsuitable for reporting a benchmark result.

Use the same evaluation flags when replaying. For an independent simulator add `--ngspice /path/to/ngspice` to both the run and check. The receipt includes its executable digest, count and maximum discrepancy. Reproducing a byte-identical external receipt requires the same executable and compatible arithmetic. [The aggregate checker](../tools/trace_review.py) can regrade the shipped actions without that executable.

## Write a policy in any language

Run `python3 -m tools.arena --policy stdio --out build/agent.json` as the evaluator. Connect your policy to its standard streams. The evaluator emits one JSON object followed by a newline and flushes it. Return exactly one action followed by a newline. Do not echo prompts or diagnostics to the action stream.

| Incoming field | Meaning |
| --- | --- |
| `format` | `nullbench-purchase/1` for a decision, `nullbench-arena-score/1` when the run has ended |
| `task` | `transfer` or `impedance` |
| `purchases`, `remaining` | Number used in this episode and number still available. Zero purchases starts a new episode. |
| `spent_us` | Additional acquisition time in integer microseconds |
| `trace` | For transfer, a [Trace input](TRACE.md) with the original and purchased observations in order |
| `installed`, `observations`, `scale_ohm` | For impedance, four installed frequencies, measured rows and the original fixed scale |

A transfer action chooses a legal unused frequency and recipe pair.

~~~json
{"hz":14500,"recipe":"quick"}
~~~

For impedance use a single integer hertz value strictly between the first and last installed settings.

~~~json
{"hz":143}
~~~

To end the current episode without a positive claim send `{"stop":true}`. A malformed, duplicate or out-of-band action aborts the evaluation. A measured transfer failure ends the episode. It is marked `unconfirmed` without credit if its independent nominal response overlaps the same guard. The policy receives no special hint from that check. Eight additional readings are permitted for the measured impedance task. Low coherence and uncertainty are charged as purchases.

A policy never has to know the generator's truth label, device name, latent fault or random seed. The reference, readings and model assumptions are visible. For a blind experiment use a fresh seed, withhold the repository and measurement archives from the policy, isolate the two processes and release the receipts after decisions are fixed. Public seeds, public archives and local action replay alone cannot enforce blinding. A transcript proves that actions and scores reconcile under the evaluator. It does not authenticate the author of the actions.

Keep hits, first-purchase detections, unconfirmed outcomes, control alarms and total cost together. A strategy that never measures anything cannot be ranked from price alone. The default rational and edge policies use the readings and menu. The inverse policy additionally uses the healthy netlist. Their comparison includes that information advantage.

## Optional measured evaluation

The single-device replay uses the original [DTU release](https://github.com/dtu-act/loudspeaker-measurements-data/releases/tag/v1.0) and NumPy. Keep the downloaded ZIP local. Supply its path to `--archive`, or use a directory of extracted `bo-encl.asdf`, `huawei-resonator-1.asdf`, `huawei-vented-1.asdf` and `libratone_3inch.asdf`. The release's internal paths use `NAME/processed.asdf`. The archive reader validates the recorded member and never executes expressions from it.

~~~sh
python3 -m tools.arena --archive ARCHIVE.zip --policy rational --out build/recorded.json
python3 -m tools.arena --archive ARCHIVE.zip --check build/recorded.json
~~~

Each action reveals one complex impedance estimate. The controller can use `rational`, `adaptive`, `gaps` or `stdio`. A measured rejection requires squared coherence at least 0.95 and magnitude strictly greater than 3.1 times the fixed scale. Repeats are checked on another noise seed and a sweep. Both require all four original checks to pass and the same purchased frequency to fail. Read the [measurement protocol](DRIVER-PROTOCOL.md) and [follow-up](RESONANCE-PROTOCOL.md) before interpreting the results.

## Run on your own impedance data

Supply the four installed rows first, in increasing order from 20 through 640 Hz. The first and fourth frequencies bound the search. Append actual new measurements in purchase order. The estimator proposes settings only. Your measured data determine the outcome.

~~~sh
python3 -m tools.impedance --example > build/impedance.csv
python3 -m tools.impedance build/impedance.csv --maximum 12 --guard 0.4
~~~

The CSV header is `hz,real_ohm,imag_ohm,coherence`. Replace the numerical example limit and absolute guard in ohms with the reviewed application values. Use `--research` only to reproduce the retrospective study. Model fits need NumPy. The gap policy runs with just Python. A passed row or exhausted budget never certifies compliance.
