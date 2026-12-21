"""The direct platforms (IQM Resonance, Quantum Inspire), with a fake bridge. No network."""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import cross_vendor_run as run  # noqa: E402

STAGE = "direct-step-zero"
BLOCK = run.IQM_BLOCK


@pytest.fixture(autouse=True)
def unblocked(monkeypatch):
    """The other tests exercise the send path behind the block, with a fake bridge."""
    monkeypatch.setattr(run, "IQM_BLOCK", None)


def grid_calibration(rows=3, columns=4, bad=()):
    """A small made-up device: a grid, every figure different, optional bad couplers."""
    names = [f"QB{i + 1}" for i in range(rows * columns)]
    cz = {}
    for r in range(rows):
        for c in range(columns):
            here = r * columns + c
            for there in ([here + 1] if c + 1 < columns else []) + ([here + columns] if r + 1 < rows else []):
                key = run.coupler(names[here], names[there])
                cz[key] = 0.2 if key in bad else 0.002 + 0.0001 * (here + there)
    return {"calibration_set_id": "set-1", "qubits": names, "cz_error": cz,
            "readout_error": {q: 0.01 + 0.001 * i for i, q in enumerate(names)},
            "source": {"cz": "made up", "readout": "made up"}}


class Bridge:
    """Stands in for both platforms and records every request."""

    def __init__(self, iqm_status="online", qi_status="idle", calibration=None):
        self.iqm_status, self.qi_status = iqm_status, qi_status
        self.calibration = calibration or grid_calibration()
        self.requests, self.jobs, self.strays, self.crash = [], {}, [], False
        self.set_now, self.seconds = "set-1", None

    def __call__(self, machine, request):
        self.requests.append((machine, request))
        action, iqm = request["action"], run.DIRECT[machine]["platform"] == "iqm"
        if action == "status":
            return ({"health": {"operational_status": self.iqm_status},
                     "calibration_set_id": self.set_now} if iqm else
                    {"status": self.qi_status, "limits": dict(run.QI_LIMITS), "messages": {}})
        if action == "calibration":
            return self.calibration
        if action == "validate":
            return {"calibration_set_id": "set-1"} if iqm else {"cqasm_sha256": "abc"}
        if action == "submit":
            assert request["send"] is True
            if self.crash:
                raise RuntimeError("lost the connection mid-submit")
            number = len(self.jobs) + 1
            self.jobs[str(number)] = machine
            return {"job_id": f"iqm-{number}"} if iqm else {"job_ids": [100 + number], "batch_job_id": 7}
        if action == "collect":
            timeline = ([] if self.seconds is None or not iqm else
                        [{"status": "execution_started", "timestamp": "2026-12-21 05:32:39+00:00"},
                         {"status": "execution_ended",
                          "timestamp": f"2026-12-21 05:32:{39 + self.seconds:09.6f}+00:00"}])
            return {"status": "DONE" if iqm else "completed", "counts": {"000111": 19, "100000": 1},
                    "link": "https://example.invalid/x?sig=1", "timeline": timeline}
        if action == "list":
            return {"batches": [{"batch_job_id": 7, "status": "finished", "created_on": "t",
                                 "job_ids": [102] + self.strays}]}
        raise AssertionError(action)

    def sent(self):
        return [r for _, r in self.requests if r["action"] == "submit"]


def test_the_dry_run_validates_and_sends_nothing(tmp_path, capsys):
    fake = Bridge()
    planned = run.run_direct(STAGE, call=fake, ledger_path=tmp_path / "l.json")
    assert fake.sent() == [] and not (tmp_path / "l.json").exists()
    assert {r["action"] for _, r in fake.requests} == {"status", "calibration", "validate"}
    assert [p["machine"] for p in planned] == ["IQM Emerald", "QI Tuna-9"]
    assert all(p["shots"] == 20 and p["refusals"] == [] for p in planned)
    assert "DRY RUN: nothing sent." in capsys.readouterr().out


def test_sending_needs_the_flag_and_records_the_vendors_job_id_at_once(tmp_path):
    fake, ledger = Bridge(), tmp_path / "l.json"
    run.run_direct(STAGE, yes_submit=True, call=fake, ledger_path=ledger)
    iqm, qi = json.loads(ledger.read_text())
    assert (iqm["job_id"], iqm["route"], iqm["provenance"]) == (
        "iqm-1", "IQM Resonance", "run through IQM Resonance")
    assert (qi["job_id"], qi["batch_job_id"], qi["route"]) == ("102", 7, "Quantum Inspire")
    assert len(fake.sent()) == 2 and all(r["send"] is True and r["shots"] == 20 for r in fake.sent())
    assert run.spent_so_far([iqm, qi]) == 0.0                # free: nothing toward the dollar cap


