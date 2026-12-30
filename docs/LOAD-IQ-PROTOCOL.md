# An extra frequency for a quadrature receiver

## The question

A receiver uses a two-way quadrature splitter and one constant complex balance correction. It must suppress an unwanted image by 40 dB or more across 1,200 to 1,800 MHz. Can a receiver adjustment that passes both band edges fail inside the band? Can one additional frequency expose the failure even if the designer is allowed to choose a different constant? Can those same three measurements calibrate a better correction?

This is a **retrospective application contract** defined after inspecting the manufacturer data. Both the band and requirement belong to this experiment. The splitter is a component of the hypothetical receiver. A finding does not establish a violation of Mini-Circuits' product specification. No receiver was built or driven. The physical inputs are recorded complex scattering measurements.

## Development and transfer

Use [the scikit-rf NanoVNA V2 splitter example](https://github.com/scikit-rf/scikit-rf/blob/280c1eed543b533537c0e7e7d3aba9b43590dee3/doc/source/examples/metrology/NanoVNA_V2_4port-splitter.ipynb) and [the associated files](https://github.com/scikit-rf/scikit-rf/tree/280c1eed543b533537c0e7e7d3aba9b43590dee3/doc/source/examples/metrology/data_MiniCircuits_splitter). The example describes the matched-port setup. The manufacturer file header identifies model ZX10Q-2-19-S+, the port map and a PNA-X N5242A. Use the manufacturer's 25 °C four-port measurement for development. Keep every integer MHz in the specified band, 601 points in order. Do not interpolate missing measurements.

At lock time only the manufacturer file, the example notebook, the list of file identifiers and sizes, and the four NanoVNA calibration files have been retrieved. None of the raw NanoVNA device traces have been retrieved for this study. This local separation is auditable through the source and selection record. There is no external preregistration timestamp.

After locking, read the NanoVNA device records 21, 12, 31, 13, 24, 42, 34 and 43. Use source port first in the physical measurement and sink index first in each filename. Invert each paired connection with a short, open, matched load and through assumed ideal. Neglect crosstalk. Solve the same equations independently as a joint incident and reflected wave system. Require agreement to within 0.0000000001 in complex transmission. A shared calibration assumption can bias both calculations.

The primary path uses S21 divided by S31. Also report the reciprocal path S12 divided by S13, the other input S24 divided by S34 and its reciprocal S42 divided by S43. Never swap ports or change orientation to improve a score. These four cases share standards and some raw traces. They are correlated views of a component model. The archives do not establish a shared board serial number, matched environmental conditions or a traceable uncertainty budget.

## Decision rule

Call the measured complex ratio r and the receiver adjustment c. Any fixed quadrature phase convention can be absorbed into c. With equal coherent sidebands and ideal combining, the relative amplitude of the image is the magnitude of r minus c divided by the magnitude of r plus c. At 40 dB rejection this ratio must be no greater than 0.01. The two old tests use the arithmetic complex mean of the endpoint ratios for c. Refit this mean for each archive and path.

Use a circular uncertainty radius of 0.2% of the magnitude of each ratio plus one unit of the reporting grid. Round real and imaginary parts to the nearest ten billionth before the decision. Treat those rounded readings as observations. Evaluate the maximum and minimum image with outward triangle bounds. An upper bound of at most 0.01 passes. A lower bound strictly above 0.01 fails. Everything else remains open. The radius is a sensitivity assumption. Also publish endpoint and impossibility decisions at relative radii 0%, 0.1%, 0.5% and 1%.

For a threshold t below one, the acceptable constant corrections for a ratio r form a disk with center r times (1+t²)/(1−t²) and radius |r| times 2t/(1−t²). For two measured ratios a and b with sum of error radii e, no constant can satisfy both if

~~~text
|a − b| − e > [2t / (1 + t²)] ( |a| + |b| + e ).
~~~

Use rational arithmetic and outward square-root bounds to find the largest threshold in millionths certified by this strict inequality. For each new tone, pair it separately with each endpoint and retain the stronger lower bound. Score a frequency by the minimum across the four paths. Maximize that value over all 599 interior frequencies. Break ties toward the lower frequency. This selects **1,512 MHz** on the manufacturer data. It is the sole new frequency for transfer. The minimum number of added frequencies is one if the old adjustment passes both endpoints and this one addition rules out every constant. Test count refers to frequency settings. A frequency setting can require multiple port connections and calibration records.

Primary success requires both endpoint upper bounds at most 0.01, the new lower bound above 0.01 for the old adjustment, and a certificate ruling out *every* fixed adjustment at 40 dB on the primary NanoVNA path. Show all other paths, failed replications and sensitivity settings irrespective of the outcome.

## Repair test

Compare the old fixed correction, linear interpolation of the two edge ratios and a complex quadratic interpolating the ratios at both edges and 1,512 MHz. Each instrument supplies its own correction coefficients. Evaluate the three correction rules over all 601 recorded frequencies. Report worst center leakage, largest upper bound and counts of pass, open and fail. Preserve the three calibration rows in the denominator and identify that 598 rows are outside the three adjustment settings. Report the worst upper bound even if it misses the target. These are ideal frequency-dependent receiver corrections evaluated on a measured grid. No guarantee between grid points, hardware implementation, repeatability or production yield follows.

## Reproduction

Use the standard library and read-only public inputs.

~~~sh
python3 -m tools.load_iq --download --choose
python3 -m tools.load_iq --download
~~~

For local files use --from-dir with the data_MiniCircuits_splitter directory. The first invocation uses only the manufacturer's file. The second verifies the frozen choice before reading the held-out traces. The catalog pins Git blob identities. The public records contain derived decisions and decimated error curves, with no raw waveforms or scattering files.
