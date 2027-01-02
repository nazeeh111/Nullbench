# A field check against a later month

## Plan and source

Use [Backblaze Drive Stats](https://www.backblaze.com/cloud-storage/resources/hard-drive-test-data), via a [pinned public mirror of 2016 Q2](https://github.com/amrutha20/backblaze-HDD-dataset-analysis/tree/f27161c7b5affcb9b9b1678e296a5e6178e3fb64/2016-Q2-backblaze). Backblaze is the source. Users are responsible for their use of these data. Do not sell the data. This study publishes aggregate findings, code and file identities only. The source is a historical public dataset. The April 1 file supplied the CSV header. No May or June files were obtained for this project before locking the rule.

A reported failure is an operator decision, which can include preventive removal. Backblaze uses drive telemetry when making those decisions. See its [definition of a failed drive](https://www.backblaze.com/blog/hard-drive-smart-stats/) and [discussion of correlated counters](https://www.backblaze.com/blog/?p=67631). Do not interpret these labels as independent teardown evidence. An association with later events does not establish causation or a manufacturer's specification violation.

## Eligibility and decision

Use the seven daily snapshots May 25 through May 31 inclusive. Take the final day's population. Require one record each day, same model and positive capacity, no failure flag, positive nondecreasing recorded power-on hours, zero raw reallocated sectors (5) and stable positive normalized 5. Require reported uncorrectable errors (187) either always zero or always absent, and available nonnegative current pending sector counts (197). Retain both availability groups separately. This deliberately sparse comparison screen is a benchmark proxy. It does not reconstruct an actual self-test or acceptance policy.

On May 31 alert exactly when raw 197 is positive. Also count how many were at zero on May 25. For each alert in increasing power-on hours, breaking ties by device identifier, match one unalerted drive with the same model, capacity and availability of 187. Use the nearest age within 720 hours, breaking ties by identifier, without replacement. Assign all pairs before obtaining June records. Keep unmatched drives in the full table. The published commitment binds the entire assignment in a single digest. No individual identifiers or per-drive digests are emitted.

## Future outcomes

Follow all eligible units through all 30 daily snapshots in June. A new media indication means that raw 5 or previously supported raw 187 becomes positive. A pending count alone never confirms an alert. The primary operational endpoint is a June failure flag. Count the intersection with a new media indication separately, with the latter required on or before the flag. Report the subset with this indication strictly before the flag. These are different fields on later dates, still from the same drive and administrative process. Publish monthly source totals before applying any screen to expose attrition.

Count each unit once. Freeze follow-up on the first flag. Without a flag require 30 matching June rows for a complete negative. Changed identity, missing days and duplicate rows leave the negative outcome unresolved. For counter follow-up also require availability of both relevant fields on every observed day unless a new indication was already seen. Give paired counts for both arms including unknowns. For the difference in observed risks report worst-case bounds assigning every unresolved unit adversely, first one way then the other. These are missing-data bounds within the matched sample. They do not include sampling error, adjust for unobserved confounding or support population inference.

The [implementation](../tools/field_drive.py) reads only the declared fields. Identity is used in memory for linking snapshots and breaking ties. No serial is needed to use the offline report. The original snapshots contain such identifiers and should stay outside a public checkout.
