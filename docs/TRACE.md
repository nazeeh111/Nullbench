# From eight passing checks to a decisive experiment

An engineer has the reference circuit and a handful of complex measurements from an assembled unit. A curve fit can point to a resonance. The harder question is which tests will still work if a different circuit explains those same measurements. Trace treats each plausible alternative as a challenge to the proposed plan.

![Two alternative circuits with different rejection regions](trace.svg)

## Use a new circuit

From the project root, generate two editable inputs. Replace the example with a passive reference and the measured transfer from your unit. Keep the load and probe model in the reference.

~~~sh
python3 -m tools.locate --example build/input
python3 -m tools.locate build/input --out build/result
python3 -m tools.locate --check build/result
~~~

Open **build/result/Trace.html**. The output is local, including its plots and downloadable plans. Run the same command on an unchanged input to check and reuse its output. Use a fresh directory after changing the input or software. Without `--out`, the solver selects a directory under `build/trace` from the input and iteration limits. Add `--json` for an agent.

For a form with live local solving, run `python3 -m tools.locate --serve` and open the printed address on the same computer. The solver binds only to the loopback interface. Its endpoint accepts text and returns a local archive. It has no instrument endpoint. Save your bundle before stopping the session. The static file also works disconnected. In that view **New trace** edits inputs for the command line.

### The two files

**reference.cir** uses an optional unit AC drive and positive R, L and C values. Name parts with a letter and digits. Use `in`, `out` and `0` for the drive, sense and common nodes. Supply a band comment for each disjoint interval in ascending order. The following abbreviated example accepts gain from 0.93 through 1.04 over 1,000 to 42,000 Hz.

~~~text
* band 1000 42000 0.93 1.04
Vin in 0 AC 1
R1 in out 33
R2 out 0 22k
L1 out n1 10m
C1 n1 n2 6.8n
R3 n2 0 4700
R99 out 0 1meg
C99 out 0 40p
.end
~~~

SPICE `m` denotes milli and `meg` denotes mega. Names are case insensitive. The parser accepts numeric values and standard multipliers. It rejects includes, control blocks, custom models, active devices, duplicate identifiers and disconnected networks. The inverse solver accepts up to 15 reference parts and 10 nodes including terminals. Simulator checks regenerate their decks from validated primitives.

**readings.csv** starts with exactly this header.

~~~csv
hz,recipe,real,imag,radius
~~~

Each row gives the integer measurement frequency, recipe name, real and imaginary parts of the calibrated output-to-input voltage ratio, and an absolute error radius in V/V. The disk must contain the true complex ratio at that frequency. A gain and phase observation converts to real and imaginary parts by multiplying the gain by the cosine and sine of phase in radians. Include phase, channel calibration, fixture and source uncertainty in the bound. Never lower a radius because a narrower model gives a convenient answer.

Without a separate specification, every supplied row is installed. The quick recipe has two records and a 0.012 V/V guard. Fine has six and 0.004 V/V. The example uses 80 settling cycles, 20 ms fixed time and 30 ms transfer time per record plus the acquisition buffers. The original eight rows of the editable example all become installed checks. The built-in demo represents those same eight as four original checks plus four previously installed additions. Their suite bindings differ.

### Carry forward an existing contract

Supply `spec.json` beside the two files to override the default profile. Its `legacy` rows must be first. The [existing SPICE example](../examples/spice/spec.json) shows the fields. With a bound `prior.json`, its additions follow those original rows in order. Additional observations come last. The instrument runner requires a separate, reviewed fixture and site profile.

An optional `options.json` can specify the placement family, an integer future source-frequency uncertainty up to 25 Hz, and positive physical bounds. The defaults below are in ohms, henries and farads.

~~~json
{"mode":"either","source_hz":0,"domain":{"r":[1,10000],"l":[0.00001,1],"c":[1e-10,0.0001]}}
~~~

Use `link` for an extra series RLC path between two nodes or `series` for a parallel resonator in series with an existing part. Both families omit branches directly across the ideal source. The search admits one added resonator. The healthy circuit is also tested for compatibility. An unmodified but electrically different topology, drift in the original components or a second resonator may invalidate the inference. The original rows use calibrated integer frequencies. A future source bound applies to proposed tests, and the model then covers every actual frequency within that window.

The complete `trace.json` is the lossless alternative to the folder. Use it to preserve an existing suite binding exactly, including JSON number representations. Do not rebuild a prior from a retyped netlist. Up to 64 installed settings and 80 total observations are accepted. Settings are unique pairs of frequency and recipe. Repeated samples belong in the estimation of one row and its error allowance.

