# Loadline

Start with the question you need to answer. All commands below run from the repository root. Core planning, the HTML viewer and the receiver correction tools require Python 3.10 or later and only the standard library. All files stay local. Nothing in this workflow opens an instrument connection.

## Replay the measurement that transferred

~~~sh
python3 -m tools.loadline
python3 -m tools.loadline --check
~~~

Open **build/loadline/Loadline.html** directly. The demo includes the two archived receiver studies, two load experiments, a fourth-reading check and a failed fixture. The plot uses an upper bound for unwanted amplitude. The failure table uses a lower bound so that even the most favorable reading fails. [Read the two-source result](LOAD-RESULTS.md#the-test-that-transferred).

The default output also contains a paired acquisition program, a drift schedule, the divider price proof, a simulated regression suite and the failed fixture report. These are derived examples. To build a portable copy, run the following.

~~~sh
python3 -m tools.load_package
python3 -I build/portable/Loadline.pyz --out build/from-package
~~~

The portable planner accepts the same case and measurement arguments as tools.loadline. It also accepts the balance, power and trim subcommands for local CSV files. Use the source checkout for the archive studies and agent arena.

## Find a problem from one passive circuit

~~~sh
python3 -m tools.loadline examples/spice/nominal.cir --out build/my-circuit
~~~

This route simulates an application and its acceptance tests. It first sets a load range and mask from the reference alone, then tries 16 resistive extensions of the output terminal. With no external load, the new series resistance carries no current. A voltage sweep can therefore miss the change at every frequency. The search keeps the largest extension that passes the installed screen and still meets the retention limit under the heavier pilot. The planner receives only the resulting readings. The reference above gives a 67,000 Hz experiment with a 545 Ω resistor.

Use --tones followed by increasing integer frequencies to choose a different set of pilot tones. The importer accepts a small passive RLC network following the [primitive netlist convention](INPUT.md). It reserves two branches for the extension and test resistor. The automatic fixture expects peak output impedance from 2.5 to 40,000 Ω at the chosen tones and an open gain between 0.025 and 4 V/V. These limits apply only to this convenience generator. An unsupported circuit can still be analyzed through measurements. Never infer safe hardware settings from this automatic application.

## Plan from your own measurements

Write a starter folder, then replace the synthetic spec.json and readings.csv with your contract and measured gains. Keep the inputs and outputs in separate folders. Test a new folder before editing an established experiment.

~~~sh
python3 -m tools.loadline --example divider --out build/inputs
python3 -m tools.loadline build/inputs --out build/decision
python3 -m tools.loadline build/inputs --out build/decision --check
~~~

Each frequency needs eight complex observations. Take a control and the unit under test, each at open circuit, calibration loads a and b and an independent check load. The open state means no *additional* shunt. Keep the acquisition path, input reference, frequency, bias and state fixed across a group. Use complex voltage transfer in V/V. Enter SI units as plain decimal text with no suffix or scientific notation. The radius is an upper bound on the joint complex error. A standard deviation alone does not supply such a bound.

~~~csv
hz,role,state,real,imag,radius
2000,control,open,0.5,0,0.000020
2000,control,a,0.4836764705882,0.0017647058824,0.000020
~~~

The snippet shows two rows. The generated file has all eight. Legal roles are control and dut. States are open, a, b and check. Row order does not matter. Duplicate or missing observations stop the calculation.

| Contract field | Meaning |
| --- | --- |
| unit, hz | A lower-case identifier and 1 to 32 strictly increasing whole frequencies in Hz from 100 through 100,000 |
| a, b, check | Each has ohm and ppm. Use non-overlapping intervals, with a below b. Set ppm to zero only for an exact modeled resistance |
| raw_min_ppm, raw_max_ppm | Installed lower and upper limits on the magnitude of the measured transfer at open, a and b. Divide by one million to obtain V/V |
| minimum_ppm | Required true loaded magnitude divided by the open magnitude. For example 860000 means 86% retained |
| low_ohm, high_ohm, ppm | Allowed domain of whole-ohm challenge settings and their relative resistor tolerance. Even the lightest challenge must load the port more heavily than any pilot |
| menu | Priced resistor choices inside the domain, each with ohm and the total modeled switch_us for a paired test |
| recipes | Unique id, records per state, and guard_ppm on the calibrated *retention ratio* |
| timing | settle_cycles per record, overhead_us per state and transfer_us per record |
| source_mvpp | Fixed at 150 for the offline two-channel profile. Actual settings require commissioning |

Parts per million always refer to a relative tolerance or a quantity in millionths, as indicated above. Nominal load and frequency use integers. Only declare limits supported by your fixture. Keep a genuine prior suite in its own workflow if it measures something different, such as phase, distortion or transient behavior. The Loadline mask covers the stated amplitude tests only.

Read report.json or open the local HTML. A supported experiment has a program.json and a blank index.template.json. A legacy hold means the old acceptance result is missing or inconclusive. A fixture hold means the independent reading contradicts the assumed measurement model. An open decision can warrant more precise measurements. No decision is a certificate of general compliance.

A positive plan can have a price interval. A minimum is claimed only when every cheaper priced action has been ruled out. A curve in the viewer is the nominal estimate. Only the marked interval has the universal guarantee. [How the price and load bounds work](LOAD-METHOD.md).

## Look between frequencies

~~~sh
python3 -m tools.loadline --case resonance --shift 40000 --out build/moving
python3 -m tools.loadline --case double --out build/two-peaks
python3 -m tools.loadline --case unstable --out build/hold
~~~

The optional domain.json declares a common control impedance bound over the entire application band, a search range and bounds on the resistance of a single parallel RLC section inserted in series. Use this only when the assumptions are independently justified. The four original frequencies do not prove them. A shift of 40000 parts per million means ±4% in resonant frequency, shared by all tests of that repeat. The schedule includes ±0.05 Hz of source deviation. Without --shift, the forecast assumes exact frequencies.

When a single resonance cannot explain the observations, a rational response fit may request exactly one more frequency. It can suggest where to look. It cannot issue the rejection. Return all eight new readings at the requested tone in a separate CSV.

~~~sh
python3 -m tools.loadline --example double --out build/two-inputs
python3 -m tools.loadline build/two-inputs --out build/request
python3 -m tools.loadline build/two-inputs --follow-up build/two-inputs/additional.csv --out build/revised
~~~

This generated example supplies additional.csv to make the handoff reproducible. It asks for 14,137 Hz, then proves separation at 3,300 Ω on the new readings. The 24 original raw checks remain unchanged. The request costs eight additional complex observations. Their acquisition time is outside the final challenge price. A failed check never becomes a pass through extrapolation.

## Grade a real quadrature sweep

Pass a calibrated CSV of complex through gains. For the primary splitter path take I from S21 and Q from S31, with the same source, common phase reference and matched unused ports. The illustrative rows below are synthetic.

~~~csv
mhz,i_real,i_imag,q_real,q_imag
1200,0,0.65,0.65,0
1512,0,0.70,0.65,0
1800,0,0.65,0.65,0
~~~

~~~sh
python3 -m tools.load_balance
python3 -m tools.load_balance sweep.csv --out build/decision-iq.json
python3 -m tools.load_trim --csv sweep.csv --ppm 2000 --write build/trim.json
~~~

The first command prints the disarmed test. The second replays the two old frequencies and adds 1,512 MHz. The process exits with 0 for pass, 1 for fail and 2 for an open decision or invalid input. Inspect the JSON to distinguish the latter. A passing three-frequency result does not establish the full band. The third command solves for switched coefficients on every supplied frequency, including those outside the three-tone test. The error allowance is on the ratio I/Q. Use the [measurement protocol](LOAD-IQ-PROTOCOL.md) and [correction method](LOAD-METHOD.md#digital-correction) to judge whether these assumptions fit.

## When only powers are available

Use **output power**, in the same linear unit for both paths. Do not enter decibels. Keep the source common within each row. Different rows can have different excitation levels. The relative detection-path gain must remain constant across frequencies apart from the stated error. The example below is synthetic.

~~~csv
mhz,i_power,q_power
1200,0.40,0.40
1512,0.50,0.41
~~~

~~~sh
python3 -m tools.load_power --csv powers.csv --ppm 2000 --limit 10000
~~~

The limit is in millionths of desired amplitude. The uncertainty is relative to the **amplitude ratio**, after conversion from power, and must cover calibration, source changes within a row and rounding. A result of fixed-gain-excluded exits with 1. Unresolved exits with 2. This screen cannot declare acceptance because it did not measure phase. With extra rows it finds the strongest two-frequency obstruction among them. [Read the scope and minimality argument](LOAD-RESULTS.md#four-power-readings).

## Data handling

Use dedicated output folders. A write checks all existing files first. Identical outputs can be reused. Missing members can be completed when existing bytes agree. A conflict stops the run. The manifest is written last. --check recomputes the expected files and does not write. Store captures, CSVs, site identifiers, settings and experimental reports privately. The [bench guide](LOAD-BENCH.md) covers waveform inputs, repeat confirmation and suite history.
