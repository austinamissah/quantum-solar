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
    assert not cfg["counts"].exists(), "counts exist: the run happened; score the ledger row"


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

