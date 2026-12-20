"""The fractional-gates plan: its circuits, its dry-run record and its power figures.

Nothing here contacts IBM. The dry-run record is a committed artifact; the power
figures are recomputed from it by the seeded simulation the plan cites.
"""
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import experiment_hardware as eh  # noqa: E402
import hardware_fractional_power as power  # noqa: E402

PLAN = ROOT / "docs" / "plans" / "hardware-run-fractional.md"
FLAT = " ".join(PLAN.read_text().split())
DRYRUN = json.loads(eh.PLANS["fractional"]["dryrun"].read_text())
ARMS = {(a["reps"], a["basis"]): a for a in DRYRUN["arms"]}


def submission_records():
    return eh.expand_fractional(json.loads(eh.PLANS["fractional"]["params"].read_text()))


def test_the_submission_order_is_the_registered_one():
    records = submission_records()
    assert len(records) == 70 and "seventy circuits" in FLAT
    order = [(r["reps"], r["basis"], r["replicate"]) for r in records]
    primary = [(2, b, k) for k in range(1, 26) for b in ("cz", "cz+rzz")]
    secondary = [(1, b, k) for k in range(1, 11) for b in ("cz", "cz+rzz")]
    assert order == primary + secondary
    assert len({eh.target_label(r) for r in records}) == 70
    assert {(r["T"], r["encoding"], r["alpha"], r["seed"]) for r in records} == {
        (3, "checkpoint3", 0.021, 0)}


def test_the_plan_reads_and_never_writes_the_depth_angles():
    cfg = eh.PLANS["fractional"]
    assert cfg["params"] == eh.PLANS["depth"]["params"]
    assert cfg["backend"] == "ibm_kingston" and "`ibm_kingston`" in FLAT


def test_the_circuit_table_is_the_dry_run():
    rows = re.findall(
        r"\| (?:\*\*)?reps=(\d)[^|]*\| (A|B) \| [^|]+\| (\d+)(?: \((\d+) `rzz`, (\d+) `cz`\))? "
        r"\| (\d+) \| (\d+) \| 4,096 \|", PLAN.read_text())
    assert len(rows) == 4
    for reps, arm, gates, rzz, cz, depth, n in rows:
        a = ARMS[int(reps), {"A": "cz", "B": "cz+rzz"}[arm]]
        assert (int(gates), int(depth)) == (a["two_qubit_gates"], a["depth"])
        if arm == "B":
            assert (int(rzz), int(cz)) == (a["rzz"], a["cz"])
        assert int(n) == eh.FRACTIONAL_REPLICATES[int(reps)]
    assert ", ".join(map(str, DRYRUN["layout"])) in FLAT
    assert f"**{DRYRUN['coarse_qpu_seconds']:.0f} QPU seconds**" in FLAT


@pytest.fixture(scope="module")
def sims():
    return {
        "x1.0": power.simulate(2, "reported-error"),
        "x1.4": power.simulate(2, "reported-error", sd_factor=1.4),
        "x2.0": power.simulate(2, "reported-error", sd_factor=2.0),
        "null": power.simulate(2, "no gap"),
        "n10": power.simulate(2, "reported-error", n=10),
        "reps1": power.simulate(1, "reported-error"),
    }


def test_the_power_figures_are_the_seeded_simulation(sims):
    """"over 99% ... 97% ... 81% ... 2.6% ... 85% ... 11%"."""
    over, wider, double, null, ten, reps1 = (float(g) for g in re.search(
        r"returned in over (\d+)% of runs if reported-error is right, (\d+)% if the "
        r"device spread is 1\.4 times larger, and (\d+)% if it is twice as large; with "
        r"no true gap it is returned ([\d.]+)% of the time\. At ten replicates per arm "
        r"the first figure is (\d+)%, and the reps=1 pair as flown returns it (\d+)%",
        FLAT).groups())
    assert sims["x1.0"]["better"] * 100 > over == 99
    assert f"{sims['x1.4']['better']:.0%}" == f"{wider:.0f}%"
    assert f"{sims['x2.0']['better']:.0%}" == f"{double:.0f}%"
    assert f"{sims['null']['better']:.1%}" == f"{null}%"
    assert f"{sims['n10']['better']:.0%}" == f"{ten:.0f}%"
    assert f"{sims['reps1']['better']:.0%}" == f"{reps1:.0f}%"
    assert double >= 80, "the run is sized to detect the smaller estimate 80% of the time"
    assert f"device sd {power.DEVICE_SD}" in FLAT


