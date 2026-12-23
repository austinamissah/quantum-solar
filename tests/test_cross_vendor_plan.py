"""The cross-vendor plan's figures against the seeded simulation it cites. No network."""
import re
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import cross_vendor_power as power  # noqa: E402

PLAN = ROOT / "docs" / "plans" / "hardware-run-cross-vendor.md"
FLAT = " ".join(PLAN.read_text().split())


def pct(x: float) -> str:
    return "over 99%" if x > 0.995 else f"{x:.0%}"


def test_the_floor_is_the_simulated_perfect_machine():
    mean, sd = power.floor()
    assert f"**{mean:.4f}** (sd {sd:.4f} a replicate)" in FLAT
    assert f"{mean:.2f}" == "0.22" and f"(contains {mean:.4f})" in FLAT


def test_the_table_rows_are_the_replicates_prices_and_power():
    rows = re.findall(r"\| (\d) \| `?([^|`]+)`? \| [^|]+\| (\d+) × 998 \| \$([\d.]+) \| ([^|]+) \|([^|]*)\|",
                      PLAN.read_text())
    assert [r[1] for r in rows] == list(power.REPLICATES)
    assert [int(r[0]) for r in rows] == [1, 1, 1, 2, 3]
    for _, machine, n, price, cell, against_ibm in rows:
        assert int(n) == power.REPLICATES[machine]
        assert float(price) == power.cost(machine)
        assert cell.strip() == (f"{pct(power.power_above_floor(0.10, int(n)))} / "
                                f"{pct(power.power_above_floor(0.15, int(n)))}")
        want = "" if machine == "ibm_kingston" else f"{power.power_pair(0.10, int(n), 0.20, 10):.0%}"
        assert against_ibm.strip() == want
    assert power.SHOTS == 998 and "normalized TVD at 998 shots" in FLAT
    assert "separates from IBM (ε 0.20) at ε 0.10, four comparisons" in PLAN.read_text()


def test_the_total_is_under_the_cap_with_the_second_day():
    assert f"with the second day, **${power.total_cost():.2f}, plus step zero.**" in FLAT
    assert power.total_cost() + 10 < power.CAP == 500 and "hard cap of **$500**" in FLAT
    assert "IBM, IQM and Rigetti run again another day" in FLAT
    assert "(25 free ones held)" in FLAT


def test_the_comparison_design_choices_hold_in_the_simulation():
    """Not quoted in the plan any more, but the reasons for two of its choices."""
    five = power.power_pair(0.10, 5, 0.20, 10)
    assert power.power_pair(0.10, 10, 0.20, 10, shots=499) < five          # 5 x 998 beats 10 x 499
    assert power.power_pair(0.10, 5, 0.20, 10, level=0.995) < five        # four comparisons beat ten
    assert power.cost("IonQ Forte-1") == round(5 * (2 * 0.18 + 998 * 0.048), 2) == 241.32
    assert power.PAIR_LEVEL == 0.9875 and "Welch interval at the 98.75% level" in FLAT
    assert power.power_pair(0.20, 10, 0.20, 10) < 0.0125 * 1.5   # false positives at the level


def test_the_simulation_is_seeded():
    assert power.power_pair(0.10, 5, 0.20, 10) == power.power_pair(0.10, 5, 0.20, 10)
    assert power.power_pair(0.10, 5, 0.20, 10) != power.power_pair(0.10, 5, 0.20, 10, seed=1)