def test_iqm_options_are_set_explicitly_and_saved_with_the_job(tmp_path):
    fake, ledger = Bridge(), tmp_path / "l.json"
    run.run_direct(STAGE, ["IQM Emerald"], yes_submit=True, call=fake, ledger_path=ledger)
    registered = {"heralding_mode": "none", "dd_mode": "disabled", "active_reset_cycles": None}
    assert run.IQM_OPTIONS == registered
    (sent,) = fake.sent()
    assert sent["options"] == registered and sent["calibration_set_id"] == "set-1"
    entry = json.loads(ledger.read_text())[0]
    assert entry["options"] == registered and entry["calibration_set_id"] == "set-1"
    bridge = (ROOT / "scripts" / "cross_vendor_bridge_iqm.py").read_text()
    for field in ("heralding_mode=HeraldingMode(", "dd_mode=DDMode(", "active_reset_cycles=registered["):
        assert field in bridge


def test_iqm_step_zero_sends_one_job_and_stops(tmp_path):
    fake, ledger = Bridge(), tmp_path / "l.json"
    run.run_direct(STAGE, ["IQM Emerald"], yes_submit=True, call=fake, ledger_path=ledger)
    with pytest.raises(run.Refused, match="1 already recorded for IQM Emerald"):
        run.run_direct(STAGE, ["IQM Emerald"], yes_submit=True, call=fake, ledger_path=ledger)
    assert len(fake.sent()) == 1 and len(json.loads(ledger.read_text())) == 1
    with pytest.raises(run.Refused, match="not open yet"):
        run.run_direct("direct-main", yes_submit=True, call=fake, ledger_path=ledger)
    held = [{"machine": "IQM Emerald", "stage": "direct-main"}] * 10
    assert run.direct_refusals("IQM Emerald", "direct-main", held[:9], status="online") == []
    assert "would pass the 10 allowed" in run.direct_refusals(
        "IQM Emerald", "direct-main", held, status="online")[0]


def test_a_machine_that_is_not_ready_is_refused(tmp_path):
    for fake, machine, word in ((Bridge(iqm_status="maintenance"), "IQM Emerald", "maintenance"),
                                (Bridge(qi_status="calibrating"), "QI Tuna-9", "calibrating")):
        with pytest.raises(run.Refused, match=f"{machine} is {word}"):
            run.run_direct(STAGE, [machine], yes_submit=True, call=fake, ledger_path=tmp_path / "l.json")
        assert fake.sent() == [] and not (tmp_path / "l.json").exists()


def test_quantum_inspires_limits_are_respected():
    clear = dict(status="idle")
    assert run.direct_refusals("QI Tuna-9", "direct-main", [], sending=5, **clear) == []
    assert "5" in run.direct_refusals("QI Tuna-9", "direct-main", [], sending=6, **clear)[0]
    waiting = [{"machine": "QI Tuna-9", "stage": "other", "batch_job_id": k, "status": "planned"}
               for k in range(5)]
    assert "5 batches not yet finished" in run.direct_refusals(
        "QI Tuna-9", "direct-main", waiting, **clear)[0]
    finished = [{**w, "status": "completed"} for w in waiting]
    assert run.direct_refusals("QI Tuna-9", "direct-main", finished, **clear) == []
    assert "the limit is 300" in run.direct_refusals(
        "QI Tuna-9", "direct-main", [], seconds=301.0, **clear)[0]
    assert run.QI_LIMITS == {"max_jobs_per_batch_job": 5, "batchjobs_per_queue_limit": 5,
                             "job_execution_time_limit": 300.0}
    assert run.qi_seconds(run.tuna9_chain(), 20) < 1 < 300


