# Ridge 01 passive fixture

[Assembly drawing](assembly.svg) · [Editable board](Ridge.kicad_pcb) · [Wiring list](point-to-point.csv) · Fabrication export available through the generator · [Geometry audit](audit.json)

![Component-side assembly and two populations](assembly.svg)

This is an unfabricated low-voltage passive prototype. The fixture provides three signal and return pairs and five component positions. It has no source, supply, active switch, fuse, current limiter or isolation barrier. Use only on a commissioned, disconnected-from-power passive test bench. Keep the [instrument guide](../../docs/BENCH.md) with the project.

## Two ways to assemble

- For a trial on isolated-pad perfboard, place the leads on a 2.54 mm grid and join the eleven pairs in the wiring list. Coordinates increase to the right and downward in the component view. Insulate any crossing jumper. Stripboard with continuous common strips needs a separate verified layout.
- For a board review, open the KiCad layout with the embedded footprints. The proposal uses two copper layers, 1.6 mm board thickness and no solder paste. A 60.96 by 38.10 mm rectangular edge encloses 16 nominal 1.00 mm plated holes. The top copper has pads only. All routing is on the bottom. The compressed fabrication bundle contains six Gerber files and the plated drill file. Solder mask data represent openings. All outputs share one unmirrored view with the CAD vertical axis inverted for CAM.

The source for both options is [the placement and routing generator](../../tools/fixture.py) in the full development kit. The package includes the saved board and CSV without requiring CAD software. The layout uses no external library footprints or solid models. There is no linked KiCad schematic. The two reference netlists and the input/output node mapping are the electrical authority.

## Terminal map

| Header | Pin 1, square | Pin 2, round |
| --- | --- | --- |
| J1 | Generator after external limiting | Common |
| J2 | CH1 at fixture input | Common |
| J3 | CH2 at fixture output | Common |

All three ground pins are connected. Do not use the headers as isolated or differential inputs. Fit a header, a short known lead or a removable two-wire terminal to each pair only after checking pitch, hole fit, orientation and clearance. The axial resistor positions span 10.16 mm. The L1 and C1 positions span 5.08 mm. Select components that physically fit, or use very short characterized insulated leads and mechanically secure the inductor. No part number or shopping price is assumed.

## Two populations

Build two separate fixtures, or repopulate one while fully disconnected. R1 is 33 ohms, R2 is 22 kilohms and L1 is 10 millihenries on both. Fit 6.8 nanofarads for the reference and 8.2 nanofarads for the candidate. The [component schedule](../ridge-bom.csv) describes the allowances.

R3 in the schematic represents **total effective series loss**, including L1, C1, leads and the added resistor. Target 4,700 ohms on the reference and 39 ohms on the candidate. Measure the loss at the test frequency. Subtract it before choosing a physical resistor. If the loss already exceeds the upper bound, reject the part or use a different declared model. Check the coil's self-resonance and impedance throughout the band. The 1 megohm and 40 picofarad values are the modeled CH2 load. Adding those parts to a connected scope would double-count loading.

## Before measurement

1. Review footprints, component body clearances, manufacturer tolerances, drill plating, stack-up and the actual DRC in a native board editor. Inspect finished copper, hole registration and insulation before assembly. The included geometric audit covers the flat placement only.
2. Before fitting components, check every jumper and the absence of shorts between the five nets with all equipment disconnected. After fitting, verify the measured component values and continuity against both netlists. A meter can read through passive components, so a continuity tone on a populated board does not establish a copper short.
3. Commission the through, attenuator, signal source, externally limited drive and measurement leads before connecting either board. Keep the generator disabled while changing fixtures. Run the reference before the candidate. The [physical evidence rules](../../docs/BENCH.md) require paired repeat measurements for promotion.

## What the audit covers

The checker rebuilt five electrical networks from the bottom trace endpoints, from the alternative jumper table and from the two SPICE files separately. It verified the drill, mask, outline, positive copper clearance, and silkscreen spacing using conservative bounding boxes. A second read with KiUtils and pcb-tools checked 8 footprints, 15 track segments and 221 CAM primitives. There is no native KiCad ERC or DRC result, vendor acceptance, fit test, calibration or hardware run.

The minimum calculated separation between different copper nets is 0.59 mm. Mask web is at least 0.43 mm. Nominal radial copper around a round hole is 0.475 mm before manufacturing variation. These are geometric results for this layout. No safety or insulation rating follows from them.
