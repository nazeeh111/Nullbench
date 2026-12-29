# Testing two existing bandwidth checks

The published [Circuit Weaver low-pass example](https://github.com/mattpainter701/circuit-weaver/blob/6ae2043fff109959cd4aa591ae2b30bc550e4fd3/docs/project-workflows.md#explicit-spice-testbenches) and [CircuitCI example](https://github.com/lzbgt/circuitci/tree/d98ad8a1a045ecb231932c96c35e1278e7cac210/examples/good_generated_rc_lowpass_bode_observation) specify the same one-kilohm, 100-nanofarad filter. They use different acceptance screens. This study retains those screens. It asks whether they are sufficient for alternative implementations of that low-pass requirement. No change is made upstream.

## Requirements and boundaries

Use the first descending crossing. The first example sweeps 1 Hz to 1 MHz, 100 points per decade. Its implementation measures half power relative to the first gain, interpolating in decibels against log frequency, and checks an inclusive 1,580 to 1,605 Hz window. The second sweeps 10 Hz to 100 kHz at 20 points per decade. It checks gain below −1 dB and phase below −20 degrees at 1 kHz and the first falling −3 dB crossing above 1,400 Hz. Half power and −3 dB are slightly different thresholds. Keep both definitions.

The original one-pole circuit is the control. A new design can satisfy the finite checks but miss the first crossing between their samples. Treating bandwidth as the first crossing of the continuous response is our engineering interpretation. A contract defined solely on sampled data would have no such failure. Do not describe the published reference designs or comparator software as defective. These fixtures did not claim coverage for arbitrary topologies.

## Search protocol

Leave the one-kilohm series resistor and 100 nF shunt capacitor unchanged. Insert a parallel RLC branch in series before the resistor. Set its nominal resonance at the logarithmic midpoint of each 100-point-per-decade interval with both endpoints in [1,000,1,400] Hz. Use inductances 47, 68, 100, 150, 220, 330 and 470 microhenries, with equivalent parallel losses 100, 150, 220, 330, 470 and 680 ohms. Set the tuning capacitance by the resonance equation. This deliberately adds a narrow mode the original circuit did not contain. Enumerate all combinations without tuning the screen thresholds. Keep every outcome.

First require both published sample grids to pass. Search the legal single-setting menu of integer frequencies 100 through 1,399 Hz under the Ridge quick and fine guard and scheduling model. A candidate must be below both thresholds by more than a guard and the control above both by at least the same guard. Rank first by modeled acquisition cost, then by greatest minimum separation, then by the higher frequency. Record strictly cheaper settings excluded. Charge discovery sweeps separately. Reuse the original gain at 1 Hz. The uncertainty in the normalized threshold must be included in any actual calibration.

For a stronger probe, require this condition for all source frequencies within one hertz of the command and twice the guard of gain separation. The complete interval must precede 1,400 Hz. Among passing implementations with such a probe, prioritize the lowest parallel-resonator quality factor R divided by angular frequency times L, then greatest early shortfall in the two masks at resonance, then stable build ID. Keep nominal and bounded probe prices separate.

## External check and replication

For the selected design and the reference, simulate the two original grids in ngspice. Run the upstream Python measurement and target helpers on the saved ASCII output. Check the second published conditions against direct samples and an independent interpolation implementation. Report exactly which upstream code ran. Insert the one extra measured point, retaining every original sample, and apply each screen again. Separately bracket the first actual crossing to a fraction of a hertz with a fine sweep and compare it with an independently derived passive response.

The model uses ideal lumped components, exact tuning and a single parallel loss. In particular, practical capacitor and inductor losses, temperature drift, loading and self-resonance can alter or eliminate the narrow mode. The resulting plan is a simulation regression. Never treat a verification of this modeled circuit as independent physical confirmation.
