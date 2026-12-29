# Why the selected experiment is minimal

## One contract and three decisions

Let g be the magnitude of the voltage ratio and u the absolute measurement allowance. The possible true interval is [max(0, g - u), g + u]. A pass requires containment in the required band [L,U]. A failure requires strict separation. Every other case is uncertain. A touching interval never proves a violation.

The reference must pass with the same guard at every permitted integer frequency and recipe. A candidate qualifies only after every legacy test passes. The model search reports a counterexample if it can find a setting with g + u < L or g - u > U. A candidate with no such setting is unresolved if any interval overlaps a limit. A complete guarded pass is called a pass on the grid.

## Voltage transfer by rooted forests

At complex frequency s, edge admittances are 1/R, sC and 1/(sL). Fix the two terminals in and 0 at voltages one and zero. Enumerate cycle-free subsets with exactly two components, one rooted at each terminal. A forest has weight equal to the product of its edge admittances. Let Q be the sum of every forest weight and P the sum over forests where out belongs to the input tree. The voltage at out equals P/Q when Q is nonzero.

One way to see the identity is to give every node the indicator of belonging to the input component, averaged with these weights. The boundary values are one and zero. In the current sum at an interior node only edges crossing the two components contribute. Adding such an edge gives a spanning tree. For a fixed tree, a contribution at that node can arise only along the path between the roots. If the node is on the path, deleting either incident path edge gives two equal tree weights with opposite signs. They cancel. Off that path there is no contribution. These are exactly the nodal equations. The argument is algebraic, so the weights need not be positive real probabilities.

Multiplying both polynomials by the same power of s clears negative exponents. The stored P_s and Q_s arrays list coefficients from the constant term upward. Products with their complex conjugates give real polynomials p and q in squared frequency. Component decimals are treated as exact rationals. The software also fixes a 50-decimal-place rational representation of 2π. All sign claims are about that representation. The independent floating-point sweeps provide a numerical cross-check.

## Why a narrow violation cannot be skipped on the grid

Comparing gain with a nonnegative bound c is equivalent to comparing p - c²q with zero once q is positive. Lower limits at or below zero receive special handling. Write a and b for the squares of the endpoint frequencies. For a degree-d polynomial r form

~~~text
(1 + t)^d r((a + b t)/(1 + t))
~~~

As t runs from zero to infinity, its argument covers the interval from a through b. If all the nonzero coefficients have the same sign and both endpoints are strict, that sign holds throughout. Otherwise split the integer frequency range into two adjacent subranges. At a singleton evaluate directly. An identically zero polynomial gets the equality case. A singular denominator on the grid aborts the analysis.

The compiler records contiguous verdict intervals. The [separate C++ checker](../tools/sweep.cpp) ignores the polynomials. It eliminates interior nodes by star-mesh transformations and evaluates every legal integer setting for each reference and build. It checks eligibility, the entire partition of each eligible build, the control and selected tests. The aggregate includes both measurement profiles, so the setting count exceeds the number of distinct electrical frequencies.

## Experiment prices and coverage

The price in microseconds for integer frequency h and R acquired records is

~~~text
fixed + ceil(1,000,000 × settling cycles / h)
      + R × (transfer + ceil(32,768 × decimation / 125))
~~~

Decimation is the smallest power of two giving at least 12 cycles in 16,384 samples at a 125 MHz clock. For each recipe both frequency-dependent terms are non-increasing. Ties go to the higher frequency and then the recipe name. The right endpoint is therefore cheapest on every constant-coverage segment. A sweep of all verdict transitions needs just one cheapest representative for each distinct set of caught designs. A report's cheaper_excluded counts settings with strictly lower price across the full legal menu, including legacy settings. A quick test can be repeated using the fine recipe.

For one build, minimize over representatives that catch it. For a suite, let U be the remaining builds, choose any uncovered build i and minimize over tests t that catch i.

~~~text
cost(empty) = 0
cost(U) = min [price(t) + cost(U minus designs caught by t)]
~~~

Every cover must contain one of these tests. Recursion and memoization establish the optimum. The independent [audit](../tools/audit.py) instead gathers all failing right endpoints, removes dominated choices, factors connected components and constructs the attainable coverage unions. The objective is additive modeled time. No shared setup discount, retuning order, equipment purchase price or true elapsed bench time is inferred.