def test_the_draft_is_short_and_says_what_it_is():
    import json
    import cross_vendor_run as run

    registered, _, notes = PLAN.read_text().partition("\n**Note, 2026-12-20, step zero")
    notes, _, amendment = notes.partition("\n**Amendment, 2026-12-20, before any main-arm data.**")
    assert len(registered.splitlines()) <= 50 and len(notes.splitlines()) <= 19
    amendment, _, second = amendment.partition("\n**Amendment, 2026-12-20, after Tuna-9's step zero")
    second, _, correction = second.partition("\n**Correction, ")
    correction, _, post_hoc = correction.partition("\n**Post hoc note, 2026-12-21")
    post_hoc, _, reselection = post_hoc.partition("\n**Note, 2026-12-21, before IQM's main arm")
    reselection, _, order = reselection.partition("\n**Post hoc note, 2026-12-21: the order of IQM's bits")
    order, _, rigetti = order.partition("\n**Amendment, 2026-12-22, before any Open Quantum main-arm data")
    rigetti, _, causes = rigetti.partition("\n**Post hoc note, 2026-12-23")
    assert 0 < len(order.splitlines()) <= 7 and 0 < len(rigetti.splitlines()) <= 13
    assert 0 < len(causes.splitlines()) <= 15
    assert 0 < len(post_hoc.splitlines()) <= 11 and 0 < len(reselection.splitlines()) <= 9
    assert 0 < len(amendment.splitlines()) <= 27 and 0 < len(second.splitlines()) <= 15
    assert 0 < len(correction.splitlines()) <= 4
    for deviation in ("sent IonQ's step-zero task to Forte-1 while it was in maintenance",
                      "canceled and refunded", "identity gate on the four idle ones",
                      'only that or "Standard", at a price increase of zero',
                      'Six tasks then failed with "Edge component failed" on three machines',
                      "step zero is paused pending their reply",
                      "was an outage at one of their providers", "no mitigation by default",
                      "step zero through Open Quantum now sends the chain circuit",
                      "Open Quantum writes qubit 0 first", "that order is shown for Rigetti alone"):
        assert deviation in FLAT, deviation
    assert ("**Status: REGISTERED 2026-12-20. Step zero through Open Quantum resumed 2026-12-21 and Rigetti has "
            "passed (see the dated notes); the `ibm_kingston`, Tuna-9 and IQM Emerald main arms ran 2026-12-21 and Rigetti's 2026-12-22, no other.**") in FLAT
    for sentence in (
        "It ranks no vendor in general.", "deciding no verdict",
        "no prediction where it is within 0.05 of IBM's, in that unit",
        "ε̂ = 1 − (1 − e₂)^g (1 − e_r)^6",
        "one OpenQASM file, identical for the four Open Quantum machines, with default options",
        "its SHA-256 goes in the amendment",
        "each IonQ replicate is two tasks of 499 shots, pooled",
        "every replicate then uses that one machine, and the record says which",
        "re-sends the saved reps=1 `cz` + `rzz` circuit", "registered angles",
        "AQT and IonQ credits are bought only after each passes step zero",
        "refuses one the balance cannot cover", "keeps to ten active jobs (the Public limit)",
        "no evidence of which device ran is flagged for a decision", "(25 free ones held)",
        "replaces Forte-1 only if Forte-1 is not accepting jobs when the IonQ stage starts",
        "g is ours, not the vendor's",
        "(20 seeds, level 3, median)", "no executed circuit, no vendor job ID",
        "mitigation is whatever the platform applies and cannot be confirmed",
        f'Results are labeled "{run.PROVENANCE}"',
        "step zero's calibration file, else the vendor's published figure, with source and date",
        "Kuhn, R., Armbruster, O., & Wold, B. (2026). Open Quantum: An open infrastructure layer "
        "for quantum computing [Preprint]. Zenodo. https://doi.org/10.5281/zenodo.22103261",
    ):
        assert sentence in FLAT, sentence
    # the facts the plan states about the platform, against the saved snapshot and the script
    targets = json.loads(run.TARGETS.read_text())["machines"]
    assert {tuple(m["configuration_options"]) for m in targets.values()} == {
        ("disable_qubit_rewiring", "shots")} and "`shots` and `disable_qubit_rewiring`" in FLAT
    step_zero = run.run_stage("step-zero", None, quote=False, yes_spend_money=False)
    assert f"${sum(t['list_price'] for t in step_zero):.2f} at list" in FLAT
    assert {t["machine"]: t["shots"] for t in step_zero}["IonQ Forte-1"] == 100
    assert "20 shots, 100 on IonQ, its minimum" in FLAT


def test_the_pinned_estimate_is_the_stated_formula():
    assert power.reported_error_estimate(0.0, 43, 0.0) == 0.0
    assert power.reported_error_estimate(0.005, 43, 0.02) == pytest.approx(
        1 - 0.995 ** 43 * 0.98 ** 6)
    # with no readout term it is the fractional plan's product over two-qubit gates
    assert power.reported_error_estimate(0.002, 35, 0.0) == pytest.approx(1 - 0.998 ** 35)


# --- the amendment of 2026-12-20 -----------------------------------------------------

def tvd(p, q):
    return 0.5 * np.abs(np.asarray(p) - np.asarray(q)).sum()


@pytest.fixture(scope="module")
def rounded():
    import cross_vendor_run as run
    return run, run.outcome_probabilities(run.rounded_circuit())


def test_the_rounded_circuit_is_the_registered_one_on_the_five_degree_grid(rounded):
    run, ideal = rounded
    logical = run.logical_circuit()
    assert tvd(run.outcome_probabilities(logical), power.IDEAL) < 1e-12
    assert run.off_grid(logical) == 27 == sum(1 for i in logical.data if i.operation.params)
    assert run.off_grid(run.rounded_circuit()) == 0
    assert "All 27 rotation angles of the registered circuit are off that grid" in FLAT
    uniform = np.full(64, 1 / 64)
    assert f"its ideal lies {tvd(ideal, power.IDEAL) / tvd(power.IDEAL, uniform):.4f} in normalized TVD" in FLAT
    assert f"and its floor is {power.floor(ideal=ideal)[0]:.4f}." in FLAT
    assert "Each machine is scored against the ideal of the circuit it was asked to run." in FLAT