def test_the_named_estimates_are_the_simulated_gaps(sims):
    table = dict(re.findall(r"\| \*\*(per-gate|reported-error)\*\* \|[^|]+\| ([+\d.]+ \| [+\d.]+) \|",
                            PLAN.read_text()))
    for estimate, cells in table.items():
        for reps, cell in zip((2, 1), cells.split(" | ")):
            assert f"{power.simulate(reps, estimate)['gap']:+.3f}" == cell
    assert len(table) == 2
    under2 = power.infidelities(2, "reported-error")
    under1 = power.infidelities(1, "reported-error")
    assert f"(+{under2[0] - under2[1]:.3f} and +{under1[0] - under1[1]:.3f} for reported-error)" in FLAT
    assert f"{power.PER_GATE:.2%} per two-qubit gate" in FLAT


def test_the_simulation_is_seeded():
    a = power.simulate(2, "reported-error", trials=200)
    assert a == power.simulate(2, "reported-error", trials=200)
    assert a != power.simulate(2, "reported-error", trials=200, seed=power.SEED + 1)


def test_the_power_guard_catches_a_moved_estimate(sims, monkeypatch):
    """Guard the guard: halve the reported errors and the pinned figures must move."""
    halved = {k: {**v, "two_qubit_infidelity": v["two_qubit_infidelity"] / 2}
              for k, v in ARMS.items()}
    monkeypatch.setattr(power, "arms", lambda: halved)
    assert f"{power.simulate(2, 'reported-error', sd_factor=2.0)['better']:.0%}" != (
        f"{sims['x2.0']['better']:.0%}")


def test_the_scoring_sentences_are_in_the_plan():
    for sentence in (
        "**UNRESOLVED counts against the prediction**",
        'reports that outcome as "no detectable difference", not as "RZZ worse"',
        "**The row is scored on the first job alone:**",
        "it does not show that one `rzz` is as clean as one `cz`",
        "If the first job uses more than 300 QPU seconds",
        "**`ibm_marrakesh` is not included.**",
    ):
        assert sentence in FLAT, sentence


# --- the day's compilation against the registered record -----------------------

def test_the_registered_record_matches_itself():
    assert eh.fractional_mismatches(DRYRUN["layout"], DRYRUN["arms"], DRYRUN) == []


def test_a_new_calibration_alone_is_not_a_mismatch():
    drifted = [{**a, "two_qubit_infidelity": a["two_qubit_infidelity"] * 1.5}
               for a in DRYRUN["arms"]]
    assert eh.fractional_mismatches(DRYRUN["layout"], drifted, DRYRUN) == []


@pytest.mark.parametrize("field", ["two_qubit_gates", "rzz", "cz", "depth"])
def test_a_changed_circuit_is_a_mismatch(field):
    moved = [dict(a) for a in DRYRUN["arms"]]
    moved[-1][field] += 1
    assert any(field in p for p in eh.fractional_mismatches(DRYRUN["layout"], moved, DRYRUN))


def test_other_qubits_or_a_missing_arm_is_a_mismatch():
    other = [q + 1 for q in DRYRUN["layout"]]
    assert any("layout" in p for p in eh.fractional_mismatches(other, DRYRUN["arms"], DRYRUN))
    assert any("arms" in p for p in
               eh.fractional_mismatches(DRYRUN["layout"], DRYRUN["arms"][:-1], DRYRUN))


def test_submit_pins_the_registered_qubits_and_refuses_on_a_mismatch():
    """The submit path reads the record, passes its layout, and raises before any job."""
    import inspect
    source = inspect.getsource(eh.run_submit)
    assert 'layout=registered and registered["layout"]' in source
    assert source.index("fractional_mismatches(") < source.index("sampler.run(")
    assert source.index("no registered dry-run record") < source.index("sampler.run(")
    assert "**Amended 2026-12-20, before submission.**" in FLAT


# --- the analysis, on simulated counts ----------------------------------------

