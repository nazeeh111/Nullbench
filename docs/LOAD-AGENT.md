# A one-measurement challenge for an analog agent

An agent sees two sets of complex gain readings at four frequencies and four load states. It receives an application requirement, a priced resistor and capture menu, and a bound on the control's output impedance. It does not receive either schematic, the fault class, the reference graph ID, the planted frequency, the random seed or an oracle sweep. One optional scouting frequency is allowed before a final paired test. A fixture problem or a healthy circuit may warrant no proposal.

## Run and replay

~~~sh
python3 -m tools.load_agent --out build/load-run.json
python3 -m tools.load_agent --check build/load-run.json
~~~

The default seed 37067 yields one graph with eight shuffled episodes. The built-in policy returned five paired rejections, two abstentions and one held fixture. It requested 32 additional complex readings and spent 2,184,404 modeled microseconds on final paired acquisitions. The independent simulation path adds --ngspice PATH to both commands. It regenerates decks for every chosen setting from validated RLC primitives and compares complex voltages.

Use --graphs 8 and a new --seed for a larger sample. Use the same seed, graph count and simulator option when checking a receipt. The [fixed transfer study](LOAD-PROTOCOL.md) separates model-specific results and counterfactual scouting strategies. This interactive policy chooses a single route, so its totals answer a different question.

## Connect an agent

Run with --stdio. Read one JSON line from standard output, write one JSON line of at most 1,024 characters including the newline to standard input and flush. Continue until the final nullbench-load-result/1 record. Each nullbench-load-request/1 record contains the following.

| Field | Meaning |
| --- | --- |
| spec | The [measurement and price contract](LOADLINE.md#plan-from-your-own-measurements) |
| readings | The original CSV with all four states on both devices at each installed frequency |
| domain | Search limits, a control impedance bound and a candidate one-resonator model. The hidden device can violate that model |
| remaining_probes | One or zero |
| extra | Null, or the requested frequency and its eight readings |

Choose exactly one action. These separate examples show the three legal forms. Choose a load and recipe actually present in the current menu.

~~~json
{"probe":14137}
~~~

~~~json
{"test":{"hz":14137,"ohm":2400,"recipe":"quick"}}
~~~

~~~json
{"stop":true}
~~~

A probe must be an unused integer Hz within the declared range. It buys eight phasors and returns a new request. It cannot be repeated. The final setting can be an installed frequency or a new one. The evaluator solves the actual loaded networks at the least favorable resistance within tolerance. It checks both control acceptance and suspect rejection with the same two-guard rule as the proof engine. A fixed model forecast can be scored directly. Its assumptions may fail. A second round of proposals following a final test is unavailable.

## Interpret the score

- **paired-rejection** means both required margins are present on the withheld circuits.
- **control-margin** means the test risks a good unit.
- **miss** means the suspect never crossed the required rejection margin.
- **held** means the agent withheld a claim when the old screen or a planted fixture change invalidated it. A purchase on such an episode is an **invalid-claim**.
- **abstain** includes both appropriate restraint on a control and missed opportunities on a possible failure.

Compare paired successes together with wrong claims, lost control margin, phasor cost and the total modeled acquisition time. The timing model excludes the scouting cost, which is counted in observations. Never rank agents by proposal count alone.

The saved record has actions, input identities, circuit identities, condition labels, grades and modeled costs. Replay regenerates the measurement stream and regrades each action. Keep held-out receipts and seeds separate from the agent during evaluation. This protocol tests information flow. The CLI does not isolate a process that can read the evaluator source or files. For independent submissions use a separate runner with private seeds and pass only messages through the interface. The [existing Trace arena](TRACE-ARENA.md) also supports the longer frequency-search and recorded-impedance tasks.
