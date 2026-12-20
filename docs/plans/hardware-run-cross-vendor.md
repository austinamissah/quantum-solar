# Pre-registration: one circuit on five machines from five vendors (T3/cp3, reps=1)

**Status: DRAFT, not registered.** Nothing has been submitted or bought. Prices are the Open
Quantum Public list read on 2026-12-20; the power figures are from a draft simulation.

**Circuit.** `T3/cp3`, seed 0, α = 0.021, reps=1, the angles in `hardware_params_depth.json`:
six qubits, one ideal distribution. Each vendor compiles it for its own gates; no mitigation.

| machine | through | replicates | shots each | price | power above floor at ε = 0.10 / 0.15 |
|---|---|---:|---:|---:|---|
| `ibm_kingston` | IBM Open Plan (Open Quantum does not offer it) | 10 | 1,000 | $0 | 82% / over 99% |
| IQM Emerald | Open Quantum | 10 | 1,000 | $11.40 | 82% / over 99% |
| Rigetti Cepheus-1-108Q | Open Quantum | 10 | 1,000 | $4.35 | 82% / over 99% |
| AQT IBEX Q1 | Open Quantum | 10 | 1,000 | $142.80 | 82% / over 99% |
| IonQ Forte-1 | Open Quantum | 5 | 1,000 | $240.90 | 40% / 86% |

Price is $0.18 a task plus the per-shot rate ($0.00096, $0.000255, $0.0141, $0.048). **Total
$399.45, plus step zero.** The script holds a hard cap of **$500**: it prices every task from a
committed price table before sending, refuses any task that would pass the cap, and spends only
with `--yes-spend-money`.

**Step zero, about $10, before anything else.** On each platform, a known-answer circuit (X on
qubits 0 and 2 of six, 20 shots) fixes the bit order, confirms mitigation and debiasing are off,
and confirms the job returns the executed circuit, its gate counts and the vendor's job ID. A
machine that fails any of the three is dropped and named; its money is not spent.

**Primary: normalized TVD at 1,000 shots**, mean over replicates with a 95% t interval, beside
the perfect-machine value at 1,000 shots, **0.22** (sd 0.024 a replicate). TVD cannot go below
that floor however good the machine. ε is the uniform-noise fraction; ε = 0.20 reads about 0.30,
which is roughly where `ibm_kingston` sat in the fractional run. **Secondaries, fixed now and
gating nothing:** linear cross-entropy fidelity, Hellinger fidelity, top-eight mass. Recorded per
machine: cost, queue time, two-qubit gates after compilation.

**Verdicts, on the primary alone, with the sentence each one licenses:**
- Per machine, **AT FLOOR** (interval contains 0.22): "indistinguishable from a perfect machine
  at 1,000 shots". **ABOVE FLOOR**: "measurably worse than a perfect machine on this circuit".
- Across machines, **SEPARATED** if any pair's Welch interval at the 99.5% level (ten pairs)
  excludes zero: "on this circuit, on these days, X degraded less than Y", for those pairs only.
  **NOT SEPARATED** otherwise: "no detectable difference between machines". Pairs at ε 0.10 and
  0.20 separate 85% of the time at ten replicates each, 49% when one is IonQ's five.
- **INCOMPLETE** for a machine that returns fewer replicates than planned: no verdict for it.

**What this cannot show.** One circuit, six qubits, one day per machine, and five repeats on the
most expensive one. It ranks nothing in general: not vendors, not technologies, not larger
circuits. Vendors compile differently, so gate counts differ by design. Day-to-day drift on one
machine was as large as the RZZ effect in the fractional run, and is not sampled here.
