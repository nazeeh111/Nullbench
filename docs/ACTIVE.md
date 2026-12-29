# Transfer to active filters

This is an additional test of the unchanged passive-circuit measurement policy. The active benchmark is designed after seeing the passive scores. There is no new fitting, label-dependent selection, deletion or tuning of the policy. Only reference responses have been evaluated before this lock. The local hashes support reproducibility. They cannot establish secrecy, priority or independent registration.

## Population and scope

Use the complete product of five values, four values and three amplifier bandwidths in each of five families. One combination is the known-good reference. Score the other 59 combinations per family. The two multiple-feedback families share a stage. A total of 295 component combinations are not 295 independent mechanisms. The exact band definitions, component values, equations and ngspice generator are fixed in [the design source](../tools/opamps.py).

- A unity-gain Sallen-Key low-pass has two 2.2 kΩ series resistors. Vary the feedback and shunt capacitors.
- The high-pass dual has two 10 nF series capacitors. Vary the feedback and shunt resistors.
- The inverting shelf has a 10 kΩ input and 10 kΩ feedback path. Vary the parallel capacitances.
- The multiple-feedback band-pass has a 10 kΩ feed and 20 kΩ return. Vary both matched capacitors together and the shunt resistor.
- The rejection filter sums the input and band-pass output through equal resistors into a second inverting stage. Keep both amplifier models the same. Vary the same kinds of filter parameters over a narrower range.

Use open-loop DC gain 100,000 with a single pole at the selected gain-bandwidth product divided by that gain. Test products of 0.5, 2 and 8 MHz. The model has infinite input impedance, a zero-impedance output buffer and a 100 kΩ and 30 pF external load. The ideal buffer isolates the load. The small-signal model omits supply rails, slew limiting, noise sources, parasitic poles, saturation and bias effects. Use no powered device. Do not issue an active-circuit test through the passive fixture driver.

The reference check exposed two issues before alternatives were evaluated. The rejection reference missed the original 0.92 floor near 3.4 kHz and overlapped the guard at 14.5 kHz. Its pass ranges now end at 3 kHz and start at 15.5 kHz. Every original probe stays fixed. The original range routine expected equally padded coefficient arrays, as provided by the passive generator. For unequal-degree active responses it dropped unmatched terms. Missing coefficients are now zero. Repeat both independent passive checks. All five final controls must pass on the entire legal grid under both recipes.

## What counts

1. Compute the closed-loop transfer function from the circuit equations with rational coefficients and a fixed high-precision approximation for the circle constant. Require a positive first column in the complete Routh array, including before any pole cancellation. Compare the full complex response to a separately stamped ngspice network on every legal integer frequency. Report the largest discrepancy. A solver mismatch larger than 0.000001 in absolute voltage ratio or any change of a guarded decision blocks the result.
2. Require every legacy decision to pass unperturbed. Find an additional failing frequency and acquisition profile, or retain a control or unresolved case as in the passive evaluation. Minimize modeled cost first, then maximize clearance, then prefer the higher integer frequency. Minimize the shared additional cost by family and check that every reference passes the enhanced suite. The added tests can use only a frequency, acquisition profile and band mask. Report discovery cost separately.
3. Use the frozen rational, edge, log-grid and random policies under the existing eight-measurement and 3,000,000 microsecond caps. Supply the contract and the observed complex readings alone. Use the original perturbation seeds and the original mechanism, a deterministic complex displacement of at most 35% of the reading guard. The measurement key is the model identity, tone and seed. Retain the eight ideal random seeds. Require a verified measurement in the same episode at the purchased tone. Preserve negative results, controls, initial blockers and unsupported proposals.
4. Publish the per-design netlists, proof ranges, minimum prices, added tests and episode transcripts. Preserve the digest of the entire external sweep and the actual ngspice samples used by every policy and regression. Repeat the complete grid verification from a trusted executable for byte-independent re-simulation. The active outcome remains separate from the passive and hardware evidence.

## Background

The architectures draw on [Texas Instruments, Analysis of the Sallen-Key Architecture](https://www.ti.com/lit/an/sloa024b/sloa024b.pdf), [Analog Devices, Multiple Feedback Band-Pass Design](https://www.analog.com/media/en/training-seminars/tutorials/mt-218.pdf) and [Analog Devices, Voltage Feedback Op Amp Gain and Bandwidth](https://www.analog.com/media/en/training-seminars/tutorials/MT-033.pdf). The component populations, masks, settings and circuit files here are original benchmark fixtures. No claim concerns a manufacturer's device or an existing production acceptance suite.
