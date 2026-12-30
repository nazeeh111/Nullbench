# Which measurement is worth making?

A passing reading is a constraint on the unknown circuit. The goal is to find a low-cost experiment that still works if the first explanation for those readings is wrong.

Frequency selection and interval diagnosis have substantial prior work. See [Alippi, Catelani, Fort and Mugnaini on choosing analog test frequencies](https://alippi.faculty.polimi.it/articoli/01433174.pdf) and [Fuentes Martínez and Kuchcinski on interval constraints for multifrequency diagnosis](https://fileadmin.cs.lth.se/esd/doc/anaDDECS03.pdf). Trace combines continuous fault parameters, unknown attachment location, a passing control, discrete instrument recipes and an explicit lower bound on the cost of a fixed rejection. The implementation makes no priority claim.

## 1. Express the unknown circuit through one added path

Let $H$ be the complex voltage gain from `in` to `out`, including the measurement load. For each admissible placement the [inverse solver](../tools/inverse.py) computes four polynomials in complex frequency $s$.

$$
H(s)=\frac{N(s)W(s)+M(s)}{D(s)W(s)+Z(s)}.
$$

For a new series branch between nodes, $W$ is its impedance. For a parallel resonator inserted in series with an existing part, $W$ is the resonator's admittance. At a positive excitation frequency $f$ in hertz both have the same form.

$$
W=r+jX,\qquad X=f\ell-k/f.
$$

| Added network | $r$ | $\ell$ | $k$ |
| --- | --- | --- | --- |
| Series RLC across two nodes | $R$ | $\tau L$ | $1/(\tau C)$ |
| Parallel RLC in series with one part | $1/R$ | $\tau C$ | $1/(\tau L)$ |

Here $j^2=-1$, $s=j\tau f$, and $\tau$ is the [fixed rational approximation to twice pi](../nullbench/forest.py). The polynomial coefficients come from sums over forests rooted at the ideal input and ground. Enumerating possible joins to a floating component gives coefficients for every allowed extra branch. Removing the chosen component gives the corresponding contribution for a series insertion. Netlists are materialized only for explicit witnesses and independent checks.

If cross multiplication makes the two transfer ratios identical as polynomials in $W$ and $s$ for placements of the same kind, equal parts give the same complex response wherever defined. Further output transfer measurements alone cannot separate those locations. The [explanation code](../tools/trace_explain.py) checks that identity coefficient by coefficient. Failure to find this identity does not prove identifiability.

## 2. Turn an uncertain complex sample into a region

An observed ratio $z$ at a known frequency has an absolute complex error radius $u$. Its condition is $|H-z|\le u$. For a regular network this is equivalent to

$$
|(N-zD)W+(M-zZ)|^2-u^2|DW+Z|^2\le 0.
$$

After expansion each observation becomes an integer inequality of the form

$$
A(r^2+X^2)+Br+CX+E\le 0.
$$

The shared physical parameters couple all frequencies. Projecting these inequalities gives a resistance interval and a polygon in $(\ell,k)$. The implementation preserves outer bounds by rounding outward. It handles linear and concave cases as well as convex disks. An outer box can contain impossible points. An exclusion is used only when the bound is empty. Existence requires an explicit rational point satisfying every original inequality and physical range.

The report separately checks the exact reference against every measurement disk. If it still fits, a test that always rejects the unknown while always accepting that same reference cannot exist. For inconsistent input the solver can identify a row for which all other rows admit an explicit circuit. It never deletes that row or assumes the reading is erroneous.

## 3. Account for both measurement error and the grading guard

For a band $[a,b]$, measured magnitude $m$ and guard $g$, grade the interval $[\max(0,m-g),m+g]$. Containment is a pass, disjointness is a failure and other overlap is uncertain. Future complex measurement error is bounded by the recipe guard. The triangle inequality adds one more guard to the rejection and control conditions.

| Requirement | Sufficient true magnitude condition |
| --- | --- |
| Guaranteed high rejection | $\lvert H\rvert>b+2g$ |
| Guaranteed low rejection | $\lvert H\rvert<a-2g$ |
| Guaranteed control pass | $a+2g\le \lvert H\rvert\le b-2g$ with a vacuous lower condition when $a=0$ |

These conditions are tight for unrestricted complex disks at a fixed frequency. For incoming data the grade uses at least the recipe guard and the row radius. Every command must stay within its specified band. With a nonzero source bound, both the reference and the rejection must survive the whole continuous error window. The [frequency proof](../tools/next_probe.py) bounds polynomial signs over each command window and encloses variation in the unknown-circuit inequalities with rational polynomial remainders. A failed numerical solve or undecided subdivision cannot certify a rejection.

## 4. Establish the price with two different arguments

1. The solver finds a finite set of concrete circuits consistent with the observations. It computes every unused integer command that forces a rejection on each one, subject to the reference passing. These are the price witnesses. Every valid plan must cover these examples.
2. Within any run of frequencies with identical coverage, only the least expensive command matters. The specified cost never increases with frequency within a recipe. An [exact weighted cover](../tools/covering.py) finds the minimum for this finite problem. Its cost is a lower bound on the full problem.
3. For the proposed plan the [continuous checker](../tools/fixed_trace.py) asks whether one circuit can simultaneously evade all purchased settings. It searches each admissible placement, keeping the unknown parts shared across settings. A concrete escape is added to the finite problem. An unresolved region leaves a gap. Excluding all escapes gives a valid upper bound.
4. Equality of lower and upper costs proves the fixed price. The verifier checks the witnesses, their intervals, the finite cover, the reference and the absence of a simultaneous escape. The command-line checker separately regenerates the decision and compares every file.

An explicit compatible circuit with no forcing command disproves any guaranteed fixed set on this menu. A pair with disjoint nonempty ranges disproves a single probe. The latter can still admit a short sequence.

The lower bound applies to a fixed set under the modeled prices. It does not minimize expected acquisition time under an unknown prior, adaptive policies, technician time or all physically possible experiments. A controller can stop early on an observed failure.

## 5. Price a better calibration

The [calibration solver](../tools/precision.py) changes no evidence. It asks what would follow if specified smaller disks could be independently supported at the same measured centers. For each explicit surviving circuit, record which tightened rows would remove it. At a proposed command every example that can escape must be removed by at least one selected row. A minimum hitting set over these row lists gives a lower bound.

The procedure alternates candidate subsets with continuous feasibility and rejection checks. A proved inconsistent subset also forbids all supersets. A solution must retain an explicit fit. It minimizes the number of rows and, within that count, the price of the new probe. Small studies independently enumerate all subsets up to the winning cardinality against the lower-bound witnesses. A different center is a new reading and invalidates the conditional result.

## 6. Repair a marginal failure

A failure observed once can disappear on repeat. At a calibrated frequency a disk of radius $u$ around the old observation permits a model-independent repeat test with total allowance $u+2g$. The [repeat checker](../tools/repeatability.py) also uses the full set of compatible models. It may repeat a previously purchased setting, switch recipe or choose a different frequency. Installed assertions remain mandatory. The result is conditional on the original checks being rerun successfully.

If single-setting coverage is impossible, [the set search](../tools/stable_suite.py) tries to cover all remaining units together. A robust portfolio can be a discovery plan. Permanent physical admission still requires one isolated new failure and two independent unit/control pairs. A simulated check has no such authority.

## Numerical limits

Algebraic decisions use exact fractions for parsed finite decimals and the fixed frequency constant. Displayed bounds, circuit examples and the chart use floating point. A diagram samples only selected frequencies. [Voltage stamping](../nullbench/model.py), a [star-mesh evaluation](../tools/sweep.cpp), and [ngspice replay](../tools/trace_audit.py) provide separate numerical checks. Rounding an example onto a decision threshold is counted as a discrepancy. An independent implementation of the equations does not provide independent physical replication.