import numpy as np  # noqa: E402
from scipy import stats  # noqa: E402

import hardware_fractional_analysis as analysis  # noqa: E402

PARAMS = json.loads(eh.PLANS["fractional"]["params"].read_text())


def simulated_counts(eps: dict, *, seed: int = 7, drop: int = 0) -> dict:
    """A counts file in the submit path's shape, sampled at a chosen infidelity per arm."""
    rng = np.random.default_rng(seed)
    results = []
    for record in submission_records():
        dist = power.ideal(record["reps"])
        e = eps[record["reps"], record["basis"]]
        p = (1 - e) * dist + e / dist.size
        sample = rng.multinomial(eh.SHOTS, p)
        arm = ARMS[record["reps"], record["basis"]]
        results.append({
            **{k: record[k] for k in ("T", "seed", "reps", "m", "encoding", "alpha",
                                      "basis", "replicate")},
            "two_qubit_gates": arm["two_qubit_gates"], "depth": arm["depth"],
            "counts": {format(i, f"0{record['m']}b"): int(c)
                       for i, c in enumerate(sample) if c}})
    return {"backend": "simulated", "results": results[:len(results) - drop]}


def test_welch_interval_is_scipys_welch_test():
    rng = np.random.default_rng(3)
    a, b = rng.normal(0.15, 0.02, 25), rng.normal(0.12, 0.03, 25)
    gap, low, high = analysis.welch_interval(a, b)
    ci = stats.ttest_ind(a, b, equal_var=False).confidence_interval(0.95)
    assert (low, high) == pytest.approx((ci.low, ci.high), rel=1e-10)
    assert gap == pytest.approx(a.mean() - b.mean())


def test_the_power_script_scores_with_the_analysis_rule():
    assert power.welch_interval is analysis.welch_interval


@pytest.mark.parametrize("low,high,word,scored,wording", [
    (0.01, 0.03, "RZZ BETTER", "held", "RZZ better"),
    (-0.03, -0.01, "RZZ WORSE", "falsified", "RZZ worse"),
    (-0.01, 0.01, "UNRESOLVED", "falsified", "no detectable difference"),
])
def test_the_verdict_rule_and_its_scoring(low, high, word, scored, wording):
    assert analysis.verdict(low, high) == word
    assert analysis.SCORING[word] == (scored, wording)


def test_the_analysis_recovers_a_planted_gap_in_each_direction():
    planted = {(2, "cz"): 0.30, (2, "cz+rzz"): 0.20, (1, "cz"): 0.15, (1, "cz+rzz"): 0.10}
    out = analysis.analyze(simulated_counts(planted), PARAMS)
    assert out["complete"] and out["verdict"] == "RZZ BETTER" and out["scored"] == "held"
    assert out["pairs"][2]["low"] > 0 and 0.05 < out["pairs"][2]["gap"] < 0.11
    assert [a["n"] for a in out["arms"].values()] == [10, 10, 25, 25]

    swapped = {(r, b): planted[r, "cz" if b == "cz+rzz" else "cz+rzz"] for r, b in planted}
    out = analysis.analyze(simulated_counts(swapped), PARAMS)
    assert out["verdict"] == "RZZ WORSE" and out["scored"] == "falsified"


def test_no_planted_gap_is_unresolved_and_worded_as_no_detectable_difference():
    same = {(2, "cz"): 0.2, (2, "cz+rzz"): 0.2, (1, "cz"): 0.1, (1, "cz+rzz"): 0.1}
    out = analysis.analyze(simulated_counts(same), PARAMS)
    assert out["verdict"] == "UNRESOLVED"
    assert (out["scored"], out["wording"]) == ("falsified", "no detectable difference")


def test_a_job_that_returns_fewer_replicates_gives_no_verdict():
    planted = {(2, "cz"): 0.30, (2, "cz+rzz"): 0.20, (1, "cz"): 0.15, (1, "cz+rzz"): 0.10}
    out = analysis.analyze(simulated_counts(planted, drop=1), PARAMS)
    assert not out["complete"] and out["verdict"] is None and "secondary" not in out