def test_the_tuna_9_circuit_stays_on_the_grid_and_is_the_rounded_circuit(rounded):
    run, ideal = rounded
    circuit, seed = run.tuna9_circuit()
    counts = [run.tuna9_compile(s).num_nonlocal_gates() for s in run.COMPILE_SEEDS]
    assert run.off_grid(circuit) == 0 and tvd(run.outcome_probabilities(circuit), ideal) < 1e-12
    assert set(circuit.count_ops()) <= {"cz", "h", "rz", "rx", "measure", "barrier"}
    assert (f"{min(counts)} `cz` (fewest of 20 seeds; median {np.median(counts):g})" in FLAT
            and circuit.num_nonlocal_gates() == min(counts) and len(counts) == 20)
    assert "Tuna-9: Q0, Q1, Q2, Q4, Q6, Q8, not Q3 or Q7" in FLAT
    assert run.TUNA9_QUBITS == [0, 1, 2, 4, 6, 8]
    pairs = {tuple(sorted(run.TUNA9_QUBITS[circuit.find_bit(q).index] for q in i.qubits))
             for i in circuit.data if i.operation.name == "cz"}
    assert pairs <= {tuple(sorted(e)) for e in run.TUNA9_EDGES}       # no routing is left to do


def test_ibms_rounded_arm_is_the_saved_file_the_plan_pins(rounded):
    import hashlib
    import json
    import experiment_hardware as eh

    run, ideal = rounded
    digest = hashlib.sha256(run.IBM_ROUNDED.read_bytes()).hexdigest()
    assert f"SHA-256 `{digest}`" in FLAT
    (circuit,) = eh.load_circuits(run.IBM_ROUNDED)
    got = eh.circuit_summary(circuit)
    registered = json.loads(eh.PLANS["fractional"]["dryrun"].read_text())
    saved = next(a for a in registered["arms"] if (a["reps"], a["basis"]) == (1, "cz+rzz"))
    assert got["qubits"] == sorted(registered["layout"]) and circuit.num_parameters == 0
    assert tvd(run.outcome_probabilities(circuit), ideal) < 1e-12
    assert (f"IBM registered: the saved circuit, {saved['two_qubit_gates']} two-qubit gates "
            f"({saved['rzz']} `rzz`, {saved['cz']} `cz`)") in FLAT
    assert (f"on the same qubits with the same settings, {got['two_qubit_gates']} "
            f"({got['rzz']} `rzz`, {got['cz']} `cz`)") in FLAT
    assert "in one job with its registered arm, the circuits alternating" in FLAT


def test_the_amended_level_and_power():
    level = power.AMENDED_PAIR_LEVEL
    assert level == 0.99 and "Five comparisons, so the level is 99%" in FLAT
    ten, five = (power.power_pair(0.10, n, 0.20, 10, level=level) for n in (10, 5))
    assert f"in {ten:.0%} of runs at ten replicates, {five:.0%} at five" in FLAT
    assert power.power_pair(0.20, 10, 0.20, 10, level=level) < 0.015


def test_the_amendment_says_what_was_decided():
    for sentence in (
        "**Amendment, 2026-12-20, before any main-arm data.**",
        "IQM Emerald through IQM Resonance (replacing its Open Quantum route) and Quantum Inspire Tuna-9",
        "each runs only if a control job succeeds there by 2027-01-15; otherwise not run",
        "Tuna-9 is compared with that arm, IQM with IBM's registered-circuit arm",
        "each pinned by SHA-256 in the amendment after step zero",
        "the platform does no routing, so 43 is what runs",
        "the candidate sent is the one with the lowest estimate by the registered formula, taken over "
        "each used coupler's and qubit's own figures (ties: fewest `cz`)",
        "that estimate is IQM's in the prediction",
        "Its client sends a circuit as given, with no routing",
        "Tuna-9 is INCOMPLETE without ten replicates by 2027-01-15",
        "as free credits cover; under five is INCOMPLETE",
        "the chain circuit (expecting 000111), smallest allowed shots",
        "IQM set explicitly to heralding none, dynamical decoupling off, no active reset",
        "IQM against IBM; none for Tuna-9",
        "`ibm_kingston` and IQM run a second day, credits permitting",
    ):
        assert sentence in FLAT, sentence


# --- the amendment after Tuna-9's step zero ---------------------------------------------

