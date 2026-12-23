"""The cross-vendor analysis on synthetic counts. No hardware data is read here."""
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import cross_vendor_analysis as analysis  # noqa: E402

IDEAL = analysis.ideals()
UNIFORM = np.full(64, 1 / 64)


def tables(circuit, eps, n, seed, shots=998):
    """``n`` count tables from the circuit's ideal mixed with uniform at ``eps``."""
    rng = np.random.default_rng(seed)
    p = (1 - eps) * IDEAL[circuit] + eps * UNIFORM
    return [{format(i, "06b"): int(c) for i, c in enumerate(rng.multinomial(shots, p)) if c}
            for _ in range(n)]


def run_with(**arms):
    names = {"ibm": "ibm_kingston registered", "ibm_rounded": "ibm_kingston rounded",
             "tuna": "QI Tuna-9", "iqm": "IQM Emerald"}
    return analysis.analyze({names[key]: value for key, value in arms.items()})


def test_the_floors_and_levels_are_the_registered_ones():
    floors = analysis.floors(IDEAL)
    assert round(floors["registered"], 4) == 0.2206 and round(floors["rounded"], 4) == 0.2227
    assert analysis.FLOOR_LEVEL == 0.95 and analysis.PAIR_LEVEL == pytest.approx(0.99)
    assert analysis.ARMS["QI Tuna-9"] == {"circuit": "rounded", "needs": 10, "against": "ibm_kingston rounded"}
    assert analysis.ARMS["IQM Emerald"] == {"circuit": "registered", "needs": 5,
                                            "against": "ibm_kingston registered"}


def test_a_perfect_machine_is_at_floor_and_a_noisy_one_above_it():
    result = run_with(ibm=tables("registered", 0.0, 10, 1), ibm_rounded=tables("rounded", 0.20, 10, 2))
    perfect, noisy = result["arms"]["ibm_kingston registered"], result["arms"]["ibm_kingston rounded"]
    assert perfect["verdict"] == "AT FLOOR" and perfect["low"] <= 0.2206 <= perfect["high"]
    assert noisy["verdict"] == "ABOVE FLOOR" and noisy["low"] > noisy["floor"]
    assert perfect["n"] == 10 and perfect["shots"] == [998]
    assert result["arms"]["QI Tuna-9"]["verdict"] == "not run"
    assert result["against_ibm"]["QI Tuna-9"]["verdict"] == "not run"
    assert analysis.floor_verdict(0.10, 0.15, 0.22).startswith("BELOW FLOOR")


def test_each_arm_is_scored_against_the_ideal_of_its_own_circuit():
    rounded = tables("rounded", 0.0, 10, 3)
    as_rounded = run_with(ibm_rounded=rounded)["arms"]["ibm_kingston rounded"]
    as_registered = run_with(ibm=rounded)["arms"]["ibm_kingston registered"]
    assert as_rounded["verdict"] == "AT FLOOR" and as_rounded["floor"] != as_registered["floor"]
    assert as_registered["mean"] > as_rounded["mean"]                       # the wrong ideal scores worse


@pytest.mark.parametrize("eps, verdict", [(0.10, "BETTER THAN IBM"), (0.30, "WORSE THAN IBM"),
                                          (0.20, "NO DETECTABLE DIFFERENCE")])
def test_the_comparison_with_ibm_gives_the_registered_words(eps, verdict):
    result = run_with(ibm_rounded=tables("rounded", 0.20, 10, 4), tuna=tables("rounded", eps, 10, 5),
                      ibm=tables("registered", 0.20, 10, 6))
    pair = result["against_ibm"]["QI Tuna-9"]
    assert pair["verdict"] == verdict and pair["against"] == "ibm_kingston rounded"
    assert pair["level"] == pytest.approx(0.99) and pair["low"] < pair["gap"] < pair["high"]
    assert (pair["gap"] < 0) == (eps < 0.20) or verdict == "NO DETECTABLE DIFFERENCE"
    wider = analysis.welch_interval(result["arms"]["QI Tuna-9"]["tvd"],
                                    result["arms"]["ibm_kingston rounded"]["tvd"], level=0.95)
    assert pair["high"] - pair["low"] > wider[2] - wider[1]              # 99%, not 95%