def test_the_per_gate_fit_recovers_a_known_rate_and_places_the_rzz_arms():
    k = 0.004
    assert analysis.per_gate_rate([46, 109], [1 - (1 - k) ** 46, 1 - (1 - k) ** 109]) == (
        pytest.approx(k, rel=1e-6))
    # rzz arms far cleaner than the cz rate predicts for their gate counts
    eps = {(2, "cz"): 0.40, (1, "cz"): 0.20, (2, "cz+rzz"): 0.05, (1, "cz+rzz"): 0.02}
    sec = analysis.analyze(simulated_counts(eps), PARAMS)["secondary"]
    assert {r["side"] for r in sec["rzz"].values()} == {"below"}
    assert [r["two_qubit_gates"] for r in sec["rzz"].values()] == [35, 83]
    eps.update({(2, "cz+rzz"): 0.60, (1, "cz+rzz"): 0.40})
    sec = analysis.analyze(simulated_counts(eps), PARAMS)["secondary"]
    assert {r["side"] for r in sec["rzz"].values()} == {"above"}


# --- the result write-up, against the committed counts --------------------------

WRITEUP = ROOT / "docs" / "results" / "hardware-run-fractional.md"
WFLAT = " ".join(WRITEUP.read_text().split())
COUNTS = json.loads(eh.PLANS["fractional"]["counts"].read_text())


@pytest.fixture(scope="module")
def result():
    return analysis.analyze(COUNTS, PARAMS)


def check_headline_table(text: str, result: dict) -> None:
    rows = re.findall(
        r"\| (?:\*\*)?reps=(\d)[^|]*n=(\d+) \| ([\d.]+) \((\d+)\) \| ([\d.]+) \((\d+)\) "
        r"\| \**([+\d.]+)\** \| \[([+\d.]+), ([+\d.]+)\] \| ([\w-]+) \|", text)
    assert len(rows) == 2, "the headline table did not parse"
    for reps, n, a, ga, b, gb, gap, low, high, inside in rows:
        cz, rzz = result["arms"][f"reps{reps}_cz"], result["arms"][f"reps{reps}_cz+rzz"]
        pair = result["pairs"][int(reps)]
        assert (int(n), int(ga), int(gb)) == (cz["n"], cz["two_qubit_gates"], rzz["two_qubit_gates"])
        assert (a, b) == (f"{cz['tvd_mean']:.4f}", f"{rzz['tvd_mean']:.4f}")
        assert (gap, low, high) == tuple(f"{pair[k]:+.4f}" for k in ("gap", "low", "high"))
        within = [e for e in ("per-gate", "reported-error")
                  if pair["low"] <= power.simulate(int(reps), e)["gap"] <= pair["high"]]
        assert inside == (within[0] if within else "neither") and len(within) <= 1


def test_the_headline_table_is_the_analysis(result):
    check_headline_table(WRITEUP.read_text(), result)


def test_the_headline_guard_catches_a_moved_gap(result):
    assert "**+0.0347**" in WRITEUP.read_text(), "the cell moved; this mutation tests nothing"
    with pytest.raises(AssertionError):
        check_headline_table(WRITEUP.read_text().replace("**+0.0347**", "**+0.0447**"), result)
    with pytest.raises(AssertionError):
        check_headline_table(WRITEUP.read_text().replace("| neither |", "| per-gate |"), result)


def test_the_verdict_and_provenance(result):
    assert result["complete"] and result["verdict"] == "RZZ BETTER" and result["scored"] == "held"
    assert "**Verdict: RZZ BETTER. The prediction held.**" in WFLAT
    assert COUNTS["job_ids"] == ["dcjnbccs3rfc73bba0pg"] and COUNTS["job_ids"][0] in WFLAT
    assert f"**{COUNTS['actual_qpu_seconds']:.0f} QPU seconds**" in WFLAT
    assert COUNTS["backend"] == "ibm_kingston" and len(COUNTS["results"]) == 70
    assert COUNTS["layout"] == DRYRUN["layout"]
    assert ", ".join(map(str, COUNTS["layout"])) in WFLAT
    flown = [{k: r[k] for k in ("reps", "basis", "two_qubit_gates", "depth")} for r in COUNTS["results"]]
    for row in flown:
        registered = ARMS[row["reps"], row["basis"]]
        assert (row["two_qubit_gates"], row["depth"]) == (registered["two_qubit_gates"], registered["depth"])
    assert "The day's compilation matched the registered table." in WFLAT