def test_the_pinned_circuits_and_estimates_are_the_ones_the_plan_states():
    import hashlib
    import json
    import cross_vendor_run as run

    pinned = json.loads(run.PINNED.read_text())
    ibm, iqm, tuna = pinned["ibm"], pinned["iqm"], pinned["tuna9"]
    # IBM: the saved file, and the estimate from the saved figures over the saved circuit's gates
    circuit, index, saved = run.ibm_registered_circuit()
    assert (index, saved.name) == (51, "hardware_fractional_circuits.qpy") == (ibm["circuit_index"], ibm["file"])
    assert hashlib.sha256(saved.read_bytes()).hexdigest() == ibm["sha256"]
    assert f"IBM registered (saved file, circuit 51): `{ibm['sha256']}`" in FLAT
    uses = {}
    for inst in circuit.data:
        if inst.operation.num_qubits == 2 or inst.operation.name == "measure":
            key = ",".join(str(circuit.find_bit(q).index) for q in inst.qubits)
            uses[inst.operation.name, key] = uses.get((inst.operation.name, key), 0) + 1
    assert uses == {(kind, key): n for kind, rows in ibm["figures"].items() for key, (_, n) in rows.items()}
    assert sum(n for (kind, _), n in uses.items() if kind != "measure") == 35
    assert run.estimate_from(ibm["figures"]) == pytest.approx(ibm["estimate"])
    # IQM: the saved operation list hashes as stated and its estimate is the lowest of 200
    assert run.wire_sha256(iqm["circuit"]) == iqm["sha256"] and len(run.IQM_SEEDS) == 200
    assert run.iqm_figures(iqm["circuit"], {
        "cz_error": {k: e for k, (e, _) in iqm["figures"]["cz"].items()},
        "readout_error": {k: e for k, (e, _) in iqm["figures"]["measure"].items()}}) == iqm["figures"]
    assert run.estimate_from(iqm["figures"]) == pytest.approx(iqm["estimate"])
    assert len(iqm["estimates_by_seed"]) == 200
    assert iqm["estimate"] == pytest.approx(min(iqm["estimates_by_seed"].values()))
    assert iqm["estimates_by_seed"][str(iqm["seed"])] == pytest.approx(iqm["estimate"])
    assert (iqm["seed"], iqm["cz"], iqm["gates"]["cz"]) == (41, 42, 42)
    assert iqm["qubits"] == ["QB43", "QB48", "QB49", "QB52", "QB53", "QB54"]
    assert iqm["calibration_set_id"].startswith("c888a132")
    assert max(e for e, _ in iqm["figures"]["measure"].values()) < 0.03
    probabilities = run.outcome_probabilities(run.from_wire(iqm["circuit"]))
    assert np.abs(probabilities - power.IDEAL).sum() < 1e-9
    assert f"IQM (operation list, seed 41, 42 `cz`): `{iqm['sha256']}`, on QB43, QB48, QB49 and QB52–54" in FLAT
    # Tuna-9: the saved cQASM hashes as stated and is the on-grid circuit
    assert hashlib.sha256(tuna["cqasm"].encode()).hexdigest() == tuna["sha256"]
    assert tuna["gates"] == run.tuna9_native(run.tuna9_circuit()[0])["counts"] and tuna["gates"]["cz"] == 43
    assert tuna["qubits"] == run.TUNA9_QUBITS
    assert f"Tuna-9 (cQASM, 43 `cz`): `{tuna['sha256']}`" in FLAT
    # the estimates are within the registered 0.05, so the stated direction was withdrawn
    assert 0 < iqm["estimate"] - ibm["estimate"] < 0.05
    assert round(iqm["estimate"] - ibm["estimate"], 3) == 0.042
    assert (f"**Correction, 2026-12-21, before any main-arm data: IQM Emerald gets no direction prediction.** The "
            "registered rule is no prediction where the estimate is within 0.05 of IBM's, and IQM's 0.152 is "
            "0.042 from IBM's 0.110.") in FLAT
    assert "was stated against that rule and is withdrawn; the estimates, the selection and the pinned circuits stand" in FLAT
    assert "**Prediction, direction only: IQM Emerald WORSE THAN IBM.**" in FLAT
    assert f"IQM {iqm['estimate']:.3f}, from interleaved-benchmarking `cz` error and assignment readout error" in FLAT
    assert f"`ibm_kingston` {ibm['estimate']:.3f} for its saved circuit" in FLAT
    assert "(calibration of 2026-12-20 23:05 -05:00)" in FLAT and ibm["calibration"] == "2026-12-20 23:05:27-05:00"
    ledger = (PLAN.parent.parent / "PREDICTIONS.md").read_text()
    assert (f"no prediction for IQM Emerald either, its estimate ({iqm['estimate']:.3f}) being within 0.05 of "
            f"IBM's ({ibm['estimate']:.3f})") in ledger and "IQM Emerald WORSE THAN IBM" not in ledger


