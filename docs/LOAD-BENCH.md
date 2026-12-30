# From a proposed load to a persistent regression

Loadline is a disarmed planning, waveform emulation and offline reduction workflow. It cannot open a connection. The paired plans include numeric settings, routing and configuration commands for review. The existing [Trace controller](TRACE-BENCH.md) covers a different, fixed-fixture acquisition path. Do not feed Loadline schedules to it.

## Rehearse the whole example

~~~sh
python3 -m tools.loadline --case resonance --shift 40000 --emulate --out build/rehearsal
python3 -m tools.load_showcase
~~~

The first command computes the single test, optional drift schedule and a simulated two-run confirmation for the **single** test. The second regenerates all three published rehearsals and compares them with [their records](../output/loadline/rehearsal.json). It adds a third paired run per case. Each example uses 36 synthetic two-channel frames, for 108 total. The captured voltages come from a separate polynomial circuit evaluation, with randomized phase, quantization and sample noise. The same reduction code reads the synthetic and imported records. The demonstration leaves the original installed phasors fixed. Only the added check receives new waveform frames in the replay.

The minimum response under load is a ratio of two gains. The first stage allows an unknown offset and scale in the pilot instrument. The confirmation must independently calibrate or remove feedthrough and bound the remaining complex gain error. Dividing two readings with a common *additive* offset does not remove that offset.

## Review the schedule

[Program construction](../tools/load_bench.py) fixes a 150 mV peak-to-peak sine and computes decimation, 16,384 samples per channel, a finite burst and integer settling cycles. Inputs are the measured drive reference and output. Check the exact instrument revision, approved fixture, grounding, cable and load ratings, allowed current, source voltage at the actual termination, thermal behavior, stored energy, calibration, noise and settling before use. The example timing model is not a safety limit. The planner cannot inspect a physical connection.

Review the [original bench limits](BENCH.md), [hardware measurements](https://redpitaya.readthedocs.io/en/latest/developerGuide/hardware/ORIG_GEN/measurements/STEMlab-125-14/fast_analog_inputs.html), [generator](https://redpitaya.readthedocs.io/en/latest/appsFeatures/remoteControl/command_list/commands-gen.html) and [acquisition reference](https://redpitaya.readthedocs.io/en/latest/appsFeatures/remoteControl/command_list/commands-acq.html) for the original STEMlab 125-14 profile. Only the emulator has exercised this new load sequence. The configuration list describes reviewed settings, not a standalone drive script.

The operator or commissioned acquisition system must independently verify idle outputs before changing devices or loads. The six states run in order. On the control take open, loaded, open. Repeat that sequence on the unit under test. The recipe gives the number of bursts per state. A shift schedule contains multiple such programs. Its guarantee requires the same resonance shift throughout the sequence. A planned schedule is not evidence of successful hardware execution.

## Import measurements

Use a new private directory for each acquisition. Copy index.template.json as index.json, without changing the program, slot order, phase or frame names. Replace only the following values.

| Field | Required value |
| --- | --- |
| run, lab, calibration | Local lower-case identifiers. Use distinct identifiers across confirmations. Keep identifying information outside the project |
| ratio_real, ratio_imag | Quoted decimal components of the nonzero complex channel correction. Divide the measured ratio by this factor |
| radius | Quoted positive decimal upper bound on each residual complex gain error after correction, including quantization and calibration |
| actual_ohm | Quoted measured resistance within the planned tolerance, common to the two devices for that run |

Each frame name is prescribed in the index. Its file is a JSON object with exactly ch1 and ch2 arrays, each containing 16,384 finite voltages in acquisition order. The input must correspond to the prescribed amplitude. Index and frame files are limited to two million bytes each. Samples, asset records and operator details remain private.

~~~sh
python3 -m tools.loadline my-input --confirm site-a site-b --out build/qualification
~~~

This command recomputes the experiment from my-input. For an extra requested frequency also supply --follow-up FILE. Only matching program identities are accepted. For every frame it fits a sinusoid plus DC and checks clipping, input amplitude, residuals, DC and disagreement between record halves. It checks that the mean of each repeated state, including the two open acquisitions together, lies in every reported disk. Content identifiers detect reused waveforms, including numeric spelling differences. A different name is insufficient.

If o and m denote open and loaded mean gains and u bounds their individual complex errors, the error in measured retention is bounded by u times (1 + |m/o|) divided by (|o| − u). A weak open signal, inconsistent repeat or bound larger than the planned guard causes a hold. The control must pass and the suspect must fail at the same setting on both runs. A positive outcome creates suite.json by appending to the old suite. To keep earlier additions, supply --prior PREVIOUS_SUITE. Changing a parent, reusing a test, mixing simulated and imported evidence, or losing an installed assertion invalidates the chain.

Distinct run, lab and calibration labels are operator assertions. Hashes support consistency checks. They cannot verify personnel, calibration certificates, hardware identity or independent custody. Imported evidence stays **unverified-local-import**. No output of this path is automatically promoted to a confirmed field failure.

## Recheck a later build

~~~sh
python3 -m tools.loadline new-pilot-input --replay build/qualification/suite.json \
  --fresh build/qualification/program.json fresh-frames --out build/replay
~~~

Keep the same contract and use a new pilot table. Supply --fresh PROGRAM FOLDER once for each appended test in order. The application regrades the original raw mask from the supplied table and each added ratio from its new waveform set. Confirmation frames cannot be reused. The operator must establish when and on which hardware the pilot table was measured. A valid replay may legitimately return a failed or inconclusive build. Read replay.json for each device's outcome. The CLI exit code here reports whether processing succeeded.

## Receiver workflow

The separate [I/Q test](../output/loadline/iq-suite.json) operates on calibrated complex transfer coefficients. It is a frequency and port-routing contract for an independently commissioned network analyzer. It contains no drive power, remote address or live commands. The splitter, frequency range, physical connections and scattering-data conventions differ from the low-frequency profile. Use [the receiver input instructions](LOADLINE.md#grade-a-real-quadrature-sweep).
