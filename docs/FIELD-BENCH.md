# Use Fieldcheck with measured inputs

Fieldcheck works on completed, qualified measurements. It does not discover instruments, open serial ports, configure excitation, start machinery, charge cells or drive a fixture. Exported files are passive measurement requests and acceptance calculations. Equipment identity, calibration, safe ranges, isolation and the approved acquisition procedure remain external. An unsupported measurement must stay unresolved.

Run from the checkout root. A portable copy accepts the same commands after replacing `python3 -m tools.fieldcheck` with `python3 Fieldcheck.pyz`. Keep all measurement CSVs and generated histories outside source control. The example paths use the ignored build directory.

## An analog output and input

This path accepts a compatible board that returns a mean 12-bit reading for each of 256 output commands. Each mean should represent 64 samples. Record two independent sweeps under the same configuration. Avoid using corrected measurements as raw means. Required columns are `code,raw_mean`, with unique integer commands 0 through 255 and means from 0 through 4,095. Other columns are ignored. Means are rounded to a thousandth of a count. Files are read in command order after parsing.

~~~sh
python3 -m tools.fieldcheck link fit build/board first.csv
python3 -m tools.fieldcheck link verify build/board first.csv second.csv
python3 -m tools.fieldcheck link verify build/board first.csv second.csv --check
~~~

1. **Fit.** Save the original endpoint adjustment, search all two-setting additions, then save the challenge and a candidate integer repair. The study error limit is two output commands and input uncertainty is four counts on each mean. A different application requires its own contract. A hold produces no verified test.
2. **Verify.** Recompute the proposal and compare with the on-disk plan before reading the second sweep. Check the first sweep's endpoint adjustment on the new endpoints. Try to fit *any* gain and offset to every selected triple. If the original screen still passes and every triple rejects, write the accepted regression to **acceptance.json**. It includes both prior settings and the two additions. Write **decoder.cpp** only if the integer repair also clears the entire second sweep with its allowance. A separate full sweep is essential for validating a proposed correction.
3. **Install and repeat.** Use the resulting settings for a new CSV containing exactly the four requested commands. The test is known to expose the measured failure. A different fault could lie elsewhere.

~~~sh
python3 -m tools.fieldcheck link screen build/board first.csv second.csv four-new-rows.csv
~~~

This writes a new input-bound screen record. It cannot replace the original or the review. Check mode replays without writing. The program rejects byte-identical numerical histories after normalization, including reordered copies. Genuinely new measurements can give identical summaries too. These are conservative duplication checks, not instrument authentication.