def test_the_second_amendment_says_what_was_decided():
    import json
    import cross_vendor_run as run

    for sentence in (
        "**IQM's candidates are 200 seeds, not 20,** by the same rule",
        "IBM's compile searches its whole device for good qubits, and 20 seeds left IQM a qubit at 9.3% readout error",
        "If that set has changed when IQM's main arm is sent, the selection is repeated by the same rule "
        "and recorded in a dated note first, and the prediction stands",
        "None for Tuna-9.",
        "Tuna-9 gave 000111 on 20 of 20 shots (job 1889719)",
        "its main arm stays locked until that job reads back with the right bit order and the credit cost is known",
        "**Tuna-9 main arm:** ten replicates of 998 shots, in two batches of five",
    ):
        assert sentence in FLAT, sentence
    jobs = json.loads((run.RESULTS / "cross_vendor_direct_step_zero.json").read_text())["jobs"]
    tuna = next(j for j in jobs if j["machine"] == "QI Tuna-9")
    assert (str(tuna["job_id"]), tuna["counts"]) == ("1889719", {"000111": 20})
    assert run.DIRECT_STAGES["direct-main"] == {"replicates": 10, "shots": 998}
    assert run.QI_LIMITS["max_jobs_per_batch_job"] == 5


# --- the post hoc note on Tuna-9 -----------------------------------------------------------

def test_the_post_hoc_note_states_what_the_checks_found():
    import json
    import cross_vendor_analysis as analysis
    import cross_vendor_run as run
    import cross_vendor_tuna9_posthoc as posthoc

    checks = json.loads(posthoc.OUT.read_text())
    arm = json.loads(analysis.OUT.read_text())["arms"]["QI Tuna-9"]
    assert f"Its normalized TVD, {arm['mean']:.2f}, is above the 1.0 of uniform noise" in FLAT
    assert f"stably across ten replicates ({min(arm['tvd']):.2f} to {max(arm['tvd']):.2f})" in FLAT
    assert arm["low"] > 1.0 and arm["verdict"] == "ABOVE FLOOR" and "the registered verdict is unchanged" in FLAT
    # (a) recomputed here: the text sent is the rounded circuit under standard definitions
    sent = posthoc.simulate(posthoc.parse(json.loads(run.PINNED.read_text())["tuna9"]["cqasm"]))
    rounded = run.outcome_probabilities(run.rounded_circuit())
    assert 0.5 * np.abs(sent - rounded).sum() == pytest.approx(checks["a_cqasm_against_rounded_ideal_raw_tvd"])
    assert 5e-8 < checks["a_cqasm_against_rounded_ideal_raw_tvd"] < 2e-7 and "(TVD 1e-7)" in FLAT
    b, c = checks["b"], checks["c"]
    assert (f"no bit order (best {b['best_bit_order']:.2f} against {checks['as_sent']:.2f} as sent), rotation "
            f"sign ({b['best_sign']:.2f}) or angle scale ({b['best_scale']:.2f}) explains the counts, which "
            f"uniform noise describes at {checks['uniform']:.2f}") in FLAT
    assert (b["bit_orders_tried"], b["sign_patterns_tried"], b["scale_patterns_tried"]) == (720, 8, 27)
    assert (f"12 phases, fits at {c['tvd']:.2f}, but 12 phases at the same places grouped at random fit as well "
            f"({c['control']['median']:.2f}), and 12 at single random places fit at "
            f"{c['control_single_places']['median']:.2f}") in FLAT
    assert c["phases"] == 12 and abs(c["tvd"] - c["control"]["median"]) < 0.05
    # the exploratory circuits
    jobs = {j["replicate"]: j["counts"] for j in json.loads(
        (run.RESULTS / "cross_vendor_direct_diagnostic.json").read_text())["jobs"]}
    ones = [sum(n for key, n in jobs[k].items() if key[-1] == "1") / sum(jobs[k].values()) for k in range(1, 17)]
    expected = [c_["expected_share_of_ones"] for c_ in json.loads(run.DIAGNOSTICS.read_text())["circuits"]]
    assert f"(at most {max(ones[:12]):.1%} wrong on 12 tests)" in FLAT
    assert (f"({ones[12]:.2f} and {ones[13]:.2f} where {expected[12]:.2f} and {abs(expected[13]):.2f} were "
            "expected)") in FLAT
    assert "a reversed sign alone is check (b)'s 0.97" in FLAT and "the cause is not established" in FLAT