def test_too_few_replicates_is_incomplete():
    result = run_with(ibm_rounded=tables("rounded", 0.20, 10, 4), tuna=tables("rounded", 0.05, 9, 5),
                      ibm=tables("registered", 0.20, 10, 6), iqm=tables("registered", 0.05, 4, 7))
    assert result["arms"]["QI Tuna-9"]["verdict"] == "INCOMPLETE"
    assert result["against_ibm"]["QI Tuna-9"]["verdict"] == "INCOMPLETE"
    assert result["against_ibm"]["IQM Emerald"]["verdict"] == "INCOMPLETE"
    five = run_with(ibm=tables("registered", 0.20, 10, 6), iqm=tables("registered", 0.05, 5, 7))
    assert five["against_ibm"]["IQM Emerald"]["verdict"] == "BETTER THAN IBM"
    assert five["against_ibm"]["IQM Emerald"]["against"] == "ibm_kingston registered"


def test_the_secondaries_are_one_for_the_ideal_and_fall_with_noise():
    p = IDEAL["registered"]
    exact = analysis.measures(p, p)
    assert exact["tvd"] == 0 and exact["cross_entropy"] == pytest.approx(1) and exact["hellinger"] == pytest.approx(1)
    assert exact["top8"] == pytest.approx(np.sort(p)[-8:].sum())
    flat = analysis.measures(UNIFORM, p)
    assert flat["tvd"] == pytest.approx(1) and flat["cross_entropy"] == pytest.approx(0)
    assert flat["top8"] == pytest.approx(8 / 64) and flat["hellinger"] < 1
    result = run_with(ibm=tables("registered", 0.0, 10, 1), iqm=tables("registered", 0.3, 10, 2))
    clean, noisy = (result["arms"][k]["secondaries"] for k in ("ibm_kingston registered", "IQM Emerald"))
    assert all(clean[key] > noisy[key] for key in ("cross_entropy", "hellinger", "top8"))


def test_ibms_two_arms_are_reported_side_by_side_without_a_verdict():
    result = run_with(ibm=tables("registered", 0.20, 10, 1), ibm_rounded=tables("rounded", 0.20, 10, 2))
    rounding = result["rounding_on_ibm"]
    assert "verdict" not in rounding and rounding["low"] < rounding["gap"] < rounding["high"]
    assert "ibm_kingston rounded" not in result["against_ibm"]
    assert run_with(ibm=tables("registered", 0.2, 10, 1))["rounding_on_ibm"] is None


def test_bit_order_and_malformed_outcomes():
    q = analysis.probabilities({"000111": 3, "100000": 1})
    assert q[0b000111] == 0.75 and q[32] == 0.25
    with pytest.raises(ValueError, match="six bits"):
        analysis.probabilities({"000000111": 5})
    mean, low, high = analysis.t_interval([1.0, 2.0, 3.0])
    assert mean == 2 and high - mean == pytest.approx(4.302652729911275 / np.sqrt(3))


RIGETTI = "Rigetti Cepheus-1-108Q through Open Quantum"


