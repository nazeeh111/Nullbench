# Loadline results and limitations

The studies answer different questions. The charts use measured transfer functions where available. A paired circuit simulation, an artificial change to a real observation, and a design tested on two measurement archives have separate evidence records. No new physical bench run or authenticated two-laboratory replication is claimed.

## The test that transferred

**One additional frequency exposed an application failure on a second instrument.** Consider a quadrature receiver made with a Mini-Circuits ZX10Q-2-19-S+ and a single complex balance setting. Require the unwanted image amplitude to stay at or below 1% of the desired amplitude, equivalent to at least 40 dB of rejection. The original acceptance suite measures the two band edges. It sets the balance to the mean of their complex ratios.

The [source example](https://github.com/scikit-rf/scikit-rf/blob/280c1eed543b533537c0e7e7d3aba9b43590dee3/doc/source/examples/metrology/NanoVNA_V2_4port-splitter.ipynb) describes a matched-port experiment and includes a [manufacturer measurement and NanoVNA readings](https://github.com/scikit-rf/scikit-rf/tree/280c1eed543b533537c0e7e7d3aba9b43590dee3/doc/source/examples/metrology/data_MiniCircuits_splitter). We defined the receiver requirement and band retrospectively on the manufacturer data. Then we selected one of the 599 interior frequencies and froze the choice, decision rule and proposed repair before fetching the NanoVNA device traces. Both sides used separately estimated correction coefficients. All available integer frequencies from 1,200 to 1,800 MHz were included.

| Primary transmission path | Manufacturer PNA-X | Separate NanoVNA replay |
| --- | ---: | ---: |
| Original 1,200 MHz check, upper bound | 0.5404% | 0.4177% |
| Original 1,800 MHz check, upper bound | 0.5396% | 0.4190% |
| Added 1,512 MHz check, lower bound | 2.7183% | 2.8797% |
| Unavoidable leakage somewhere among the three points, every constant correction | >1.3729% | >1.5457% |
| Measured frequencies definitely failing under the old adjustment | 476 / 601 | 516 / 601 |
| Unresolved under the same adjustment | 28 / 601 | 11 / 601 |

![The same extra receiver setting catches an interior failure on the manufacturer and NanoVNA archives.](loadline.svg)

The statement about every constant is stronger than showing that one adjustment failed. Each of the three frequency readings restricts the possible corrections to a disk. Even the enlarged disks at an edge and the new frequency are disjoint. No compromise between amplitude and phase can cover both. Because the old suite passes and one extra frequency suffices, the minimum addition is one frequency. This counts frequencies. A three-receiver analyzer requires multiple connection orientations and standards.

The primary path uses S21/S31. Three related orientations showed the same acceptance gap under the primary error assumption. The ratio observations have an assumed joint uncertainty radius of 0.2% of magnitude plus a rounding allowance. All four paths in both archives also show the gap at 0.5%. At 1% the manufacturer data no longer support the full claim under the strict old-screen rule. The allowance is a sensitivity study, with no claim that the calibration actually attained it. The NanoVNA analysis assumes ideal calibration standards, negligible crosstalk and matched unused ports. Two numerical formulations agreed on 4,808 complex transmissions within 10⁻¹⁰. Both share these physical assumptions.

The archives describe the same splitter model. A common serial number, calibrated uncertainty budget and matched environmental conditions have not been established. The physical measurements support a failure of the **specified fixed-correction receiver design**. The receiver itself was modeled. The 40 dB requirement belongs to this application. No Mini-Circuits product defect is alleged.

[Selection data](../output/loadline/iq-choice.json) · [Transfer record](../output/loadline/iq-transfer.json) · [Disarmed test](../output/loadline/iq-suite.json) · [Frozen protocol and equations](LOAD-IQ-PROTOCOL.md)

## Four power readings

After the held-out experiment, we asked whether a simpler instrument could still exclude a fixed gain even if phase could be corrected independently at every frequency. We kept just the powers on the two through paths at 1,200 and 1,512 MHz. Both archives give a decisive answer on this same pair.

| Primary path | Lower bound on unavoidable image | Largest whole-ppm ratio error still excluding a fixed gain |
| --- | ---: | ---: |
| Manufacturer | >1.3670% | 0.9342% |
| NanoVNA | >1.2349% | 0.6699% |

The lower bounds assume the original ±0.2% relative error on amplitude ratio. The last column changes that allowance until the obstruction disappears. The NanoVNA archive alone gives an even wider margin using 1,512 and 1,800 MHz. That alternative pair was identified retrospectively.

For one frequency, let r be the square root of the power ratio and c the magnitude of the correction. The best phase aligns the channels. The smallest possible image fraction is then |r−c|/(r+c). If the allowed fraction is t, a passing gain must be between r/k and r k, where k=(1+t)/(1−t). With relative ratio error e, even the enlarged intervals are disjoint when

~~~text
larger ratio × (1 − e) > smaller ratio × (1 + e) × k².
~~~

The code squares both sides and uses integer products. A constant unknown relative detector gain multiplies both ratios by the same factor and cancels. A common drive at each frequency also cancels. Frequency-dependent detector bias still needs an error bound.

Four independent scalar readings suffice. They are also necessary in the stated model with no prior readings, positive outputs, an unknown source scale at each frequency and no bound connecting the missing channels. Three readings can supply at most one complete pair. Choose the gain to match that pair, then choose the unknown channel of the remaining observation to match the gain too. A phase adjustment can then suppress the image. With a usable earlier pair on the same setup only two new readings are needed. A direct ratio meter counts differently.

These powers were derived from calibrated scattering data. We have not validated a separate power meter, cable switch or absolute calibration. This test can prove a failure. An unresolved result cannot establish adequate phase balance. [Derived power results](../output/loadline/iq-power.json) · [Supply measured powers](LOADLINE.md#when-only-powers-are-available)

## A repair that did not transfer cleanly

The original proposed repair interpolated the complex adjustment using the two edge readings and the new one. It cleared all 601 manufacturer points. On the NanoVNA primary path it left **8 definite failures and 47 unresolved points**. The largest upper bound rose to 1.5629%. This result remains part of the frozen experiment.

In a separate retrospective analysis, allow the receiver to change digital coefficients at band boundaries. Each real and imaginary coefficient is a signed 10-bit integer divided by 256. A longest-prefix search and a backward dynamic program agreed on the minimum number of contiguous bands. With that count fixed, the solver minimized the worst residual upper bound to whole millionths.

| Data used for fitting | Minimum bands on the primary path | Largest image upper bound | Frequencies covered |
| --- | ---: | ---: | ---: |
| Manufacturer | 3 | 0.9029% | 601 / 601 |
| NanoVNA | 5 | 0.9853% | 601 / 601 |

The five NanoVNA bands start at 1,200, 1,260, 1,332, 1,622 and 1,729 MHz. Using seven fractional bits needs eight bands. Six fractional bits need ten. Every measured frequency participated in this fit. The optimizer gives a finite-grid redesign for these records. Between-frequency behavior, switching hardware, temperature change and new units remain unverified.

[Per-band settings and derived upper bounds](../output/loadline/iq-bands.json) · [Why the count is minimal](LOAD-METHOD.md#digital-correction)

## Unfamiliar passive circuits

The [fixed graph study](LOAD-PROTOCOL.md) has 32 held-out reference topologies with eight related conditions each. None of those references duplicates a pilot or an earlier benchmark reference under the stated graph test. The planner receives complex readings, tolerances, the control bound and a menu. The evaluator keeps the underlying circuit. See [all 256 episode records](../output/loadline/graphs.json).

| Hidden load violation between the sampled frequencies | Applicable episodes | One new frequency from the scout | Widest logarithmic gap midpoint |
| --- | ---: | ---: | ---: |
| Single resonance | 29 | 29 | 5 |
| Two resonances | 22 | 21 | 7 |
| Same single resonance with 20× the reading radius | 29 | 18 | 4 |

This subset requires a passing installed screen and a passing true load response at all four original tones. A violation must occur at a planted center. Each policy can purchase eight complex readings at exactly one extra frequency. A success requires a direct proof using those new readings and an independent physical-load circuit solve. The study includes all remaining conditions even when they do not meet the subset definition. The three rows are correlated.

The single-resonance forecast alone produced 27 correct conditional proposals in 32 single-resonance cases. It contradicted all 32 two-resonance cases. It issued no proposal with the wider single-resonance uncertainty. That loss of coverage is a reason to keep a separate scout that requests data before grading.

For the original-frequency price menu, every reported positive command also passed the withheld circuit check.

| Condition | Oracle has a decisive action | Solver issued a decisive action | Minimum proved from observations | Same price as the full-information oracle |
| --- | ---: | ---: | ---: | ---: |
| Series resistor | 32 | 32 | 27 | 14 |
| Impedance scaling | 32 | 32 | 27 | 14 |
| Near the boundary | 10 | 10 | 8 | 9 |
| Two resonances | 2 | 2 | 2 | 2 |

The oracle knows the actual schematic. A minimum under measurement uncertainty can cost more. In 12 of the 76 positive cases the solver left a price gap. The nominal three-point method issued four wrong proposals across the series and scaling rows. Ignoring leakage issued 17 wrong proposals across the series, scaling and near-boundary rows. None of the 32 healthy controls earned a rejection. All 32 planted fixture changes caused a hold.

ngspice 46 reproduced 9,644 complex voltages across 2,438 decks. Maximum absolute discrepancy was 10⁻¹⁴ V/V at the recorded precision. This checks circuit calculations on ideal networks, not hardware operation. [Acquisition and pricing details](LOAD-METHOD.md) · [Agent protocol](LOAD-AGENT.md)

## Why two settings can cost less than one precise setting

In the [drift example](../output/loadline/rehearsal.json), four original frequencies pass even under the heaviest load. The measured model places the resonance between 14,037 and 14,237 Hz. At exact source frequency the cheapest certified untested command is 14,195 Hz and 3,000 Ω. With ±0.05 Hz source error and zero shift the command changes to 14,194 Hz. Its nominal cost is 423.868 ms.

Allow a common ±4% resonance shift during a repeat. Two quicker tests at 13,861 Hz with 1,800 Ω and 14,432 Hz with 2,000 Ω cost **869.892 ms** together. Independent enumeration of 18,798 useful intervals found the same minimum. They cost less than one fine capture in the relevant frequency region. No single priced test spans the whole drift range. The schedule cleared the guard at all 801 simulation points. The single zero-shift command cleared it at 529 points. A separate continuous interval argument covers the spaces between points under the declared model.

On the divider, the minimum priced setting is 2,400 Ω at 2 kHz with a quick acquisition costing 728.236 ms. The quick guaranteed range is 1,702 through 2,650 Ω. The fine range is 1,495 through 2,946 Ω. The next whole ohm at either end admits a circuit that fits all four observations and reaches the rejection or control boundary.

## Calibration and repeatability

A [published one-port calibration](https://scikit-rf.readthedocs.io/en/latest/examples/metrology/One%20Port%20Tiered%20Calibration.html) supplied a further test of fixture consistency. On 2,005 held-out target readings, selecting three calibration standards using only ideal geometry reduced median absolute reflection error from 0.004575 to 0.003947. The 95th percentile moved from 0.014597 to 0.012373. The choice helped on 864 targets, tied on 591 and lost on 550. All five measurements at each of the 401 unmodified frequencies admitted one common map at radius 0.010.

At that same radius we added one known error at a time to the real readings. Deleting each possible standard in turn identified the changed position in 193 of 205 trials, abstained 12 times and blamed the wrong one zero times. Choosing the largest prediction error was correct 116 times. At radius 0.025 the proof method identified only 19 of 205. The injected errors are artificial. The bounds describe consistency with the stated calibration model. [Calibration record](../output/loadline/standards.json) · [Protocol](LOAD-RF-PROTOCOL.md)

We also revisited the seven pairs of long electrical recordings from the [DTU archive](https://github.com/dtu-act/loudspeaker-measurements-data/releases/tag/v1.0). These devices and their earlier outcomes were known during development. In the retrospective follow-up, the local peak search called track selected a point within 95% of the coherent grid peak in five of seven original groups. On the second recording the same point succeeded in only one group. Selecting two points from the same search prefix succeeded in four of seven. The analogous original adaptive search reached two of seven with either one or two points. The new policy used 7.972 seconds of modeled search time across groups and another 2.099 seconds for its two-point repeats. No repeated specification violation was found. The other policies and the sensitivity to spectral estimation are in the [full transfer record](../output/loadline/transfer.json).

## Reproduce

Run the offline audit from the source checkout. It checks the study locks, decisions, summaries, waveforms' grade records, graph counts, price proof and figures. Add --frames to regenerate digitized voltages and the independent drift price sweep. The graph rerun is longer. An optional ngspice installation must be independently trusted. The comparator accepts only regenerated, validated passive decks.

~~~sh
python3 -m tools.load_review
python3 -m tools.load_review --frames
python3 -m tools.load_review --graphs
python3 -m tools.load_review --graphs --ngspice /path/to/ngspice
python3 -m unittest discover
node tests/loadline.mjs build/loadline/Loadline.html
~~~

The original study used Python 3.14.7. A full replay with Python 3.12.16 changed one component of five of the 8,192 synthetic pilot phasors by 0.0000000000001 V/V, the last place printed by the generator. Every recorded action, price, status and aggregate matched. The [numeric record](../output/loadline/numeric-variants.json) pins the alternate case and proof identities together. The graph review accepts these specific pairs. It has no approximate tolerance on decisions or prices. The locked study module retains its original byte-for-byte comparison mode. Prefer the review command above for a cross-version check. Other platforms can still produce a new fingerprint that warrants inspection.

Generate the viewer before the final command with python3 -m tools.loadline. The Node check exercises the actual embedded JavaScript with an inert DOM double. It tests actions, data and SVG output at three widths. It does not replace a full browser layout test.

For source-data replication, choose explicit downloads or use the local input options described in each command's help. These are optional. Only the last experiment requires NumPy and large files. It reads approximately 0.96 GB of compressed material by range and processes each member separately. The default lab never downloads those files.

~~~sh
python3 -m tools.load_iq --download --choose
python3 -m tools.load_iq --download
python3 -m tools.load_trim --download
python3 -m tools.load_power --download
python3 -m tools.load_rf --download
python3 -m tools.load_transfer --download
~~~