def test_the_post_hoc_simulator_is_the_standard_one():
    import cross_vendor_tuna9_posthoc as posthoc

    ops = posthoc.parse("version 3.0\nqubit[9] q\nbit[2] b\nRy(1.5707963) q[4]\nCZ q[4], q[6]\n"
                        "Rx(3.1415927) q[6]\nb[0] = measure q[6]\nb[1] = measure q[4]")
    p = posthoc.simulate(ops)                                # q6 flipped to 1 -> bit 0; q4 in superposition
    assert p == pytest.approx([0, 0.5, 0, 0.5], abs=1e-6)
    assert posthoc.simulate(ops, scale={"Rx": 0.0}) == pytest.approx([0.5, 0, 0.5, 0], abs=1e-6)
    assert posthoc.reorder(np.array([0.1, 0.2, 0.3, 0.4]), (1, 0)) == pytest.approx([0.1, 0.3, 0.2, 0.4])
    with pytest.raises(ValueError):
        posthoc.parse("H q[0]")
    stray = posthoc.simulate(posthoc.parse("Ry(1.5707963) q[0]\nCZ q[0], q[1]\nRy(-1.5707963) q[0]\n"
                                           "b[0] = measure q[0]"), stray=lambda k, q: [np.pi, 0.0])
    assert stray == pytest.approx([0, 1], abs=1e-6)          # a stray phase of 180 degrees gives all 1s


# --- the note before IQM's main arm --------------------------------------------------------

def test_the_note_before_iqms_main_arm_states_the_repeated_selection():
    import json
    import cross_vendor_run as run

    pinned = json.loads(run.PINNED.read_text())
    first, again = pinned["iqm"], pinned["iqm_reselected"]
    assert run.iqm_pin() == again and again["replaces_calibration_set_id"] == first["calibration_set_id"]
    assert (first["calibration_set_id"][:8], again["calibration_set_id"][:8]) == ("c888a132", "05f355b0")
    assert "Emerald's set is now `05f355b0`, not `c888a132`" in FLAT
    assert (again["seed"], again["cz"], again["candidates"]) == (135, 42, 200)
    assert again["qubits"] == first["qubits"] and "seed 135, 42 `cz` on the same six qubits" in FLAT
    assert run.wire_sha256(again["circuit"]) == again["sha256"] and f"operation list `{again['sha256']}`" in FLAT
    # the registered rule again: the lowest estimate of the 200, from the saved figures
    assert again["estimate"] == pytest.approx(run.estimate_from(again["figures"]))
    assert again["estimate"] == pytest.approx(min(again["estimates_by_seed"].values()))
    assert f"estimate {again['estimate']:.3f} (was {first['estimate']:.3f}" in FLAT
    for sentence in ("the prediction does not change: IQM has none",
                     "gave 000111 on 17 of 20 shots with the bit order as expected",
                     "ran 1 second and cost 0.75 credits, so cost is counted at 0.75 credits per started second",
                     "the rest follow only if ten are projected under 20 credits",
                     "fewer than five is INCOMPLETE"):
        assert sentence in FLAT, sentence
    assert (run.IQM_CREDITS_PER_SECOND, run.IQM_CREDIT_CAP, run.IQM_MINIMUM) == (0.75, 20.0, 5)
    zero = json.loads((run.RESULTS / "cross_vendor_direct_step_zero.json").read_text())["jobs"]
    iqm = next(j for j in zero if j["machine"] == "IQM Emerald")
    assert iqm["counts"]["000111"] == 17 and iqm["bit_order"]["verdict"] == "as expected"


def test_iqms_billed_cost_is_the_recorded_one():
    import json
    import cross_vendor_run as run

    rows = [e for e in run.read_ledger() if e.get("route") == "IQM Resonance"]
    assert len(rows) == 11 and all(e["credits_basis"] == run.IQM_BILLED for e in rows)
    assert all(e["credits"] == run.iqm_credits(e["runtime_seconds"]) for e in rows)
    assert sum(e["credits"] for e in rows) == 83.25 and 30 - 83.25 == -53.25
    last = next(e for e in rows if e.get("replicate") == 10)
    assert (last["runtime_seconds"], last["credits"]) == (90, 67.5)
    billed = {e["job_id"]: e["credits"] for e in rows}
    jobs = json.loads((run.RESULTS / "cross_vendor_direct_main.json").read_text())["jobs"]
    assert all(j["credits"] == billed[j["job_id"]] for j in jobs if j["machine"] == "IQM Emerald")
    assert "The day cost 83.25 credits against 30, 67.50 of them for replicate 10's 90 seconds" in FLAT
    assert "replicates 2 to 10 were sent together on replicate 1's cost alone" in FLAT


