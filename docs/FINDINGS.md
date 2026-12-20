# What is actually new here, and what is not

This repository contains three results about getting QAOA to work on a *constrained*
problem. **One of them appears to be new. Two are rediscoveries of published work**,
kept because the measurements are worth having, not because the ideas are mine.

The prior-art searches were run with an AI assistant; every source named below was
then checked by me. Disclosure in the README.

This file exists so that a reader who knows the literature can see, quickly, which is
which — and so that nobody cites the wrong one. A prior-art scan was run on
2026-08-24 (about a dozen searches plus a domain survey); its limits are recorded at
the bottom.

Every number below is measured in this repository and checked by a test. The
write-up each one lives in is linked, and `tests/test_*_tables.py` pins it to the
artifact it came from.

---

## The three legs

A constrained problem handed to QAOA needs three separate things to be right. Each
failure is **invisible in the metric one would naturally watch**, which is the reason
all three are worth writing down together.

| | what must be right | what goes wrong if it is not | new? |
|---|---|---|---|
| 1 | **the encoding is sound** | mass piles onto states that are not schedules, and the metric reports success | **apparently yes** |
| 2 | **the penalty weight** | the landscape stops being reproducible | no — known |
| 3 | **the tuning selection rule** | the run that would have worked is not the one kept | no — known |

---

## Leg 1 — encoding soundness. **This is the contribution.**

`Checkpoint` pins the battery's state of charge every `k` slots instead of carrying a
slack register at every interior hour. Pinning bounds the between-checkpoint
excursion by `E(k) = max_j min(c·j, d·(k−j))` grid levels, where a charge moves `c`
levels and a discharge `d`; that is `⌊k/2⌋` at equal rates. So **every zero-penalty
assignment is genuinely feasible** whenever `E(k) ≤ min(k₀, n_max − k₀)` — the
condition `max_sound_spacing()` computes. This is a *proved* property of the
encoding, not a bias. Until 2026-12-19 the guard assumed equal rates and accepted
unsound spacings at unequal ones; a review run with an AI assistant found it.

**What is not new here.** Removing slack variables is a crowded field — unbalanced
penalization, exponential and Heaviside custom penalties, Lagrangian and
augmented-Lagrangian duals, and in this application domain the
Powell–Hestenes–Rockafellar formulation of Hong, Xu and Teng for stochastic unit
commitment (arXiv:2502.15917). **Slack-free encoding is not new here, and neither is
the qubit reduction.** The nearest prior art is Halffmann, Holzer, Plociennik and
Trebing, *A Quantum Computing Approach for the Unit Commitment Problem*
(arXiv:2212.06480, OR Proceedings 2022), which builds a UC QUBO specifically to avoid
slack variables and, largely, squared sums, from the same motivation given here: each
slack variable costs qubits, and squared penalty terms create the all-to-all
connectivity NISQ hardware cannot embed. They report **20 variables and 38
interactions against 50 and 106** for the generic construction. On qubit count and
connectivity they got there first.

**So the qubit count is not the headline.** 117 qubits → 52 on the real instance is
real, and it is the *contested* half: Halffmann et al. and several other published
methods also remove slack. The uncontested half is narrower than "removes slack".

**What is left, stated narrowly.** For a **running-sum** constraint — a state of
charge coupled across the whole horizon — the zero-penalty set is contained in the
feasible set, proved under a sufficient spacing condition that the constructor
enforces rather than assumes.

**How that differs from Halffmann et al.** The two guarantees are of different kinds,
and the difference is where they live rather than how strong they are:

- **Theirs is about the minimization.** Infeasible assignments must not win, secured
  by a condition on penalty magnitude, `B > D · maxᵢ mindownᵢ`, stated in prose
  alongside the formulation. It is needed because their last penalty term, in their
  words, "provides a bonus for an infeasible solution" when a start variable is left
  unset, so the start penalty has to outweigh that bonus.
- **Ours is about the zero set.** Zero penalty implies feasible, proved, and
  `max_sound_spacing()` refuses to construct the encoding outside the condition
  instead of leaving it to whoever picks the weights.

The constraint classes differ too. Theirs are windowed minimum up and down times,
local to a `minup`/`mindown` window; ours is a state variable accumulated across the
whole horizon, which is what makes the excursion bound the thing needing proof. They
also keep the squared demand penalty, the one term they did not remove.

