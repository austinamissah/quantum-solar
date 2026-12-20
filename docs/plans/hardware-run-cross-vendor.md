# Pre-registration: one circuit on five machines from five vendors (T3/cp3, reps=1)

**Status: DRAFT, not registered.** Nothing submitted or bought. Prices: Open Quantum Public
list, read 2026-12-20. Power figures: a draft simulation, not yet committed.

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
$399.45, plus step zero.** The script prices every task from a committed price table, refuses
any task that would pass a hard cap of **$500**, and spends only with `--yes-spend-money`.

**Step zero, about $10, before anything else.** On each platform, a known-answer circuit (X on
qubits 0 and 2 of six, 20 shots) fixes the bit order, confirms mitigation and debiasing are off,
and confirms the job returns the executed circuit, its gate counts and the vendor's job ID. A
machine that fails any of the three is dropped and named.

**Primary: normalized TVD at 1,000 shots**, mean over replicates with a 95% t interval, beside
the perfect-machine value at 1,000 shots, **0.22** (sd 0.024 a replicate). ε is the
uniform-noise fraction; ε = 0.20 reads about 0.30, roughly `ibm_kingston` in the fractional run.
**Secondaries, fixed now and gating nothing:** linear cross-entropy fidelity, Hellinger fidelity,
top-eight mass. Recorded per machine: cost, queue time, two-qubit gates after compilation.

**Verdicts, on the primary alone, with the sentence each one licenses:**
- Per machine, **AT FLOOR** (interval contains 0.22): "indistinguishable from a perfect machine
  at 1,000 shots". **ABOVE FLOOR**: "measurably worse than a perfect machine on this circuit".
- Across machines, **SEPARATED** if any pair's Welch interval at the 99.5% level (ten pairs)
  excludes zero: "on this circuit, on these days, X degraded less than Y", for those pairs only.
  **NOT SEPARATED** otherwise: "no detectable difference between machines". Pairs at ε 0.10 and
  0.20 separate 85% of the time at ten replicates each, 49% when one is IonQ's five.
- **INCOMPLETE**, no verdict, for a machine that returns fewer replicates than planned.

**What this cannot show.** One circuit, six qubits, one day per machine, five repeats on the
most expensive. It ranks no vendor or technology in general. Gate counts differ by design, and
day-to-day drift, as large as the RZZ effect in the fractional run, is not sampled.
