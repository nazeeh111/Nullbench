# Bench handoff

**Hardware commissioning is outstanding.** No board, digital multimeter, source or oscilloscope was connected during development. This source edition includes disarmed plans, model definitions and numerical summaries. Synthetic traces can be generated locally. The original measurement files and private site profiles stay outside this repository.

Two paths are implemented. The first drives an original Red Pitaya STEMlab 125-14 and reads two voltage channels. The second speaks the serial command subset of a dedicated Pico characterization jig. The RF and other historical cases are file replays. Do not apply low-frequency scope plans to RF devices, a powered board, a computer power supply or a USB power port.

## 1. Run without a bench

From the source root, inspect the settings. Raw recordings and the manufacturer-specific setup are not included. The conditional guard is an absolute allowance in output volts per input volt.

~~~sh
python3 -m nullbench plan results/plans/ridge-tolerance.plan.json
python3 -m nullbench plan output/installed/discover.plan.json
~~~

To record another synthetic search, choose a new output folder. The instrument double receives the same commands as the real adapter. It evaluates the passive polynomial, synthesizes two quantized traces with noise, and returns ASCII buffers. The agent never receives a build label or a simulator verdict.

~~~sh
python3 -m nullbench emulate examples/ridge.json d0ecc83aa7f77 \
  results/plans/ridge-adaptive.plan.json captures/demo
~~~

Run `python3 -m tools.source_check --plans build/instruments` for the structural cases. Each case includes the original checks, the individual minimum and a paired control deck. Where the model allows a single tolerance-aware command, its plan is included too. A conditional result still needs an observed original pass. Inspect the [branch selection rules](BRANCH-PROOF.md) before choosing a plan.

## 2. Passive fixture

Open the [component-side drawing](../instruments/fixture/assembly.svg) and [wiring notes](../instruments/fixture/README.md) for a point-to-point build or an editable PCB proposal. This board has no limiter. The plots have not been fabricated, electrically qualified or run through native KiCad design rules.

Use only an isolated, externally current-limited, unpowered linear network whose component and port ratings have been reviewed locally. Check the common return with power removed. Avoid mains, batteries, external rails and unknown source impedances. A physical disconnect must remain available. Networking and software cannot guarantee shutdown after a cable or process failure.

~~~text
OUT1 -- external limiting --o in -- R1 --o out ---- CH2
                            |           |
                           CH1          +-- R2 --------- common
                                        |
                                        +-- L1 -- C1 -- R3 -- common

Both channel returns and OUT1 return meet at fixture common.
R99 and C99 represent the CH2 input and lead, already included in the fixture.
~~~

See [the component schedule](../instruments/ridge-bom.csv). The example changes C1 from 6.8 to 8.2 nF and total series loss from 4.7 kΩ to 39 Ω. The latter includes the winding and capacitor loss. Measure the coil at the operating frequency. A coil whose loss exceeds the allowed budget cannot be corrected with a positive series resistor. Verify self-resonance, cable loading and parasitics before trusting the box calculation.

The minimum nominal setting is 18,689 Hz. At the specified corner that frequency would pass. The [tolerance plan](../results/plans/ridge-tolerance.plan.json) uses 18,206 Hz. Its worst-case remaining margin is only about 0.0001125 V/V. It is conditional on the exact box, including a 1 Hz frequency error bound, a 0.012 measurement error bound and a further 0.012 decision allowance. A larger actual allowance voids that guarantee. For a high-clearance diagnostic, the example agent proposes 17,696 Hz. None of these are hardware measurements.

### Supplemental low-pass gain measurements

The [published bandwidth study](CROSSING.md) is a different circuit from the Ridge fixture. The AC replay has two original sweep axes and two alternative one-point additions. It remains separate from the low-frequency instrument profile. Use the published comparison conditions on the complete sweeps.