A 2026 survey of quantum computing for unit commitment — the application area with
exactly this constraint structure — records no encoding carrying a proved
containment of this kind.

**A later paper proves the stronger statement, for a different object.** Mochida and
Yasuda, *Compact Slack-Free Penalty Functions for Inequality Constraints in
Higher-Order Unconstrained Binary Optimization* (arXiv:2611.25102, 18 November 2026),
construct a penalty for `X ≤ U`, `L ≤ X` and `L ≤ X ≤ U` on a binary-encoded integer
`X` directly from the bits of the threshold, with no slack variables, and prove by
induction that it vanishes **if and only if** the constraint holds. In their words
the result is a penalty "whose zero-energy set coincides exactly with the feasible
set". It postdates the first release here by nearly three months, so it is not prior art,
but it is the nearest published statement of the same kind and it changes what can
be said about this one:

- **A proved zero-set guarantee for a slack-free inequality penalty is not unique to
  this repository.** Theirs is also the stronger of the two: an equality of sets.
  The guarantee here is a containment. Pinning the state of charge also removes
  feasible schedules, the ones that hold charge across a checkpoint, and that loss
  is what [`results/slack-free-encoding.md`](results/slack-free-encoding.md) prices.
- **Their variable is a register; this one is a running sum.** Their `X` is an
  integer written out in binary digits, each bit a variable of the problem. A state
  of charge is not stored anywhere: it is `S_0` plus a sum of charge and discharge
  decisions up to slot `t`, one such sum per slot, all sharing the same bits. Using
  their penalty on it would need one of two things first: the sum copied into a
  binary register, which is an auxiliary register again, or a substitution that
  writes each binary digit of the sum as a polynomial in the decision bits, which
  needs no extra variables and raises the degree well past two. That reading is
  mine; the paper does not discuss cumulative or multi-period constraints.
- **Theirs is higher-order; this one is quadratic.** Their penalties have up to `k`
  product terms of degree up to `k` for a `k`-bit integer, and the paper records
  that the slack-free property "may not be fully preserved after quadratization".
  Unbanded, `Checkpoint` is an equality penalty of degree two on the decision bits,
  the form QAOA's cost layer takes directly.
- **Theirs is a construction; nothing in it is run.** The paper verifies its zero
  sets exhaustively at `k = 6` and reports no solver or hardware comparison, which
  it lists among its limitations.

So the surviving claim is narrower by one more step: not "a slack-free inequality
penalty with a proved zero set", which now exists in general form for threshold
constraints, but a **quadratic** one for a **running-sum** constraint, by
containment, enforced at construction.

**What it costs when the guarantee is absent, measured.** At a penalty weight below
the soundness threshold, the QUBO's own minimum-energy assignment is infeasible — and
the standard metric cannot tell:

> At α = 0.006, **32 of 40 tunings "clear" the concentration bar**, with the best
> putting 0.0959 mass on the QUBO's minimizer — against a bar of 0.078125. Every one
> of those is mass on a state that is not a schedule.
> — [`results/basin-structure-reps2.md`](results/basin-structure-reps2.md)

Read the clearing column without the exactness column and weak penalties look like
the best setting on the page. That is the failure mode a soundness guarantee
removes.

**Where the evidence is.** Three tests, covering three different strengths of the
claim, all in `tests/test_qubo_search.py`:

| test | what it establishes |
|---|---|
| `test_every_zero_penalty_assignment_is_feasible` | **the published sentence, exhaustively** — enumerating the whole register on three instances (T = 3 and 4, banded and unbanded, every sound spacing), *every* zero-penalty assignment is feasible |
| `test_checkpoint_is_sound_at_scale` | the **minimum-energy** assignment is feasible at T ∈ {6, 12, 24}, past brute-force range, for every sound spacing |
| `test_the_soundness_guard_refuses_an_unsound_spacing` | past `max_sound_spacing` the encoding **refuses to build** rather than silently biasing |

The exhaustive test isolates the penalty by differencing against a zero-weight QUBO
on the same encoding, so it exercises `build_qubo`'s penalty terms directly rather
than any reimplementation. It is non-vacuous: the instances carry 7, 7 and 19
zero-penalty assignments respectively, and none is infeasible.