The archived example's [C++ function](../instruments/field_decoder.cpp) accepts a sum of 64 codes from 0 through 262,080. It returns a command estimate scaled by 256, or −1 on an out-of-range sum. Coefficients are board-specific. Compile a new board's generated function only after review. It makes no hardware calls. The [independent test](FIELD-REPLAY.md#native-cross-checks) exhausts the recorded example's full arithmetic domain.

## Gate returns

Use completed passive records from a qualified logger. The returned data can distinguish activity from a constant level under the assumed error model. An active path can still have the wrong timing or function. A constant level may be intentional. Preserve the stimulus, routing and configuration alongside the local capture.

~~~sh
python3 -m tools.fieldcheck schedule 19 29
python3 -m tools.fieldcheck gate before.csv --compare after.csv --out build/check.json
python3 -m tools.fieldcheck gate before.csv --compare after.csv --out build/check.json --check
~~~

The [compiler](FIELD-SCHEDULE.md) prices other run bounds. The **gate** reader implements the 19–29 sample contract. It expects header `offset,lane8,lane9,lane10,lane11,lane12,lane13,lane14,lane15` and exactly four rows indexed 0, 1, 3 and 4. Each value is a decimal byte from 0 through 255. Bit zero comes first. One blank per lane marks a missing byte. A further one-bit error per lane is allowed. The native [C++ function](../instruments/field_gate.cpp) reports low (0), high (1), activity (2) or invalid (−1). The Python reader additionally checks that some admissible signal explains each switching pattern. A rapid oscillation can trigger the activity screen while failing that compatibility check. Run the offline language check before considering recovery. Both records require the same qualified conditions.

### Compare command response

On hardware satisfying the [48-sample pulse model](FIELD-CONTRAST.md), provide a second input format. Use the gate header prefixed with `setting,`. Supply the same offsets at settings 0 and 1, which denote the two different applied commands. Choose the first member of the addressed lane pair with `--lane`. These switches operate on files alone.

~~~sh
python3 -m tools.fieldcheck motion paired.csv --lane 14
~~~

* When `action` is `extend`, supply one more row for each setting at the requested byte offset in the original buffers. The order is 0, 1, 3, 4, then 2, then 5. A complete six-position file also works. Reported base bytes are the cost of the stopping policy. A supplied continuation is checked for disagreement.
* A `review` means every admissible explanation gave the same classification on each addressed lane. Check the statuses. A silent path can still need inspection. A `hold` means the data or assumptions were insufficient. A changed signal class, an incompatible control or a missing timing reference must be investigated.
* If an independent instrument bound justifies limiting the common trigger displacement to two samples about zero, repeat with `--clock 2`. Supply the bound that actually applies. A counter alone may be uncalibrated.
* Use `--periodic` **only for an independently qualified exactly repeating waveform**. One sample of jitter can reverse the conclusion. A `request` specifies a lane, setting and absolute zero-based offset within that setting's existing buffer. Supply a JSON list via `--answers`, one entry per request, copying its three fields and adding `value` with the observed byte or `null` for a known loss. Replay from the same base CSV with the growing list. Stop when the tool no longer requests data. Do not substitute a fresh capture with a new trigger.
* Save a local receipt with `--out build/motion.json`. Reuse the exact same arguments and add `--check` for verification. Receipt hashes can check consistency, without authenticating hardware or proving calibration.

The [example analysis](FIELD-RESEARCH.md#the-97th-byte) shows how to read the competing explanations and why an additional observation can still leave a hold.

## Capacity from a logger

Use a complete discharge record from an independently qualified fixture. Supply seconds in **Time**, volts in **Voltage_measured**, and signed amperes in **Current_measured**, negative during discharge. Use the original index order, including an initially unloaded reading at time zero. The accepted nominal currents are 1, 2 and 4 A. The archived 2.7 V reference endpoint is fixed in this application. These commands perform no cycling.

~~~sh
python3 -m tools.fieldcheck charge first.csv --limit-mah 1400 --nominal-a 2 --out build/mask.json
python3 -m tools.fieldcheck charge repeat.csv --reuse build/mask.json --out build/repeat.json
~~~

The first invocation prices a mask for that record. Reuse requires a proved minimum. A logger must retain the timestamps and voltages through the event, and the early current through the first sample at least 30 seconds after the load begins. Current cells outside the purchased indices may then be blank. A purchase beyond the event costs no reading. There is no affirmative acceptance verdict from a missing crossing or weak bound. A single trace can support a conditional shortfall only. The prior charge state and continuous current envelope cannot be recovered from missing samples.

**Save minimum plan** in the lab exports absolute sample indices, starting at zero. The budget slider demonstrates alternatives. The saved plan always uses the proven minimum. **Save shared sample list** exports the smallest mask found on three known traces, indexed from one after the last early-screen observation. Apply that JSON with the same `--reuse` option. The alternate masks with a loss budget of one tolerate at most one missing requested post-screen current. Other requested values remain mandatory.

For plans that require an external idle record, add `--idle-record record.json`. It must declare format `nullbench-idle/1`, the exact current CSV SHA-256 as **capture**, and integers **max_ua** and **through_ms**. The former is an independently established upper bound in microamps, at most 70,000. The latter must cover the last unloaded sample and end before the first loaded sample. The program charges the whole uncertain turn-on interval at the fixture ceiling. A self-written JSON declaration does not create measurement evidence. Without a real idle guarantee, use the ordinary mode.

## A two-tone bench record

Build the lab first for the example files. The next three commands use the **synthetic** example and show the file contract. They contribute no physical evidence.

~~~sh
python3 -m tools.fieldcheck
python3 -m tools.fieldcheck predict build/fieldcheck/signal.csv build/example
python3 -m tools.fieldcheck confirm build/fieldcheck/assay.csv build/example
python3 -m tools.fieldcheck retest build/fieldcheck/repeat.csv build/example
python3 -m tools.fieldcheck history build/example
~~~

**Predict.** Supply columns `unit,visit,hz,neg_imag_ohm`. Use an anonymous unit code, visits numbered from zero, and one row each at 10,000 and 31.6 Hz for each visit. The last number is **minus the imaginary part** of the impedance in ohms. Use the same fixture, charge state, cell type, environment and sampling protocol. This model was unreliable on cold data. At least five reference visits and three later visits are required. A first alarm requests an assay. Silence is not a pass.

**Confirm.** Supply `unit,visit,discharge_id,capacity_mah` with exactly the first five and the three requested later visits. The latter follow the alarm and exclude the alarm visit itself. Each discharge must have a distinct ID. Compute the reference as the median baseline. An observed capacity plus 20 mAh must fall strictly below 80% of the reference minus its own 20 mAh allowance, on all three discharges. Thus for a 4,000 mAh baseline each reading must be below 3,164 mAh. The opposite guard gives an above-threshold result. Overlap or disagreement means hold.

**Retest.** A confirmed shortfall installs an immutable rule in the second history entry. Supply exactly three fresh consecutive discharges for that unit. Never replace prior evidence. The five baseline capacities remain fixed even after a subsequent passing retest. Reusing the identical CSV checks the existing record. Reusing visits or acquisition IDs as new evidence is rejected.

### What a receipt proves

Every method keeps measurement identity and result binding local. Histories detect inconsistent edits, missing interior entries, reordered steps and changed parameters. Keep an external copy of the latest digest when deletion or rewriting is a concern. Someone able to replace the entire local history could create a consistent replacement. A declaration does not prove calibration, fresh acquisition, sensor independence or custody.

The interactive viewer handles plain CSV in memory and offers immediate feedback. Use the command line for saved evidence. Keep generated results, identifiers and raw inputs private. [How the study checked all 15 impedance histories](../tools/field_adapter.py) · [Charge method and uncertainty](FIELD-METHOD.md#sparse-charge-test).