def test_the_post_hoc_note_on_iqms_bit_order_states_what_the_check_finds():
    from collections import Counter
    import cross_vendor_iqm_posthoc as posthoc

    found = posthoc.check()
    first, second, third = (1, 2, 0, 4, 5, 3), (2, 1, 0, 5, 4, 3), (0, 2, 1, 3, 5, 4)
    assert Counter(found["by_replicate"]) == {first: 5, second: 4, third: 1} and found["order"] == first
    fits = sorted((distance, order) for order, distance in found["sent"].items())
    assert fits[0][0] < 1e-9 and fits[0][1] == posthoc.RECORDED
    assert fits[1][1] == (1, 0, 2, 4, 3, 5) and f"(next best: TVD {fits[1][0]:.3f}, bits 0 and 1 swapped)" in FLAT
    mean, low, high = found["tvd"]
    recorded = found["scores"][:, posthoc.ORDERS.index(posthoc.RECORDED)].mean()
    assert f"IQM scores {mean:.3f} [{low:.3f}, {high:.3f}], not {recorded:.3f}" in FLAT
    gap, low, high = found["gap"]
    assert f"{gap:+.3f} [{low:+.3f}, {high:+.3f}], WORSE THAN IBM" in FLAT
    assert (found["floor_verdict"], found["pair_verdict"]) == ("ABOVE FLOOR", "WORSE THAN IBM")
    for index in range(6):                                   # the reading convention, on one outcome
        one = [0.0] * 64
        one[1 << first[index]] = 1.0
        assert posthoc.reread(posthoc.np.array(one), first)[1 << index] == 1.0


# --- the amendment of 2026-12-22: Rigetti's arm through Open Quantum ------------------------

def test_rigettis_pinned_circuit_estimate_and_prediction_are_the_ones_the_plan_states(tmp_path):
    import hashlib
    import json
    import cross_vendor_run as run
    from qiskit import qasm2

    pinned = json.loads(run.PINNED.read_text())
    rigetti, ibm = pinned["rigetti:cepheus-1-108q"], pinned["ibm"]
    saved = run.MAIN_QASM.read_bytes()
    assert hashlib.sha256(saved).hexdigest() == run.MAIN_SHA256 == rigetti["sha256"]
    assert f"saved as `docs/results/{run.MAIN_QASM.name}`, SHA-256 `{run.MAIN_SHA256}`" in FLAT
    circuit = qasm2.loads(saved.decode())
    assert circuit.count_ops()["cx"] == 30 and "30 `cx`" in FLAT
    assert np.abs(run.outcome_probabilities(circuit) - power.IDEAL).sum() < 1e-9      # the registered circuit
    assert run.pinned_main_qasm() == saved
    (tmp_path / "other.qasm").write_bytes(saved + b"\n")
    with pytest.raises(SystemExit, match="not the pinned"):
        run.pinned_main_qasm(tmp_path / "other.qasm")

    (cz_label, (e2, g)), = rigetti["figures"]["cz"].items()
    (ro_label, (er, n)), = rigetti["figures"]["measure"].items()
    compiled = json.loads(run.COMPILED.read_text())["machines"]["Rigetti Cepheus-1-108Q"]
    assert (g, n) == (compiled["median"], 6) and (cz_label, ro_label) == ("median of 193 couplers", "median of 107 qubits")
    assert rigetti["estimate"] == pytest.approx(1 - (1 - e2) ** g * (1 - er) ** n) == run.estimate_from(rigetti["figures"])
    assert f"g = {g}, the local compile's median; e₂ = {e2:.4f} and e_r = {er:.3f}" in FLAT
    assert "medians of the 193 couplers' interleaved-benchmarking `cz` error and of the 107 qubits' readout error" in FLAT
    assert f"ε̂ = {rigetti['estimate']:.3f} against `ibm_kingston`'s {ibm['estimate']:.3f}" in FLAT
    assert rigetti["calibration_captured"] == "2026-12-21T21:32:03+00:00" and "(captured 2026-12-21 21:32 UTC)" in FLAT
    # the registered rule: a direction only where the estimates differ by more than 0.05
    assert rigetti["estimate"] - ibm["estimate"] > 0.05
    assert "**Prediction, direction only: Rigetti Cepheus-1-108Q WORSE THAN IBM.**" in FLAT
    for caveat in ("They are device medians because the platform chooses the qubits.", "so the days differ",
                   "AQT, IonQ and Open Quantum's IQM route stay closed."):
        assert caveat in FLAT, caveat
    assert run.MAIN_OPEN == ("Rigetti Cepheus-1-108Q",)

    # the medians are recomputed from a calibration record of the platform's shape
    record = {"gates": [{"name": "cz", "qubits": ["$0", "$1"], "fidelity": {"value": f}} for f in (0.99, 0.98, 0.90)],
              "qubits": {"$0": {"readout": {"fidelity": {"value": 0.95}}}, "$1": {"t1": {}},
                         "$2": {"readout": {"fidelity": {"value": 0.97}}}}}
    figures = run.open_quantum_figures(record, 43)
    assert figures["cz"] == {"median of 3 couplers": [pytest.approx(0.02), 43]}
    assert figures["measure"] == {"median of 2 qubits": [pytest.approx(0.04), 6]}
    local = run.RESULTS / "cross_vendor_step_zero_calibration_rigetti_cepheus-1-108q.json"
    if local.exists():                               # kept locally, not in the repository
        assert run.open_quantum_figures(json.loads(local.read_text()), int(g)) == rigetti["figures"]


# --- the post hoc note on the two scores above 1.0 ---------------------------------------