def test_the_estimate_and_mass_sentences(result):
    gaps = {(r, e): power.simulate(r, e)["gap"] for r in (2, 1) for e in ("per-gate", "reported-error")}
    assert (f"At reps=2 the reported-error estimate ({gaps[2, 'reported-error']:+.3f}) lies just below "
            f"the interval and the per-gate estimate ({gaps[2, 'per-gate']:+.3f}) far above it. At reps=1 "
            f"reported-error ({gaps[1, 'reported-error']:+.3f}) is inside and per-gate "
            f"({gaps[1, 'per-gate']:+.3f}) above.") in WFLAT
    assert gaps[2, "reported-error"] < result["pairs"][2]["low"] < result["pairs"][2]["high"] < gaps[2, "per-gate"]
    assert result["pairs"][1]["high"] < gaps[1, "per-gate"]
    a = result["arms"]
    assert (f"({a['reps2_cz+rzz']['optimal_mass']:.4f} against {a['reps2_cz']['optimal_mass']:.4f}, and "
            f"{a['reps1_cz+rzz']['optimal_mass']:.4f} against {a['reps1_cz']['optimal_mass']:.4f})") in WFLAT
    assert (f"({a['reps2_cz+rzz']['feasibility']:.4f} against {a['reps2_cz']['feasibility']:.4f}, and "
            f"{a['reps1_cz+rzz']['feasibility']:.4f} against {a['reps1_cz']['feasibility']:.4f})") in WFLAT


def test_the_secondary_fit_is_reported_as_uninformative(result):
    sec, a = result["secondary"], result["arms"]
    k = sec["per_gate_rate"]
    fitted = [1 - (1 - k) ** a[f"reps{r}_cz"]["two_qubit_gates"] for r in (1, 2)]
    assert f"**{k:.2%}** per gate" in WFLAT
    assert f"puts them at {fitted[0]:.3f} and {fitted[1]:.3f}, and they measured 0.2416 and 0.2498" in WFLAT
    r1, r2 = sec["rzz"]["reps1"], sec["rzz"]["reps2"]
    assert (r1["side"], r2["side"]) == ("above", "below")
    assert (f"above its prediction ({r1['observed']:.4f} against {r1['predicted']:.3f}) and the reps=2 "
            f"arm below ({r2['observed']:.4f} against {r2['predicted']:.3f})") in WFLAT
    assert "**The secondary fit is uninformative.**" in WFLAT
    assert "Neither placement means anything, and no other model was substituted." in WFLAT
    # "does not describe": the fit misses each cz arm by far more than that arm's standard error
    for r, f in zip((1, 2), fitted):
        arm = a[f"reps{r}_cz"]
        assert abs(f - arm["tvd_mean"]) > 5 * arm["tvd_sd"] / arm["n"] ** 0.5


def test_the_post_hoc_observation_and_its_pointer(result):
    a = result["arms"]
    assert (f"{a['reps1_cz']['tvd_mean']:.4f}", f"{a['reps2_cz']['tvd_mean']:.4f}") == ("0.2416", "0.2498")
    expected = 1 - (1 - power.PER_GATE) ** 109
    assert f"{expected:.2f}" == "0.53"
    assert "**One observation, post hoc and not registered.**" in WFLAT
    assert "46 and 109 gates, 0.2416 to 0.2498, where the per-gate estimate expected about 0.53" in WFLAT
    lessons = " ".join((ROOT / "docs" / "LESSONS.md").read_text().split())
    assert ("at 46 and 109 `cz` gates (0.2416 and 0.2498), a post hoc observation in "
            "[`results/hardware-run-fractional.md`]") in lessons


def test_the_limits_are_stated_and_the_writeup_is_short():
    assert "It does not show that one `rzz` is as clean as one `cz`" in WFLAT
    assert len(WRITEUP.read_text().splitlines()) <= 51


# --- the replication re-sends the first job's circuits ---------------------------

SAVED = eh.load_circuits(eh.PLANS["fractional"]["circuits"])