## Read the decision

| Result | Meaning and next action |
| --- | --- |
| Minimum proved | The fixed probes cover all compatible units under the declared model. The cheapest way to catch an explicit subset costs the same. |
| Cost bounded | The probes work. The best lower price is still below their cost. |
| Exploratory | The setting distinguishes explicit alternatives or tests one example. Buy a reading and replan. |
| Original checks blocked | At least one prerequisite failed or remains uncertain. Resolve it first. |
| Inconsistent | All modeled locations and the reference are excluded. Suggested rechecks are supported by fits to the other rows. No row was silently removed. |
| Unresolved | The proof budget ran out, the reference still fits or the control cannot be protected. This gives no compliance guarantee. |
| Observed failure | Retain the reading and review the separate repeatability report. Confirm the installed checks again on both the control and unit. |

The header’s cost covers only the newly proposed settings. A fixed sequence is priced in full. Earlier purchases, mandatory rechecks, repeated setup when plans split, and calibration work are separate. Time is the declared model in microseconds. It excludes staff time, connection latency, proof search and unmodeled fixture operations.

To add measured settings, supply the same CSV header and an ordered prefix of the next recommendation. Earlier readings are retained and a new result is written.

~~~sh
python3 -m tools.locate build/result --append next.csv --out build/result-2
~~~

A single recorded fixed-plan capture can be re-reduced using `--capture CAPTURE_FOLDER` in place of `--append next.csv`. Trace reacquires the earlier exploratory rows with the original checks and the new command. It uses the fresh record as a whole. This avoids combining readings from two sessions as if they came from the same sweep. A confirmation retests only the prior and the chosen failure. Read multiple batches using the [batch workflow](BENCH.md).

## How valuable is a better calibration?

~~~sh
python3 -m tools.precision build/result/trace.json --radius 0.00025 --out build/calibration.json
python3 -m tools.precision build/result/trace.json --check build/calibration.json
~~~

On the provided example, row seven at 19,291 Hz is sufficient if its existing center can be supported at 0.00025 V/V. A 15,923 Hz quick test then costs 89.221 ms. This saves 89.207 ms before any recalibration cost. The solver minimizes the number of tightened rows and then the price of a single probe. It never edits a measurement. New readings with different centers require a fresh analysis.

## Stop a flaky failure from becoming a regression

~~~sh
python3 -m tools.trace_review --example single > build/marginal.json
python3 -m tools.locate build/marginal.json --out build/repeat
python3 -m tools.locate --check build/repeat
~~~

The example first fails at 13,595 Hz. One compatible circuit can escape that same test on repeat. A fine test at 13,779 Hz is proved robust in the stated model. Use `--example sequence` to see a case where no single setting works. Three quick settings are sufficient together.

| File | Purpose |
| --- | --- |
| `trace.json`, `proof.json`, `dispatch.json` | Observations, model witnesses, guards, prices and disposition |
| `case.json`, `prior.json` | Validated reference, example alternatives if available, and the installed suite |
| `candidate.suite.json` | Prior plus proposed settings. Exploratory settings have no acceptance authority. |
| `collection.suite.json` | Extra exploratory readings needed for a complete fresh acquisition, when applicable |
| `trace-batches.json`, `trace-part*.plan.json` | Disarmed collection schedule, including every mandatory part |
| `repeat.json`, `repeat.suite.json`, `repeat-batches.json` | Repeatability argument and, when supported, a separate stronger schedule |
| `receipt.json` | Hash of each output. The checker also regenerates the decision and plans. |

If hardware limits prevent compilation, the mathematical result and reason remain available. A model result never replaces an installed suite. For a [field extension](TRACE-BENCH.md), isolate a single failing setting and require fresh paired confirmation.

## Offline distribution

~~~sh
python3 -m tools.trace_package
python3 -m tools.trace_package --check
~~~

The output contains `build/portable/Trace.html` and `build/portable/Trace.pyz`. Copy either to another machine. The Python application accepts the same arguments as `tools.locate`, with `precision` and `impedance` subcommands for the other planning tasks. The physical controller is separate from the planning app.

The optional command `python3 -m tests.trace_http` uses Node to test the form, actual HTTP decoding, solver response and archive download with a local in-memory connection. It opens no port and does not exercise a browser’s layout engine.

[Model and proofs](TRACE-METHOD.md) · [Trial evidence](TRACE-RESULTS.md) · [Agent protocol](TRACE-ARENA.md) · [Instrument workflow](TRACE-BENCH.md)
