# Pre-registration: one circuit on five machines from five vendors (T3/cp3, reps=1)

**Status: REGISTERED 2026-12-20. Step zero through Open Quantum resumed 2026-12-21 and Rigetti has passed (see the dated
notes); the `ibm_kingston`, Tuna-9 and IQM Emerald main arms ran 2026-12-21 and Rigetti's 2026-12-22, no other.** Prices: Open Quantum Public list, 2026-12-20. **Circuit:**
`T3/cp3`, seed 0, α = 0.021, reps=1, registered angles, six qubits. The IBM arm re-sends the saved reps=1
`cz` + `rzz` circuit of the fractional run.

| order | machine | through | replicates × shots | price | above floor at ε 0.10 / 0.15 | separates from IBM (ε 0.20) at ε 0.10, four comparisons |
|---:|---|---|---:|---:|---|---:|
| 1 | `ibm_kingston` | IBM Open Plan | 10 × 998 | $0 | 86% / over 99% | |
| 1 | IQM Emerald | Open Quantum | 10 × 998 | $11.38 | 86% / over 99% | 92% |
| 1 | Rigetti Cepheus-1-108Q | Open Quantum | 10 × 998 | $4.34 | 86% / over 99% | 92% |
| 2 | AQT IBEX Q1 | Open Quantum | 10 × 998 | $142.52 | 86% / over 99% | 92% |
| 3 | IonQ Forte-1 | Open Quantum | 5 × 998 | $241.32 | 42% / 88% | 67% |

**What is sent:** one OpenQASM file, identical for the four Open Quantum machines, with default options;
its SHA-256 goes in the amendment below. **IonQ:** debiasing starts at 500 shots and cannot be switched
off here, so each IonQ replicate is two tasks of 499 shots, pooled. Forte Enterprise, same price, replaces
Forte-1 only if Forte-1 is not accepting jobs when the IonQ stage starts; every replicate then uses that
one machine, and the record says which. **Money:** with the second day, **$415.28, plus step zero.**
Billing is in credits (25 free ones held), so step zero measures what a task deducts. Free credits first;
AQT and IonQ credits are bought only after each passes step zero. Per task, `scripts/cross_vendor_run.py`
reads balance and quote, refuses one the balance cannot cover or that passes a hard cap of **$500**, keeps
to ten active jobs (the Public limit), and spends only with `--yes-spend-money`.

**Step zero, on every platform first, $5.83 at list.** A known-answer circuit (X on qubits 0 and 2 of six;
20 shots, 100 on IonQ, its minimum) fixes the bit order and records what a task deducts and all the job
returns; a machine with no evidence of which device ran is flagged for a decision. **Known now:** a job
returns results, maybe a calibration file, and a signed proof; no executed circuit, no vendor job ID. Its
only options are `shots` and `disable_qubit_rewiring`, so mitigation is whatever the platform applies and
cannot be confirmed. Results are labeled "run through Open Quantum Public Compute".

**Primary: normalized TVD at 998 shots**, beside the perfect-machine value, **0.2206** (sd 0.0240 a
replicate); ε is the uniform-noise fraction. **Secondaries, gating nothing:** linear cross-entropy and
Hellinger fidelity, top-eight mass; cost and queue time are recorded. **Verdicts, on the primary alone,
with the sentence each licenses.** Per machine, 95% t interval: **AT FLOOR** (contains 0.2206),
"indistinguishable from a perfect machine at 998 shots", or **ABOVE FLOOR**, "measurably worse than a
perfect machine". Each machine against `ibm_kingston`, Welch interval at the 98.75% level: **BETTER** or
**WORSE THAN IBM** if it excludes zero, "on this circuit, on these days, X degraded less (more) than
`ibm_kingston`"; else **NO DETECTABLE DIFFERENCE**. Too few replicates: **INCOMPLETE**.

**Predictions, direction only, a dated amendment after step zero, before any main run:** one per machine
against IBM. The estimate is the fractional plan's reported-error figure with readout, ε̂ = 1 − (1 − e₂)^g
(1 − e_r)^6; no prediction where it is within 0.05 of IBM's, in that unit. g is ours, not the vendor's: a
local compile to each published native gate and connectivity (20 seeds, level 3, median). e₂ and e_r: step
zero's calibration file, else the vendor's published figure, with source and date. **Day yardstick,
deciding no verdict:** IBM, IQM and Rigetti run again another day, the shift reported beside the vendor
gaps. **Cannot show:** one circuit, one or two days per machine, five repeats on IonQ. It ranks no vendor
in general. **Credit:** Kuhn, R., Armbruster, O., & Wold, B. (2026). Open Quantum: An open infrastructure
layer for quantum computing [Preprint]. Zenodo. https://doi.org/10.5281/zenodo.22103261

