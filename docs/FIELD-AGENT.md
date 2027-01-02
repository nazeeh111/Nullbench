# Evaluate an agent under a measurement budget

Two tasks use measured hardware. In the [converter task](#choose-two-settings) the agent picks where to measure. In the [cell task](#decide-when-to-order-a-discharge-check) it decides when to buy confirmation. Both accept a policy over standard input and output. No instrument is connected.

## Choose two settings

Keep the two endpoint measurements. Choose exactly two more settings from a calibration sweep. Can the agent rule out **every nonnegative gain and offset**, even after losing any one of the four readings on a separate sweep? One addition could itself disappear and leave just the endpoints. If the endpoints admit a line, two additions are the minimum possible for this objective.

~~~sh
python3 -m tools.field_challenge --download --grid --out build/challenge.json
python3 -m tools.field_challenge --download --check build/challenge.json
python3 -m tools.field_challenge --download --stdio
~~~

Use `--from-dir /path/to/archive` for the [four pinned measurements](../bench/field-adc.json). Use `--local calibration.csv repeat.csv` for a new [8-bit command and 12-bit input link](FIELD-BENCH.md#an-analog-output-and-input). Only the loopback task runs in local mode.

The controller sends one JSON line at stage `choose` per case. Each entry in `points` gives the raw input mean and target in thousandths. The target is a command or a millivolt value. The model applies `u` to the raw reading and provides `reference` and `limit` for the target. All three use the same scale of 1,000. Indices refer to the ordered list sent to the agent. On the C3 this list contains only the 0.1–2.7 V window. Reply with a single line such as `{"add":[12,104]}` or `{"stop":true}`. Flush after each reply. Use at most 1,024 bytes including the newline. Choose distinct, strictly increasing interior indices. No reply is needed at `done`.

The grader validates the choice before opening the second capture. An abstention skips it unless `--grid` is requested. Loopback commands must match exactly. For the C3, each target maps to its nearest repeat voltage within 150 mV, using acquisition order for ties. A missing match or collision loses credit. A decision needs an impossible line on all four surviving triples and a feasible line on all six pairs, on **both** captures. A non-decisive proposal is unsupported even if it would succeed on the second capture. The score checks the existence of a line using exact integer inequalities. The separate `floor` field rounds a lower bound on the weakest required error down to thousandths. A floor equal to the limit need not imply feasibility.

| Board | Interior pairs | Decisive on calibration | Also decisive on repeat | Chosen floor on repeat | Best possible with hindsight among eligible pairs |
| --- | ---: | ---: | ---: | ---: | ---: |
| Loopback | 32,131 | 2,326 | 2,194 | 3.335 commands | 3.568 commands |
| C3 | 25,878 | 1,106 | 592 | 6.034 mV | 6.353 mV |

`--policy maximin` is the default. It maximizes the weakest calibration floor. The alternatives `spacing` and `largest` choose near-thirds of the list or the largest absolute deviations from the endpoint line. Both baselines failed the deletion test on calibration on both boards. The default reproduced both original proposals. Neither maximized the later floor. [Saved comparison](../output/field/adc/challenge.json) · [Price proof](FIELD-ADC.md#price-and-independent-check).

The entire grid comparison was added **after** the two studies. Choices on the same board share readings. These are two physical cases. The answers and held data are public and the controller is not an isolation boundary. Use a separate process with access only to the protocol for a blind evaluation on your own unseen captures. The challenge scores an experiment against a family of corrections. For a durable regression that additionally checks the original endpoint correction and validates a repair use [the board workflow](FIELD-BENCH.md).

## Decide when to order a discharge check

The task is deciding **when to spend a verification order**. An impedance signal can rise early, especially at low temperature. Spend one order and the method reveals three subsequent discharge results. Spend too early on an unhelpful reading and the remaining budget shrinks. All observations come from [recorded laboratory histories](FIELD-SOURCES.md#impedance). This is a replay, with no live instrument access.

## Run a policy

~~~sh
python3 -m tools.field_agent --policy fast
python3 -m tools.field_agent --policy separation
python3 -m tools.field_agent --policy feedback --out build/feedback.json
python3 -m tools.field_agent --check build/feedback.json
~~~

The game has 15 histories and 4,339 visits after initialization. The reference cell CA1 is excluded. The first two policies stop after one order. The feedback policy uses the fast pair and permits up to three. After an early alert it waits four visits per positive half-percentage-point bin of the largest returned capacity margin, with a minimum of four and a maximum of 48. It must then observe a fresh positive run. The policy and cost comparisons were developed after seeing these archives. Their performance is descriptive. Keep them separate from the original [sealed decision study](FIELD-PAIR.md).

| Policy | Confirmations | Orders | Orders without confirmation | Impedance visits after baseline |
| --- | ---: | ---: | ---: | ---: |
| Fast pair, first alarm | 5 | 14 | 9 | 1,500 |
| Greatest pilot separation | 0 | 15 | 15 | 1,143 |
| Fast pair with feedback | 12 | 22 | 10 | 1,723 |

Fourteen histories have a three-reading low-capacity run. One never does. The feedback policy missed two and stayed quiet on the latter control. Its median delay among successes was 19 retained visits, counting from the first low observation in the first sustained run to the end of the successful check. Report orders, misses, quiet controls, delay and the cost of tone observations together. The modeled exposure of the feedback policy is about 171.2 seconds, including the five initial visits per history. This excludes discharge time, instrument overhead and settling.

## Interface for another program

Run with `--stdio` and optionally `--out build/run.json`. The controller sends one JSON line per request. Respond with one JSON line, at most 1,024 bytes including the newline. Flush each time. The following are examples of individual replies.

| Request stage | Information available | Reply |
| --- | --- | --- |
| choose | Two named measurement policies, rational pair costs in microseconds and three orders | `{"rule":"fast"}` or `{"rule":"separation"}` |
| scan | Visit number, signed impedance margin, length of the current consecutive positive run and orders left | `{"order":false}` or `{"order":true}` |
| follow | After an unconfirmed order, the last revealed visit and three signed capacity bins | `{"skip":12}` |
| done | Final aggregate and receipt digest | No response |

A reply of `{"stop":true}` ends the current case at any decision. The next **choose** starts a new case. A purchase requires at least three fresh positive margins. It discloses the following three capacity observations. Positive capacity bins indicate values above the guarded low boundary. Negative bins lie below it. A full rejection requires three strictly negative readings and a consecutive exported index. An incomplete order, a confirmation or exhaustion of orders ends the case. A follow-up delay must be an integer from 0 to 96. No observations during the order or skip contribute to a later positive streak.

The input deliberately omits file names, unit IDs, experiment lengths and future values. Impedance clearance is expressed in tenths of the guard and clipped to 999. Capacity uses half-percentage-point bins clipped to 100. Both round outward and preserve sign. The code regenerates every interactive response from the stored sequence of actions for replay. The interface does not isolate a submitted program from the filesystem. For an independent exercise, connect only the standard streams of a separately isolated process and keep [the public answers](../output/field/episodes.json) out of that process. A new seed only reorders cases. It creates no additional physical evidence.

## Give fixed appointments the advantage of hindsight

Allow a common calendar of at most three disjoint three-discharge blocks. Charge one order when a series still running and not previously confirmed reaches the appointment, even if its next block later proves incomplete. Stop paying once confirmed. A sensitivity case forgives incomplete orders. No impedance scans are required by this comparator. Its choices are fit to all test histories and can use the actual end of each history when optimizing the common dates.

[The optimizer](../tools/field_calendar.py) groups adjacent dates only when availability, completeness, positive results and timely results are identical across the entire set. A repeated successful interval cannot add a success on a second visit. Any chosen date may move left inside its group until it touches the prior order or the start of that group, with no loss or overlap. Search one such representative per group combination. A separate [JavaScript implementation](../tests/field-calendar.mjs) checks every individual appointment list across 13 deadlines. No interval compression is used in that check.

| Objective, with at most 22 orders | Feedback | Best common calendar in hindsight |
| --- | ---: | ---: |
| Confirm at any time | 12 | 13 |
| Within 10 visits | 3 | 5 |
| Within 20 visits | 7 | 6 |
| Within 30 visits | 8 | 7 |
| Within 40 visits | 8 | 9 |
| Within 60 visits | 12 | 10 |

The best calendar depends on the objective. At a deadline of 30 visits it ordered after visits 120, 178 and 233, spending 21 orders. With no deadline it could confirm 13 by ordering after visits 85 and 233, spending 22 orders. Limits on service age, environmental information, uncertainty and transfer to a different population could change the comparison. [All cases and schedules](../output/field/report.json) · [Original analog challenge](LOAD-AGENT.md).
