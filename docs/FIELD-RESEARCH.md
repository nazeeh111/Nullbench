# What would change the decision?

A test engineer can often get a compelling waveform in minutes. The hard part comes later. Can trigger movement, another calibration, a disabled path or a dropped reading explain the same evidence? Which part of the recording would actually separate the explanations? This release makes those questions executable in a few restricted signal families.

## A real intervention

The [original bench](FIELD-SOURCES.md#timing-bench) counted all 12,800 events at the expected time-to-digital converter destinations. None arrived at the wrong destination. Its eight quiet windows were empty. Two separate gate returns stayed high. The source team reported two physical shorts in its fixture. After repair, the event test gave the same result and both returns switched.

Nullbench rechecked both tests, first by reading packed samples and event files, then by testing sparse selections with a separately compiled C++ reader. Four bytes from each of eight returns identified the two high lines at the first setting. They stayed high in **404 of 404** captures. After repair both switched in **404 of 404**. Six other returns switched on both sides. The full sweeps are checks on a 32-byte screen. This is one historical intervention.

The initial prediction for a different 80-capture scan was wrong. The two high lines were present, **and a third line stayed low**. The source describes intentionally suppressing that line. The table separates the two interventions. Each row refers to an acquisition or mode, not a new set of defects.

| Mode | Returns 8 and 9, both on channel 12 | Returns 10 and 12 | Source of the comparison |
| --- | --- | --- | --- |
| Gate B intentionally off | 8 switches but movement stays inside five samples. 9 is low | Both high | Initial short configuration scan |
| Gate B restored before hardware repair | Both move by at least 14 samples | Both still high | Two held endpoint captures from the separate 20-point configuration check |
| Complementary mode, before repair | Both move by at least 14 samples | Both high | 101 settings per addressed input |
| Complementary mode, after repair | Both move by at least 10 samples | Both switch and move by at least eight samples on their own addressed tests | 101 settings per addressed input |

These are conditional lower bounds on circular movement from the selected packets. The reference is the other active returns. The source authors' account of the interventions was available. We can distinguish the recorded effects of configuration and repair. Liveness alone cannot identify a short, the original event test did not certify the gate path, and intervening power and setup changes preclude attributing every phase change to the repair.

[Gate protocol](FIELD-TIMING.md) · [Record comparison correction](FIELD-REPAIR.md) · [Configuration control](FIELD-CONTRAST.md) · [Initial result](../output/field/timing/discovery.json) · [Repeat](../output/field/timing/verification.json) · [Native audit](../output/field/timing/native.json)

## The 97th byte

Channel 6 illustrates a different problem on the same board. Its two returns, 14 and 15, were already switching before repair. After repair the question was whether their rising edges moved by **more than five samples** between the two endpoint commands. The first 96 bytes allow conflicting explanations for return 15. For each explanation, at least five of six simultaneous controls fit within one sample of its proposed common trigger change. The result below includes the permitted bit error.

| Available information | Possible movement of return 15 | Decision |
| --- | ---: | --- |
| 96 bytes, common trigger inferred from controls | 5 to 15 samples | Hold |
| One additional byte at offset 6 of setting 0, exact recurrence | 6 to 14 | Motion |
| Same extra read, allow one sample of edge jitter | Both 5 and 15 remain possible | Hold |
| Original 96 bytes, separately qualified trigger within ±2 samples of zero | 6 to 14 | Motion |
| Original 96 bytes, trigger only known within ±3 samples | 5 to 15 | Hold |

**Why the extra read matters.** The two [stored explanations](../output/field/contrast/discovery.json) put the first rising edge at sample 5 or 7. Under exact repetition the next byte admits only 6. That rules out the threshold case even allowing the one-bit budget. The [planner](FIELD-NEXT.md) reserved up to three extra bytes to recover the first rising position at that setting under every allowed bit error and erasure. None of the 28 cheaper fixed multisets guarantees that stronger result. Only the first byte was needed for the measured decision. This minimum is conditional on the existing 96 bytes and the single-setting goal. It does not establish a globally cheapest 97-byte test or guarantee that exact rise recovery settles a pair. If the actual rises were 5 and 45, even perfect target readings would still permit movements of 5 and 11 with common shifts of −3 and +3.

**Try to break it.** Let the later rising edge change by just one sample. Both 5 and 7 can now become 6, and both widths can change to 27 without moving the fall. Either account can match every later complete period on return 15 at that setting. The [independent check](../tools/field_recurrence.py) verifies the two counterexamples against both buffers. Each endpoint had 682 identical complete periods on this lane. Other lanes exhibited variation. Seeing stable periods in this record cannot independently qualify a future instrument. The clock-bound rows are sensitivity analyses, not measured calibration tolerances. Local analysis defaults to a hold at this boundary.

**Check alignment dependence.** Repeating the analysis at all 48 starting bits on four pairs gave 192 comparisons of the same eight endpoint captures. The base rule settled 144. On all 48 starts of channel 6 the extension settled the ambiguity with one extra byte under exact recurrence. These overlapping windows measure alignment sensitivity. Their number provides no estimate of field reliability. The liveness audit similarly checks 29,062,464 lane windows in 888 distinct packets, with 857 distinct eight-lane bit patterns. The shorter scan accounts for the repeats, with only 49 distinct patterns across 80 packets.

[First proposals](../output/field/contrast/discovery.json) · [Held configuration pair](../output/field/contrast/verification.json) · [Additional byte](../output/field/contrast/extension.json) · [Counterexamples and sensitivity](../output/field/contrast/sensitivity.json)

## A timing anomaly that remains open

On the repaired board, the main channel 8 sweep shows a large simultaneous change between commands 655 and 1,311. The first analysis called this shared because the six controls also moved. A [second calculation](FIELD-PHASECHECK.md) allowed every common shift consistent with five stable controls at a resolution of one thousandth of a sample. Of 400 adjacent comparisons, 398 excluded the defined step, one was ambiguous and **only this one forced it**. All 4,001 admissible origins gave the step. This is a finite-set check at the stated resolution.

The follow-up files contain just the addressed pair. Six comparisons lack the control channels that the first test required. Those six remain unresolved. Under the separate recorded-clock assumption, none reproduced the large step. We retain both outcomes. A missed intermittent fault and an acquisition artifact have very different costs. The archives alone cannot resolve the cause.

## Relation to earlier work

* [IEEE 2427-2025](https://ieeexplore.ieee.org/document/11343929) defines how to enumerate and report analog defects detected by a test. A measured application conflict does not enumerate a device's defect universe. We give the narrower claim a concrete experiment and preserve what it leaves unobserved.
* [Scott and colleagues](https://doi.org/10.1016/j.automatica.2014.03.016) design inputs separating fault models with bounded uncertainty. We use the same principle of disjoint possible observations. Here the objects are discrete read positions, tolerable losses, sparse pulses and calibration envelopes. The [schedule compiler](FIELD-SCHEDULE.md) produces an actual overlap for a cheaper plan when it cannot separate the cases.
* [q-devBench](https://arxiv.org/abs/2610.41717) studies the difference between operating virtual scientific instruments and interpreting their data. [Assemble Labs](https://assemblelabs.ai/evals) reports live electronics debugging tasks. Fieldcheck works offline on public measurements. It stresses experiment choice, proof of cost and the right to abstain. A policy that remembers the public answers has not demonstrated generalization. Use the [agent interface](FIELD-AGENT.md) on a separately isolated policy and newly acquired sweeps for that question.

**Next physical discriminator.** Retain simultaneous controls and a separately qualified trigger reference on channel 8 when repeating both sweep directions. A capture of the addressed pair alone cannot reproduce the original relative test. No fresh lab, external timestamp or original discovery of the recorded shorts is claimed.

[Replay all decisions](FIELD-REPLAY.md) · [Analyze a capture](FIELD-BENCH.md#gate-returns) · [Explore the lab](FIELDCHECK.md)