**Note, 2026-12-20, step zero: three deviations.** (1) A script fault sent IonQ's step-zero task to
Forte-1 while it was in maintenance: availability was read from a record that does not carry it. The
job was canceled and refunded, the check now reads the backend list and refuses when it is silent, and
the task went to Forte Enterprise, as the rule above gives. (2) The platform rejects a circuit with idle
qubits, so the known-answer circuit carries an identity gate on the four idle ones. (3) The queue is named
"Standard Queue"; the script accepts only that or "Standard", at a price increase of zero.
Six tasks then failed with "Edge component failed" on three machines, including Open Quantum's own Bell
example sent as a control; step zero is paused pending their reply.
Added 2026-12-21, IQM's main arm: replicates 2 to 10 were sent together on replicate 1's cost alone. The
day cost 83.25 credits against 30, 67.50 of them for replicate 10's 90 seconds, and the balance is -53.25.
Whether that charge is correct is a question now with IQM.
Added 2026-12-21, Open Quantum's reply: "Edge component failed" was an outage at one of their providers, now
fixed, so the same jobs are resent; a completed job records its device's short code; no mitigation by default.
Added 2026-12-21, before any step-zero result: step zero through Open Quantum now sends the chain circuit of
the first amendment's (7), expecting 000111, with no idle qubit or identity gate; earlier tasks sent the first.
Added 2026-12-21, Rigetti's step zero (job 2e0c1f51): 111000 on 16 of 20 shots, 111010 on 3, 011000 on 1, none
000111. Open Quantum writes qubit 0 first, the reverse of what step zero assumed; read so, 16 of 20 are right.
Correction, 2026-12-21: that order is shown for Rigetti alone; no other machine there has a step-zero answer.

**Amendment, 2026-12-20, before any main-arm data.** (1) **Main run, free and direct:** `ibm_kingston`,
IQM Emerald through IQM Resonance (replacing its Open Quantum route) and Quantum Inspire Tuna-9, ten
replicates of 998 shots each. (2) **The Open Quantum arms** stay registered and paused; each runs only if
a control job succeeds there by 2027-01-15; otherwise not run. (3) **The rounded circuit.** Quantum
Inspire's server rounds x, y and z rotation angles to the nearest 5°. All 27 rotation angles of the
registered circuit are off that grid, so no decomposition avoids it. The rounded circuit is the registered
one with those angles rounded: its ideal lies 0.0605 in normalized TVD from the registered ideal and its
floor is 0.2227. Each machine is scored against the ideal of the circuit it was asked to run. (4) **Like
for like:** `ibm_kingston` also runs the rounded circuit, ten replicates, in one job with its registered
arm, the circuits alternating. Tuna-9 is compared with that arm, IQM with IBM's registered-circuit arm,
and IBM's two scores are reported side by side as what the rounding itself changes. Five comparisons, so
the level is 99%: ε 0.10 separates from IBM's 0.20 in 90% of runs at ten replicates, 63% at five. (5)
**Circuits sent**, each pinned by SHA-256 in the amendment after step zero. IBM registered: the saved
circuit, 35 two-qubit gates (23 `rzz`, 12 `cz`). IBM rounded: compiled 2026-12-20 on the same qubits with
the same settings, 35 (26 `rzz`, 9 `cz`), SHA-256
`560827214bf4b9d086217f77ad560245588c054995d3d9954a616ba86b554193`. Tuna-9: Q0, Q1, Q2, Q4, Q6, Q8, not Q3
or Q7; 43 `cz` (fewest of 20 seeds; median 45), translated gate by gate so every rotation stays a multiple
of 5°; the platform does no routing, so 43 is what runs. IQM: 20 seeds at level 3 against the calibration
read at step zero; the candidate sent is the one with the lowest estimate by the registered formula, taken
over each used coupler's and qubit's own figures (ties: fewest `cz`), and that estimate is IQM's in the
prediction. Its client sends a circuit as given, with no routing. (6) Tuna-9 is INCOMPLETE without ten
replicates by 2027-01-15. IQM credits are undefined: step zero measures what a small job deducts; IQM runs
as many replicates, up to ten, as free credits cover; under five is INCOMPLETE. (7) **Step zero on both:**
the chain circuit (expecting 000111), smallest allowed shots; bit order, what returns, the vendor's job
ID. (8) **Mitigation:** IBM none; IQM set explicitly to heralding none, dynamical decoupling off, no
active reset; Quantum Inspire has no option. (9) **Prediction**, in that amendment: IQM against IBM; none
for Tuna-9. **Day yardstick:** `ibm_kingston` and IQM run a second day, credits permitting.