def test_the_estimate_is_the_registered_formula_over_each_used_figure():
    calibration = {"cz_error": {"QB1__QB2": 0.01, "QB2__QB3": 0.02},
                   "readout_error": {"QB1": 0.03, "QB2": 0.04, "QB3": 0.05}}
    wire = {"ops": [{"name": "cz", "qubits": ["QB2", "QB1"]}, {"name": "cz", "qubits": ["QB2", "QB3"]},
                    {"name": "cz", "qubits": ["QB1", "QB2"]}, {"name": "r", "qubits": ["QB1"]},
                    {"name": "measure", "qubits": ["QB1"], "clbit": 0},
                    {"name": "measure", "qubits": ["QB3"], "clbit": 1}]}
    assert run.iqm_estimate(wire, calibration) == pytest.approx(
        1 - 0.99 * 0.98 * 0.99 * 0.97 * 0.95)


def test_the_selection_takes_the_lowest_estimate_then_the_fewest_gates():
    calibration = {"cz_error": {"QB1__QB2": 0.01, "QB3__QB4": 0.10},
                   "readout_error": {f"QB{k}": 0.0 for k in range(1, 5)}}

    def candidate(pair, gates):
        return {"ops": [{"name": "cz", "qubits": list(pair)}] * gates,
                "counts": {"cz": gates}, "qubits_used": sorted(pair)}

    # three gates on the good coupler beat one on the bad one: the estimate, not the count
    chosen = run.iqm_select(calibration, {0: candidate(("QB3", "QB4"), 1), 1: candidate(("QB1", "QB2"), 3)})
    assert (chosen["seed"], chosen["cz"], chosen["qubits"]) == (1, 3, ["QB1", "QB2"])
    assert chosen["estimate"] == pytest.approx(1 - 0.99 ** 3)
    flat = {"cz_error": {"QB1__QB2": 0.0, "QB3__QB4": 0.0}, "readout_error": calibration["readout_error"]}
    tie = run.iqm_select(flat, {5: candidate(("QB1", "QB2"), 4), 9: candidate(("QB3", "QB4"), 2),
                                7: candidate(("QB3", "QB4"), 2)})
    assert (tie["seed"], tie["cz"]) == (7, 2)                # equal estimates: fewest cz, then seed


def test_the_selection_avoids_a_bad_coupler_on_a_real_compile():
    calibration = grid_calibration(bad=("QB1__QB2", "QB2__QB3", "QB1__QB5"))
    chosen = run.iqm_select(calibration, seeds=range(20))
    assert chosen["candidates"] == 20 and len(chosen["qubits"]) == 6
    assert chosen["estimate"] == pytest.approx(run.iqm_estimate(chosen["circuit"], calibration))
    assert chosen["estimate"] == min(chosen["estimates"].values())
    assert set(chosen["circuit"]["counts"]) == {"r", "cz", "measure"}
    probabilities = run.outcome_probabilities(run.from_wire(chosen["circuit"]))
    assert np.abs(probabilities - run.plan.IDEAL).sum() < 1e-9
    chain = run.iqm_chain(calibration, chosen["qubits"])
    assert set(chain["qubits_used"]) <= set(chosen["qubits"])
    assert run.outcome_probabilities(run.from_wire(chain))[0b000111] == pytest.approx(1.0)


def test_the_tuna_9_chain_is_native_on_the_grid_and_gives_the_known_answer():
    wire = run.tuna9_chain()
    assert wire["qubits_used"] == run.TUNA9_QUBITS and wire["num_qubits"] == 9
    assert set(wire["counts"]) == {"x", "rz", "ry", "cz", "measure"} and wire["counts"]["cz"] == 4
    edges = {tuple(sorted(e)) for e in run.TUNA9_EDGES}
    assert all(tuple(sorted(op["qubits"])) in edges for op in wire["ops"] if op["name"] == "cz")
    assert all(abs(p / run.ANGLE_STEP - round(p / run.ANGLE_STEP)) < 1e-9
               for op in wire["ops"] for p in op.get("params", []))
    assert not {3, 7} & {q for op in wire["ops"] for q in op["qubits"]}
    assert run.outcome_probabilities(run.from_wire(wire))[int(run.CHAIN_EXPECTED, 2)] == pytest.approx(1.0)
    # the main circuit goes through the same translation and stays the rounded circuit
    main = run.tuna9_native(run.tuna9_circuit()[0])
    assert main["counts"]["cz"] == 43 and "h" not in main["counts"]
    rounded = run.outcome_probabilities(run.rounded_circuit())
    assert np.abs(run.outcome_probabilities(run.from_wire(main)) - rounded).sum() < 1e-9