For an independently commissioned passive low-pass fixture, the [nominal](../output/crossing/nominal.plan.json) and [bounded](../output/crossing/bounded.plan.json) spot plans start with a 1 kHz gain check. A single spot test cannot establish the entire original acceptance. The shared [nominal](../output/crossing/nominal-batches.json) and [bounded](../output/crossing/bounded-batches.json) equivalents each require two parts. Each part has at most 80 records. Keep the same DUT, control, lab, calibration and fixture throughout. Discard incomplete batch conclusions. Limits on the original half-power reference, the phase and the programmed gain must be verified separately.

Never connect active filters, powered programmable impedances or microwave hardware to this driver. The active transfer benchmark uses software simulations only.

## 3. Commission an original STEMlab

Read the manufacturer’s [hardware specifications](https://redpitaya.readthedocs.io/en/latest/developerGuide/hardware/ORIG_GEN/measurements/STEMlab-125-14/index.html), [generation commands](https://redpitaya.readthedocs.io/en/latest/appsFeatures/remoteControl/command_list/commands-gen.html), [instant acquisition](https://redpitaya.readthedocs.io/en/latest/appsFeatures/examples/acquisition/acqRF-2-instant.html), [decimation](https://redpitaya.readthedocs.io/en/latest/appsFeatures/examples/acquisition/acqRF-samp-and-dec.html) and [known issues](https://redpitaya.readthedocs.io/en/latest/appsFeatures/remoteControl/knownIssues.html). Confirm the exact command spellings and responses against the installed [SCPI server](https://github.com/RedPitaya/RedPitaya/blob/master/scpi-server/src/scpi-commands.cpp).

1. Reserve the bench for exclusive use. Disconnect the DUT. Select the physical LV jumpers on both fast analog inputs. The original device’s nominal inputs are 1 MΩ in parallel with 10 pF. The model’s 40 pF includes the lead and fixture. Validate both at the terminals.
2. Independently verify a small, zero-offset burst into the intended load and open circuit. Confirm no unexpected DC, clipping or ringing. Establish a hard current bound externally, and verify idle and disconnect behavior before a DUT is attached. The programmed amplitude is 75 mV peak. Check it independently. The software rejects unexpected observed levels.
3. Use a calibrated through and known attenuator over the required frequencies. For a through, determine the complex CH2/CH1 correction at the same gain and decimation settings. The adapter accepts one complex correction for the band. Validate a conservative **absolute transfer error bound** after that correction, including channel skew, source frequency error, loading, noise and drift. If a constant correction cannot bound the residual, narrow the contract or do not run. The program does not infer calibration from ideal simulations.
4. Verify the documented burst count, trigger, initial and final values and both disabled outputs on the pinned firmware. The server uses TCP port 5000. Use an isolated network with a dedicated direct private IPv4 address. Board name, numeric board ID, firmware and identification string are checked against the profile. They are not proof of unique physical identity. Verify the asset label independently.
5. Copy [the intentionally invalid example](../instruments/bench.example.json). Replace all identifiers and the reserved address. Set role to control or dut. Fill in the actual DUT serial, lab, operator, fixture, instrument asset and calibration record as lower-case identifiers. Set valid_until to the last valid UTC date, ratio_re and ratio_im to the complex correction, and systematic to the absolute error bound. Get the plan digest with the plan command. After the physical checks, the approval field is the exact line below.

~~~text
exclusive, isolated, current-limited, passive, common ground, LV jumpers, output disconnected from power
~~~

The prepare command validates inputs without opening a socket. The arming code binds a plan and profile. It prevents accidental reuse after an edit. It is not a credential. The capture command is the only command in this runner that actuates the bench. Replace the placeholder with the returned code.

~~~sh
python3 -m nullbench prepare results/plans/ridge-adaptive.plan.json site.json
python3 -m nullbench capture results/plans/ridge-adaptive.plan.json site.json \
  captures/discovery --arm ARM-REPLACE
~~~

### What the runner does

The first commands check identity, both output states and error count. Only an idle matching device proceeds. A quiet acquisition must show less than 20 mV absolute on both channels. The driver sets the source and acquisition mode, checks programmed amplitude, frequency, offset, number of cycles, repetition count, initial and last values, LV mode, ADC scaling and decimation. Each record uses one finite sine burst and an immediate trigger after settling. Both 16,384-sample channels are read as voltages after output disable. A finally block requests shutdown and checks the result even on interruption.

Least squares fits a constant, sine and cosine to each channel, then corrects their complex ratio. Excess residual, bias, clipping, low input, repeat disagreement, short records, repeated waveforms or unsettled halves stop the run. The effective guard is the larger of the recipe allowance and the sum of site error, maximum complex repeat deviation and maximum half-record drift. This deterministic rule needs bench validation. The programmed prices are a scheduling model. Transport delays, repeat settling and watchdog overhead are not measured by the price formula.

A capture writes an intent, a compressed command and waveform transcript, and a derived receipt. An identical completed run is read back without energizing anything. An incomplete intent blocks automatic retries. If a connection failed, independently verify the output is disabled and inspect the last effect before choosing a new run ID.

### Independent confirmation

Generate a fixed trial from a valid adaptive DUT capture. The optional prior is a saved suite. If omitted, the contract’s original checks are used. The same prior must be used when promoting.

~~~sh
python3 -m nullbench propose examples/ridge.json captures/discovery > fixed.plan.json
python3 -m nullbench confirm captures/a-control captures/a-dut captures/b-control captures/b-dut
python3 -m nullbench promote examples/ridge.json accepted-field.json \
  captures/a-control captures/a-dut captures/b-control captures/b-dut
~~~

Between the first and second commands, record all four **new** captures with the fixed plan. Prepare and arm each reviewed profile individually. The paired runs must use the same fixture and calibration within a lab. Each lab must use a separate instrument, operator, fixture and calibration from the other lab. Use the same DUT in both labs and a different known-good device for each control comparison. A DUT must pass the current suite in each run and fail the same new assertion in the same direction. The two failed gain intervals must overlap. If they do not, investigate the difference between sites before claiming replication. The control must pass throughout.

Readback recomputes each waveform decision. It allows small floating-point differences between math libraries only for real-valued fits, with 1e-12 absolute and 1e-11 relative tolerances. Commands, raw buffer digests, frequencies, counts and decisions must agree exactly. Duplicate traffic and repeated raw frames across runs are rejected. The CLI rejects synthetic captures. Provenance is self-attested. Inspect the underlying lab and calibration records independently before accepting a field claim. No paired instrument finding has been filed in this release.

## 4. Pico characterization jig

The [original fixture and firmware](https://github.com/kitanokitsune/rp2040adc_correction/tree/5bcc701254b4bac8d68173ec598c5dc6a48e2262/testboard) use a filtered 15-bit PWM stimulus from GPIO21 and an ADC reading on A0. Use that dedicated fixture and matching raw-read firmware only. Confirm its wiring, supply, return, conversion range, settling and ADC input voltage with the [RP2040 data sheet](https://pip-assets.raspberrypi.com/categories/814-rp2040/documents/RP-008371-DS-2-rp2040-datasheet.pdf). Never connect a raw PWM pin in place of the reviewed analog filter. Do not use the acquisition command on a general-purpose serial device.

Live acquisition needs pyserial. Specify an individual USB serial port and the exact 16-digit hexadecimal board ID. The program does not scan devices or flash firmware. The example port, serial number and arming string must be replaced.

~~~sh
python3 -m tools.pico prepare /dev/cu.usbmodemEXAMPLE 0000000000000000
python3 -m tools.pico acquire /dev/cu.usbmodemEXAMPLE 0000000000000000 \
  --arm JIG-REPLACE --out captures/pico
python3 -m tools.pico readback captures/pico
~~~

At 115200 baud, the program checks identity first. The firmware commands are n for board ID, p for a duty setting and a 12 for twelve raw samples. The runner waits one second on the first level and 45 ms after each setting. It rejects clipped codes or a group spanning more than 24 codes, then requests zero duty on exit. The receipt retains the entire command sequence and replies, including the zero-duty acknowledgement. Readback replays the transcript, checks the port and board binding and recomputes all decisions offline. Reusing a completed destination only verifies it. A partial destination blocks any retry until the operator inspects the hardware and chooses a new destination. The profile uses the original host script’s settling interval as a starting assumption. The archive used adjacent ramp steps. Larger jumps in the short experiment may need more settling. Verify this on hardware before treating a short-sequence result as equivalent. Archive replay exercises the parser and reduction. It cannot validate analog settling.

### Run the decision on the Pico

The [MicroPython program](../instruments/pico/nullbench_pico.py) is an optional alternative to the serial firmware. It computes its own additional pair on a dedicated Pico fitted with the reviewed low-pass fixture from GPIO21 to GP26/ADC0. The GPIO and PWM slice must be free. Check both the physical board label and the ID returned at the prompt. Copy the source under its own name on a commissioned board. Do not install it as a startup script. Importing the module leaves the pins untouched. There is no automatic command to install or flash firmware.

~~~python
import json
import nullbench_pico
print(nullbench_pico.board_id())
~~~

After verifying the actual ID, filter output, settling, input range and common ground independently, substitute the 16-digit lowercase hexadecimal board ID below. Only the explicit run call drives the pin.

~~~python
trace = nullbench_pico.run("REPLACE_WITH_CHECKED_BOARD_ID")
print(json.dumps(trace))
~~~

Save the printed JSON object without the prompt as trace.json. Regrade the raw samples independently on the host.

~~~sh
python3 -m tools.pico grade trace.json
~~~

The program starts at zero duty, checks the programmed carrier near the system clock divided by 65,536, and uses twice each target setting in the 16-bit duty interface. The effective duty resolution and ripple are hardware-dependent. It waits one second for a large step or 100 ms for an adjacent pair, then takes twelve samples. The lower four bits of each scaled 16-bit reading are discarded to recover a 12-bit code. Clipped readings or a range above 24 codes abort the sequence. The five original pairs must all pass before the extra two settings can be tried. The requested last action sets duty to zero, deinitializes PWM and drives the pin low. A device reset or loss of power can bypass software cleanup.

These timing and scaling choices differ from the archived continuous ramp. The [cross-runtime result](../instruments/pico/verification.json) covers the decision function on recorded rows and an injected bad input. It verifies no actual voltage or settling time. The host grade checks the exact drive order, held settings and program decisions. The returned file cannot establish physical provenance by itself.

See the official [RP2 ADC quick reference](https://docs.micropython.org/en/latest/rp2/quickref.html), [PWM API](https://docs.micropython.org/en/latest/library/machine.PWM.html), [ADC implementation](https://github.com/micropython/micropython/blob/v1.25.0/ports/rp2/machine_adc.c) and [PWM implementation](https://github.com/micropython/micropython/blob/v1.25.0/ports/rp2/machine_pwm.c) for the actual firmware version in use.

## 5. RF and historical replays

[RF suites](../results/plans/rf-suites.json) refer to measured files and exact recorded frequencies. Each frequency includes both transmission directions. No microwave source, high-current supply or powered historical product is actuated by this software. Preserve the calibration and through used by the archive. Replacing those files or the fixture changes the experiment.

## 6. Regrade a retained waveform

The [paired scope test](../instruments/harmonics.json) reads two existing WaveForms scope CSV files from the same fixture at a 100 Hz, 1 V peak sine setting. The first is a known-good reference. The second is a candidate. Both must have 32,768 readings on channel 1 and the required header. The grader compares the output fundamental, then checks the six higher harmonic ratios on the same captures. It emits a receipt and returns 1 for a rejection. This path never sends commands or controls any source.

~~~sh
python3 -m tools.harmonics reference.csv candidate.csv --out readings/paired.json
~~~

This command needs locally supplied source files from equivalent acquisition settings. Keep them outside the repository.

## 5. Search with previously installed checks

The source includes one adaptive plan per family under output/installed/plans. Each plan includes every original setting and the earlier nominal additions. The runner measures them **all** first. One overlap or failure prevents further exploration. It then feeds all readings to the fixed adaptive policy. Before arming, reserve enough recorder space for the largest permitted recipe on every remaining call. The number of calls may be smaller than eight. There is no search when no complete additional experiment fits. The disarmed compiler binds the prior suite, plan and maximum number of calls.

The following commands produce and inspect a plan offline. Use a new path for redirected output. The examples in this section assume the matching network case in the source tree. Use only the emulation step for an unbuilt case.

~~~sh
python3 -m nullbench discover-plan output/sequence/interior/case.json --prior output/sequence/interior/four.suite.json
python3 -m nullbench plan output/installed/discover.plan.json
python3 -m nullbench emulate output/sequence/interior/case.json interior output/installed/discover.plan.json build/mock-search
python3 -m nullbench readback build/mock-search
~~~

The recorded rehearsal used a fixed noise seed for each synthetic run. A separate emulator launch can yield different fitted readings or purchases. The recorded synthetic run passed ten checks, bought 13,246 Hz and measured 0.6854425 V/V in synthetic buffers. Its fixed repeat measured 0.6854466 V/V. The synthetic control returned 0.4319962 V/V. An adaptive run with the new assertion stopped at the installed failure. The instrument pack includes [the summary](../output/installed/summary.json), before and after plans and the proposed suite. The public repository excludes the capture streams. Use the emulator to generate local examples. No synthetic result is eligible for field promotion.

For an actual commissioned job use the existing prepare, capture, propose and promote steps. Use the identical --prior file in discovery and proposal. Using a different prior fails closed. A new setting needs fixed verification at both sites. The search, emulator and pricing code cannot create a paired field record on their own.

## 6. Respect the capture limit

A printed *-batches.json names all parts of one acceptance run. Each part repeats the original settings, includes a nonoverlapping part of the additions, and remains within 80 records. Individually inspect every plan and prepare it separately with its own plan ID. Use the same reviewed setup and device within a run. Calibration must be valid for each acquisition. Reconnect or replace a device only in a new run.

~~~sh
python3 -m nullbench.batches inspect output/schedule/ladder/combined-batches.json
python3 -m nullbench.batches compile output/sequence/interior/case.json output/sequence/interior/six.suite.json build/six
python3 -m nullbench.batches inspect build/six/fixed-batches.json
~~~

For your own data use compile with the downloaded unit and the matching suite. The destination may be new or an exact previous export. Replacing part of an existing export or combining architectures is rejected. The inspect command checks all price terms, IDs, duplicate settings, receipt order and record counts without opening an instrument.

After capturing all parts in order with the separate procedure above, replace the sample capture paths below. Use --prior for the exact suite that was already installed. With no --prior, only the original contract is treated as mandatory before the new comparisons. A receipt records the precise choice.

~~~sh
python3 -m nullbench.batches read output/schedule/ladder/combined-batches.json captures/first captures/second captures/third --prior results/suites/ladder.json --receipt captures/decision.json
~~~

This replays the original command traffic and raw buffers. Missing captures, changed plans, out-of-order files, reused waveforms and changes in device, calibration, lab, operator, fixture or role block the decision. A previously failing unit stays rejected. Only an earlier pass followed by a new rejection on a DUT counts as a witness. Exit codes 0, 1 and 3 indicate a final pass, failure and overlap. Code 2 is a rejected request. A completed batch is a single-device result. Independent paired confirmation is a separate operation and still requires the complete fixed trial at both sites.

The [Match schedule](../output/sequence/match/sequence-batches.json) can be run as one fixed plan. The [combined ladder schedule](../output/schedule/ladder/combined-batches.json) takes three. The three-part ladder extension in the synthetic test uses a different schedule and includes 202 bursts. Its older nominal checks already reject the DUT. Scoring that run against the earlier 32 additions would produce a discovery. Scoring against the installed nominal upgrade correctly returns blocked.

The error guarantees assume the effective measurement allowance is no larger than the stated recipe and apply only to the listed model. The matched control must pass at the actual setting and amplitude. An observation that exceeds a modeled guard must use the real effective guard. Review output loading, loss, heating and the actual settling time before considering any schedule for a physical device.