**Amendment, 2026-12-20, after Tuna-9's step zero, before main-arm data.** Circuits by SHA-256, IBM rounded
as above. IBM registered (saved file, circuit 51): `90e77ef86f1b855378b42fc056cbceeda96b5bf0a218d424f5cea7e91de8444b`.
Tuna-9 (cQASM, 43 `cz`): `a683be02932576cb88089763567f64bfc93be72d455a4010334ed7a7b26d6d6b`. IQM (operation
list, seed 41, 42 `cz`): `188f2764e40e2e460f1dbe3d74ddad8d140faaa5cf907d7b71d2ba51d2467b07`, on QB43, QB48,
QB49 and QB52–54 under calibration set `c888a132`. **IQM's candidates are 200 seeds, not 20,** by the same
rule: IBM's compile searches its whole device for good qubits, and 20 seeds left IQM a qubit at 9.3%
readout error. If that set has changed when IQM's main arm is sent, the selection is repeated by the same
rule and recorded in a dated note first, and the prediction stands. **Prediction, direction only: IQM
Emerald WORSE THAN IBM.** Registered formula over each used coupler and qubit: IQM 0.152, from
interleaved-benchmarking `cz` error and assignment readout error; `ibm_kingston` 0.110 for its saved
circuit, from reported `rzz`, `cz` and readout errors (calibration of 2026-12-20 23:05 -05:00); the
figures are in `docs/results/cross_vendor_pinned.json`. None for Tuna-9. **Step zero:** Tuna-9 gave 000111
on 20 of 20 shots (job 1889719). IQM's is pending; its main arm stays locked until that job reads back
with the right bit order and the credit cost is known. **Tuna-9 main arm:** ten replicates of 998 shots,
in two batches of five.

**Correction, 2026-12-21, before any main-arm data: IQM Emerald gets no direction prediction.** The
registered rule is no prediction where the estimate is within 0.05 of IBM's, and IQM's 0.152 is 0.042 from
IBM's 0.110. "WORSE THAN IBM" in the amendment above was stated against that rule and is withdrawn; the
estimates, the selection and the pinned circuits stand.

**Post hoc note, 2026-12-21: Tuna-9 scored worse than uniform noise, and the cause is not established.**
Its normalized TVD, 1.30, is above the 1.0 of uniform noise, stably across ten replicates (1.22 to 1.38);
the registered verdict is unchanged. Checks on the pooled counts, none registered
(`scripts/cross_vendor_tuna9_posthoc.py`): (a) the cQASM sent, simulated with standard gate definitions,
is the rounded circuit (TVD 1e-7); (b) no bit order (best 0.91 against 1.29 as sent), rotation sign (0.97)
or angle scale (0.84) explains the counts, which uniform noise describes at 0.63; (c) a model with one
stray `Rz` phase per coupler and qubit after each `CZ`, 12 phases, fits at 0.40, but 12 phases at the same
places grouped at random fit as well (0.41), and 12 at single random places fit at 0.55. Exploratory
known-answer circuits then found no stray phase after any `CZ` (at most 6.5% wrong on 12 tests) and a
reversed rotation sign in two `Rz` tests (0.81 and 0.96 where 0.25 and 0.00 were expected); a reversed
sign alone is check (b)'s 0.97.

