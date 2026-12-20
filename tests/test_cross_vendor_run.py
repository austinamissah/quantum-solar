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
        return {"accepting_jobs": self.accepting}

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
    assert "print(found" not in source and "environ" not in source


def test_the_planned_tasks_are_the_plans_replicates_and_prices():
    main = run.planned_tasks("main")
    assert len(main) == 35 and {t["shots"] for t in main} == {1000}
    assert round(sum(run.list_price(t["machine"], t["shots"]) for t in main), 2) == 399.45
    second = run.planned_tasks("second-day")
    assert {t["machine"] for t in second} == {"IQM Emerald", "Rigetti Cepheus-1-108Q"}
    assert round(sum(run.list_price(t["machine"], t["shots"]) for t in main + second), 2) == plan.total_cost()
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