def test_the_read_back_reports_bit_order_and_saves_no_link(tmp_path):
    fake, ledger = Bridge(), tmp_path / "l.json"
    run.run_direct(STAGE, yes_submit=True, call=fake, ledger_path=ledger)
    jobs = run.run_direct_collect(STAGE, call=fake, ledger_path=ledger, results_dir=tmp_path)
    assert [j["job_id"] for j in jobs] == ["iqm-1", "102"] and len(fake.sent()) == 2
    assert all(j["bit_order"] == {"verdict": "as expected", "top": "000111", "share": 0.95} for j in jobs)
    assert [e["status"] for e in json.loads(ledger.read_text())] == ["DONE", "completed"]
    saved = (tmp_path / "cross_vendor_direct_step_zero.json").read_text()
    assert "example.invalid" not in saved and '"000111": 19' in saved
    assert run.bit_order({"111000": 20})["verdict"] == "reversed"
    assert run.bit_order({"010101": 20})["verdict"] == "unclear"
    assert run.bit_order({})["verdict"] == "no counts"


def test_the_bridges_send_only_on_request_and_never_show_the_token():
    for name in ("cross_vendor_bridge_iqm.py", "cross_vendor_bridge_qi.py"):
        source = (ROOT / "scripts" / name).read_text()
        checks, sends = source.split('request.get("send") is not True'), source.count(".run(")
        assert len(checks) - 1 == sends >= 1 and ".run(" not in checks[0]
        assert all(part.count(".run(") == 1 for part in checks[1:])           # a check before every send
    iqm = (ROOT / "scripts" / "cross_vendor_bridge_iqm.py").read_text()
    assert '.replace(secret, "<token>")' in iqm and "print(token" not in iqm and "os.environ" not in iqm
    assert "create_circuit_job_definition(" in iqm           # validation builds, and sends nothing
    main = (ROOT / "scripts" / "cross_vendor_run.py").read_text()
    assert main.count('"send": True') == 4 and "IQM_TOKEN" not in main


def test_a_crash_mid_submit_leaves_a_line_and_the_read_back_finds_the_stray_job(tmp_path, capsys):
    fake, ledger = Bridge(), tmp_path / "l.json"
    fake.crash = True
    with pytest.raises(RuntimeError):
        run.run_direct(STAGE, ["QI Tuna-9"], yes_submit=True, call=fake, ledger_path=ledger)
    (entry,) = json.loads(ledger.read_text())
    assert "about_to_submit" in entry and "job_id" not in entry
    fake.crash = False
    with pytest.raises(run.Refused, match="1 already recorded"):          # no blind second send
        run.run_direct(STAGE, ["QI Tuna-9"], yes_submit=True, call=fake, ledger_path=ledger)
    fake.strays = [555]
    jobs = run.run_direct_collect(STAGE, call=fake, ledger_path=ledger, results_dir=tmp_path)
    assert jobs[0]["status"] == "no vendor job ID recorded"
    saved = json.loads((tmp_path / "cross_vendor_direct_step_zero.json").read_text())
    assert {j["job_id"] for j in saved["unrecorded"]} == {"102", "555"}
    assert "NOT IN THE RECORD: Quantum Inspire job 555" in capsys.readouterr().out


def test_the_record_is_written_before_the_job_is_sent(tmp_path):
    fake, ledger = Bridge(), tmp_path / "l.json"
    seen = []
    original = fake.__call__

    def watching(machine, request):
        if request["action"] == "submit":
            seen.append(json.loads(ledger.read_text())[-1])
        return original(machine, request)

    run.run_direct(STAGE, yes_submit=True, call=watching, ledger_path=ledger)
    assert len(seen) == 2 and all("about_to_submit" in e and "job_id" not in e for e in seen)
    assert all("job_id" in e for e in json.loads(ledger.read_text()))



# --- the main arms: Tuna-9 in two batches, ibm_kingston in one job ------------------------

class MainBridge(Bridge):
    """Returns the pinned cQASM hash on validation and one job ID a copy on submit."""

    def __init__(self, sha=None, **kwargs):
        super().__init__(**kwargs)
        self.sha = sha or json.loads(run.PINNED.read_text())["tuna9"]["sha256"]

    def __call__(self, machine, request):
        if request["action"] == "validate":
            self.requests.append((machine, request))
            return {"cqasm_sha256": self.sha}
        if request["action"] == "submit":
            self.requests.append((machine, request))
            assert request["send"] is True
            start = 1000 * len(self.sent())
            return {"batch_job_id": 50 + len(self.sent()),
                    "job_ids": [start + k for k in range(request["copies"])]}
        return super().__call__(machine, request)