def test_the_write_up_states_the_recorded_results():
    import itertools
    import json
    from qiskit import qasm2
    import cross_vendor_iqm_posthoc as posthoc
    import cross_vendor_run as run

    text = " ".join((run.RESULTS / "hardware-run-cross-vendor.md").read_text().split()).replace("\u2212", "-")
    done = json.loads(analysis.OUT.read_text())
    assert done == json.loads(json.dumps(analysis.analyze(analysis.load())))     # the saved analysis is current
    pinned = json.loads(run.PINNED.read_text())
    ibm_circuits = run.ibm_main_circuits()[0]
    sent = qasm2.loads(run.pinned_main_qasm().decode()).count_ops()["cx"]
    gates = {"IQM Emerald": run.iqm_pin()["cz"], "QI Tuna-9": pinned["tuna9"]["gates"]["cz"],
             RIGETTI: f"{sent} as sent",
             **{f"ibm_kingston {arm}": ibm_circuits[arm].num_nonlocal_gates() for arm in run.IBM_ARMS}}
    for name, arm in done["arms"].items():
        machine = f"`{name.split()[0]}`" if name.startswith("ibm") else name
        if arm["verdict"] == "not run":                 # registered and waiting: listed, with no row
            assert name.removesuffix(" through Open Quantum") in text.split("**Not run:**")[1]
            continue
        row = (f"| {machine} | {arm['circuit']} ({gates[name]}) | {arm['mean']:.3f} [{arm['low']:.3f}, "
               f"{arm['high']:.3f}] | {arm['floor']:.3f} |")
        pair = done["against_ibm"].get(name)
        row += (f" {pair['gap']:+.3f} [{pair['low']:+.3f}, {pair['high']:+.3f}] | {arm['verdict']}, "
                f"{pair['verdict']} |" if pair else f" | {arm['verdict']} |")
        assert row in text, row
        assert arm["n"] == 10 and arm["shots"] == [998]
    rounding = done["rounding_on_ibm"]
    assert rounding["low"] < 0 < rounding["high"] and f"moved IBM by {rounding['gap']:+.3f}" in text
    ibm, iqm, rigetti, tuna = (done["arms"][n]["secondaries"]
                               for n in ("ibm_kingston registered", "IQM Emerald", RIGETTI, "QI Tuna-9"))
    for words, key in (("linear cross-entropy", "cross_entropy"), ("Hellinger fidelity", "hellinger")):
        assert ibm[key] > iqm[key] > rigetti[key] > tuna[key]
        assert f"{words} {ibm[key]:.3f}, {iqm[key]:.3f}, {rigetti[key]:.3f} and {tuna[key]:.3f}" in text
    order = [done["arms"][n]["mean"] for n in ("ibm_kingston registered", "IQM Emerald", RIGETTI, "QI Tuna-9")]
    assert order == sorted(order) and "IBM, IQM, Rigetti, Tuna-9" in text
    assert f"{iqm['top8']:.3f} against {ibm['top8']:.3f}" in text
    assert min(done["arms"]["QI Tuna-9"]["tvd"]) > 1
    found = posthoc.check()
    assert f"best-fitting order gives {found['tvd'][0]:.3f}, and both verdicts stand" in text
    billed = [e["credits"] for e in run.read_ledger() if e.get("route") == "IQM Resonance"]
    assert f"IQM billed {sum(billed):.2f} credits against 30, of which {max(billed):.2f} for one replicate" in text
    assert "ranks no vendor in general" in text and "On this circuit, on these days" in text
    # Rigetti: the one arm with a prediction, and what its worse-than-noise score is not
    pair = done["against_ibm"][RIGETTI]
    assert (pair["predicted"], pair["verdict"], pair["prediction"]) == ("WORSE THAN IBM", "WORSE THAN IBM", "held")
    assert "Rigetti's arm carried the one prediction, WORSE THAN IBM: **held**." in text
    assert not any("predicted" in p for name, p in done["against_ibm"].items() if name != RIGETTI)
    main = json.loads((run.RESULTS / "cross_vendor_main.json").read_text())["jobs"]
    assert len(main) == 10 and {j["status"] for j in main} == {"Completed"}
    assert {j["submitted"][:10] for j in main} == {"2026-12-22"} and "Rigetti's on 2026-12-22" in text
    assert min(done["arms"][RIGETTI]["tvd"]) > 1 and "worse than uniform noise too,** in all ten replicates" in text
    pooled = {}
    for job in main:
        for key, n in job["counts"].items():
            pooled[key] = pooled.get(key, 0) + n
    ideal = IDEAL["registered"]
    def score(order):
        table = {}
        for key, n in pooled.items():
            moved = "".join(key[i] for i in order)
            table[moved] = table.get(moved, 0) + n
        return analysis.measures(analysis.probabilities(table), ideal)["tvd"]
    orders = {order: score(order) for order in itertools.permutations(range(6))}
    registered = orders[tuple(range(6))]
    assert len(orders) == 720 and registered == min(orders.values())
    assert f"fits best of all 720 ({registered:.3f} on the pooled counts)" in text
    shots = sum(pooled.values())
    ones = [sum(n for key, n in pooled.items() if key[i] == "1") / shots for i in range(6)]
    expected = [sum(ideal[x] for x in range(64) if format(x, "06b")[i] == "1") for i in range(6)]
    assert sum(o < e for o, e in zip(ones, expected)) == 5 and "five of the six qubits read 1 less often" in text
    assert sum(j["quote_credits"] for j in main) == 10
    assert "Rigetti's ten tasks took 10 of Open Quantum's 25 free credits" in text
    assert "**Not run:** AQT IBEX Q1 and IonQ Forte-1, through Open Quantum." in text


