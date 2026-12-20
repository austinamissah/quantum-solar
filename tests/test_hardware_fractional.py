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