def test_tuna_9s_main_arm_is_ten_replicates_in_two_batches_of_five(tmp_path, capsys):
    fake, ledger = MainBridge(), tmp_path / "l.json"
    assert run.run_tuna9_main(call=fake, ledger_path=ledger) == []           # the dry run
    assert fake.sent() == [] and not ledger.exists()
    run.run_tuna9_main(yes_submit=True, call=fake, ledger_path=ledger)
    entries = json.loads(ledger.read_text())
    assert [r["copies"] for r in fake.sent()] == [5, 5] and all(r["shots"] == 998 for r in fake.sent())
    assert [e["replicate"] for e in entries] == list(range(1, 11))
    assert [e["batch"] for e in entries] == [1] * 5 + [2] * 5
    assert len({e["job_id"] for e in entries}) == 10 and {e["batch_job_id"] for e in entries} == {51, 52}
    assert all(e["stage"] == "direct-main" and e["list_price"] == 0.0 and "about_to_submit" in e
               for e in entries)
    with pytest.raises(run.Refused, match="would pass the 10 allowed"):       # never an eleventh
        run.run_tuna9_main(yes_submit=True, call=fake, ledger_path=ledger)
    assert len(fake.sent()) == 2


def test_tuna_9s_main_arm_is_refused_off_the_pin_or_when_the_machine_is_busy(tmp_path):
    for fake, word in ((MainBridge(sha="0" * 64), "not the pinned one"),
                       (MainBridge(qi_status="calibrating"), "QI Tuna-9 is calibrating"),
                       (MainBridge(qi_status="offline"), "QI Tuna-9 is offline")):
        with pytest.raises(run.Refused, match=word):
            run.run_tuna9_main(yes_submit=True, call=fake, ledger_path=tmp_path / "l.json")
        assert fake.sent() == [] and not (tmp_path / "l.json").exists()
    assert MainBridge(qi_status="executing") and run.direct_refusals(
        "QI Tuna-9", "direct-main", [], sending=5, status="executing") == []


class Ibm:
    """A stand-in for IBM's service, backend and sampler."""

    def __init__(self, operational=True, remaining=442, status="QUEUED"):
        self.operational, self.remaining, self.job_status = operational, remaining, status
        self.name, self.submitted, self.options_seen = "ibm_kingston", [], None
        self.options = type("O", (), {})()
        self.options.dynamical_decoupling = type("D", (), {"enable": None})()
        self.options.twirling = type("T", (), {"enable_gates": None, "enable_measure": None})()

    def connect(self):
        return self, self, lambda mode: self

    def usage(self):
        return {"usage_remaining_seconds": self.remaining}

    def status(self):
        return self.job_status if self.submitted and self._as_job else type(
            "S", (), {"operational": self.operational})()

    _as_job = False

    def properties(self):
        return None

    def run(self, pubs):
        self.submitted.append(pubs)
        self.options_seen = (self.options.dynamical_decoupling.enable,
                             self.options.twirling.enable_gates, self.options.twirling.enable_measure)
        return self

    def job_id(self):
        return "ibm-job-1"

    def job(self, job_id):
        assert job_id == "ibm-job-1"
        self._as_job = True
        return self

    def result(self):
        raise AssertionError("counts were read")


def test_ibms_two_arms_go_as_one_job_alternating_only_with_the_flag(tmp_path):
    fake, ledger = Ibm(), tmp_path / "l.json"
    run.run_ibm_main(connect=fake.connect, ledger_path=ledger)
    assert fake.submitted == [] and not ledger.exists()
    run.run_ibm_main(yes_submit=True, connect=fake.connect, ledger_path=ledger)
    (pubs,), (entry,) = fake.submitted, json.loads(ledger.read_text())
    circuits, order, hashes, problems = run.ibm_main_circuits()
    assert problems == [] and len(pubs) == 20 and all(shots == 998 for _, _, shots in pubs)
    assert order[:4] == [("registered", 1), ("rounded", 1), ("registered", 2), ("rounded", 2)]
    assert all(pub[0] == circuits[arm] for pub, (arm, _) in zip(pubs, order))
    assert circuits["registered"] != circuits["rounded"]
    assert fake.options_seen == (False, False, False)                         # no mitigation, set explicitly
    assert (entry["job_id"], entry["stage"], entry["sha256"]) == ("ibm-job-1", "ibm-main", hashes)
    assert hashes["rounded"] == run.IBM_ROUNDED_SHA256 and "about_to_submit" in entry
    with pytest.raises(run.Refused, match="already recorded"):
        run.run_ibm_main(yes_submit=True, connect=fake.connect, ledger_path=ledger)
    assert len(fake.submitted) == 1


