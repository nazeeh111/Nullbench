# Run Trace on the acquisition side

**No physical instrument was connected during development.** The original STEMlab controller and this extension require commissioning on the actual fixture, hardware revision and firmware. The waveform rehearsals below work without hardware. A result from either rehearsal cannot enter the physical acceptance history.

## One autonomous run with generated samples

~~~sh
python3 -m tools.trace_bench emulate build/discovery --report build/discovery-view
python3 -m tools.trace_bench check build/discovery
python3 -m tools.trace_bench emulate build/control --control
~~~

The commands emulate a modified and a healthy unit. No network transport is opened. Each begins at the original eight settings. The controller gets the measured input and output ratios, a healthy reference and the menu. It never receives the simulated modification. It acquires each new setting only after the previous samples have been reduced. A measured failure ends the search.

| Simulated modified unit | Added setting | Grade |
| --- | ---: | --- |
| First purchase | 16,257 Hz | Pass |
| Second purchase | 16,015 Hz | Uncertain |
| Third purchase | 15,972 Hz | Fail |
| New confirmation with all prior checks | 15,984 Hz | Fail on the unit, pass on the control |

The [modified run](../output/trace/controller/unit.json) used 38 two-channel records and 267.514 ms of modeled additional acquisition time. The [control](../output/trace/controller/control.json) exhausted six additional purchases with no rejection. The [fresh comparison](../output/trace/controller/confirmation.json) used a stronger repeat setting computed from these observations. A budget ending without a failure makes no statement of compliance.

~~~sh
python3 -m tools.trace_controller_check build/controller
python3 -m tools.trace_controller_check build/controller --check
~~~

This exercise recreates the autonomous runs, checks the acquisition path and replayed cost, then acquires the fresh nine-setting pair on the emulator. It verifies that synthetic evidence is rejected by the field gate. The separate `python3 -m tools.trace_rehearsal` exercise reruns the entire current collection after each decision. It remeasures earlier exploratory points and therefore has different samples, commands and [accounting](../output/trace/rehearsal.json).

## Disarmed planning

Start with a case file or the original reference deck and `spec.json`. The optional `prior.json` and `options.json` follow the [input contract](TRACE.md). You can also use a complete `trace.json`. Input observations and example modifications are excluded from the compiled program. The controller must collect fresh observations of its own.

~~~sh
python3 -m tools.trace_bench compile examples/ridge.json build/program.json --calls 4 --budget-us 1200000
~~~

The program binds the entire search contract, reference, component bounds, placement family, installed checks, controller revision and budgets. The command prints two identifiers. The program ID identifies the complete adaptive experiment. The profile plan ID is for the nested acquisition envelope used by the native runner. Inspect the whole program and the entire allowed frequency range before considering a live run.

The controller caps new purchases and their modeled duration. The instrument profile also caps the total number of two-channel records, including the original measurements. The budget is an acquisition model. It cannot limit elapsed time inside an external transport or simulator. Each waveform is independently reduced. Measured guard inflation discards any queued recommendation and requires replanning. Outputs must be idle during that computation. A repeated buffer, waveform error, identity mismatch, active output, interrupted burst or unknown instrument state blocks continuation.

## Commissioning and evidence boundary

Follow [the complete original bench procedure](BENCH.md) first. The application is restricted to the specified isolated, current-limited passive common-ground fixture, original Red Pitaya STEMlab 125-14 and its reviewed low-voltage input setup. Check the physical jumpers, load, input and output limits, connections, handoff and independent shutdown provisions on the actual unit. The software cannot verify wiring, calibration, passive behavior or the absence of hazardous stored energy.

Review the manufacturer’s [original input measurements](https://redpitaya.readthedocs.io/en/latest/developerGuide/hardware/ORIG_GEN/measurements/STEMlab-125-14/fast_analog_inputs.html), [signal generator commands](https://redpitaya.readthedocs.io/en/latest/appsFeatures/remoteControl/command_list/commands-gen.html) and [acquisition commands](https://redpitaya.readthedocs.io/en/latest/appsFeatures/remoteControl/command_list/commands-acq.html). These documents describe the instrument. They do not validate this controller or a particular firmware build.

An approved local profile starts from the [inert example](../instruments/bench.example.json). Replace every placeholder and review every setting locally. Keep the profile, raw input files, run directories and transcripts private. Use the profile plan ID from the compiler. A live adaptive search requires the DUT role. Confirmations use separate fixed plans on both devices.

`python3 -m tools.trace_bench prepare build/program.json site.json` validates the program and local profile offline. It prints an approval string specific to that program and profile. This prevents accidental reuse after edits. It does not authenticate personnel. Only the explicit `capture` command can open a device connection. Its arguments are the reviewed program, site profile, fresh capture directory, and `--arm` with the corresponding approval string. Never authorize an adaptive range on the strength of an example.

A run writes an intent before any connection. Reusing a complete run ID replays the existing traffic. An incomplete run stays blocked. Verify actual hardware state independently before selecting a new ID. Fresh acquisitions must have unique paths. The software attempts shutdown even on capture errors. A dropped link does not confirm that shutdown occurred.

## From a measured signal to a permanent test

1. Reprocess an existing capture with `python3 -m tools.trace_bench check CAPTURE --report build/decision`. Review the original settings and every proposed frequency against the exact fixture.
2. The trace schedule reproduces the original failing setting. The repeat schedule, if present, tests the more robust alternative. If the latter contains several probes, use the collection to obtain a single measured failure. Rerun Trace with the measured rows to isolate a single confirmation. A multi-setting guarantee is conditional on at least one failing and does not say which one will fail on a given unit.
3. Use the [fixed-plan workflow](BENCH.md) to prepare and run **four fresh captures** of exactly the prior suite plus one witness, one control and one DUT in each independent laboratory. Each installed setting must pass on every run. Both DUTs must be the same unit and fail the same side of the limit on the new setting. Both controls must pass.
4. Only after the evidence exists, check and publish the extension locally with a fresh destination. The example below names directories that must already contain the real captures.

~~~sh
python3 -m nullbench confirm captures/a-control captures/a-dut captures/b-control captures/b-dut
python3 -m nullbench promote build/decision/case.json accepted-field.json \
  --prior build/decision/prior.json captures/a-control captures/a-dut captures/b-control captures/b-dut
~~~

The [field gate](../nullbench/field.py) rejects edited schedules, missing checks, duplicate evidence and synthetic runs. Laboratory metadata remain attestations. Instrument traffic, raw observations, operator details and site profiles do not belong in a public release. The installed suite is never overwritten by the computation.
