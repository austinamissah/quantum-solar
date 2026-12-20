# Pre-registration: one circuit on five machines from five vendors (T3/cp3, reps=1)

**Status: DRAFT, not registered.** Nothing submitted or bought. Prices: Open Quantum Public
list, 2026-12-20. **Circuit:** `T3/cp3`, seed 0, α = 0.021, reps=1, registered angles, six qubits,
no mitigation. The IBM arm re-sends the saved reps=1 `cz` + `rzz` circuit of the fractional run.

| order | machine | through | replicates × shots | price | above floor at ε 0.10 / 0.15 |
|---:|---|---|---:|---:|---|
| 1 | `ibm_kingston` | IBM Open Plan | 10 × 1,000 | $0 | 85% / over 99% |
| 1 | IQM Emerald | Open Quantum | 10 × 1,000 | $11.40 | 85% / over 99% |
| 1 | Rigetti Cepheus-1-108Q | Open Quantum | 10 × 1,000 | $4.35 | 85% / over 99% |
| 2 | AQT IBEX Q1 | Open Quantum | 10 × 1,000 | $142.80 | 85% / over 99% |
| 3 | IonQ Forte-1 | Open Quantum | 5 × 1,000 | $240.90 | 42% / 88% |

Price is $0.18 a task plus the per-shot rate; with the second day, **$415.20, plus step zero.**
Billing is in credits and the account holds 25 free ones, so these are list prices until step
zero measures what a task deducts. **Spending is staged:** free credits first; AQT and IonQ
credits are bought only after each passes step zero. Before every task the script reads the
balance and the quote, refuses one the balance cannot cover or that would pass a hard cap of
**$500**, keeps at most ten jobs active (the Public limit), and spends only with `--yes-spend-money`.

**Step zero, on every platform before any main run.** A known-answer circuit (X on qubits 0 and 2
of six, 20 shots) fixes the bit order, confirms mitigation is off, and records what a task deducts
and all the job returns. A machine with no evidence of which device ran is flagged for a decision.

**Primary: normalized TVD at 1,000 shots**, beside the perfect-machine value, **0.2204** (sd 0.0239
a replicate). **Secondaries, gating nothing:** linear cross-entropy and Hellinger fidelity,
top-eight mass. Recorded: cost, queue time, compiled 2Q gates. ε is the uniform-noise fraction.

**Verdicts, on the primary alone, with the sentence each one licenses:**
- Per machine, 95% t interval. **AT FLOOR** (contains 0.2204): "indistinguishable from a perfect
  machine at 1,000 shots". **ABOVE FLOOR**: "measurably worse than a perfect machine".
- Each machine against `ibm_kingston`, Welch interval at the 98.75% level (four comparisons).
  **BETTER** or **WORSE THAN IBM** if it excludes zero: "on this circuit, on these days, X
  degraded less (more) than `ibm_kingston`"; else **NO DETECTABLE DIFFERENCE**. A machine at ε
  0.10 against IBM at 0.20 separates 92% of the time at ten replicates and 66% at IonQ's five;
  ten IonQ replicates of 500 shots, same price, give 46%. Too few replicates: **INCOMPLETE**.

**Predictions, direction only, a dated amendment after step zero and before any main run:** one
per machine against `ibm_kingston`, from published two-qubit and readout errors over the compiled
gate count; none where that estimate is within 0.05 of IBM's. Main runs follow the table's order.
**Day yardstick, deciding no verdict:** `ibm_kingston`, IQM Emerald and Rigetti run again on
another day; the shift is reported beside the vendor gaps. **What this cannot show:** one circuit,
one or two days per machine, five repeats on the most expensive. It ranks no vendor in general.
**Credit:** Open Quantum Public Compute (Wold, Armbruster and Kuhn, 2026; openquantum.com/citation).