def test_open_quantum_main_counts_are_loaded_through_the_one_bit_order_function(tmp_path, monkeypatch):
    import json

    monkeypatch.setattr(analysis.run, "RESULTS", tmp_path)
    monkeypatch.setattr(analysis.run, "IBM_COUNTS", tmp_path / "none.json")
    (tmp_path / "cross_vendor_main.json").write_text(json.dumps({"jobs": [
        {"machine": "Rigetti Cepheus-1-108Q", "short_code": "rigetti:cepheus-1-108q", "replicate": 1,
         "output": {"111000": 16, "111010": 3, "011000": 1}}]}))
    loaded = analysis.load()
    assert loaded == {"Rigetti Cepheus-1-108Q through Open Quantum": [{"000111": 16, "010111": 3, "000110": 1}]}
    assert analysis.probabilities(loaded["Rigetti Cepheus-1-108Q through Open Quantum"][0])[0b000111] == 0.8
    monkeypatch.setattr(analysis.run, "open_quantum_counts", lambda counts, code: {"000000": 20})
    assert analysis.load()["Rigetti Cepheus-1-108Q through Open Quantum"] == [{"000000": 20}]


def test_rigettis_arm_is_registered_against_ibm_with_its_prediction_judged():
    name = "Rigetti Cepheus-1-108Q through Open Quantum"
    assert analysis.ARMS[name] == {"circuit": "registered", "needs": 10, "against": "ibm_kingston registered",
                                   "predicted": "WORSE THAN IBM"}
    ibm = tables("registered", 0.2, 10, 1)
    idle = analysis.analyze({"ibm_kingston registered": ibm})
    assert idle["arms"][name]["verdict"] == "not run"
    assert idle["against_ibm"][name] == {"against": "ibm_kingston registered", "verdict": "not run",
                                         "predicted": "WORSE THAN IBM"}
    worse = analysis.analyze({"ibm_kingston registered": ibm, name: tables("registered", 0.6, 10, 2)})
    assert worse["against_ibm"][name]["verdict"] == "WORSE THAN IBM" and worse["against_ibm"][name]["prediction"] == "held"
    better = analysis.analyze({"ibm_kingston registered": ibm, name: tables("registered", 0.0, 10, 3)})
    assert better["against_ibm"][name]["verdict"] == "BETTER THAN IBM" and better["against_ibm"][name]["prediction"] == "falsified"
    short = analysis.analyze({"ibm_kingston registered": ibm, name: tables("registered", 0.6, 9, 2)})
    assert short["against_ibm"][name]["verdict"] == "INCOMPLETE" and "prediction" not in short["against_ibm"][name]
    assert "prediction" not in worse["against_ibm"].get("IQM Emerald", {})


