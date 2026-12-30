# What the load test proves

The key question is which circuit properties the existing instrument can distinguish. A passive output with open transfer H and output impedance Z has transfer H R / (R + Z) into an additional resistor R. A series output section with no current through it leaves H unchanged. Scaling every impedance by the same positive number also leaves H unchanged. Even infinitely many exact open-circuit gain readings cannot separate these designs. A change of termination can.

[NI's load-impedance note](https://knowledge.ni.com/KnowledgeArticleDetails?id=kA00Z000000fywlSAA) describes a practical example of load-dependent voltage. The [Keysight impedance measurement handbook](https://www.keysight.com/us/en/assets/7018-06840/application-notes/5950-3000.pdf) discusses residual fixture effects. The algebra, guarantees and experiments below specify the model used here. No general claim of a new calibration principle is intended.

## What the fixture can hide

At one frequency let the indicated complex transfer at load R be

~~~text
m(R) = B + A R / (R + Z)
~~~

A is the open response times a complex scale and B is complex leakage. Both are unknown. Each can change across frequencies and devices. Both must stay fixed during a load sequence. A measured value represents a closed disk in the complex plane. The disk represents a joint bound on the real and imaginary error. There is no independent Gaussian-noise assumption.

Two observations are insufficient. For a chosen nonzero Z one can fit A and B to the open and one loaded reading. Write o, u and v for the open, a-ohm and b-ohm readings with a less than b. Then

~~~text
D = v − u
N = (b − a)o + a u − b v
Z = N / D
A = (o − u)(a + Z) / Z
B = o − A
~~~

The stationary model predicts a fourth reading at c as o minus (o−u)(a+Z)/(c+Z). Three points by themselves can hide a bad fixture. The fourth is an independent consistency check in the experiment. A compatible result exhibits one set of complex readings inside all four disks, at allowed loads, that fits the model. An incompatible result bounds the change of a cross-multiplied quadratic identity under all allowed perturbations. Its residual exceeds what those perturbations can explain. Anything else remains unresolved. A compatible fit is necessary for continuation. It cannot establish that future drift is absent or identify the cause of an inconsistency.

The [closure checker](../tools/load_closure.py) uses the same cross-ratio relation as the [archived one-port study](LOAD-RF-PROTOCOL.md). It checks a particular fit by direct substitution, even when a local linearization suggested the fit.

## Guard against the next reading

Retention T is R / |R+Z|. Let m be its minimum requirement and g the absolute error allowance on the next calibrated retention estimate. Require the control to have T strictly greater than m+2g and the suspect to have T strictly less than m−2g. One g allows the reading to move. The second allows its grading interval to extend farther. The strict inequalities deliberately leave boundary contact inconclusive. This decision rule is conditional on a valid future measurement bound. [JCGM 106](https://www.bipm.org/en/doi/10.59161/jcgm106-2012) gives the wider conformity-assessment context.

At every possible pilot setting the implementation first needs a positive real part of Z. It bounds the minimum magnitude of D away from zero. For fixed a,b, with center z=N₀/D₀, the numerator of Z−z has coefficients b−a, a+z and −b−z. The sum of their magnitudes times the three error radii divided by the lower bound on |D| encloses the impedance about z. The full enclosure includes the separate resistor errors. Open and loaded readings must remain distinguishable.

For fixed phasors put w=(o−u)/(v−u). Then Z=(b−a)w−b. Proving positive real part at the largest a and smallest b implies Re w is greater than one. Decreasing a or increasing b can only increase Re Z and the magnitude of its imaginary part. The smallest |R+Z| thus occurs at the largest a and smallest b, the largest at the opposite corner. For a passive Z, T increases with R. Challenge the suspect at the largest actual challenge resistor and the control at the smallest. The per-observation uncertainty model allows independent values inside the intervals. A shared physical resistor known more precisely can justify tighter intervals.

## A proof without a phase grid

For the target q on a particular side, put P=N+RD and K=R/q. T equals q precisely when |P| equals K|D|. Check which side the centers are on. Could some other reading in the three disks reverse that decision? The uncertainty set is connected. A reversal must meet equality, which requires P+λD=0 for some complex λ with magnitude K.

At fixed λ the uncertainty in P+λD is exactly a disk of radius

~~~text
(b−a)u₀ + |a−R−λ|u₁ + |R−b+λ|u₂
~~~

Here u₀, u₁, u₂ are the three radii. All three squared summands fᵢ are affine functions of the real coordinate of λ/K. The square of the center magnitude is affine in both coordinates. For any three positive rational weights wᵢ, Cauchy–Schwarz bounds the squared disk radius above by

~~~text
(sum of wᵢ) × (sum of fᵢ / wᵢ).
~~~

Subtract this majorant from the squared center magnitude. The difference has the form h + x cos θ + y sin θ. Its strict positivity for the entire circle is exactly h>0 and h²>x²+y². A single set of rational weights can therefore certify all phases. A rational parametrization and a one-dimensional search propose the weights. Only the final comparison establishes the result. A missed tangent can cause abstention.

Conversely, if the center lies inside the reachable disk at a rational direction, allocate the required complex displacement among the three terms in proportion to conservative lower bounds on their radii. Divide each share by its complex coefficient. This constructs actual phasors in the original disks with exact boundary contact. The proof stores the direction compactly. Substitution verifies the error bounds, positive real impedance, original readings and the failure of the strict test. A violating center is an even simpler example.

[The geometry implementation](../tools/load_geometry.py) uses exact fractions, integer square roots and outward rounding. The [evidence verifier](../tools/load_plan.py) checks certificates without repeating the optimizer. Randomly sampled perturbations in [the tests](../tests/test_load_geometry.py) exercise the implementation. They are separate from the guarantee.

## Can a cheaper test work?

After the fourth-reading check the solver considers all usable pairs of loaded pilots with the open reading. Every such triple contains a superset of the four-reading possibilities. One successful bound suffices. A blocking example must also fit the omitted measurement. For that check, multiply the disk condition by |c+Z| squared. The result is quadratic in real c. Its minimum over the allowed resistor interval occurs at an endpoint or an interior minimum. This checks the same proposed counterexample against all four readings.

Monotonicity gives one contiguous range of usable resistors when a strict success and the neighboring obstruction are both established. Bisection finds the boundary. A partial result means the indicated inside is safe but the outside example may fail the extra measurement. A full boundary means the next integer is ruled out by a compatible example or the declared domain ends there.

The price comparison is separate from the lightest load. It includes every listed resistor, recipe and installed frequency. The earlier readings are sunk costs. A fresh paired test takes open, loaded and open captures on two units. Price is six times per-state overhead plus the per-record time for settling, transfer and two buffer periods across those states, plus the declared total switching time. The exact integer rounding is in the timing function. A minimum requires an obstruction for every cheaper setting. These are modeled acquisition costs, excluding manual work, new pilots and independent replications. The claim concerns a single purchased action in the given menu and independent passive ports at each observed frequency. A known topology can constrain different frequencies jointly.

## A frequency that has never been measured

When the suspected change is a parallel RLC section in series with the port, the difference between device and control impedances has reciprocal

~~~text
W(f) = g + j (p f − q / f)
g = 1/R,    p = 2π C,    q = 1/(2π L).
~~~

The real part is constant. The imaginary part is linear in the two unknown coordinates p and q at each positive frequency. Subtract the two disk enclosures. A disk with center z and radius u that excludes zero inverts to a disk centered at conjugate(z) / (|z|²−u²) with radius u / (|z|²−u²). Enclose that disk in an outward box and clip a shared p,q polygon with each strip. Points that cannot support inversion give no strip. An empty polygon or conductance interval rules out the declared model.

Assume the reference has nonnegative real impedance and magnitude at most M across the test band. This bound must come from outside the measurements. The implementation also requires p in [10⁻¹⁴, 1] and q in [10⁻⁸, 10¹⁰] in the coordinates above. It uses the supplied positive resistance range. These are explicit modeling assumptions. A surviving polygon is an outer bound. It need not contain a realizable circuit once all original correlations are restored.

For any control impedance Zc and proposed resistance r, the rejection inequality after multiplication by |W|² is

~~~text
|1 + (r+Zc)W|² − (r / target)² |W|² > 0.
~~~

Passing the control bound first makes this expression concave in the two coordinates of W. It is sufficient to check the endpoints of g and the extreme imaginary parts. For fixed g and t=Im W the smallest possible squared denominator |r+Zc+1/W|² is

~~~text
(r + g/(g²+t²))² + max(0, |t|/(g²+t²) − M)².
~~~

The worst control can cancel some imaginary impedance but cannot reduce the positive real part. Both signed extremes of p f−q/f move monotonically. Concavity and symmetry give a continuous interval for each load and recipe. Integer bisection returns its inner whole-Hz endpoints. The proposal is the least priced unmeasured command within the certified intervals, conditional on this enlarged model. The algorithm does not claim the globally cheapest physical rejection. Read [the solver](../tools/load_seek.py).

When the model is contradicted or too weak, [the scout](../tools/load_scout.py) tries real-coefficient rational fits of orders two and four. It can fall back to the geometric center of a positive-to-negative reactance crossing. Only a new four-state experiment on both devices at the selected frequency can earn a direct certificate. A failed fixture check blocks this path.

## A schedule that survives resonance drift

Assume a fixed shift factor s over one repeat. The added section at an actual frequency h behaves as the old section at h/s. The control still obeys its independent bound. Let [a,b] be a certified inner interval and d bound independent frequency-setting error. Command h then covers every shift in [(h+d)/b, (h−d)/a]. Empty intervals have no value.

For a covered prefix ending at x, the highest command satisfying h+d≤b x reaches farthest to the right. For the same load and recipe, its integer price is also no larger than that of a lower frequency. Exclude the original pilot frequencies. Only one extension per load and recipe is needed at each prefix. A shortest-path search discards any prefix reached no farther at equal or greater price.

The saved lower envelope must contain the initial prefix at price zero. Under every allowed extension cheaper than the proposed total, it must contain a label of no greater price reaching at least as far. No such prefix can finish the job. Induction proves the price lower bound. Separately, the receipt contains a covering chain at that price. A second algorithm enumerates every useful command interval and sweeps starts in increasing order. The guarantee is for the stated inner intervals, price model, permitted commands and one common shift. Independently drifting resonances between settings can invalidate it. [Read both algorithms](../tools/load_drift.py).

## Digital correction

The [receiver protocol](LOAD-IQ-PROTOCOL.md) explains why a single fixed adjustment can be impossible. The follow-up allows a complex coefficient c whose components are signed 10-bit integers divided by 256. The setting may change across contiguous frequency bands.

For a measured ratio r with complex error radius u, define D=1−t², K=1+t² and S=2t. A code c meets the target t for every possible ratio in the disk exactly when

~~~text
|D r − K c| + D u ≤ S |c|.
~~~

This is inclusion of the entire measurement disk in the acceptance disk for a fixed correction. The implementation squares twice, checking the intermediate sign. It enumerates every allowed lattice point in a necessary nominal bounding box. Each feasible code gets an integer upper bound in millionths on its worst image amplitude. A second calculation maps the entire input disk through the fractional linear image response and checks the selected bound.

For each measured frequency, retain the feasible codes. Extend the current band until the intersection becomes empty. That is the longest possible first band. Ending it earlier cannot reduce the number of later bands, because deleting a prefix of a feasible band preserves feasibility. Repeat on the suffix. A second algorithm walks backward, keeping the best band count for each last code. The two counts must agree. Binary search lowers the worst image bound while preserving that minimum count. [Inspect the optimizer](../tools/load_trim.py).

The result assumes exact digital coefficients in the stated format and arbitrary changes between measured frequencies. No coefficient slew, settling, interpolation hardware, noise correlation or gain quantization beyond those words is modeled. The later band fit uses the whole measured grid. It is a retrospective correction design, with no withheld frequencies and no guarantee between samples.