Also: the condition and its derivation in `src/quantum_solar/encodings.py`
(`max_sound_spacing`); qubit accounting and the annual cost of over-checkpointing in
[`results/slack-free-encoding.md`](results/slack-free-encoding.md); the trap
quantified in [`results/basin-structure-reps2.md`](results/basin-structure-reps2.md).

**What is *not* established: that the bound is tight.** Nothing here shows that a
spacing one past `max_sound_spacing` would actually admit an infeasible zero-penalty
assignment — the guard refuses to construct it, so the question cannot be probed
without disabling the guard. The claim is that the condition is **sufficient** and
enforced, not that it is necessary.

**The competing approach a reader will raise.** Feasibility-preserving mixers (the
quantum alternating operator ansatz, XY mixers) guarantee feasibility *by
construction* by never leaving the feasible subspace. That is an alternative and it
is not addressed here. The relevant differences: XY mixers conserve excitation
number, which fits fixed-cardinality constraints rather than an interval constraint
holding at every step; they need explicit structural knowledge of the feasible set and
a non-trivial feasible initial state; and all-to-all topologies carry a barren-plateau
risk. **None of that is measured here** — it is why the alternative exists, not a
finding against it.

---

## Leg 2 — the penalty weight. **Known idea; the reproducibility cost is the part worth reading.**

`α* = (objective span across feasible solutions) / (penalty scale)` = **0.0209** on
the worked instance. The default rule of thumb is ~10× the objective scale, which on
these instances is a **48× overshoot**.

**This is a rediscovery.** Setting a QUBO penalty from the objective's range, and
seeking the smallest sufficient penalty, are both established practice — the standard
tutorial guidance is 10–100× the maximum coefficient, and published work already
evaluates penalty weights *as fractions of the objective range* and finds small values
beat conservative bounds. **My `default_weights` implements the standard heuristic,
so "48× overshoot" is a critique of common practice rather than of a local mistake.**

**What does not appear in the sources scanned** is the consequence measured here:
overshoot costs **reproducibility**, not just solution quality or convergence speed.

> At reps=1 the basin count is **1** at α\* and at every α below it, rising to **19**
> at the default weight. The usable window is `0.010 ≤ α ≤ 0.021` and **α\* sits at
> its upper edge** — 1.4× above it the count already doubles.
> — [`results/basin-structure.md`](results/basin-structure.md)

That study was **pre-registered and its prediction was falsified** — it predicted a
U-shape with a strict minimum at α\*; there is no lower branch. The mechanism was
real but invisible to the metric: below α\* the search converges just as reproducibly,
to a single *wrong* basin.

At reps=2 the single-basin regime does not survive at all — **15 basins at α\***, and
11 is the smallest count anywhere on the ladder
([`results/basin-structure-reps2.md`](results/basin-structure-reps2.md)).

---

## Leg 3 — the tuning selection rule. **Known metric; the head-to-head is the part worth reading.**

Multi-start tuning produces many candidate parameter sets. The standard choice is the
one with the lowest `⟨H⟩` — which is what `QAOASolver` applies. **Selecting on total
feasible mass instead picks a better circuit.**

**This is close to published work.** The quantity has a name — *in-constraint
probability*, the proportion of feasible samples — and the same failure modes are
already documented in the literature: a penalty too large gives "a nearly uniform
mixture of feasible states", too small gives low in-constraint probability. Published
work uses it as a lower-bound constraint *inside* the optimizer. **Using it as a
post-hoc selector among restarts, benchmarked head-to-head against `⟨H⟩`, is the only
part I did not find** — and it is a small step from what is published.

What is measured here:

> At reps=2 on the pre-designated primary instance, a point above the bar **exists**
> — one tuning of 40 reaches 0.07952 against 0.078125. **`⟨H⟩` ranks that tuning
> 12th of 40**, and the rule returns one at 0.07546, **3.4% short**, which is the
> entire remaining gap. `⟨H⟩` and mass correlate at **−0.918**: it is not a broken
> proxy, it works through the bulk and decouples exactly where the decision is made.
> — [`results/basin-structure-reps2.md`](results/basin-structure-reps2.md)