For persistent upgrades, existing tests are fixed. Only the minimum extension for newly escaping builds is optimized. Neither coverage nor prices certify a continuum, an unidentified DUT or unmodeled component behavior.

## A proof across component tolerances

[The worked design](../examples/ridge-tolerances.json) has input resistor B, shunt conductance G, shunt susceptance K and a series RLC leg with total resistance R and reactance X. Here G combines R2 and R99, K is angular frequency times C99, and X equals angular frequency times L1 minus the reciprocal of angular frequency times C1. Write M = R² + X² and A = 1 + BG. Then

~~~text
1 / |H|² = (A + BR/M)² + B²(K - X/M)²
         = A² + (BK)² + [2B(AR - BKX) + B²] / M
~~~

The bench guard covers an unknown error of up to u in a reading. To guarantee the resulting interval still fails for **every** possible reading, require true gain + 2u < L. For legacy and reference acceptance require true gain - 2u ≥ L and true gain + 2u ≤ U. The triangle inequality gives a lower bound on true gain from the largest total shunt admittance. The real part of 1/H is at least one, so true gain is at most one.

First choose one allowed realization. Use low R1 and R3, high R2, R99, L1, C1 and C99, and a +1 Hz source error. Every universally decisive test must pass the doubled-guard failure screen at this realization. The exact range calculation rules out every cheaper test. It remains to prove that the chosen frequency also works throughout the box.

For fixed other quantities the inverse squared gain increases with both B and G, by expanding it as 1 + 2B Re(Y) + B²|Y|² for total shunt admittance Y. Hence use their minima. For opposite signs of X with equal magnitude, the positive sign gives the smaller inverse squared gain. The largest positive reactance x bounds the absolute value of every allowed reactance at this setting. For 0 ≤ X ≤ x the derivative with respect to X has the opposite sign of

~~~text
(B + 2AR) X + BK (R² - X²).
~~~

This expression is nonnegative because Kx < 1. The worst reactance is therefore x. At x, K(R²+x²) < x for the entire box, so the largest K minimizes the squared denominator. Finally its derivative with respect to R has the sign of

~~~text
A(x² - R²) - BR + 2BKxR.
~~~

The checked inequality x² > Rmax² + Bmax Rmax makes this positive. Thus the same corner realizes the maximum gain. [The implementation](../nullbench/robust.py) checks the sign conditions with fractions and evaluates all 256 endpoint and frequency-extreme combinations numerically. The endpoint sweep alone would not prove the interior result. The certificate includes total loss in R3. Parasitics outside the declared box invalidate it.

## A tight limit on blind search

The [resonator challenge](../tools/resonators.py) adds a series motional branch to the same passive control, at one of 32 distinct centers. Let Y be the base load admittance. With branch impedance Z, the difference between the two complex transfers is

~~~text
|H - H0| = |B/Z| / (|1 + BY| × |1 + B(Y + 1/Z)|) ≤ B / |X|
~~~

Both denominator factors are at least one because the real admittances are nonnegative. The branch reactance X increases strictly with frequency. Checking X at center ±410 Hz therefore bounds the difference outside each exclusive open window. The largest such bound in the published instance is below 0.002, inside even the smaller 0.004 guard.

An allowed measurement process returns the reference phasor outside the true window and the actual phasor inside. All original readings are common. Until a query enters the true window, the entire transcript equals the common one. For any fixed policy randomness, a sequence of eight settings along that common path can intersect at most eight disjoint windows. A verified hit requires entering one. Averaging over a uniformly selected hidden center and then over policy randomness gives success at most 8/32. Visiting eight distinct known centers attains this bound within the modeled time budget. The bound applies to this constructed worst-case measurement process. It is not a universal statement about random lab noise.

## Context

The exercise draws on established [analog test generation](https://www.sciencedirect.com/science/article/abs/pii/S0026269205002089), [analog benchmark circuits](https://sagroups.ieee.org/2427/analogue-benchmark-circuits/) and [polynomial interval sign methods](https://flintlib.org/doc/algorithms/polynomials/real-roots-integers.html). No priority claim or IEEE qualification is made.