def test_the_causes_note_states_what_the_fits_found():
    import json
    import cross_vendor_analysis as analysis
    import cross_vendor_causes_posthoc as causes

    found = json.loads(causes.OUT.read_text())
    arms = json.loads(analysis.OUT.read_text())["arms"]
    r, t = found["rigetti"], found["tuna9"]
    assert "**Post hoc note, 2026-12-23:" in FLAT and "Nothing registered, nothing sent" in FLAT
    assert (f"fit at deviance {r['no_circuit']['deviance']:,.0f} against {r['uniform']['deviance']:,.0f} for uniform "
            f"noise, and would score {r['no_circuit']['predicted_score']:.2f}") in FLAT
    lost = r["decay"]["one_ends_as_zero"]
    assert (f"with {r['decay']['error_per_cx']:.1%} depolarizing per `cx` and a 1 ending as a 0 with probability "
            f"{min(lost):.2f} to {max(lost):.2f} by qubit fits at {r['decay']['deviance']:,.0f} and predicts "
            f"{r['decay']['predicted_score']:.2f} against {arms[causes.RIGETTI]['mean']:.2f} measured") in FLAT
    assert r["no_circuit"]["predicted_score"] > 1 and r["no_circuit"]["deviance"] < 0.05 * r["uniform"]["deviance"]
    assert f"lost {r['known_answer_ones_lost'][0]} of {r['known_answer_ones_lost'][1]} ones" in FLAT
    assert f"is {r['calibration_t1_median_us']:.0f} µs" in FLAT
    ideal, measured = r["share_of_ones"]["ideal"], r["share_of_ones"]["measured"]
    assert sum(m < i for m, i in zip(measured, ideal)) == 5
    assert f"every `Rz` reversed would score {t['reversed_perfect_machine_score']:.2f}" in FLAT
    back, forth = t["reversed"]["with_read_errors"], t["intended"]["with_read_errors"]
    assert (f"the reversed circuit fits at {back['deviance']:,.0f} and predicts {back['predicted_score']:.2f} against "
            f"{arms['QI Tuna-9']['mean']:.2f} measured; the circuit as intended fits at {forth['deviance']:,.0f}, the "
            "same as no circuit") in FLAT
    assert forth["deviance"] == pytest.approx(t["no_circuit"]["deviance"], abs=1.0)
    orders = t["bit_orders"]
    assert (f"Among {orders['tried']:,} bit orders and signs, reversed in the registered order ranks "
            f"{orders['rank_of_reversed_in_registered_order']}th, so the fit is not unique") in FLAT
    rerun = t["rerun_with_rz_negated"]
    assert (f"at {rerun['at_fitted_error']:.2f} ({rerun['range'][0]:.2f} to {rerun['range'][1]:.2f} at 5% to 10% "
            "error per `CZ`)") in FLAT and rerun["range"][1] < 1 < back["predicted_score"]
    assert "Which part of the route reverses the sign is not established." in FLAT
    write_up = " ".join((ROOT / "docs" / "results" / "hardware-run-cross-vendor.md").read_text().split())
    assert f"would score {t['reversed_perfect_machine_score']:.2f}, and the reversed circuit" in write_up
    assert f"would by itself score {r['no_circuit']['predicted_score']:.2f}" in write_up
    assert "not established" in write_up


def test_the_causes_simulator_matches_the_ideal_and_a_hand_case():
    import json
    import cross_vendor_analysis as analysis
    import cross_vendor_causes_posthoc as causes
    import cross_vendor_run as run

    ideal = analysis.ideals()
    sent = causes.parse_qasm((run.RESULTS / "cross_vendor_circuit.qasm").read_text())
    assert sum(name == "CX" for name, *_ in sent) == 30
    assert causes.noisy(sent) == pytest.approx(ideal["registered"], abs=1e-6)
    cqasm = causes.parse(json.loads(run.PINNED.read_text())["tuna9"]["cqasm"])
    assert causes.noisy(cqasm) == pytest.approx(ideal["rounded"], abs=1e-6)
    assert causes.noisy(cqasm, sign={"Rz": -1}) == pytest.approx(causes.simulate(cqasm, sign={"Rz": -1}), abs=1e-9)
    bell = causes.parse_qasm("h q[0]; cx q[0],q[1]; measure q[0] -> meas[0]; measure q[1] -> meas[1];")
    assert causes.noisy(bell) == pytest.approx([0.5, 0, 0, 0.5])
    assert causes.noisy(bell, error=1.0) == pytest.approx([0.25] * 4)        # fully depolarized
    assert causes.misread(np.array([0.0, 0.0, 0.0, 1.0]), [(0, 0.5), (0, 0)]) == pytest.approx([0, 0, 0.5, 0.5])
    with pytest.raises(ValueError):
        causes.parse_qasm("swap q[0],q[1];")