Selecting on feasible mass picks the **argmax** tuning in **9 of 9** sound
reproducible cells ([`results/selection-rule.md`](results/selection-rule.md)), in
**12 of 12** on three fresh instances
([`results/selection-rule-replication.md`](results/selection-rule-replication.md)),
and in **4 of 4** sizes from 8 to 14 qubits
([`results/selection-rule-scaling.md`](results/selection-rule-scaling.md)) — where the
alternative of selecting on *measured optimal mass* stops working, because at 14
qubits the optimum is recoverable from a 4,096-shot sample in only 7 of 20 tunings.

**The limits**, all recorded in those write-ups and pinned by tests: the
discriminating comparison rests on **two hard instances out of six seeds**; the
margin over `⟨H⟩` is a median 5.0% and only matters at the bar; and the largest size
tested is still enumerable, so it probes the regime by *shot budget*, not by
intractability.

---

## Scope, and what this is not

- **One problem family** — residential battery scheduling under a two-tier tariff —
  at T = 3 to 7, 6 to 14 qubits, `checkpoint(3)`, reps ∈ {1, 2}.
- **Not a claim of quantum advantage.** `dp_solve` returns the exact optimum for
  every instance here in microseconds. These are claims about *how to run the
  algorithm*, not about beating a classical solver.
- **No hardware claim for legs 2 and 3.** Three runs on `ibm_fez` (146 QPU-seconds)
  support the device-degradation result in
  [`results/slack-free-encoding.md`](results/slack-free-encoding.md). A reps=2
  `cp3` circuit has since flown, on 2026-08-25
  ([`results/hardware-run-depth.md`](results/hardware-run-depth.md)), but it
  measured **depth**, not the penalty weight or the selection rule; legs 2 and 3
  remain simulator findings.

## How the claims are supported

Every study here was **pre-registered before it ran** (`docs/plans/` then
`docs/results/`), and the sweep scripts refuse to run against an uncommitted plan, so the
ordering is checkable in `git log` rather than asserted. **Five write-ups report a
registered prediction falsified in their verdict line**;
[`PREDICTIONS.md`](PREDICTIONS.md) scores all **30** registered predictions, **10** of
them falsified. Every number in every write-up is pinned by a test to the artifact that
produced it, and the limiting sentences — the caveats — are pinned too, because a document
that keeps its findings and loses its qualifications has every number right and the
conclusion wrong. See [`ARCHITECTURE.md`](ARCHITECTURE.md) §Conventions.

## Limits of the prior-art scan

Roughly a dozen searches on 2026-08-24 across encoding, penalty, mixer and application
vocabularies, plus a 2026 domain survey. **No citation-graph traversal was done.** The
leg-1 novelty claim rests on not finding something, which is weaker evidence than finding
it; the encoding literature is large and moves quickly. A slack-free encoding with a
proved feasibility guarantee for a sequential running-sum constraint would bring that
claim down, and the issue tracker is the place to say so.

**Extended 2026-08-26, and the extension is the point.** Halffmann et al.
(arXiv:2212.06480) and Hong et al. (arXiv:2502.15917) are not results of that scan. They
came from the reference list of a survey (arXiv:2601.01777) read afterwards. The nearest
prior art to the leg-1 claim was one citation hop from a document already in hand, which
is precisely the gap "no citation-graph traversal was done" describes. The claim was
narrowed on finding it: slack removal and the qubit saving are no longer claimed as new,
and what remains is the containment property alone.

**Extended 2026-12-18.** Mochida and Yasuda (arXiv:2611.25102) came from a search for 2026
work on slack-free penalties, run with an AI assistant, and the paper was then read in
full. It was submitted on 18 November 2026, after every release of this repository to
date, and is positioned under Leg 1 above. Three other 2026 preprints on slack-free
inequality penalties, the third read with an AI assistant only, treat no running-sum
constraint and prove no zero-penalty feasibility:
- arXiv:2610.04908 (Lee, Goh and Lau): rewrites a slack-free penalty on a linear
  inequality as Pauli-Z strings through the Walsh-Hadamard transform, truncated for QAOA.
- arXiv:2606.25117 (Ferrari, Vandelli and Dragoni): keeps the penalty terms and trains
  each penalty weight's schedule as a QAOA parameter.
- arXiv:2607.26349 (Lee et al.): projects such a penalty onto a QUBO; feasibility not guaranteed.
