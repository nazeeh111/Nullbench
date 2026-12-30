# Circuit transfer protocol

This locally pinned protocol applies to the simulated Loadline graph study. The public seed and source enable exact replay. A local checksum is a change detector. It supplies neither secrecy nor an independent timestamp. Development used examples and four pilot graphs with seed 483710. The study uses seed 836420, 32 further graphs and eight paired conditions per graph. Results for this seed were not used to tune the method before this lock.

## Circuit and fixture

The reference is a passive network with a resistive path from the output to ground and another from the output to the driven input. Removing the ideal source leaves two parallel resistors. Their parallel resistance, rounded up to the next whole ohm, bounds the magnitude of the reference output impedance. The rest of the passive network has nonnegative driving-point conductance. Two to four internal nodes, extra paths and passive cross connections vary. Keep a reference only when DC topology is well posed and open magnitude lies between 0.25 and 0.77 V/V at the pilot frequencies. Reject duplicate graphs after canonical relabeling of internal nodes while preserving port labels, component classes and parallel edges. Exclude the four pilot graphs, the earlier Trace references and all the development and holdout graphs under bench/specs. Neither modified responses nor the solver's performance influence reference selection.

The four installed frequencies are 6,500, 10,300, 18,600 and 29,200 Hz. Each unit has an open reading and two ordinary resistive loads, followed by a separate check load. Use independent complex gain and offset per unit and frequency. They stay fixed across those loads except in the deliberate drift condition. Corrupt both axes of the readings and vary each measured resistor within its declared interval. The acceptance screen requires the first three magnitude disks on each device to lie in 0.145 to 0.915 V/V. The application requires at least 86% retention at every permitted load. Neither requirement comes from a manufacturer.

Use the same seven priced resistor values and two recipes relative to each reference's bound, as given by the generator. Candidate loads vary by ±0.5%. The two capture guards are 0.012 and 0.005 on calibrated retention. Require strict separation with twice the applicable guard against both devices at opposite load extremes. This accounts for both future measurement error and the acceptance interval. The price covers the proposed paired capture, including modeled switching. Pilot measurements, any extra scouting round and time outside the acquisition model remain separate.

## Conditions per graph

| Key | Change to the device under test | Reading radius in V/V |
| --- | --- | ---: |
| control | Same circuit, independent fixture | 0.000003 |
| series | Resistive output extension | 0.000010 |
| scale | Multiply resistances and inductances, divide capacitances by the same factor | 0.000010 |
| edge | Smaller resistive output extension near the requirement | 0.000003 |
| single | One parallel RLC section in series with the output | 0.0000008 |
| coarse | Same resonant circuit with a wider measurement disk | 0.000016 |
| twin | Two such sections in distinct gaps | 0.0000008 |
| drift | Series case with a 0.004 imaginary offset on one check observation | 0.000010 |

The first resonance appears in one of the three gaps selected by seeded shuffle. Place the center at a uniform fraction between 20% and 80% along the logarithmic gap. Draw quality factor from 10 to 38. The second resonance, when present, uses the next gap. No open-circuit measurement can distinguish the series modifications in the ideal model. Rescaling all impedances also leaves the open response unchanged. Children of one reference are related. Counts of episodes must not be described as counts of independent devices.

## Comparisons and scoring

1. On all 256 episodes run the four-reading solver over the original tones. Retain old-screen failures, validation failures, open price bounds and abstentions. Check every positive proposal against actual nodal solves with the physical resistor installed at both adverse extremes. Compare its cost to the cheapest successful setting with full schematic knowledge, ignoring inverse uncertainty for that comparator. Report minimum prices certified under the evidence model separately. Compare with plugging in the nominal three-point estimate and with an estimate that ignores leakage. Give both comparators the same future guard, resistor tolerance and price menu. Never remove misses from a success denominator.
2. On control, single, twin and coarse run the same conditional single-resonator method over the remaining integer frequencies from 5 to 32 kHz. Retain model conflicts and all wrong predictions on mismatched circuits. A conditional result is a forecast. It does not authorize suite promotion.
3. Separately allow exactly one extra frequency with the same four states on each unit. Compare fitting a rational model of order two or four, with a reactive sign-change fallback, against the geometric center of the widest logarithmic gap. Run both policies even if the direct method already succeeded. Each policy sees only measured prefixes. The extra frequency is outside the installed screen. Require fresh fixture validation and direct robust separation at this frequency. Count abstention as a miss. Record the subset that passed the installed raw screens and the actual retention requirement at all four pilot frequencies under the heaviest load at its adverse limit, yet dropped below the limit at an injected center under the heaviest nominal load. Primary transfer results are successes on that subset, separated by condition.
4. Regenerate primitive decks for both devices. Compare complex voltage against ngspice at open, the three nominal pilot resistances, and the adverse challenge resistances of every proposed test, including both scouting strategies. Test all installed frequencies and successful new proposal frequencies on the open and pilot decks. Record program identity and counts. Reject simulation warnings, missing frequencies or a complex discrepancy of 0.0000001 V/V or more.

An independent circuit simulator tests a numerical prediction on an ideal design. It cannot establish physical hardware failure, calibration traceability or the independence of a field replication. The separate RF study has its [own fixed protocol](LOAD-RF-PROTOCOL.md). The long-record transfer follow-up is retrospective.