def test_the_at_a_glance_page_states_the_recorded_results_and_where_each_machine_stands():
    import json
    import cross_vendor_run as run

    raw = (run.ROOT / "docs" / "VENDORS.md").read_text()
    text = " ".join(raw.split())
    rows = {line.split("|")[1].strip(): [cell.strip() for cell in line.split("|")[2:-1]]
            for line in raw.splitlines() if line.startswith("| ") and "---" not in line}
    done = json.loads(analysis.OUT.read_text())
    scored = {"`ibm_kingston`": "ibm_kingston registered", "IQM Emerald": "IQM Emerald", "Tuna-9": "QI Tuna-9",
              "Rigetti Cepheus-1-108Q": RIGETTI}
    for label, name in scored.items():
        pair = done["against_ibm"].get(name, {})
        assert rows[label][1:4] == ["ran", f"{done['arms'][name]['mean']:.3f}", pair.get("verdict", "")]
        assert done["arms"][name]["n"] == 10 and done["arms"][name]["shots"] == [998]
    assert min(done["arms"][n]["mean"] for n in scored.values()) == done["arms"]["ibm_kingston registered"]["mean"]
    assert f"1.0 is uniform noise and {done['floors']['registered']:.3f} a perfect machine" in text
    assert all(min(done["arms"]["QI Tuna-9"]["tvd"]) > 1 for _ in [0]) and "worse than noise in every replicate" in text

    ledger = run.read_ledger()
    ibm = next(e for e in ledger if e["stage"] == "ibm-main")
    assert ibm["list_price"] == 0 and rows["`ibm_kingston`"][4] == "free, 8 QPU seconds"
    assert "Each is written up in" in (run.ROOT / "README.md").read_text()
    billed = [e["credits"] for e in ledger if e.get("route") == "IQM Resonance"]
    assert rows["IQM Emerald"][4] == f"{sum(billed):.2f} credits billed against 30 free"
    assert f"cost {max(billed):.2f} credits" in text
    direct = {j["machine"]: j["counts"] for j in json.loads((run.RESULTS / "cross_vendor_direct_step_zero.json").read_text())["jobs"]}
    assert direct["QI Tuna-9"] == {"000111": 20} and "right on 20 of 20 shots" in text

    # Open Quantum: every job the account holds, from the two read-back records
    step_zero = json.loads((run.RESULTS / "cross_vendor_step_zero.json").read_text())
    control = json.loads((run.RESULTS / "cross_vendor_control.json").read_text())
    main = json.loads((run.RESULTS / "cross_vendor_main.json").read_text())
    jobs = step_zero["jobs"] + control["jobs"] + main["jobs"]
    assert {e["job_id"] for e in ledger if e.get("provenance") == run.PROVENANCE} == {j["job_id"] for j in jobs}
    failed = [j for j in jobs if j["status"] == "Failed"]
    assert len(failed) == 7 and len({j["short_code"] for j in failed}) == 4
    assert all(j["message"] == "Edge component failed" and j["submitted"] < "2026-12-21" for j in failed)
    assert "failed seven test jobs on four machines on 2026-12-20, each refunded" in text
    completed = [j for j in jobs if j["status"] == "Completed"]
    spent = {code: sum(j["quote_credits"] for j in completed if j["short_code"] == code)
             for code in ("rigetti:cepheus-1-108q", "ionq:forte-ent")}
    assert {j["short_code"] for j in completed} == set(spent)
    assert rows["Rigetti Cepheus-1-108Q"][4] == f"{spent['rigetti:cepheus-1-108q']} of 25 free credits" and "25 free credits" in text
    assert not [j for j in jobs if j["status"] in run.ACTIVE_STATUSES]
    assert rows["IonQ Forte Enterprise"][1] == "known-answer test passed"
    assert rows["IonQ Forte Enterprise"][4] == f"{spent['ionq:forte-ent']} of 25 free credits"
    assert step_zero["balance_credits"] == main["balance_credits"] == 25 - sum(spent.values())
    aqt = [j for j in jobs if j["short_code"] == "aqt:ibex-q1"]
    assert [j["status"] for j in aqt] == ["Failed"] and rows["AQT IBEX Q1"][1] == "no job completed"
    bell = next(j for j in control["jobs"] if j["status"] == "Completed")
    assert bell["counts"]["00"] + bell["counts"]["11"] == 18 and sum(bell["counts"].values()) == 20
    assert "returned 00 or 11 on 18 of 20 shots" in text
    chain = next(j for j in step_zero["jobs"] if j["status"] == "Completed" and j["machine"].startswith("Rigetti"))
    assert chain["counts"]["000111"] == 16 and sum(chain["counts"].values()) == 20
    assert chain["bit_order_as_returned"]["verdict"] == "reversed" and "keyed with qubit 0 first" in text
    assert "its known-answer test was right on 16 of 20" in text
    ionq = next(j for j in step_zero["jobs"] if j["status"] == "Completed" and j["short_code"] == "ionq:forte-ent")
    assert ionq["counts"] == {"000111": 100} and ionq["bit_order_as_returned"]["verdict"] == "reversed"
    assert "IonQ's known-answer test was right on 100 of 100 shots; its arm is not open." in text

    # where the unscored arms stand: tied to the records, so a run cannot leave this page behind
    sent = [e for e in ledger if e["stage"] in ("main", "second-day")]
    assert {(e["machine"], e["stage"]) for e in sent} == {("Rigetti Cepheus-1-108Q", "main")} and len(sent) == 10
    pinned = json.loads(run.PINNED.read_text())
    arm = done["against_ibm"][RIGETTI]
    assert arm["prediction"] == "held" and min(done["arms"][RIGETTI]["tvd"]) > 1
    assert rows["Rigetti Cepheus-1-108Q"][5] == "worse than uniform noise; its prediction held"
    assert (f"with its prediction (estimate {pinned['rigetti:cepheus-1-108q']['estimate']:.3f} against IBM's "
            f"{pinned['ibm']['estimate']:.3f}) before it ran") in text
    assert max(e["submitted"] for e in ledger if e["stage"] == "ibm-main") < "2026-12-22" <= min(e["submitted"] for e in sent)
    assert "on 2026-12-21, Rigetti's on 2026-12-22" in text
    assert run.MAIN_OPEN == ("Rigetti Cepheus-1-108Q",)
    for caveat in ("this ranks no vendor in general", "on this circuit, on these days", "cause not established",
                   "whether the bill is correct is a question with IQM", "No second-day run has been made.",
                   "AQT's and IonQ's, reached through Open Quantum, have no score yet."):
        assert caveat in text, caveat
