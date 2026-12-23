"""The cross-vendor spending guard, with fake clients. No network, no credentials, no money."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import cross_vendor_power as plan  # noqa: E402
import cross_vendor_run as run  # noqa: E402


@pytest.fixture(autouse=True)
def unblocked(monkeypatch):
    monkeypatch.setattr(run, "IQM_BLOCK", None)              # the block has its own test


@pytest.fixture(autouse=True)
def no_sdk_needed(monkeypatch):
    """The guard is exercised with stand-in request types, so the SDK need not be installed."""
    monkeypatch.setattr(run, "_models", lambda: (NS, NS))


class Fake:
    """Management and scheduler in one: records every call that could cost money."""

    def __init__(self, balance=25, quote=1, active=0, accepting=True, plans=("Public", "Private")):
        self.balance, self.quote, self.active, self.accepting = balance, quote, active, accepting
        self.plans, self.created, self.uploads = plans, [], 0

    def list_user_organizations(self):
        return [NS(id="org")]

    def get_credit_balance(self, organization_id):
        return NS(spark_credits=self.balance, full_credits=0)

    def get_backend_class(self, code):
        return {"short_code": code}          # as on the platform: no availability here

    def list_backend_classes(self):
        return [NS(short_code=code, accepting_jobs=self.accepting, status="Online")
                for code in (*run.SHORT_CODE.values(), *run.FALLBACK.values())]

    def list_jobs(self, organization_id=None, status=None, limit=20, cursor=None):
        return NS(jobs=[NS()] * (self.active if status == "Running" else 0))

    def upload_job_input(self, file_content=None, file_path=None):
        self.uploads += 1
        return "upload"

    def prepare_job(self, preparation):
        self.last_preparation = preparation
        return NS(id="prep")

    def wait_for_preparation(self, preparation_id):
        return NS(quote=[NS(name=name, price=self.quote * (2 if name == "Private" else 1),
                            execution_plan_id=name.lower(),
                            queue_priorities=[NS(name="Standard", price_increase=0, queue_priority_id="std"),
                                              NS(name="Priority", price_increase=5, queue_priority_id="pri")])
                         for name in self.plans])

    def create_job(self, job):
        self.created.append(job)
        return NS(id=f"job{len(self.created)}")


def stage(fake, tmp_path, **kwargs):
    options = dict(quote=False, yes_spend_money=False)
    options.update(kwargs)
    return run.run_stage("step-zero", ["Rigetti Cepheus-1-108Q"], management=fake, scheduler=fake,
                         circuit_for=lambda task, code: run.step_zero_qasm(),
                         ledger_path=tmp_path / "ledger.json", **options)


def test_the_default_sends_nothing_at_all(tmp_path, capsys):
    fake = Fake()
    stage(fake, tmp_path)
    assert (fake.uploads, fake.created) == (0, []) and not (tmp_path / "ledger.json").exists()
    assert "PLAN ONLY: nothing sent." in capsys.readouterr().out


def test_quote_reads_a_quote_and_creates_no_job(tmp_path, capsys):
    fake = Fake(quote=3)
    tasks = stage(fake, tmp_path, quote=True)
    assert fake.uploads == 1 and fake.created == [] and not (tmp_path / "ledger.json").exists()
    assert tasks[0]["quote_credits"] == 3 and tasks[0]["balance_before"] == 25
    assert "QUOTES ONLY: no job created, nothing spent." in capsys.readouterr().out


def test_spending_needs_the_flag_and_writes_the_ledger(tmp_path):
    fake = Fake(quote=2)
    stage(fake, tmp_path, yes_spend_money=True)
    assert len(fake.created) == 1
    assert (fake.created[0].execution_plan_id, fake.created[0].queue_priority_id) == ("public", "std")
    entry = json.loads((tmp_path / "ledger.json").read_text())[0]
    assert entry["job_id"] == "job1" and entry["quote_credits"] == 2
    assert entry["provenance"] == "run through Open Quantum Public Compute"
    assert entry["list_price"] == run.list_price("Rigetti Cepheus-1-108Q", entry["shots"])


@pytest.mark.parametrize("fake,reason", [
    (Fake(balance=1, quote=2), "exceeds the balance"),
    (Fake(active=10), "the Public limit is 10"),
    (Fake(plans=("Private",)), "no Public \\+ Standard option"),
])
def test_a_task_the_guard_refuses_creates_no_job(tmp_path, fake, reason):
    with pytest.raises(run.Refused, match=reason):
        stage(fake, tmp_path, yes_spend_money=True)
    assert fake.created == [] and not (tmp_path / "ledger.json").exists()


def test_the_cap_counts_what_the_ledger_already_holds(tmp_path):
    (tmp_path / "ledger.json").write_text(json.dumps([{"list_price": 499.90}]))
    fake = Fake()
    with pytest.raises(run.Refused, match="would pass the \\$500 cap"):
        stage(fake, tmp_path, yes_spend_money=True)
    assert fake.created == []


def test_refusals_lists_every_reason_and_none_when_clear():
    clear = dict(price=1.0, spent=0.0, quote_credits=1, balance_credits=5, active_jobs=0)
    assert run.refusals(**clear) == []
    assert len(run.refusals(price=1.0, spent=499.5, quote_credits=9, balance_credits=5,
                            active_jobs=10)) == 3
    assert run.refusals(**{**clear, "quote_credits": None}) == ["no quote was read for this task"]
    assert run.refusals(**{**clear, "spent": 499.0}) == []          # exactly at the cap is allowed
    assert plan.CAP == 500 and run.MAX_ACTIVE_PUBLIC_JOBS == 10


def test_ionq_falls_back_only_when_forte_1_is_not_accepting(tmp_path):
    for accepting, code in ((True, "ionq:forte-1"), (False, "ionq:forte-ent")):
        fake = Fake(accepting=accepting, balance=100)
        tasks = run.run_stage("step-zero", ["IonQ Forte-1"], quote=True, yes_spend_money=False,
                              management=fake, scheduler=fake, ledger_path=tmp_path / "l.json",
                              circuit_for=lambda task, code: run.step_zero_qasm())
        assert tasks[0]["short_code"] == code == fake.last_preparation.backend_class_id


def test_credentials_are_parsed_and_never_echoed(tmp_path, capsys):
    env = tmp_path / ".openquantum.env"
    env.write_text("export OPENQUANTUM_CLIENT_ID=s_abc\nexport OPENQUANTUM_CLIENT_SECRET='hunter2'\n")
    found = run.load_credentials(env)
    assert found == {"OPENQUANTUM_CLIENT_ID": "s_abc", "OPENQUANTUM_CLIENT_SECRET": "hunter2"}
    env.write_text("export OPENQUANTUM_CLIENT_ID=s_abc\n")
    with pytest.raises(SystemExit) as failure:
        run.load_credentials(env)
    out = capsys.readouterr()
    assert "s_abc" not in str(failure.value) + out.out + out.err
    source = (ROOT / "scripts" / "cross_vendor_run.py").read_text()
    assert "print(found" not in source and "os.environ" not in source and "getenv" not in source


def test_the_planned_tasks_are_the_plans_replicates_and_prices():
    main = run.planned_tasks("main")
    assert len(main) == 40 and {t["shots"] for t in main} == {998, 499}
    assert round(sum(run.list_price(t["machine"], t["shots"]) for t in main), 2) == 399.56
    second = run.planned_tasks("second-day")
    assert {t["machine"] for t in second} == {"IQM Emerald", "Rigetti Cepheus-1-108Q"}
    # the plan totals its table rows, each rounded to the cent
    assert sum(run.list_price(t["machine"], t["shots"]) for t in main + second) == pytest.approx(
        plan.total_cost(), abs=0.02)
    assert run.step_zero_qasm().count(b"x q[") == 2


def test_the_saved_targets_and_the_local_compile_agree():
    targets = json.loads(run.TARGETS.read_text())["machines"]
    compiled = json.loads(run.COMPILED.read_text())["machines"]
    assert set(targets) == set(compiled) == {*run.SHORT_CODE, "IonQ Forte Enterprise"}
    for name, machine in targets.items():
        assert machine["configuration_options"] == ["disable_qubit_rewiring", "shots"]
        assert compiled[name]["native_two_qubit_gate"] == run.native_two_qubit_gate(machine["native_ops"])
    assert targets["IonQ Forte-1"]["limits"]["min_shots"] == 100
    assert run.compile_counts(targets["AQT IBEX Q1"]) == compiled["AQT IBEX Q1"]


def test_the_ionq_machine_is_decided_once_and_never_mixed(tmp_path):
    """Availability flips mid-stage, and again after a restart: the arm keeps its machine."""
    class Flipping(Fake):
        def list_backend_classes(self):
            self.checks = getattr(self, "checks", 0) + 1
            self.accepting = self.checks > 1                # not accepting on the first look only
            return super().list_backend_classes()

    fake, ledger = Flipping(balance=10 ** 6), tmp_path / "l.json"
    options = dict(management=fake, scheduler=fake, ledger_path=ledger,
                   circuit_for=lambda task, code: b"qasm")
    first = run.run_stage("main", ["IonQ Forte-1"], quote=False, yes_spend_money=True, **options)
    assert {t["short_code"] for t in first} == {"ionq:forte-ent"} and fake.checks == 1
    assert len(first) == 10 and {t["shots"] for t in first} == {499}
    assert run.run_stage("main", ["IonQ Forte-1"], quote=True, yes_spend_money=False, **options) == []
    ledger.write_text(json.dumps(json.loads(ledger.read_text())[:4]))      # a restart after four tasks
    again = run.run_stage("main", ["IonQ Forte-1"], quote=True, yes_spend_money=False, **options)
    assert len(again) == 6 and {t["short_code"] for t in again} == {"ionq:forte-ent"} and fake.checks == 1
    assert run.decide_backend("IonQ Forte-1", "main", [], Fake(accepting=True)) == "ionq:forte-1"


def test_no_ionq_task_may_reach_500_shots():
    clear = dict(price=1.0, spent=0.0, quote_credits=1, balance_credits=5, active_jobs=0)
    assert run.refusals(**clear, machine="IonQ Forte-1", shots=499) == []
    assert "debiasing starts at 500" in run.refusals(**clear, machine="IonQ Forte-1", shots=500)[0]
    assert run.refusals(**clear, machine="IQM Emerald", shots=998) == []
    ionq = [t for t in run.planned_tasks("main") if t["machine"] == "IonQ Forte-1"]
    assert [(t["replicate"], t["part"], t["shots"]) for t in ionq] == [
        (k, part, 499) for k in range(1, 6) for part in (1, 2)]
    assert max(t["shots"] for t in run.planned_tasks("step-zero")) < 500


def test_one_circuit_file_for_all_four_machines_in_gates_each_supports():
    import numpy as np
    from qiskit.quantum_info import Statevector

    circuit, text = run.main_circuit(), run.main_qasm()
    assert text == run.main_qasm() and text.startswith(b"OPENQASM 2.0;")
    assert set(circuit.count_ops()) - {"measure", "barrier"} <= set(run.COMMON_BASIS)
    probabilities = Statevector(circuit.remove_final_measurements(inplace=False)).probabilities()
    assert np.abs(probabilities - plan.IDEAL).sum() < 1e-9


def test_the_platforms_queue_name_is_matched_and_a_refusal_says_what_was_offered():
    queue = [NS(name="Standard Queue", price_increase=0, queue_priority_id="std"),
             NS(name="Priority Queue", price_increase=2, queue_priority_id="pri")]
    quote = [NS(name="Public Plan", price=1, execution_plan_id="pub", queue_priorities=queue)]
    assert run.public_standard(quote) == ("pub", "std", 1)
    with pytest.raises(run.Refused, match="offered: Private Plan 1 \\[Standard Queue \\+0"):
        run.public_standard([NS(name="Private Plan", price=1, execution_plan_id="x",
                                queue_priorities=queue)])


def test_collect_saves_no_download_link(tmp_path):
    link = "https://example.invalid/file?X-Amz-Signature=abc"
    assert run.scrub({"output_data_url": link, "a": [link, {"b_url": link, "c": 1}]}) == {
        "a": ["<link removed>", {"c": 1}]}

    class Done(Fake):
        def get_job(self, job_id):
            return NS(status="Completed", message=None, submitted_at="t", transaction_id="tx",
                      output_data_url=link, calibration_data_url=link, extra={},
                      proof=NS(statement="s", signature="sig", certificate_serial="1",
                               execution_certificate_serial="2", extra={"see": link}))

        def download_job_output(self, job):
            return {"counts": {"000101": 20}, "source": link}

        def download_job_calibration(self, job):
            return {"t1": 1.0}

    ledger = tmp_path / "ledger.json"
    ledger.write_text(json.dumps([{"machine": "AQT IBEX Q1", "stage": "step-zero",
                                   "short_code": "aqt:ibex-q1", "job_id": "j"}]))
    fake = Done()
    jobs = run.run_collect("step-zero", management=fake, scheduler=fake, ledger_path=ledger,
                           results_dir=tmp_path)
    assert jobs[0]["output"]["counts"] == {"000101": 20} and fake.created == []
    assert "device_short_code" not in json.loads(ledger.read_text())[0]      # the job list was silent

    class Listed(Done):
        def list_backend_classes(self):
            return [NS(id="class-aqt", short_code="aqt:ibex-q1"), NS(id="other", short_code="iqm:emerald")]

        def list_jobs(self, organization_id=None, status=None, limit=20, cursor=None):
            return NS(jobs=[NS(id="j", backend_class_id="class-aqt")] if status == "Completed" else [])

    jobs = run.run_collect("step-zero", management=Listed(), scheduler=Listed(), ledger_path=ledger,
                           results_dir=tmp_path)
    assert json.loads(ledger.read_text())[0]["device_short_code"] == "aqt:ibex-q1" == jobs[0]["device_short_code"]
    saved = "".join(f.read_text() for f in tmp_path.glob("cross_vendor_step_zero*.json"))
    assert "X-Amz" not in saved and "example.invalid" not in saved and '"t1": 1.0' in saved
    assert run.step_zero_qasm().count(b"id q[") == 4


def test_availability_is_read_from_the_backend_list_and_silence_is_a_refusal():
    assert run.accepting_jobs(Fake(accepting=False), "ionq:forte-1") is False

    class Silent(Fake):
        def list_backend_classes(self):
            return [{"short_code": "ionq:forte-1", "status": "Maintenance"}]

    with pytest.raises(run.Refused, match="does not say whether"):
        run.decide_backend("IonQ Forte-1", "main", [], Silent())
    with pytest.raises(run.Refused, match="not in the platform's backend list"):
        run.accepting_jobs(Silent(), "ionq:forte-ent")


def test_the_queue_is_matched_by_exact_name_at_no_surcharge():
    def quote(queue_name, increase=0, plan_name="Public Plan"):
        return [NS(name=plan_name, price=1, execution_plan_id="pub", queue_priorities=[
            NS(name=queue_name, price_increase=increase, queue_priority_id="q")])]

    for name in run.STANDARD_QUEUE_NAMES:
        assert run.public_standard(quote(name)) == ("pub", "q", 1)
    for refused in (quote("Standard Plus"), quote("Standard Queue", increase=1),
                    quote("standard queue"), quote("Standard", plan_name="Public Premium")):
        with pytest.raises(run.Refused):
            run.public_standard(refused)


def test_a_withdrawn_task_frees_the_arm_and_stays_in_the_ledger(tmp_path):
    class Cancelable(Fake):
        canceled = []

        def get_job(self, job_id):
            return NS(status="Queued", cancel_requested=job_id in self.canceled)

        def cancel_job(self, job_id):
            self.canceled.append(job_id)
            raise ValueError("empty body")       # as the platform answers

    ledger = tmp_path / "ledger.json"
    ledger.write_text(json.dumps([{"machine": "IonQ Forte-1", "stage": "step-zero",
                                   "short_code": "ionq:forte-1", "job_id": "j", "list_price": 4.98}]))
    fake = Cancelable(accepting=False)
    run.run_withdraw("step-zero", "IonQ Forte-1", cancel=True, management=fake, scheduler=fake,
                     ledger_path=ledger)
    kept = json.loads(ledger.read_text())
    assert fake.canceled == ["j"] and kept[0]["withdrawn"]["cancel_requested"] is True
    assert run.spent_so_far(kept) == 4.98                    # still counts toward the cap
    assert run.decide_backend("IonQ Forte-1", "step-zero", kept, fake) == "ionq:forte-ent"


def test_the_control_stage_is_two_small_rigetti_tasks():
    tasks = run.planned_tasks("control")
    assert [(t["machine"], t["circuit"], t["shots"]) for t in tasks] == [
        ("Rigetti Cepheus-1-108Q", "bell", 20), ("Rigetti Cepheus-1-108Q", "chain", 20)]
    chain = run.CONTROL_QASM["chain"]
    assert b"id q" not in chain and chain.count(b"cx ") == 4 and b"x q[0];" in chain
    assert all(f"q[{k}]".encode() in chain for k in range(6))          # no idle qubit
    assert run.CONTROL_QASM["bell"].count(b"cx ") == 1
    assert [(t["circuit"], t["replicate"]) for t in run.planned_tasks("control", circuits=["bell"])] == [("bell", 1)]


def test_the_circuit_option_sends_only_the_bell_job_of_the_control_stage(tmp_path, monkeypatch):
    import functools
    import sys

    class Uploads(Fake):
        sent = []

        def upload_job_input(self, file_content=None, file_path=None):
            self.sent.append(file_content)
            return "upload"

    fake, ledger = Uploads(), tmp_path / "ledger.json"
    monkeypatch.setattr(run, "clients", lambda: (fake, fake))
    monkeypatch.setattr(run, "run_stage", functools.partial(run.run_stage, ledger_path=ledger))
    monkeypatch.setattr(sys, "argv", ["cross_vendor_run.py", "control", "--circuit", "bell"])
    run.main()
    assert fake.sent == [] and not ledger.exists()                    # plan only without the flag
    monkeypatch.setattr(sys, "argv", [*sys.argv, "--yes-spend-money"])
    run.main()
    assert fake.sent == [run.CONTROL_QASM["bell"]] and len(fake.created) == 1
    assert [(e["circuit"], e["replicate"]) for e in json.loads(ledger.read_text())] == [("bell", 1)]
    fake.sent.clear()
    monkeypatch.setattr(sys, "argv", ["cross_vendor_run.py", "step-zero", "--machine",
                                      "Rigetti Cepheus-1-108Q", "--yes-spend-money"])
    run.main()                                     # step zero sends the chain, one machine when named
    assert fake.sent == [run.chain_qasm()] and len(fake.created) == 2
    assert json.loads(ledger.read_text())[-1]["circuit"] == "chain"
    monkeypatch.setattr(sys, "argv", ["cross_vendor_run.py", "control", "--circuit", "ghz"])
    with pytest.raises(SystemExit):
        run.main()


def test_open_quantum_counts_are_read_with_bit_0_last_and_rigettis_step_zero_is_the_known_answer(tmp_path):
    recorded = json.loads((run.RESULTS / "cross_vendor_step_zero.json").read_text())["jobs"]
    job = next(j for j in recorded if j["job_id"].startswith("2e0c1f51"))
    assert job["output"] == {"111000": 16, "111010": 3, "011000": 1}          # as the platform returned it
    assert run.bit_order(job["output"])["verdict"] == "reversed"
    counts = run.open_quantum_counts(job["output"], job["device_short_code"])
    assert counts == {"000111": 16, "010111": 3, "000110": 1} == job["counts"]
    assert run.bit_order(counts) == {"verdict": "as expected", "top": "000111", "share": 0.8}
    assert run.open_quantum_counts({"10": 3, "1 0": 2, "01": 1}, "rigetti:cepheus-1-108q") == {"01": 5, "10": 1}
    ionq = next(j for j in recorded if j["job_id"].startswith("df9e57b7"))
    assert ionq["output"] == {"111000": 100} and ionq["bit_order_as_returned"]["verdict"] == "reversed"
    assert run.open_quantum_counts(ionq["output"], ionq["device_short_code"]) == {"000111": 100} == ionq["counts"]
    for unshown in ("aqt:ibex-q1", "ionq:forte-1", "iqm:emerald"):
        with pytest.raises(ValueError, match="no step zero has shown the bit order"):
            run.open_quantum_counts({"111000": 20}, unshown)

    # Both scoring paths go through it: the read-back record, and the replicates the analysis loads.
    class Done(Fake):
        def get_job(self, job_id):
            return NS(status="Completed", message=None, submitted_at="t", transaction_id=None, proof=None,
                      output_data_url="https://example.invalid/x", calibration_data_url=None, extra={})

        def download_job_output(self, job):
            return {"111000": 20}

    ledger = tmp_path / "ledger.json"
    ledger.write_text(json.dumps([
        {"machine": "Rigetti Cepheus-1-108Q", "stage": "step-zero", "circuit": "chain",
         "short_code": "rigetti:cepheus-1-108q", "job_id": "a"},
        {"machine": "AQT IBEX Q1", "stage": "step-zero", "circuit": "chain",
         "short_code": "aqt:ibex-q1", "job_id": "b"}]))
    rigetti, aqt = run.run_collect("step-zero", management=Done(), scheduler=Done(), ledger_path=ledger,
                                   results_dir=tmp_path)
    assert rigetti["counts"] == {"000111": 20} and rigetti["bit_order_as_returned"]["verdict"] == "reversed"
    assert "counts" not in aqt and aqt["bit_order_as_returned"]["verdict"] == "reversed"   # shown, not yet scored
    part = {"machine": "Rigetti Cepheus-1-108Q", "short_code": "rigetti:cepheus-1-108q"}
    jobs = [{**part, "replicate": 2, "output": {"110000": 5}},
            {**part, "replicate": 1, "part": 2, "output": {"100000": 2, "000001": 1}},
            {**part, "replicate": 1, "part": 1, "output": {"100000": 4}},
            {**part, "replicate": 3}]                                           # not finished: no output
    assert run.open_quantum_replicates(jobs) == {
        "Rigetti Cepheus-1-108Q": [{"000001": 6, "100000": 1}, {"000011": 5}]}
    with pytest.raises(ValueError, match="ionq:forte-1"):
        run.open_quantum_replicates([{"machine": "IonQ Forte-1", "short_code": "ionq:forte-1",
                                      "replicate": 1, "output": {"000111": 499}}])


def test_the_main_stage_is_open_for_rigetti_alone_and_sends_the_pinned_file_one_task_at_a_time(tmp_path, monkeypatch):
    import functools
    import sys

    class Uploads(Fake):
        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self.sent = []

        def upload_job_input(self, file_content=None, file_path=None):
            self.sent.append(file_content)
            return "upload"

        def get_credit_balance(self, organization_id):
            return NS(spark_credits=self.balance - len(self.created), full_credits=0)

    fake, ledger = Uploads(balance=12), tmp_path / "ledger.json"
    monkeypatch.setattr(run, "clients", lambda: (fake, fake))
    monkeypatch.setattr(run, "run_stage", functools.partial(run.run_stage, ledger_path=ledger))
    for closed in (["main"], ["main", "--machine", "AQT IBEX Q1"], ["main", "--machine", "IonQ Forte-1"],
                   ["main", "--machine", "IQM Emerald"], ["second-day", "--machine", "Rigetti Cepheus-1-108Q"]):
        for flag in ("--quote", "--yes-spend-money"):
            monkeypatch.setattr(sys, "argv", ["cross_vendor_run.py", *closed, flag])
            with pytest.raises(SystemExit, match="open"):
                run.main()
    assert fake.sent == [] and fake.created == [] and not ledger.exists()

    rigetti = ["cross_vendor_run.py", "main", "--machine", "Rigetti Cepheus-1-108Q"]
    monkeypatch.setattr(sys, "argv", rigetti)
    run.main()
    assert fake.sent == [] and not ledger.exists()                       # plan only without a flag
    fake.accepting = False
    monkeypatch.setattr(sys, "argv", [*rigetti, "--yes-spend-money"])
    with pytest.raises(run.Refused, match="not accepting jobs"):
        run.main()
    assert fake.sent == [] and fake.created == [] and not ledger.exists()
    fake.accepting = True
    run.main()
    entries = json.loads(ledger.read_text())
    assert fake.sent == [run.MAIN_QASM.read_bytes()] * 10 and len(fake.created) == 10
    assert [(e["replicate"], e["shots"], e["short_code"]) for e in entries] == [
        (k, 998, "rigetti:cepheus-1-108q") for k in range(1, 11)]
    assert [e["balance_before"] for e in entries] == list(range(12, 2, -1))      # read again before each task
    run.main()                                       # a rerun of a complete arm sends nothing
    assert len(fake.created) == 10 and len(json.loads(ledger.read_text())) == 10
    ledger.write_text(json.dumps([e for e in entries if e["replicate"] != 10]))
    run.main()                                       # and a rerun of a short one, only what is missing
    resumed = json.loads(ledger.read_text())
    assert len(fake.created) == 11 and [e["replicate"] for e in resumed] == [*range(1, 10), 10]
    ledger.write_text(json.dumps(entries[:9]))
    monkeypatch.setattr(run, "MAIN_SHA256", "0" * 64)
    with pytest.raises(run.Refused, match="not the pinned"):
        run.main()
    assert len(fake.created) == 11
