# Independent acquisition check for the nonlinear archive

The waveform study identified five retrospective misses of the application requirement. Its most interesting case is the one-forward, one-reverse impedance inside the circuit at the T10 tone setting. The fundamental level passed but the harmonic vector did not. A second numerical reader already checks the oscilloscope reductions. This follow-up asks whether separately recorded **spectrum analyzer** observations support those same decisions.

The [archive](https://github.com/frantic0/dafx25/tree/36c9cf56381c86d862fab640ee6b6005cb965863) also includes 48 spectrum files. Their acquisition metadata are visible. Three file pairs have the same upstream object IDs across different circuit labels. The scope results and selected spectrum headers were known before this plan. The numeric spectrum rows were not inspected before the plan was saved. This is a follow-up on known outcomes. It is not a blind validation on new hardware.

## Entry rules

Use every spectrum file paired by its folder with the [scope protocol](NONLINEAR.md). Check frequency and amplitude in the instrument header, channel 1, zero generator offset, sine drive, the recorded Blackman–Harris window, 16,384 samples at 40,000 Hz and 8,193 frequency bins from zero to 20 kHz. A separately time-stamped spectrum must be at least one second from its corresponding scope record, longer than the acquisition window for each. Missing or invalid values, duplicate spectra under different labels, a conflicting setting, or unresolved scope provenance make a comparison unavailable. Quarantine every label of an exact collision. Do not substitute a neighboring stimulus. Report the number of distinct files, all exclusions and any disagreements.

The instrument serials are compared locally, and only equality of identifiers and archive-relative timing information are retained. A different timestamp and separate instrument mode are evidence for different observations on the same bench. The data alone cannot prove a physical reconnection, independence of experimenters or sample identity.

## Analysis

Convert each voltage amplitude in dBV to a quantity proportional to squared voltage, using 10 to the power of the bin value divided by ten. Around each exact harmonic through seven, take the nearest bin and four neighbors on either side. Take the square root of the sum. Repeat with six neighbors on either side. At the lowest tone the bands remain disjoint. Use ratios within each identical window convention, so a common window-energy scale cancels. Compare the original real pair and the candidate only within the same fixture and stimulus. The analyzer file has only one trace for this comparison.

Apply the original limits and allowances unchanged. Count support for a scope miss only when the analyzer also passes the old level check, the same new setting fails the same quantity on the same side with both integration widths, and the corresponding scope control passed. Tabulate each of the five separately. Keep mismatches and collisions in the denominator. Report whether both measurements support the ordinary one-pair replacement separately from intentionally altered pairs. No new failure is inferred from a blocked original or from an excluded measurement.

This comparison does not turn one laboratory into two. It does not grant a field receipt, guarantee a product specification or claim a new failure by the study authors.
