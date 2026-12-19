# Exploratory plan: why does level 3 help `cz` so much more than RZZ on the real day?

**Status:** registered, not yet run. **Exploratory and post hoc.** **Compilation
only: no simulator, no QPU.** Written **2026-12-19**.

This plan follows a result that was already in hand. The question, the hypothesis
and the three measurements were all chosen after reading the counts in
[`gate-count-study.md`](../results/gate-count-study.md), and the hypothesis was
fitted to those counts. It registers no prediction and no decision rule. Whatever it
finds is a description of one circuit under one transpiler version, and the sections
below say what would count against the hypothesis so that the reading is fixed
before the measurements exist.

## The question

On the 52-qubit real day (`T24/cp5band`, reps=1), going from `optimization_level=1`
to `optimization_level=3` on heavy-hex connectivity changes the median two-qubit
count by:

| heavy-hex arm | level 1 | level 3 | saving |
|---|---:|---:|---:|
| `cz` | 6587 | 4520 | 31.4% |
| RZZ | 5359 | 5131 | 4.3% |

Level 3 takes 31% off the `cz` arm and 4% off the RZZ arm, which is why the RZZ arm
ends 13.5% above the baseline it started 18.6% below. The write-up records that
reversal as unexplained. **Why does level 3 save 31% in one basis and 4% in the
other?**

## The hypothesis

**At level 1 every count is interactions plus swaps, with nothing merged.** A ZZ
interaction costs 2 two-qubit gates in the `cz` basis and 1 in the RZZ basis, and a
swap costs 3 in either. With 1,228 interactions that gives

- `cz`: 2 × 1,228 + 3 × swaps = 6587, so about **1,377 swaps**;
- RZZ: 1 × 1,228 + 3 × swaps = 5359, the same 1,377.

**At level 3 the `cz` arm merges a swap with a neighboring interaction on the same
pair into 3 `cz`,** where the two cost 5 separately, saving 2 per merge. **The RZZ
arm does not do the same:** a swap beside a native `rzz` stays 3 + 1.

If that is right, then for one routed circuit the two arms at level 3 differ by
`interactions − 2 × merges`, and the RZZ arm comes out above the `cz` arm exactly
when more than half the interactions, 614, are merged into a swap.

## What the committed counts already show

No circuit was compiled for this plan. Everything in this section is arithmetic on
the per-seed counts in
[`gate_count_study.json`](../results/gate_count_study.json), and it is where the
hypothesis came from, so none of it is evidence for it.

- **Level 1 fits the accounting on every seed.** The `cz` count minus the RZZ count
  is exactly 1,228 on all 5 seeds, on heavy-hex and on the square lattice. The
  implied swap counts are whole numbers and identical between the two bases: 1400,
  1377, 1359, 1285, 1391 on heavy-hex and 1052, 1004, 1048, 1036, 1032 on the square
  lattice.
- **The RZZ arm at level 3 also fits "interactions plus 3 per swap".** Every count
  is 1,228 plus a multiple of 3, which gives 1304, 1291, 1276, 1301, 1322 implied
  swaps on heavy-hex and 984, 939, 999, 990, 992 on the square lattice. Read that
  way, the whole 4% is fewer swaps and none of it is merging.
- **If both bases route alike at level 3,** the implied merges in the `cz` arm are
  924, 1018, 986, 839, 768 on heavy-hex, all above 614, and 293, 340, 282, 299, 291
  on the square lattice, all below it. That matches where the reversal appears and
  where it does not. Whether the two bases do route alike at level 3 is not known
  from the counts; measurement (a) is there to find out.

## Measurements, fixed here

The circuit, the two coupling maps, the two basis-gate lists, transpiler seeds 0 to
4 and levels 1 and 3 are those of the gate-count study, unchanged. Compilation is
against connectivity only, with no error data. The Qiskit and `qiskit-ibm-runtime`
versions are recorded in the output.

**A guard before any result is read.** Measurements (a) to (c) need the compilation
split in two: route, then translate and optimize. Every committed per-seed count for
this circuit, 4 arms × 2 levels × 5 seeds, is first reproduced through that split
path itself, with both halves in the same basis. If any seed differs, the split has
changed the compilation and the run stops there with nothing else read.

**(a) Swap count after routing, in each arm at both levels.** The number of `swap`
instructions in the circuit as it leaves the routing stage, before translation to
the basis, for all 4 arms × 2 levels × 5 seeds. The number of two-qubit
interactions at that point is recorded beside it.

**(b) The RZZ arm compiled from the `cz` arm's routed circuit, on heavy-hex.** The
routed, untranslated circuit from the heavy-hex `cz` arm is passed through the
translation and optimization stages of the RZZ arm's pass manager at the same level
and seed. Routing is then identical by construction and only the basis differs. The
reverse, the `cz` basis applied to the RZZ arm's routed circuit, is recorded too.

**(c) The same as (b) on the square lattice.** There the RZZ arm is below the `cz`
arm at level 3 on every seed, and the hypothesis does not predict a reversal.

Reported per seed, with medians beside them. Two-qubit depth is recorded and not
used.

## What would count against the hypothesis

1. **Level 1 swap counts from (a) that are not the ones implied above.** The
   accounting would be wrong at its simplest point.
2. **Level 3 swap counts from (a) that differ between the two bases by enough to
   cover the gap.** The reversal would then be a routing difference, not a merging
   one.
3. **In (b), an RZZ count at level 3 at or below the `cz` count from the same routed
   circuit.** With routing fixed, the basis would not be what costs the gates.
4. **In (b), an RZZ count that is not interactions plus 3 per swap.** The RZZ arm
   would be merging something after all.
5. **In (c), a `cz` saving on the square lattice that the same merge accounting does
   not reproduce,** or a square-lattice reversal once routing is fixed.

## How this is recorded

[`PREDICTIONS.md`](../PREDICTIONS.md) keeps exploratory plans apart from
pre-registrations, and this section was added before anything was compiled.

- This plan has no row in the table of predictions and is never scored *held*,
  *falsified* or *rule verdict*. The headline there stays 29 predictions: 13 held,
  10 falsified, 6 rule verdicts.
- It has one row in a second table, "Exploratory plans (no prediction registered)".
  The outcome column of that row says which of the five numbered outcomes above
  occurred, or "none of the five".
- Where the repository counts its plans, the count reads fifteen pre-registrations
  and one exploratory plan. The fifteen does not rise.
- `tests/test_predictions_ledger.py` holds both points: every plan file appears in
  exactly one of the two tables, and a row in the exploratory table cannot carry a
  prediction verdict.

## What no outcome here can show

- **That the hypothesis was tested.** It was written to fit these counts, on this
  circuit, and is checked on the same circuit and seeds. Agreement shows the
  accounting is consistent, not that it would have been predicted.
- **Why the square lattice merges less,** if it does. The hypothesis says what a
  merge saves, not how many swaps end up beside an interaction on the same pair.
- **Anything about fidelity.** One `rzz` is still counted as one `cz`.
- **Anything beyond one circuit, 5 seeds, two connectivity snapshots and one
  transpiler version.** A different version may merge differently in either basis.
- **That any real-day circuit is near submittable.** Every arm stays above 4,000
  two-qubit gates.
