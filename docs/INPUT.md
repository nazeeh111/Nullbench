# Input and acceptance history

## Start with the requirement

An acceptance test is an input setting plus a verdict rule. Each band expresses a requirement on the magnitude of output voltage divided by input voltage. The original suite is a list of settings in those bands. A design can pass those settings and still violate the band elsewhere. An omitted requirement cannot be discovered from this format.

[The smallest example contract](../examples/spice/spec.json) covers 1,000 through 42,000 Hz inclusive. The output ratio must be between 0.93 and 1.04. The existing quick checks use 1,000, 8,000, 32,000 and 42,000 Hz. The quick profile has a 0.012 allowance and two records. The fine profile has a 0.004 allowance and six records. These are benchmark assumptions. Actual instrument accuracy needs calibration.

A case contains four fields.

| Field | Meaning |
| --- | --- |
| format | Use `nullbench/1` for explicit builds or `nullbench-space/1` for a design space. |
| spec | Name and title, non-overlapping bands, original settings, measurement profiles and pricing terms. |
| reference | Complete list of branches for a conforming control. A pass including the allowance is required at every grid point under every profile. |
| builds | A map from stable build names to complete branch lists. In a space, use `replace` and `changes` instead. |

For each branch give a unique part name, its two nodes and a positive SI value. Use R, L and C with numeric suffixes, lower-case node names, the terminals in and out, and 0 for return. Include output loading. Nodes in and 0 are clamped to one and zero volts for the AC calculation. The measurement uses the voltage actually seen at the input terminal. The source impedance does not enter that ratio for this single-input linear network. It does matter to current and absolute signal levels.

The [Ridge design space](../bench/specs/development/ridge.json) gives alternative values for three components and allows up to two simultaneous changes. The enumerator constructs every one- and two-part substitution before examining their responses. Variant IDs use the first 12 hex digits of the canonical netlist digest. Duplicate IDs are rejected. Custom build nets may also change topology. The compiler limits cases to 256 builds, 18 branches, 12 nodes, four recipes, 12 disjoint bands and 64 original settings. The shared optimizer supports up to 200 simultaneous targets and stops after 500,000 distinct search states. It does not silently fall back to a heuristic.

## Start with the reference alone

The [reference search](HUNT.md) proposes structural changes without an input list. The original circuit must leave room for three new branches and two new nodes. For a custom test of measurement error and component variation, use the [continuous coverage compiler](BRANCH-PROOF.md). Existing contracts and controls are bound using their canonical numeric form. Reusing the unchanged source file avoids differences between floating-point and integer encodings of equivalent parts.

## A complete campaign

~~~sh
python3 -m tools.campaign bench/specs/development/ridge.json build/ridge
python3 -m nullbench history build/ridge/history
~~~

The first command consumes a validated space or case. Each run stores a local Lab.html, a suite, its compiled plan, post-upgrade decisions, independent decks and a file digest receipt under the printed run path. The standalone folder shows the current input analyzed on its own. The accepted suite at the run root also preserves previously installed assertions. Two additional folders contain error-aware proposals. The reserve folder starts from the original checks. The extension folder keeps every installed assertion and appends the cheapest extra coverage under the stated errors. Neither proposal changes the nominal history. No physical input or output occurs here.

Repeat the operation in the same workspace when changing the candidate designs under a fixed reference and contract. A second call verifies the last accepted generation before considering any new extension. If a run stops during export, replaying the same input reconstructs missing files and checks existing bytes. Never delete a conflicting receipt or use a history for a changed specification.

## SPICE input

Start with an asterisk comment, follow it with one primitive per line, and optionally include the one-volt AC input and an end line. R, L and C values accept decimal notation, scientific notation or the standard t, g, meg, k, m, u, n, p and f multipliers. Case is ignored, so M means milli. Use meg for a million. Start any title with an asterisk. The first non-comment line must be a recognized element.

The parser accepts no includes, arbitrary sources, models, parameter expressions, control scripts or active devices. It generates entirely new simulation decks from validated primitives. The importer never executes a supplied netlist.

## What a patch contains

Every suite stores its original settings, the extra settings, and a SHA-256 binding over the validated spec and reference. An added test checks the same allowed interval on any future build. The test has no component name, design ID or expected wrong value. An existing input that the old suite rejected is excluded from the search. An ambiguous overlap never counts as an original pass.

Run the following from the project root to see one durable upgrade. The last command deliberately returns 1.

~~~sh
python3 -m nullbench strengthen examples/ridge.json my-history
python3 -m nullbench strengthen examples/ridge.json my-history
python3 -m nullbench history my-history
python3 -m nullbench check examples/ridge.json d0ecc83aa7f77 --history my-history
~~~

The second upgrade reads the committed generations first. It adds nothing when the existing suite catches all the same failures. A new generation contains the exact input builds, affected IDs, previous digest and complete suite. The writer syncs a temporary file and publishes it through an exclusive hard link on the same filesystem. Concurrent attempts cannot overwrite a generation. A pending file is never treated as a commit.

The history reader checks continuity, legacy preservation, reference behavior and pre/post decisions. Deep review recompiles each extension. Pass `--expect HEAD` to history, strengthen or a history-backed check to detect an unexpected head, including rollback to an earlier valid prefix. Replace HEAD with the digest kept separately under review. Local digests detect changes against a trusted copy. They do not authenticate the operator.

The [saved histories](../results/histories) cover the ten families with additions. Twin-T receives no extra test. The empty extension leaves the original contract intact. An expanded input set can add tests to the same contract. Changing the reference or requirement calls for a new reviewed history.

## A paired field extension

A physical search has stronger prerequisites. Record a DUT discovery, compile its fixed replay, then collect the entire prior suite plus exactly that witness on a DUT and control in each lab. The new field receipt contains the previous suite digest, both pairs of evidence digests and the complete expanded suite. Keep the source captures and prior suite with it. Use a new receipt path. See [the bench instructions](BENCH.md).
