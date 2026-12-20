# Pre-registration: one circuit on five machines from five vendors (T3/cp3, reps=1)

**Status: DRAFT, not registered.** Nothing submitted or bought. Prices: Open Quantum Public
list, read 2026-12-20. **Circuit:** `T3/cp3`, seed 0, α = 0.021, reps=1, the angles in
`hardware_params_depth.json`: six qubits, no mitigation anywhere. Each vendor compiles it for
its own gates; the IBM arm re-sends the saved reps=1 `cz` + `rzz` circuit of the fractional run.

| order | machine | through | replicates × shots | price | above floor at ε 0.10 / 0.15 |
|---:|---|---|---:|---:|---|
| 1 | `ibm_kingston` | IBM Open Plan | 10 × 1,000 | $0 | 85% / over 99% |
| 1 | IQM Emerald | Open Quantum | 10 × 1,000 | $11.40 | 85% / over 99% |
| 1 | Rigetti Cepheus-1-108Q | Open Quantum | 10 × 1,000 | $4.35 | 85% / over 99% |
| 2 | AQT IBEX Q1 | Open Quantum | 10 × 1,000 | $142.80 | 85% / over 99% |
| 3 | IonQ Forte-1 | Open Quantum | 5 × 1,000 | $240.90 | 42% / 88% |

Price: $0.18 a task plus per-shot ($0.00096, $0.000255, $0.0141, $0.048); with the second day,
**$415.20, plus step zero.** The script refuses any task past a hard cap of **$500**; `--yes-spend-money` spends.

**Step zero, about $10, on every platform before any main run.** A known-answer circuit (X on
qubits 0 and 2 of six, 20 shots) fixes the bit order, confirms mitigation is off, and confirms
the job returns the executed circuit, its gate counts and the vendor's job ID; a machine failing
any is dropped. Main runs follow the table's order: the three cheap machines, AQT, then IonQ.

**Primary: normalized TVD at 1,000 shots**, beside the perfect-machine value at 1,000 shots,
**0.2204** (sd 0.0239 a replicate); ε is the uniform-noise fraction. **Secondaries, gating nothing:**
linear cross-entropy and Hellinger fidelity, top-eight mass. Recorded: cost, queue time, compiled 2Q gates.

**Verdicts, on the primary alone, with the sentence each one licenses:**
- Per machine, from its 95% t interval. **AT FLOOR** (contains 0.2204): "indistinguishable from a
  perfect machine at 1,000 shots". **ABOVE FLOOR**: "measurably worse than a perfect machine".
- Each other machine against `ibm_kingston`, Welch interval at the 98.75% level (four
  comparisons). **BETTER** or **WORSE THAN IBM** if it excludes zero: "on this circuit, on these
  days, X degraded less (more) than `ibm_kingston`"; otherwise **NO DETECTABLE DIFFERENCE**. A
  machine at ε 0.10 against IBM at 0.20 separates 92% of the time at ten replicates and 66% at
  IonQ's five; ten IonQ replicates of 500 shots, same price, give 46%. A machine returning
  fewer replicates than planned is **INCOMPLETE**: no verdict.

**Predictions, direction only, added as a dated amendment after step zero and before any main
run.** One per machine against `ibm_kingston`, from the reported-error estimate: the vendor's
published two-qubit and readout errors over the gate count step zero returns. Where that
estimate is within 0.05 of IBM's, no prediction is registered for that machine.
**Day yardstick, deciding no verdict.** `ibm_kingston`, IQM Emerald and Rigetti run again on
another day; the day-to-day shift on each is reported beside the vendor gaps.
**What this cannot show.** One circuit, one or two days per machine, five repeats on the most
expensive. It ranks no vendor in general.