def test_the_replication_entry_differs_only_in_its_counts_file_and_in_resending():
    first, second = eh.PLANS["fractional"], eh.PLANS["fractional-replication"]
    assert {k for k in second if first.get(k) != second[k]} == {"counts", "resend"}
    assert set(second) - set(first) == {"resend"}


def test_the_saved_circuits_are_the_registered_ones_in_submission_order():
    assert len(SAVED) == 70
    assert eh.saved_circuit_mismatches(SAVED, submission_records(), DRYRUN) == []
    by_arm = {}
    for record, circuit in zip(submission_records(), SAVED):
        by_arm.setdefault((record["reps"], record["basis"]), []).append(circuit)
    assert all(all(c == group[0] for c in group) for group in by_arm.values())
    assert all(c.num_parameters == 0 and c.num_qubits == 156 for c in SAVED)


def test_the_saved_circuits_produce_the_ideal_distribution():
    """They are the circuits the analysis compares against, not merely the right size."""
    from qiskit import QuantumCircuit
    from qiskit.quantum_info import Statevector

    for reps, basis in [(1, "cz"), (1, "cz+rzz"), (2, "cz"), (2, "cz+rzz")]:
        index = next(i for i, r in enumerate(submission_records())
                     if (r["reps"], r["basis"]) == (reps, basis))
        circuit = SAVED[index]
        qubits = eh.circuit_summary(circuit)["qubits"]
        where = {q: i for i, q in enumerate(qubits)}
        small, clbit_of = QuantumCircuit(6), {}
        for inst in circuit.data:
            idx = [where[circuit.find_bit(q).index] for q in inst.qubits]
            if inst.operation.name == "measure":
                clbit_of[circuit.find_bit(inst.clbits[0]).index] = idx[0]
            elif inst.operation.name != "barrier":
                small.append(inst.operation, idx)
        probs = Statevector(small).probabilities()
        states = np.arange(64)
        measured = np.zeros(64)
        outcome = sum(((states >> clbit_of[c]) & 1) << c for c in range(6))
        np.add.at(measured, outcome, probs)
        assert eh.tv_distance(measured, power.ideal(reps)) < 1e-9


def test_the_saved_circuit_guard_catches_a_wrong_order_and_a_short_file():
    records = submission_records()
    assert any("depth" in p for p in eh.saved_circuit_mismatches(SAVED[::-1], records, DRYRUN))
    assert eh.saved_circuit_mismatches(SAVED[:-1], records, DRYRUN) == [
        "69 saved circuits for 70 records"]


def test_submit_resends_without_compiling_and_dry_runs_save_circuits():
    import inspect
    source = inspect.getsource(eh.run_submit)
    assert source.index('cfg.get("resend")') < source.index("compile_fractional(")
    assert source.index("saved_circuit_mismatches(") < source.index("sampler.run(")
    assert "save_circuits(circuits, cfg[\"circuits\"])" in source
    assert "**Amended 2026-12-20, before the replication.**" in FLAT
    assert "seventy circuits instead of recompiling" in FLAT


# --- the replication's counts and its lines in the write-up ---------------------

REPLICATION = json.loads(eh.PLANS["fractional-replication"]["counts"].read_text())


def test_the_replication_lines_are_the_analysis_of_its_counts(result):
    second = analysis.analyze(REPLICATION, PARAMS)
    assert second["complete"] and second["verdict"] == result["verdict"] == "RZZ BETTER"
    p2, p1 = second["pairs"][2], second["pairs"][1]
    assert (f"reps=2 gap **{p2['gap']:+.4f}** [{p2['low']:+.4f}, {p2['high']:+.4f}], reps=1 gap "
            f"{p1['gap']:+.4f} [{p1['low']:+.4f}, {p1['high']:+.4f}]") in WFLAT
    assert "**Replication, 2026-12-20: reproduced.**" in WFLAT
    assert REPLICATION["job_ids"] == ["dck0sccf4m3s73cfhch0"] and REPLICATION["job_ids"][0] in WFLAT
    assert REPLICATION["actual_qpu_seconds"] == 79.0 and "**79 QPU seconds**. RZZ BETTER again" in WFLAT
    # "the size did not": the two primary intervals are disjoint
    assert result["pairs"][2]["high"] < p2["low"]
    assert "the two reps=2 intervals do not overlap" in WFLAT
    a = second["arms"]
    assert f"{a['reps1_cz']['tvd_mean']:.4f} to {a['reps2_cz']['tvd_mean']:.4f}" in WFLAT
    assert a["reps2_cz"]["tvd_mean"] - a["reps1_cz"]["tvd_mean"] > 0.02