def test_ibms_job_is_refused_on_a_hash_mismatch_a_down_machine_or_too_little_time(tmp_path, monkeypatch):
    ledger = tmp_path / "l.json"
    for fake, word in ((Ibm(operational=False), "not operational"), (Ibm(remaining=10), "QPU s needed"),
                       (Ibm(remaining=None), "QPU s needed")):
        with pytest.raises(run.Refused, match=word):
            run.run_ibm_main(yes_submit=True, connect=fake.connect, ledger_path=ledger)
        assert fake.submitted == [] and not ledger.exists()
    monkeypatch.setattr(run, "IBM_ROUNDED_SHA256", "0" * 64)
    fake = Ibm()
    with pytest.raises(run.Refused, match="the rounded circuit file is not the registered one"):
        run.run_ibm_main(yes_submit=True, connect=fake.connect, ledger_path=ledger)
    assert fake.submitted == [] and not ledger.exists()


def test_a_status_read_touches_no_counts(tmp_path):
    fake, ledger = Ibm(status="DONE"), tmp_path / "l.json"
    run.run_ibm_main(yes_submit=True, connect=fake.connect, ledger_path=ledger)
    assert run.run_ibm_collect(counts=False, connect=fake.connect, ledger_path=ledger,
                               out=tmp_path / "c.json") == {"status": "DONE"}
    assert not (tmp_path / "c.json").exists()
    bridge, direct = MainBridge(), tmp_path / "d.json"
    run.run_tuna9_main(yes_submit=True, call=bridge, ledger_path=direct)
    run.run_direct_collect("direct-main", call=bridge, ledger_path=direct, results_dir=tmp_path, counts=False)
    asked = [r for _, r in bridge.requests if r["action"] == "collect"]
    assert len(asked) == 10 and all(r["counts"] is False for r in asked)
    assert not (tmp_path / "cross_vendor_direct_main.json").exists()
    for name in ("cross_vendor_bridge_iqm.py", "cross_vendor_bridge_qi.py"):
        assert 'request.get("counts", True)' in (ROOT / "scripts" / name).read_text()


# --- exploratory diagnostics on Tuna-9 ---------------------------------------------------

class DiagnosticBridge(Bridge):
    def __call__(self, machine, request):
        if request["action"] == "submit":
            self.requests.append((machine, request))
            assert request["send"] is True
            start = 100 * len(self.sent())
            return {"batch_job_id": 70 + len(self.sent()),
                    "job_ids": [start + k for k in range(len(request["circuits"]))]}
        return super().__call__(machine, request)


def test_the_diagnostics_are_sixteen_small_circuits_on_the_grid_with_known_answers():
    circuits = run.tuna9_diagnostics()
    assert len(circuits) == 16 == run.DIRECT_STAGES["direct-diagnostic"]["replicates"]
    assert run.DIRECT_STAGES["direct-diagnostic"]["shots"] == 200
    stray, convention = circuits[:12], circuits[12:]
    assert {(tuple(c["coupler"]), c["tested"]) for c in stray} == {
        (pair, q) for pair in run.TUNA9_USED_COUPLERS for q in pair}
    used = {tuple(sorted(op["qubits"])) for op in run.tuna9_native(run.tuna9_circuit()[0])["ops"]
            if op["name"] == "cz"}
    assert used == set(run.TUNA9_USED_COUPLERS)
    for c in stray:
        names = [op["name"] for op in c["wire"]["ops"]]
        assert names == ["ry", "cz", "ry", "measure", "measure"] and c["expected_outcome"] == "00"
        assert c["expected_share_of_ones"] == pytest.approx(0.0, abs=1e-12)
    assert [round(c["expected_share_of_ones"], 3) for c in convention] == [0.25, 0.0, 0.5, 1.0]
    once = convention[0]["share_of_ones_if"]
    assert round(once["sign reversed"], 2) == 0.75 and round(once["rotation ignored"], 2) == 0.5
    assert len({round(v, 3) for v in once.values()} | {0.25}) == 5          # every reading is distinguishable
    assert all(abs(p / run.ANGLE_STEP - round(p / run.ANGLE_STEP)) < 1e-9
               for c in circuits for op in c["wire"]["ops"] for p in op.get("params", []))
    assert not {3, 7} & {q for c in circuits for op in c["wire"]["ops"] for q in op["qubits"]}