**Note, 2026-12-21, before IQM's main arm: the calibration set changed, and the selection was repeated.**
Emerald's set is now `05f355b0`, not `c888a132`. The same rule over 200 seeds gives seed 135, 42 `cz`
on the same six qubits, operation list `eb4b11c68b44cd1e076b33e58b08d34c2f03ea3577887eac942f90c4e8733d0d`,
estimate 0.183 (was 0.152; IBM's 0.110 was not re-read). As the second amendment fixed, the prediction
does not change: IQM has none. Its step zero, on the first 20-seed selection's qubits, gave 000111 on 17
of 20 shots with the bit order as expected. Billing, read from the IQM dashboard: that job ran 1 second
and cost 0.75 credits, so cost is counted at 0.75 credits per started second, the rounding unknown.
Replicate 1 is sent alone; the rest follow only if ten are projected under 20 credits, else as many as
fit, and fewer than five is INCOMPLETE.

**Post hoc note, 2026-12-21: the order of IQM's bits within each half.** Step zero's 000111 cannot show it.
Of the 36 orders, reading bits 1, 2, 0 of each half as 0, 1, 2 fits the ideal best in five replicates,
2, 1, 0 in four and 0, 2, 1 in one; the recorded order is best in none. The operation list sent, simulated,
gives the registered ideal only in the recorded order (next best: TVD 0.003, bits 0 and 1 swapped). Under
the order best on average (1, 2, 0) IQM scores 0.522 [0.499, 0.546], not 0.563: still ABOVE FLOOR and, at
+0.205 [+0.168, +0.242], WORSE THAN IBM. That order was picked on these counts, which favors IQM; no
verdict changes (`scripts/cross_vendor_iqm_posthoc.py`).

**Amendment, 2026-12-22, before any Open Quantum main-arm data: Rigetti's arm opens.** Its control job and
step zero passed on 2026-12-21 (the dated notes above), the condition the first amendment set. **Circuit
sent:** the one OpenQASM file, 30 `cx`, saved as `docs/results/cross_vendor_circuit.qasm`, SHA-256
`bd98645738488dacd96098a2da6fd1b0e8a5b81a6d7fa2f6e392b37ec8d86da6`; the script sends those bytes or nothing.
**Counts** are read with each key reversed, as step zero showed. **Estimate,** by the registered formula: g =
43, the local compile's median; e₂ = 0.0142 and e_r = 0.041, the medians of the 193 couplers'
interleaved-benchmarking `cz` error and of the 107 qubits' readout error in step zero's calibration file
(captured 2026-12-21 21:32 UTC). They are device medians because the platform chooses the qubits. ε̂ = 0.579
against `ibm_kingston`'s 0.110; the figures are in `docs/results/cross_vendor_pinned.json`. **Prediction,
direction only: Rigetti Cepheus-1-108Q WORSE THAN IBM.** It is compared with IBM's registered arm of
2026-12-21 at the 99% level, so the days differ. Ten tasks of 998 shots are sent one at a time, each after the
balance, the quote and the machine's availability are read. AQT, IonQ and Open Quantum's IQM route stay
closed.

**Post hoc note, 2026-12-23: what the two scores above 1.0 are consistent with. Nothing registered, nothing
sent** (`scripts/cross_vendor_causes_posthoc.py`; pooled counts; deviance, about 63 from sampling alone).
**Rigetti:** independent bits at the measured shares of 1s fit at deviance 429 against 10,914 for
uniform noise, and would score 1.18. The registered circuit with 7.2% depolarizing per `cx` and a 1 ending
as a 0 with probability 0.00 to 0.67 by qubit fits at 293 and predicts 1.10 against 1.12 measured.
The lean toward 0 carries the score past 1.0 and little of the circuit is left. The known-answer test lost
1 of 60 ones, on qubits that may differ, which points away from readout alone; median T1 in the calibration
file is 28 µs. **Tuna-9:** a perfect machine running the cQASM with every `Rz` reversed would score 1.70.
With depolarizing per `CZ` and per-bit read errors the reversed circuit fits at 1,074 and predicts 1.29
against 1.30 measured; the circuit as intended fits at 2,682, the same as no circuit. Among 1,440 bit orders and
signs, reversed in the registered order ranks 6th, so the fit is not unique, and 1,074 is far from 63.
**To do, not registered:** resend with every `Rz` negated. If the sign is the cause the fit puts the score
at 0.84 (0.71 to 0.91 at 5% to 10% error per `CZ`); a score still above 1.0 would rule it out. Which part of
the route reverses the sign is not established.
