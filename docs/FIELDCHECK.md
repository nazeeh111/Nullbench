# Fieldcheck

A small test should survive more than a second calculation on the same numbers. Start with a measurement the search has never used, keep the original prediction and ask what evidence could contradict it.

In the [converter experiment](FIELD-RESULTS.md#the-analog-link), two extra commands settle a question about **every possible straight-line calibration**. A separate sweep confirms the conflict. A deployable calculation then recovers the commanded value to the study tolerance. The [capacity experiment](FIELD-RESULTS.md#capacity-under-load) asks which current readings the logger can discard. The [bearing experiment](FIELD-RESULTS.md#three-cincinnati-runs) uses a second transducer and accounts for unknown trigger placement.

## Open the offline lab

Run from the checkout root with Python 3.10 or later.

~~~sh
python3 -m tools.fieldcheck lab
python3 -m tools.field_review
~~~

Open **build/fieldcheck/Fieldcheck.html**. No server or installation is necessary. To build a portable standard-library archive use

~~~sh
python3 -m tools.field_pack
python3 build/field-portable/Fieldcheck.pyz lab build/my-lab
~~~

The portable app contains the viewer, synthetic CSV examples, passive test settings and local tools. Keep the full checkout for the source-study replays.

| View | A concrete exercise |
| --- | --- |
| Analog link | Discard any one of the four observations. The remaining error floor still exceeds two commands. Then try the repair at ±4 and ±9 ADC counts. |
| Gate returns | Compare the configuration and repair, then buy the 97th byte. Test a missing word and widen the tolerated pulse widths. |
| Two tones | Compare both policies on CA2. Reveal the following three discharges. Repeat at −10 °C. |
| Charge proof | Choose B0006, discharge 127. Use one fewer reading. Restore the minimum and examine the two recharges. Try the one-loss shared plan. |
| Bearings | Check what happened to the level alarm and compare the unsuccessful first attempt on bearing 4 with its single retry. |
| Agent trials | Move the deadline from 10 to 30 to 40 visits. The better policy depends on the deadline. |
| Your signals | Try the synthetic example. Then import two-tone measurements and the separate discharge results locally. |

The [timing experiment](FIELD-RESEARCH.md) has two ways to resolve a boundary case, and a counterexample when the signal changes by just one sample. The [schedule compiler](FIELD-SCHEDULE.md) prices unfamiliar clocks.

## Evidence boundaries

* **Independent physical evidence** here means a separate archived physical observation. Some studies add another sensor or a separate acquisition method. The operator or original experimenter's diagnosis is checked separately where available. No new independent laboratory replicated these studies.
* **Unseen** means the stated waveform or file was withheld from this project or from the decision function until the recorded stage. Source reports were public. Labels can be identifiable. Each protocol specifies the actual boundary. The local locks establish file identities and reproducibility. They do not supply a third-party timestamp or external blinding.
* **Cheapest** refers to the stated measurement menu and objective. Reading count, signal periods, simultaneous exposure length and capacity assays have different costs. No currency or wall-clock conversion is implied.
* **Acceptance** is explicit in each experiment. The C3 project actually recorded a coverage check. The NASA notes give capacity criteria. Other early checks and accuracy limits are application tests introduced here. A diagnostic cue from a bearing or drive does not establish an unstated contractual limit.

## Navigate the repository

[Results](FIELD-RESULTS.md) · [Methods](FIELD-METHOD.md) · [Reproduce](FIELD-REPLAY.md) · [Supply your own measurements](FIELD-BENCH.md) · [Agent trials](FIELD-AGENT.md) · [Sources](FIELD-SOURCES.md)

The existing [Loadline](LOADLINE.md) and [Trace](TRACE.md) tools work on circuit models and acceptance gaps. The original [hardware workflow](LOAD-BENCH.md) has separate instrument profiles. Fieldcheck's measurement adapters remain passive and make no device connections.