def test_the_diagnostics_write_expectations_first_and_send_only_with_the_flag(tmp_path):
    fake, ledger, out = DiagnosticBridge(), tmp_path / "l.json", tmp_path / "d.json"
    assert run.run_tuna9_diagnostic(call=fake, ledger_path=ledger, out=out) == []
    assert fake.sent() == [] and not ledger.exists()
    assert len(json.loads(out.read_text())["circuits"]) == 16                # expectations exist unsent
    run.run_tuna9_diagnostic(yes_submit=True, call=fake, ledger_path=ledger, out=out)
    entries = json.loads(ledger.read_text())
    assert [len(r["circuits"]) for r in fake.sent()] == [5, 5, 5, 1]
    assert all(r["shots"] == 200 for r in fake.sent()) and len(entries) == 16
    assert [e["replicate"] for e in entries] == list(range(1, 17))
    assert all(e["stage"] == "direct-diagnostic" and "exploratory" in e["provenance"] for e in entries)
    with pytest.raises(run.Refused):                                          # never a second set
        run.run_tuna9_diagnostic(yes_submit=True, call=fake, ledger_path=ledger, out=out)
    assert len(fake.sent()) == 4
    busy = DiagnosticBridge(qi_status="calibrating")
    with pytest.raises(run.Refused, match="calibrating"):
        run.run_tuna9_diagnostic(yes_submit=True, call=busy, ledger_path=tmp_path / "m.json", out=out)
    assert busy.sent() == []


def test_the_diagnostic_report_reads_the_tested_bit(tmp_path):
    out = tmp_path / "d.json"
    run.run_tuna9_diagnostic(call=DiagnosticBridge(), ledger_path=tmp_path / "l.json", out=out)
    jobs = [{"replicate": 1, "job_id": "a", "counts": {"00": 150, "01": 40, "10": 10}},
            {"replicate": 13, "job_id": "b", "counts": {"0": 150, "1": 50}}]
    (tmp_path / "c.json").write_text(json.dumps({"jobs": jobs}))
    (tmp_path / "p.json").write_text(json.dumps({"c": {"phases_degrees": {"(0, 1):0": 90.0}}}))
    rows = run.tuna9_diagnostic_report(expectations=out, posthoc=tmp_path / "p.json", collected=tmp_path / "c.json")
    assert rows[0]["observed"] == 0.2 and rows[0]["partner_ones"] == 0.05
    assert rows[0]["fit_implies"] == pytest.approx(0.5) and rows[12]["observed"] == 0.25
    assert "observed" not in rows[1]


# --- IQM Emerald's main arm ----------------------------------------------------------------

def iqm_pinned(tmp_path, set_id="set-1"):
    wire = {"ops": [{"name": "cz", "qubits": ["QB1", "QB2"]}], "counts": {"cz": 1}, "clbits": 6,
            "qubits_used": ["QB1", "QB2"]}
    path = tmp_path / "pinned.json"
    path.write_text(json.dumps({"iqm": {"calibration_set_id": "old", "circuit": wire},
                                "iqm_reselected": {"calibration_set_id": set_id, "circuit": wire,
                                                   "sha256": run.wire_sha256(wire), "qubits": wire["qubits_used"],
                                                   "gates": wire["counts"]}}))
    return path


def iqm_main(fake, tmp_path, pinned, send=True):
    return run.run_iqm_main(yes_submit=send, call=fake, ledger_path=tmp_path / "ledger.json", pinned_path=pinned)


