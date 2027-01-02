# When four bytes stop being enough

How much does a one-sample timing allowance cost? In the [gate-return study](FIELD-TIMING.md) each switching signal stays high or low for a bounded number of samples. Buying four selected bytes is enough if every full run lasts from 19 through 29 samples. Widen both limits by a single sample and the minimum jumps to **six bytes**. Even five bytes spaced arbitrarily far apart cannot guarantee the same decision.

## Try an unfamiliar clock

Give minimum and maximum run lengths in **samples**. Include drift, duty-cycle distortion and sampling uncertainty in both limits. The inputs are integer bounds from 1 through 96. Choose bounds from an independently qualified fixture. A sparse capture cannot certify the assumptions used to choose it.

~~~sh
python3 -m tools.field_schedule 19 29 --verify
python3 -m tools.field_schedule 18 30 --verify
python3 -m tools.field_schedule 18 30 --explain 0 1 3 4
~~~

The [compiler](../tools/field_schedule.py) selects distinct whole bytes numbered 0 through 11 in a common time window. It minimizes the number selected, then the last offset, then the ordered list. Each lane can lose one requested byte at a known position and suffer one bit flip elsewhere. Prices refer to bytes retained per lane. The span is the time from the start of the first requested byte through the end of the last. The tool issues no instrument commands.

| Admissible run lengths | Bytes per lane | Selected offsets | Span in samples | Minimum distance after loss |
| --- | ---: | --- | ---: | ---: |
| 19–29 | 4 | 0, 1, 3, 4 | 40 | 3 |
| 18–30 | 6 | 0 through 5 | 48 | 10 |
| 12–36 | 6 | 0 through 5 | 48 | 4 |
| Exactly 48 | 4 | 0, 1, 6, 7 | 64 | 8 |
| 1–96 | Unresolved | None | — | — |

The distance counts differing bits between a possible live stream and the closer constant, after the worst allowed deletion. Distance three leaves at least two of each bit value after a flip. A corrupted constant contains at most one minority bit. At distance two or less a common observation is possible. The sample strings in the output are constructed examples. They contain no measured data.

- **minimum** supplies a plan. Each entry under **cheaper** reports the number of schedules after translation, the best distance at that price and a digest of the evaluations. **prior** shows one counterexample to a strongest plan costing one fewer byte.
- **unresolved** means even all twelve bytes can be ambiguous. A longer observation or another physical observable may help.
- **--explain** tests a specific schedule. The **live** string contains 96 bits in time order. Remove the byte at **lost** and concatenate the remaining selected bytes. When **ambiguous** is present, this observation differs by at most one bit both from that concatenation and from a constant low stream.

The [four-byte reader](../tools/field_gate.py) implements the original fixed offsets. A newly computed plan may require a different sampler. An activity check can reject a constant under the stated model. A noisy or misrouted signal could also toggle. Check routing and timing separately.

## How to verify the minimum

For each schedule erase each possible byte in turn. Count the fewest ones that a legal stream could place in the retained positions. Symmetry under exchanging the levels gives the same bound for zeros. Keeping every byte only adds information. Unknown phase allows the first and last runs to be clipped to any positive length up to the maximum. A finite legal prefix extends at both ends to a legal stream, so translating the schedule to start at zero loses no adversary.

The optimizer builds alternating runs. At each possible end sample and level, store the cheapest predecessor ending in the opposite level. The last run pays for the retained samples it covers if it is high. Prefix sums and a moving minimum avoid enumerating every length. Backtracking yields the actual counterexample. A separate verifier advances one bit at a time. It keeps sets of possible run lengths for each level and each count of zero, one or two retained ones. A nonempty final set witnesses ambiguity. The [tests](../tests/test_field_schedule.py) also compare the optimization with every legal 40-sample prefix on four envelopes.

## Why no five-byte solution exists for the wider limits

Suppose 18 and 30 are both allowed. Consider a repeating 48-sample signal with 30 highs followed by 18 lows. Map any five byte positions to their starting residues modulo six bytes, counting multiplicity. Some arc of four consecutive residues contains at least four starts because the average is 20/6.

If an arc contains exactly four starts and both endpoints occur twice, the other four-residue arc with those endpoints contains all five starts. Thus we can either discard the lone outside byte and retain an endpoint with multiplicity at most one, or start with all five inside the arc. In the latter case delete a byte from the less populated endpoint if possible, otherwise delete any byte. Again one endpoint occurs at most once.

Rotate the 30 highs to cover the 32-sample arc except two samples at that endpoint. After the chosen deletion at most two sampled bits differ from constant high. The two hypotheses can therefore produce an identical observation. The test suite checks all 252 residue multisets, including repeated positions modulo the period.

Conversely, with runs between 12 and 36, any 48 consecutive samples include at least 12 of each bit. A single run of one level covers at most 36 samples. Two such runs enclose at least 12 samples of the other level. Deleting eight samples leaves at least four of each. Six consecutive bytes suffice. Together these arguments prove a global minimum of six for any run interval that includes 18–30 and lies inside 12–36, for fixed byte choices. Adaptive capture and sub-byte selection are outside this price model.
