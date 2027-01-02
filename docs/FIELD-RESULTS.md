# What the measurements support

This is a replay of recorded physical experiments. Units and failures recur across analyses. Do not sum the studies into a single failure count. [Provenance and source terms](FIELD-SOURCES.md) · [Reproduction](FIELD-REPLAY.md) · [Price proofs](FIELD-METHOD.md).

## Configuration, damage and repair

The [timing study](FIELD-RESEARCH.md) distinguishes two silent gate returns associated with a reported fixture repair from a third deliberately suppressed gate. A separate event check passed in both full sweeps. The test cost is four bytes per lane under the stated run lengths. The follow-up [motion comparison](FIELD-CONTRAST.md) asks whether a live gate responds to the setting. It includes an initially ambiguous pair and [a request for one further byte](FIELD-NEXT.md). A one-sample change to the stability assumption reopens the question.

## The analog link

One public ESP32 loopback experiment sent 256 commands, from 0 to 255, through an analog output to a 12-bit input. The objective here is to reconstruct the command within **two units**. A mean reading has an assumed allowance of ±4 input counts. This is a link-level application test. Either converter can contribute error. No external voltmeter is needed for the commanded-integer target.

The search used only the first sweep to fit the endpoint line, price the tests and design the original repairs. It searched 32,131 pairs of interior commands using the two original endpoints. Of these, 2,321 pairs gave a sufficient rejection proof after deleting any single reading. The strongest weakest-case certificate chose **120 and 238**. The [recorded proposal](../output/field/adc/discovery.json) preceded retrieval of the test sweep.

| Test on the second sweep | Result |
| --- | --- |
| Endpoint line checked only at 0 and 255 | Both passed with the allowance |
| Same line checked on the full grid | 246 direct misses. 243 remain definite even allowing favorable movement of each mean |
| Best possible line after any one deletion from 0, 120, 238, 255 | At least 3.335 commands of error on some retained setting. All six pairs individually fit |
| Two fitted lines on the original sweep | 0 misses on the second sweep. Worst error 1.713 commands directly and 1.887 over ±4 counts |
| Extra design margin on the first sweep | Three and four pieces reduced the guarded maximum to 1.510 and 1.334 commands |

The three-point bounds survive independent exact line-feasibility checks. Two additional settings are minimal for rejection with one arbitrary loss given this endpoint screen. See the [converter protocol](FIELD-ADC.md) and [repeat measurements analysis](../output/field/adc/verification.json).

### The integer repair

The original two lines can step **down** at count 3,072. The jump is about 0.18 command. A sweep can miss a reversal between measurements. A follow-up design enforces a common anchor and monotonicity. It uses one branch, integer multiplication and division by 128. Coefficients were fitted only on the first sweep. This engineering follow-up happened after the first evaluation, so the same repeat is a regression check for it.

| Assumed movement of the measured mean | Maximum absolute error in commands | Settings outside ±2 |
| --- | ---: | ---: |
| None | 1.695 | 0 |
| ±4 counts | 1.867 | 0 |
| ±9 counts | 2.086 | 7 |
| ±12 counts | 2.289 | 19 |

The [C++ implementation](../instruments/field_decoder.cpp) was compiled on a host. An [independent implementation](../tests/field-decoder.cpp) searched the coefficient menu, evaluated all 262,081 legal sums of 64 input codes and checked every realizable sum in the guarded test intervals. There were zero reversals. The largest adjacent step was 1/256 command. These checks prove arithmetic behavior, with no execution claim on a microcontroller. [Integer receipt](../output/field/adc/fixed.json) · [Transfer errors](../output/field/adc/link.json).

### A different converter

The ESP32-C3 project marked its coverage check complete. The 291 recorded points span the requested 0.1–3.2 V range. The authors already describe saturation. In the distinct 33-point measurement with an added capacitor, the selected voltage neighborhoods gave **2.957 V and 3.128 V**, both with a reported mean of **4,095**. Even with ±2 mV reference error, a deterministic lookup of that code must err by at least **83.5 mV** at one setting. That exceeds the study's 25 mV requirement. A more complicated code-only lookup cannot recover the missing information.

