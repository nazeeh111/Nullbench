# Counting interrupted recordings

The [timebase check](FIELD-CLOCK.md) aborted the first **verification** run before a results table was produced. A scan of time axes, without using any detection scores, found gaps of at least a millisecond in two of the 105 scheduled repeat files. They are N15_M01_F10_KI01_1 and N15_M07_F04_KI04_9. Both are in supplementary conditions. None of the 35 primary speed-transfer recordings has this issue.

Keep the 1 ms exclusion. Reject those two captures as unusable. Count each as one slot with zero votes, leaving the requirement at three out of the five scheduled captures in **each** condition. Never interpolate through the gaps, replace a record or remove a slot. Keep the prior order consensus on eligible strong records and the prior direct comparison. Stop on any additional unexpected input failure. Store missing observations explicitly.

The [verification wrapper](../tools/field_gaps.py) implements this missing-record convention after the input failure. It preserves the prediction table, all eligibility limits and both decision thresholds. The intact primary path is also compared directly to the original consensus calculation. The complete archive was already present locally at this amendment. The authors' diagnosis table was consulted before the rerun. Only the original numerical predictions and thresholds preceded access to those outcomes.
