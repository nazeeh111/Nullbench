# Reopening a suite that caught every known failure

The original 32 additions catch all 355 hidden component substitutions in the first study. On those same eleven circuits, a new search added three parts without changing a single existing connection. **2,076 more modeled designs pass the original checks and those 32 additions while violating the full requirement.** The ten selected in the [earlier experiment](RECHALLENGE.md) are already included here.

[Explore a design](../README.md#try-the-lab) · [Look up every variant](../output/enumeration/index.csv) · [Review the requirements](ENUMERATION.md) · [See the retained and alternative prices](../output/enumeration/summary.json)

## Every design remains in the denominator

| First applicable classification | Designs | Interpretation |
| --- | ---: | --- |
| Initial failure | 11,275 | At least one installed comparison already rejects it. |
| Initial overlap | 1,010 | None fails but at least one is inconclusive. |
| Pass on the grid | 6,225 | Every allowed measurement passes with its guard. |
| Unresolved | 358 | Every installed comparison passes. Some other intervals overlap a limit, and no setting proves a violation. |
| Hidden failure | 2,076 | Every installed comparison passes. At least one other legal reading fails decisively. |
| Total | 20,944 | Eleven families, each with 1,904 changes. |

Each change adds an R, L and C in series from the output to the input or to common. Resistance includes modeled circuit loss. Of the hidden failures, 1,719 use the path to common and 357 use the path to the input. The fast design generator shortlisted 996 of these. Its preliminary sample was deliberately narrow. The complete census includes 634 with a quality factor above 60 and 430 whose rounded resonance lacks one hertz of room inside a specified band. These explanations can overlap.

## What one shared upgrade costs

Every family keeps its existing acceptance checks including the earlier nominal additions. A shared upgrade costs less than buying a separate experiment for every design. Quotes below are additional modeled time, in milliseconds, for one run per parent. Original acquisition, repeated original tests in a split schedule, discovery and retuning are excluded.

| Parent | Fast shortlist | Full hidden set | Shared additions | Cost in ms | Cost retaining the later single tests in ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| Coupling | 3 | 34 | 6 | 657.774 | 745.837 |
| Ridge | 191 | 282 | 19 | 2,162.555 | 2,162.660 |
| Sense | 0 | 9 | 2 | 358.054 | 358.054 |
| Snubber | 186 | 295 | 16 | 2,250.960 | 2,251.267 |
| Duet | 151 | 232 | 20 | 2,226.922 | 2,350.314 |
| Ladder | 242 | 359 | 19 | 4,035.058 | 4,035.807 |
| Match | 18 | 109 | 5 | 817.235 | 907.510 |
| Shelf | 81 | 138 | 5 | 470.260 | 470.411 |
| Tank | 101 | 222 | 22 | 3,994.117 | 4,078.551 |
| Twin | 20 | 320 | 2 | 544.959 | 753.608 |
| Window | 3 | 76 | 7 | 718.218 | 815.829 |
| Total | 996 | 2,076 | 123 | 18,236.112 | 18,929.848 |

Separate purchases would cost 269.935527 seconds. Buying each unique family, frequency and profile once leaves 1,704 distinct settings and 193.190354 seconds. The shared solution costs 18.236112 seconds. With the original checks, the earlier 32 additions and repeated anchors in 14 files, the corresponding schedule totals 35.827859 seconds.

Two policies answer different questions. The joint proposal extends the earlier 32 checks. The retain proposal also keeps the ten later assertions chosen one case at a time. They already cover 549 findings. Its 119 further purchases bring the count above the original 32 to 129. Both histories and proposals remain available. Never replace existing checks just to match a lower retrospective bill.

## Reproduce a decision

Every row in the [CSV](../output/enumeration/index.csv) can be opened from the command line in a fresh folder. For example, the following candidate passes its previous eight checks, then fails on one new setting. The two expected rejection commands return 1.

~~~sh
python3 -m tools.closure --family ridge --case d9e71fb9c77e6 --extract build/ridge-branch
python3 -m nullbench check build/ridge-branch/case.json d9e71fb9c77e6 --suite build/ridge-branch/before.json
python3 -m nullbench check build/ridge-branch/case.json d9e71fb9c77e6 --suite build/ridge-branch/individual.suite.json
python3 -m nullbench check build/ridge-branch/case.json d9e71fb9c77e6 --suite build/ridge-branch/joint.suite.json
python3 -m nullbench check build/ridge-branch/case.json reference --suite build/ridge-branch/joint.suite.json
~~~

The individual experiment is 4,165 Hz. It rules out 37,835 cheaper settings. The joint solution catches this design at 3,471 Hz as part of wider coverage. The retain solution keeps 4,165 Hz. The [stronger single test](BRANCH-PROOF.md) is at 3,692 Hz. This example adds a second branch and differs from the earlier Ridge substitution at 18,689 Hz. The bundled Ridge board layout is for the earlier study.

The extraction includes candidate and reference decks. A candidate with no proven failure gets no individual test. A nominal witness is a model result. Validate the fixture and actual uncertainty before a physical measurement.

## Why the prices and labels can be checked

The [star-mesh solver](../tools/sweep.cpp) eliminates the internal nodes of each modified network at every legal integer frequency. The [separate polynomial calculation](../tools/portproof.py) first computes two networks per parent, one with a one-ohm output load added to the original fixture. The ratio between the corresponding denominators recovers the impedance looking back into the port. It uses this impedance to calculate each new branch response and checks selected identities against direct rooted-forest expansions.

If the original voltage ratio is N/D and the impedance is Z/D, a branch of impedance W to terminal voltage e gives (NW + eZ)/(DW + Z). Here e is 0 or 1. Multiplying by the capacitor admittance clears negative powers. Rational polynomial signs then cover the integer commands. Both methods agreed on all 1,697,872,960 profile decisions. See the [direct count](../output/enumeration/grid-summary.json) and [partition equality](../output/enumeration/polynomial-audit.json).

Every individual witness minimizes recorded price. Price ties here favor larger separation, then higher frequency. The [shared optimizer](../tools/covering.py) works on sets of rejected variants. It keeps at least one cheapest representative for each encountered pattern and uses inclusion of test choices to isolate a smaller set of difficult cases. The verifier reconstructs possible purchases in reverse order. It checks the lower bound recursively on that subset, then verifies that the selected commands cover the entire set. A lower bound on a subset and a feasible solution for the full set at the same price establish optimality. The original [pricing formula](PROOF.md) is unchanged.

[ngspice](../output/enumeration/ngspice-summary.json) ran 2,119 decks covering 18,404 distinct frequency observations counted per deck. It checked the installed tests, the minimum individual witness, a detecting setting from each shared proposal, and the reference. The largest difference from a complex nodal calculation was below 0.000000000001 V/V. This comparison shares the linear model. No board was measured.

The [stronger scheduled upgrade](BRANCH-PROOF.md) also requires a full tolerance guarantee wherever a single such command exists. The separate [agent contest](BRANCH-CONTEST.md) pays for observations instead of reading the design.