def test_the_replication_flew_the_first_jobs_circuits_in_a_later_calibration():
    assert [(r["reps"], r["basis"], r["replicate"], r["two_qubit_gates"], r["depth"], r["shots"])
            for r in REPLICATION["results"]] == [
           (r["reps"], r["basis"], r["replicate"], r["two_qubit_gates"], r["depth"], r["shots"])
            for r in COUNTS["results"]]
    assert REPLICATION["layout"] == COUNTS["layout"] and REPLICATION["backend"] == COUNTS["backend"]
    assert (REPLICATION["backend_calibration"]["last_update_date"]
            > COUNTS["backend_calibration"]["last_update_date"])
    ledger = (ROOT / "docs" / "PREDICTIONS.md").read_text()
    assert "Replication: reproduced, +0.0682 [+0.0613, +0.0751]" in ledger


# --- the post hoc note: five further measures, both jobs -------------------------

MEASURES = [analysis.post_hoc_measures(COUNTS, PARAMS),
            analysis.post_hoc_measures(REPLICATION, PARAMS)]
#: +1 where a larger value is better, -1 where a smaller one is.
BETTER = {"tvd": -1, "cross_entropy": 1, "hellinger": 1, "top8": 1, "feasible": 1, "energy": -1}


def favors(job: dict, reps: int, measure: str) -> str:
    edge = BETTER[measure] * (job[f"reps{reps}_cz+rzz"][measure] - job[f"reps{reps}_cz"][measure])
    return "rzz" if edge > 0 else "cz"


def test_the_post_hoc_note_quotes_the_computed_measures():
    cells = [f"{job['reps2_cz+rzz'][m]:.{d}f} against {job['reps2_cz'][m]:.{d}f}"
             for m, d in (("hellinger", 4), ("cross_entropy", 3), ("top8", 3)) for job in MEASURES]
    assert (f"Hellinger fidelity ({cells[0]}, then {cells[1]}) favor RZZ, while linear cross-entropy "
            f"fidelity ({cells[2]}, then {cells[3]}) and mass on the ideal's eight likeliest states "
            f"({cells[4]}, then {cells[5]}) favor `cz`, as does mean energy narrowly.") in WFLAT
    assert "**Post hoc: which arm is better at reps=2 depends on the measure.**" in WFLAT
    assert "The registered verdict is unchanged." in WFLAT


def test_the_directions_the_note_states_hold_in_both_jobs():
    for job in MEASURES:
        assert [favors(job, 2, m) for m in ("tvd", "hellinger")] == ["rzz", "rzz"]
        assert [favors(job, 2, m) for m in ("cross_entropy", "top8", "energy")] == ["cz"] * 3
        assert {favors(job, 1, m) for m in BETTER} == {"rzz"}
    # feasible mass at reps=2 is left out of the note because the jobs disagree on it
    assert [favors(job, 2, "feasible") for job in MEASURES] == ["cz", "rzz"]


def test_the_post_hoc_tvd_is_the_registered_statistic(result):
    for name, row in MEASURES[0].items():
        assert row["tvd"] == pytest.approx(result["arms"][name]["tvd_mean"])
        assert row["feasible"] == pytest.approx(result["arms"][name]["feasibility"])


def test_cross_entropy_fidelity_is_zero_and_tvd_is_one_for_uniform_counts():
    """The normalizations, on counts that are exactly uniform."""
    record = submission_records()[0]
    for label, counts, want in (
        ("uniform", {format(i, "06b"): 64 for i in range(64)}, 0.0),
    ):
        fake = {"results": [{**{k: record[k] for k in ("T", "seed", "reps", "m", "encoding", "alpha",
                                                        "basis")}, "counts": counts}]}
        row = analysis.post_hoc_measures(fake, PARAMS)["reps2_cz"]
        assert row["cross_entropy"] == pytest.approx(want, abs=1e-12), label
        assert row["tvd"] == pytest.approx(1.0)

