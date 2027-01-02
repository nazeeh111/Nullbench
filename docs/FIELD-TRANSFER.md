# Transfer to untouched run histories

Can the [streaming policy](FIELD-WATCH.md) identify damage on another test with no changes to thresholds, clocks, harmonics, prefix lengths, competitor channels, confirmation or stopping? This is a measurement holdout, with outcomes already in public view. The policy was developed on Cincinnati set 2. The other two sets were unopened in this project at lock time. The [laboratory's original document](https://github.com/VishnuVR01/IMS-Bearing-Analysis/blob/b13b18765e14d93b161117366188b8b509d0fca0/docs/Readme%20Document%20for%20IMS%20Bearing%20Data.pdf) and the public file index were consulted. Competing reports of the end of set 3 were known when choosing the following scope.

## Freeze the opportunities

Use the [IMS archive](https://data.nasa.gov/dataset/ims-bearings), University of Cincinnati Center for Intelligent Maintenance Systems, through a [pinned mirror](https://github.com/VishnuVR01/IMS-Bearing-Analysis/tree/b13b18765e14d93b161117366188b8b509d0fca0/raw%20data). The mirror also contains unrelated processed tables. None are inputs.

* Set 1 has 2,156 eight-channel recordings. Split alternate columns into two four-bearing streams using the lab's arrangement. Score each orientation in isolation with the unchanged policy. The primary call is the earliest confirmation, choosing the first orientation on an exact time tie. Report both outcomes. Each distinct physically documented bearing surface can count at most once across orientations.
* Set 3 has 6,324 four-channel files in the mirror's nested directory. The report says 4,448. The listed final time matches the file at index 4,447 exactly. Treat indices 0 through 4,447 as the documented study. Continue the same stream past that boundary as an explicit supplementary observation. Never credit a later decision to the documented interval or assume an inspection on a later date. A claim outside the interval can corroborate a vibration pattern only.
* For both sets take the zero-based indices divisible by six, starting at zero. This controls retrieval cost and typically gives one waveform per hour. Use order and actual timestamps. There are recording interruptions, so do not infer exact sampling intervals or a failure date. Each stream uses its own first 36 observations as calibration. Select and confirm without seeing the end of the stream.

## Second holdout after the stream

Commit all histories before requesting any additional traces. For every confirmed stream, use the next three source indices immediately following its decision. They are not divisible by six. Require the selected **same** prefix and spatial check to work on two of three, with no change of plan. If set 1 has a confirmation, apply the same probe to the orthogonal accelerometers as a separate sensitivity test. Do not retune to the other axis. Missing data do not count as support.

Credit a replicated diagnosis only when the first decision and the entire additional block fall inside the documented interval, the original inspection matches both location and surface, and the additional block passes. Report signals confined to an extension, wrong locations and no decisions. Set 1 has two reported defects. A single first decision cannot recover both. Count the second orientation explicitly when reporting coverage. These are runs on the same machine family. No confidence interval over independent equipment can be inferred.

The [transfer adapter](../tools/field_transfer.py) changes only the input schedule and channel layout. It calls the locked watcher directly. The first development study and review of the source reports precede this transfer. This is local protocol locking with publicly available labels, without an independent blinding custodian.