def test_iqm_main_sends_one_replicate_then_the_rest_once_its_cost_is_read(tmp_path):
    fake, pinned, ledger = Bridge(), iqm_pinned(tmp_path), tmp_path / "ledger.json"
    ledger.write_text("[]")
    fake.seconds = 1.4
    assert iqm_main(fake, tmp_path, pinned, send=False) == [] and fake.sent() == []       # a dry run sends nothing
    first = iqm_main(fake, tmp_path, pinned)
    assert [e["replicate"] for e in first] == [1] and len(fake.sent()) == 1
    assert fake.sent()[0]["options"] == run.IQM_OPTIONS and fake.sent()[0]["shots"] == 998
    with pytest.raises(run.Refused, match="replicate 1 has not read back"):
        iqm_main(fake, tmp_path, pinned)
    run.run_direct_collect("direct-main", call=fake, ledger_path=ledger, results_dir=tmp_path, counts=False)
    entry = json.loads(ledger.read_text())[0]
    assert entry["runtime_seconds"] == pytest.approx(1.4) and entry["credits"] == 1.5     # two started seconds
    rest = iqm_main(fake, tmp_path, pinned)
    assert [e["replicate"] for e in rest] == list(range(2, 11)) and len(fake.sent()) == 10
    assert all(e["projected_credits"] == 1.5 and e["job_id"] for e in rest)
    with pytest.raises(run.Refused, match="10 of 10 replicates are already in the record"):
        iqm_main(fake, tmp_path, pinned)


def test_iqm_main_sends_only_what_fits_under_the_credit_cap():
    done = lambda credits: [{"credits": credits}]  # noqa: E731
    assert run.iqm_allowance([]) == 1
    assert run.iqm_allowance(done(1.5)) == 10                # 15 credits for ten
    assert run.iqm_allowance(done(2.25)) == 8                # ten would be 22.5; eight are 18
    assert run.iqm_allowance(done(3.75)) == 5                # 18.75
    with pytest.raises(run.Refused, match="INCOMPLETE"):
        run.iqm_allowance(done(4.5))                         # only four fit
    assert run.iqm_credits(0.035) == 0.75 and run.iqm_credits(2.0) == 1.5


def test_iqm_main_refuses_a_changed_calibration_set_and_a_crash_leaves_a_line(tmp_path):
    fake, pinned, ledger = Bridge(), iqm_pinned(tmp_path), tmp_path / "ledger.json"
    ledger.write_text("[]")
    fake.set_now = "set-2"
    with pytest.raises(run.Refused, match="the calibration set is now set-2"):
        iqm_main(fake, tmp_path, pinned)
    assert fake.sent() == [] and json.loads(ledger.read_text()) == []
    fake.set_now, fake.crash = "set-1", True
    with pytest.raises(RuntimeError):
        iqm_main(fake, tmp_path, pinned)
    (line,) = json.loads(ledger.read_text())
    assert "about_to_submit" in line and "job_id" not in line


def test_every_iqm_submission_is_refused_while_the_block_stands(tmp_path, monkeypatch):
    import cross_vendor_bridge_iqm as bridge

    assert BLOCK and BLOCK == bridge.IQM_BLOCK
    monkeypatch.setattr(run, "IQM_BLOCK", BLOCK)
    fake, ledger = Bridge(), tmp_path / "ledger.json"
    ledger.write_text("[]")
    with pytest.raises(run.Refused, match="blocked by the account owner"):
        iqm_main(fake, tmp_path, iqm_pinned(tmp_path))
    with pytest.raises(run.Refused, match="blocked by the account owner"):
        run.run_direct(STAGE, ["IQM Emerald"], yes_submit=True, call=fake, ledger_path=ledger)
    with pytest.raises(run.Refused, match="blocked by the account owner"):         # through Open Quantum
        run.run_stage("step-zero", ["IQM Emerald"], quote=False, yes_spend_money=True, ledger_path=ledger)
    assert fake.sent() == [] and json.loads(ledger.read_text()) == []
    monkeypatch.setattr(bridge, "backend_for", lambda alias: pytest.fail("reached the platform"))
    with pytest.raises(SystemExit, match="blocked by the account owner"):
        bridge.handle({"action": "submit", "send": True, "alias": "emerald"})


def test_a_billed_cost_is_not_replaced_by_an_estimate(tmp_path):
    fake, ledger = Bridge(), tmp_path / "ledger.json"
    fake.seconds = 1.4
    ledger.write_text(json.dumps([{"machine": "IQM Emerald", "stage": "direct-main", "job_id": "iqm-1", "replicate": 1,
                                   "runtime_seconds": 90, "credits": 67.5, "credits_basis": run.IQM_BILLED}]))
    run.run_direct_collect("direct-main", call=fake, ledger_path=ledger, results_dir=tmp_path)
    assert json.loads(ledger.read_text())[0]["credits"] == 67.5