There is a different failure inside the narrower 0.1–2.7 V band. The first sweep priced 25,878 pairs, with 1,106 sufficient certificates. The four selected reference neighborhoods mapped to 138.5, 1,009, 2,489 and 2,668 mV in the follow-up. After deletion of any single measurement, the remaining points force at least 6.034 mV error under the specified allowances. The study limit is 5 mV. Two reference anomalies were excluded by a recorded rule. The shorter exports are subsets of that one follow-up. No failure of a vendor guarantee is inferred.

### How sensitive was the choice of settings?

A later [agent comparison](FIELD-AGENT.md#choose-two-settings) rechecked all **58,009 pairs**. With exact line feasibility, five additional loopback pairs just clear the limit that the rounded proof could not distinguish. Of 2,326 decisive pairs on calibration, 2,194 remained decisive on the second sweep (94.3%). On the C3, just 592 of 1,106 did (53.5%). Choosing the two worst individual errors, or spacing the new tests evenly, failed on both boards. The rates describe choices on two boards. All choices reuse the same four captures.

## Capacity under load

The original [cell protocol](FIELD-CELL-PROTOCOL.md) used the individual laboratory series' 1.4 or 1.6 Ah stopping criteria referenced to 2.7 V. It also defined a quick study screen after recharge, with 30 seconds of loaded response. That screen is a proxy introduced here.

Of 2,254 discharges on 21 held-out cells, 742 nonoverlapping groups of three were available, with 28 trailing discharges. An initial signal required two further discharges on the same unit at the same nominal current and recorded ambient after separate charge records. The original cell-current calculation also had to agree with a load-current calculation and the reported lab capacity on every rejection.

| First result | Blocks | Repeated on both following records with corroboration |
| --- | ---: | ---: |
| Shortfall | 298 | 253 |
| Passed capacity | 256 | 235 |
| Failed early screen or charge check | 128 | Ineligible |
| Unresolved | 60 | Ineligible |

Twenty cells produced alerts. **18** had at least one confirmed shortfall and **13** retained a block under larger allowances. Six, B0006, B0018, B0033, B0036, B0047 and B0048, had a prior passing block at the same operating point. B0018 and B0033 showed later passes under the same recorded conditions after at least one failure. B0038–B0040 showed later passes at different conditions. Measured underdelivery need not imply irreversible aging.

A separate CSV export of the same experiments matched all 759 confirmed capacity fields. Recalculation from the load side using decimal rectangles agreed on 54 selected failures and 18 controls. This is a cross-check of data handling, not another laboratory. [Full evidence](../output/field/cell/verification.json) · [CSV cross-check](../output/field/cell/export.json).

### Charge completion

A discharge can be short because the start state differs. The initial charge check alone cannot resolve this. A later sensitivity audit therefore inspects the **last active charging observation**. It requires at least ten readings near 1.5 A, peak battery voltage at least 4.2 V, terminal battery voltage between 4.18 and 4.22 V and the recorded charging currents to have fallen to at most 20 mA. See the [exact filter](../tools/field_endpoint.py).

* The profile check retained 247 of 253 blocks. Requiring the battery-current endpoint in all three runs retained 88 blocks on eight cells.
* Requiring **both** sensors to meet the endpoint on every preceding charge retained **six blocks on four cells**, B0033, B0036, B0039 and B0040. Only B0036 also had an earlier passing capacity block under the original rule at the same operating point. Its discharges 190–192 reported 1.576, 1.572 and 1.573 Ah against 1.6 Ah. This block does not survive the larger measurement allowances.
* B0039 has three such strict blocks. Discharges 4–6 delivered about 0.479, 0.471 and 0.467 Ah at 4 A and recorded ambient 24 °C. At 1 A and recorded ambient 44 °C the later block beginning at discharge 13 passed. Load and ambient changed together.
* No internal charger stop flag is available. A missing endpoint observation can reflect sampling or equipment behavior. It is not proof of undercharging. The [endpoint analysis](../output/field/cell/endpoint.json) was designed after the initial result.

### A smaller test

![Twenty-six extra current readings leave the bound above the limit. Twenty-seven suffice and the fixed sample list transfers to the next two discharges.](fieldcheck.svg)

For B0006 discharge 127, the best 26 extra readings still allow **1.400160 Ah** under the specified sample model. A particular 27 of 251 reduce the bound to **1.399973 Ah**. After blanking every other post-screen current sample in a separate CSV export, the fixed list gave 1.394138 and 1.388602 Ah on discharges 128 and 129. These are calculated upper bounds, not instrument precision. The charge endpoint audit above does not certify all three preceding charges. [Masked replay](../output/field/cell/example.json).

Freezing the first run's sample choices retained **244 of 253** confirmed blocks. The retained blocks used 3,385 of 96,670 available post-screen current readings. This excludes the initial screen, voltage monitoring and nine missed blocks. A simpler elapsed-time bound at 105% current and 0.2% time inflation sufficed for 234 blocks.

Fitting one list to each entire known block instead gave a provable minimum for 251 blocks with allowance for **one lost current reading**. The other two remained inconclusive even with every sample. Under an additional independently enforced idle-current assumption, all 253 had a solution. This is retrospective coverage. [Shared tests](FIELD-METHOD.md#shared-masks-and-missing-readings) · [Price table](../output/field/cell/portfolio.json).

### Eight additional cells

The original study excluded four cells without a documented stop capacity and four from a series interrupted by software failure. We froze the learned masks before retrieving these files and assigned explicit application limits. Of 260 discharges, 84 triples were available. Fourteen first alerts produced ten confirmed triples on B0049 and B0051, five each. The other first results were 20 ineligible and 50 open. Neither the same application nor this dataset establishes a manufacturer defect.

The mask found all ten full-method shortfall triples even after removal of the most helpful current reading, but **an elapsed-time bound already caught all ten**. None passed the stricter charge endpoint test. In 42 other triples all three records showed a passing battery-side result with corroboration. [Protocol](FIELD-EXTERNAL.md) · [Verification](../output/field/external/verification.json).

## Two tones and a separate discharge

The [pilot search](FIELD-PAIR.md) used one cell and tested 2,112 rules on 528 frequency pairs. Of 522 feasible rules, the fastest used 10 kHz and 31.6 Hz. None of 187 cheaper pairs met the pilot condition. The cost was 95.24 ms for three periods at each tone. The greatest-separation rule used 7.5 kHz and 0.999 Hz and cost 3.003 s. Neither time includes settling. Results are extracted from full sweeps.

On the other seven room-temperature histories, the fast rule alerted on six. CA2, CA4, CA5 and CA8 showed the required three subsequent low discharge readings. CA3 and CA7 were early and CA6 remained quiet without a low block. The slower rule gave seven unsupported alerts. On the [cold transfer](FIELD-COLD.md), the fast rule confirmed one of eight initial alerts and the slower rule none. The relative-change variant achieved no training confirmations under its deliberately conservative constraint. It confirmed one cold history and missed seven. It does not establish temperature invariance.

These are successive retained, paired observations. The original preprocessing can skip an incomplete impedance sweep while keeping an earlier cycle number. Interpret physical adjacency cautiously. [Room-temperature outcomes](../output/field/pair/verification.json) · [Cold outcomes](../output/field/cold/verification.json) · [Follow-up costs](FIELD-AGENT.md).

## Surface diagnosis after a speed change

A locked search on the [Paderborn KAt](FIELD-SOURCES.md#bearings) subset flagged both real and spurious surfaces at 1,500 rpm. The primary confirmation used 900 rpm and required a separate time-domain calculation with no new tuning. Three of five documented pitted surfaces matched, each on a different bearing. The missed surfaces were on the same multiply damaged bearing. Neither the two manufactured defects nor the healthy control is counted in that result.

| Bearing | Source classification | First search | Confirmed at 900 rpm |
| --- | --- | --- | --- |
| K001 | Healthy | None | None |
| KA01 | Machined outer | Both | Outer |
| KA04 | Outer pitting | Outer | Outer |
| KB23 | Inner and outer pitting | Both | Neither |
| KI01 | Machined inner | Inner | Inner |
| KI04 | Inner pitting | Inner | Inner |
| KI21 | Inner pitting | Both | Inner |

No unsupported surface survived the primary check. A supplementary lower-torque run supported both KB23 surfaces but also retained unsupported calls. The original input reader stopped on variable sample counts. [Resampling](FIELD-CLOCK.md) was locked before obtaining the held conditions. Two supplementary files then failed the clock-gap limit. Both counted as zero votes under a [documented amendment](FIELD-GAPS.md). The 35 primary captures were intact. The 28 discovery and 105 scheduled repeats yielded 133 distinct file identities. [Detector](FIELD-SPIN-PROTOCOL.md) · [Recorded votes](../output/field/pader/verification.json).

### Four additional units

A second [file collection](FIELD-RINGS.md) contributed four previously unused units from the same test stand. The detector saw one full-torque recording per unit, then one at reduced torque. **The only naturally damaged unit was missed.** KA22's outer ring scored 9.445 dB on the first recording, below the 13 dB rule. K006, the healthy control, stayed quiet.

The full-duration test confirmed the engraved inner ring of KI08. It missed the engraved outer ring of KA06. Although the latter detector scored 19.614 dB at reduced torque, only one direct harmonic cleared its local threshold. The separately selected 500 ms prefix had four. The two preselected acceleration prefixes, 500 ms and 2 s respectively for KA06 and KI08, both confirmed their engineered faults. Shaft speed was estimated over all four seconds, so the prefixes price the acceleration window only. Neither replaces the primary decision. [Choices](../output/field/rings/discovery.json) · [Results](../output/field/rings/verification.json)

## Three Cincinnati runs

1. In set 2 a retrospective search picked bearing 1, outer race, around 235.86 Hz. All six additional recordings reproduced the pattern and the [source team reported that failure](FIELD-SOURCES.md#bearings). The first matching window was 72 hours before the final timestamp. That search chose its winner using the full sampled history.
2. A [streaming replay](FIELD-WATCH.md) used the 879 records excluded from that study on the same known run. The selector rejected 125 ms and bought 250 ms. Its fixed test passed two of the three following recordings. Confirmation at record 540 led the 1.5× level alarm at 703 by **27 h 10 min**. There were 73 h 50 min until the last timestamp. This interval is not a prospective prediction of remaining life.
3. The [unchanged transfer](FIELD-TRANSFER.md) found no confirmed surface on either orientation in set 1 and none in the documented interval of set 3. A call on bearing 4 after the latter boundary did not match the report and failed the next three checks. **No transferred surface diagnosis received credit.**

A later [position-only test](FIELD-TWIN.md) used two orthogonal sensors. On three fresh records per position, bearing 3 agreed on both axes in all three. Bearing 4 initially agreed on only one axis in all three. The [single retry](FIELD-RESERVE.md) required a larger margin on a later history and passed on both axes in all three additional recordings. Sensor agreement supports location, not a specific damaged surface. [The native readout](../output/field/meter.json) reproduced every decision on nine records.

## In-service drive comparison

The [Backblaze study](FIELD-DRIVES.md) screened 65,133 drives. All 195 alerts could be paired by model, capacity, counter availability and similar age before opening the subsequent month. In June, 14 alerts and zero controls had an operator failure flag. Only two flagged failures had a new media counter on or before that day, neither strictly earlier. A further 25 alert and 22 control outcomes were unresolved. Across the matched arms, the possible difference in operator outcomes spans **−8 to +39 drives**. These missing-data bounds admit reversal. Operator decisions can depend on the same telemetry. Count none as independently inspected damage. [Aggregate verification](../output/field/drive/verification.json).
