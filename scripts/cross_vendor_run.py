"""Cross-vendor run through Open Quantum Public Compute: targets, compile, and guarded spend.

Implements ``docs/plans/hardware-run-cross-vendor.md``. Three kinds of stage:

- ``targets``  reads each machine's published native gates, connectivity and limits
  and saves them (network, read-only, free);
- ``compile``  compiles T3/cp3 reps=1 to each machine's native two-qubit gate from
  that saved snapshot, 20 seeds, level 3 (offline);
- ``step-zero`` / ``main`` / ``second-day``  price tasks from the committed table and
  print the plan. Nothing reaches the platform without ``--quote`` (uploads a circuit
  and reads its quote; creates no job, spends nothing) or ``--yes-spend-money``.

Before every task that would spend, the balance and the task's quote are read, and
the task is refused if the balance cannot cover it, if the list-price total would
pass the cap, or if ten jobs are already active. Credentials are read from
``~/.openquantum.env`` by this script and are never printed or written anywhere.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cross_vendor_power as plan  # noqa: E402  (replicates, prices, cap: one source)
import experiment_hardware as eh  # noqa: E402

RESULTS = eh.RESULTS_DIR
TARGETS = RESULTS / "cross_vendor_targets.json"
COMPILED = RESULTS / "cross_vendor_compiled.json"
LEDGER = RESULTS / "cross_vendor_ledger.json"
CREDENTIALS = Path.home() / ".openquantum.env"
MAX_ACTIVE_PUBLIC_JOBS = 10
ACTIVE_STATUSES = ("Created", "Pending", "Queued", "Running")
#: Exact names, so a renamed or dearer option is refused and never guessed at.
PUBLIC_PLAN_NAMES = ("Public", "Public Plan")
STANDARD_QUEUE_NAMES = ("Standard", "Standard Queue")
PROVENANCE = "run through Open Quantum Public Compute"

#: Open Quantum short codes. IonQ falls back to Forte Enterprise, same list price,
#: only if Forte-1 is not accepting jobs when its stage starts. The choice is made
#: once per stage and every task of the stage uses it; the ledger records which ran.
SHORT_CODE = {"IQM Emerald": "iqm:emerald", "Rigetti Cepheus-1-108Q": "rigetti:cepheus-1-108q",
              "AQT IBEX Q1": "aqt:ibex-q1", "IonQ Forte-1": "ionq:forte-1"}
FALLBACK = {"IonQ Forte-1": "ionq:forte-ent"}
#: Published native two-qubit gate, as Qiskit names it, with a one-qubit basis to
#: compile into. Only the two-qubit count is used, so the one-qubit choice is neutral.
NATIVE_BASIS = {"cz": ["cz", "rz", "sx", "x"], "xx": ["rxx", "rz", "rx", "ry"],
                "zz": ["rzz", "rz", "rx", "ry"]}
STEP_ZERO_SHOTS = 20            # raised to the machine's minimum where that is higher
#: IonQ debiases by default from 500 shots and there is no option to turn it off
#: here, so no IonQ task may reach 500.
MAX_SHOTS_PER_TASK = {"IonQ Forte-1": 499}
#: What the four Open Quantum machines are sent: one file, gates every one of them
#: lists as supported, logical qubits, default options. The platform compiles it.
COMMON_BASIS = ["cx", "rz", "rx", "h"]
MAIN_QASM = RESULTS / "cross_vendor_circuit.qasm"
COMPILE_SEEDS = range(20)
STAGE_MACHINES = {"step-zero": list(SHORT_CODE), "main": list(SHORT_CODE),
                  "second-day": [m for m in plan.SECOND_DAY if m in SHORT_CODE],
                  "control": ["Rigetti Cepheus-1-108Q"]}


class Refused(SystemExit):
    """A task the guard would not send."""


# --- credentials: read here, never shown -------------------------------------------

def load_credentials(path: Path = CREDENTIALS) -> dict:
    """Client id and secret from two ``export NAME=value`` lines. Values are never echoed."""
    found = {}
    for line in Path(path).read_text().splitlines():
        match = re.match(r"\s*(?:export\s+)?(OPENQUANTUM_CLIENT_(?:ID|SECRET))=(.*)$", line)
        if match:
            found[match.group(1)] = match.group(2).strip().strip("'\"")
    missing = {"OPENQUANTUM_CLIENT_ID", "OPENQUANTUM_CLIENT_SECRET"} - set(found)
    if missing or not all(found.values()):
        raise SystemExit(f"{path.name}: missing or empty {sorted(missing) or 'value'}")
    return found


def clients(path: Path = CREDENTIALS):
    from openquantum_sdk.auth import ClientCredentials, ClientCredentialsAuth
    from openquantum_sdk.clients import ManagementClient, SchedulerClient

    found = load_credentials(path)
    auth = ClientCredentialsAuth(creds=ClientCredentials(
        client_id=found["OPENQUANTUM_CLIENT_ID"], client_secret=found["OPENQUANTUM_CLIENT_SECRET"]))
    return ManagementClient(auth=auth), SchedulerClient(auth=auth)


def _models():
    """The SDK's request types, imported late so the guard is testable without the SDK."""
    from openquantum_sdk.models import JobCreate, JobPreparationCreate
    return JobCreate, JobPreparationCreate


# --- the guard: pure, so it is tested without a network ----------------------------

def list_price(machine: str, shots: int) -> float:
    """Dollars for one task at the committed Open Quantum Public list price."""
    return round(plan.PER_TASK + shots * plan.PER_SHOT[machine], 4)


def refusals(*, price: float, spent: float, quote_credits, balance_credits: float,
             active_jobs: int, cap: float = plan.CAP, machine: str = "", shots: int = 0) -> list[str]:
    """Every reason not to send one task. Empty means it may be sent."""
    reasons = []
    limit = MAX_SHOTS_PER_TASK.get(machine)
    if limit is not None and shots > limit:
        reasons.append(f"{shots} shots on {machine}: debiasing starts at {limit + 1}, limit is {limit}")
    if spent + price > cap:
        reasons.append(f"list-price total ${spent + price:.2f} would pass the ${cap:.0f} cap")
    if quote_credits is None:
        reasons.append("no quote was read for this task")
    elif quote_credits > balance_credits:
        reasons.append(f"quote of {quote_credits} credits exceeds the balance of {balance_credits}")
    if active_jobs >= MAX_ACTIVE_PUBLIC_JOBS:
        reasons.append(f"{active_jobs} jobs already active; the Public limit is {MAX_ACTIVE_PUBLIC_JOBS}")
    return reasons


def public_standard(quote) -> tuple[str, str, int]:
    """(plan id, priority id, credits) for Public + Standard, or refuse: never upgrade."""
    for option in quote:
        if option.name.strip() in PUBLIC_PLAN_NAMES:
            for priority in option.queue_priorities:
                if priority.name.strip() in STANDARD_QUEUE_NAMES and priority.price_increase == 0:
                    return (option.execution_plan_id, priority.queue_priority_id,
                            option.price + priority.price_increase)
    offered = "; ".join(f"{o.name} {o.price} [" + ", ".join(
        f"{q.name} +{q.price_increase}" for q in o.queue_priorities) + "]" for o in quote)
    raise Refused("the quote offers no Public + Standard option; not choosing a dearer one "
                  f"(offered: {offered or 'nothing'})")


def read_ledger(path: Path = LEDGER) -> list[dict]:
    return json.loads(path.read_text()) if path.exists() else []


def spent_so_far(ledger: list[dict]) -> float:
    return round(sum(entry["list_price"] for entry in ledger), 4)


def planned_tasks(stage: str, machines=None) -> list[dict]:
    tasks = []
    for machine in machines or STAGE_MACHINES[stage]:
        if stage == "control":
            tasks += [{"machine": machine, "stage": stage, "replicate": k, "circuit": name,
                       "shots": STEP_ZERO_SHOTS} for k, name in enumerate(CONTROL_QASM, 1)]
        elif stage == "step-zero":
            tasks.append({"machine": machine, "stage": stage, "replicate": 1, "shots": STEP_ZERO_SHOTS})
        else:
            parts = plan.TASKS_PER_REPLICATE.get(machine, 1)
            tasks += [{"machine": machine, "stage": stage, "replicate": k, "part": part,
                       "shots": plan.SHOTS // parts}
                      for k in range(1, plan.REPLICATES[machine] + 1)
                      for part in range(1, parts + 1)]
    return tasks


def accepting_jobs(management, code: str) -> bool:
    """Whether a machine is accepting jobs, from the backend list, which is where the
    platform reports it. A machine the list does not describe is a refusal, never a yes:
    reading this from the backend's detail record, which lacks the field, once sent a
    step-zero task to a machine in maintenance."""
    listed = management.list_backend_classes()
    for item in getattr(listed, "backend_classes", listed):
        item = item if isinstance(item, dict) else vars(item)
        if item.get("short_code") == code:
            if "accepting_jobs" not in item:
                raise Refused(f"the platform does not say whether {code} is accepting jobs")
            return bool(item["accepting_jobs"])
    raise Refused(f"{code} is not in the platform's backend list")


def decide_backend(machine: str, stage: str, ledger: list[dict], management) -> str:
    """The short code every task of this machine and stage uses. Decided once.

    If the ledger already holds a task of this arm, that machine stands, so a
    restarted stage cannot mix Forte-1 and Forte Enterprise in one arm.
    """
    for entry in ledger:
        if (entry.get("machine"), entry.get("stage")) == (machine, stage) and not entry.get("withdrawn"):
            return entry["short_code"]
    code = SHORT_CODE[machine]
    if machine in FALLBACK and not accepting_jobs(management, code):
        return FALLBACK[machine]
    return code


def main_circuit():
    """T3/cp3 reps=1 at the registered angles, in gates all four machines accept."""
    from qiskit import transpile

    record = next(r for r in json.loads(eh.PLANS["fractional"]["params"].read_text())
                  if r["reps"] == 1 and r.get("replicate", 1) == 1)
    _, _, ansatz = eh.build_from_record(record)
    circuit = ansatz.assign_parameters(record["params"])
    circuit.measure_all()
    return transpile(circuit, basis_gates=COMMON_BASIS, optimization_level=1,
                     seed_transpiler=eh.QAOA_SEED)


def main_qasm() -> bytes:
    from qiskit import qasm2

    return qasm2.dumps(main_circuit()).encode()


def step_zero_qasm() -> bytes:
    """X on qubits 0 and 2 of six: the one outcome is 000101 if bit 0 is written last.

    The idle qubits carry an identity: the platform's precompiler rejects a circuit
    whose used qubits are not contiguous.
    """
    return (b'OPENQASM 2.0;\ninclude "qelib1.inc";\nqreg q[6];\ncreg c[6];\n'
            b"x q[0];\nid q[1];\nx q[2];\nid q[3];\nid q[4];\nid q[5];\nmeasure q -> c;\n")


def chain_qasm() -> bytes:
    """A known answer with no idle qubit and no identity: 000111 if bit 0 is written last."""
    return (b'OPENQASM 2.0;\ninclude "qelib1.inc";\nqreg q[6];\ncreg c[6];\n'
            b"x q[0];\ncx q[0],q[1];\ncx q[1],q[2];\ncx q[3],q[4];\ncx q[4],q[5];\nmeasure q -> c;\n")


#: The control stage: a Bell pair as the platform's own documentation writes it, and the
#: chain above. Sent to one machine to tell a platform fault from a fault in our circuit.
CONTROL_QASM = {
    "bell": (b'OPENQASM 2.0;\ninclude "qelib1.inc";\nqreg q[2];\ncreg c[2];\n'
             b"h q[0];\ncx q[0],q[1];\nmeasure q -> c;\n"),
    "chain": chain_qasm(),
}


# --- the rounded circuit (plan amendment of 2026-12-20) -----------------------------

#: Quantum Inspire's server rounds x, y and z rotation angles to the nearest 5 degrees.
ANGLE_STEP = math.pi / 36
#: Tuna-9 as the platform published it on 2026-12-20, and the six qubits registered for
#: this run: connected, and clear of Q3 and Q7, which the vendor flags as degraded.
TUNA9_EDGES = [(0, 1), (0, 2), (1, 3), (1, 4), (2, 4), (2, 5), (3, 6), (4, 6), (4, 7), (5, 7),
               (6, 8), (7, 8)]
TUNA9_QUBITS = [0, 1, 2, 4, 6, 8]
IBM_ROUNDED = RESULTS / "cross_vendor_ibm_rounded.qpy"


def logical_circuit():
    """T3/cp3 reps=1 at the registered angles, as rzz, rz, rx and h, measured."""
    from qiskit import transpile

    record = next(r for r in json.loads(eh.PLANS["fractional"]["params"].read_text())
                  if r["reps"] == 1 and r.get("replicate", 1) == 1)
    _, _, ansatz = eh.build_from_record(record)
    circuit = ansatz.assign_parameters(record["params"])
    circuit.measure_all()
    return transpile(circuit, basis_gates=["rzz", "rz", "rx", "h"], optimization_level=0)


def off_grid(circuit) -> int:
    """Rotations whose angle is not a multiple of 5 degrees."""
    return sum(1 for inst in circuit.data if inst.operation.params
               and abs(float(inst.operation.params[0]) / ANGLE_STEP
                       - round(float(inst.operation.params[0]) / ANGLE_STEP)) > 1e-7)


def rounded_circuit():
    """The registered circuit with every rotation angle rounded to the 5-degree grid."""
    source = logical_circuit()
    out = source.copy_empty_like()
    for inst in source.data:
        op = inst.operation
        if op.params:
            op = type(op)(round(float(op.params[0]) / ANGLE_STEP) * ANGLE_STEP)
        out.append(op, inst.qubits, inst.clbits)
    return out


def outcome_probabilities(circuit):
    """Exact probabilities over the classical bits of a measured circuit of any width."""
    import numpy as np
    from qiskit import QuantumCircuit
    from qiskit.quantum_info import Statevector

    used = sorted({circuit.find_bit(q).index for inst in circuit.data
                   if inst.operation.name != "barrier" for q in inst.qubits})
    where = {q: i for i, q in enumerate(used)}
    small, clbit_of = QuantumCircuit(len(used)), {}
    for inst in circuit.data:
        index = [where[circuit.find_bit(q).index] for q in inst.qubits]
        if inst.operation.name == "measure":
            clbit_of[index[0]] = circuit.find_bit(inst.clbits[0]).index
        elif inst.operation.name != "barrier":
            small.append(inst.operation, index)
    by_qubit = Statevector(small).probabilities()
    out = np.zeros(2 ** len(clbit_of))
    for state, value in enumerate(by_qubit):
        target = 0
        for qubit, clbit in clbit_of.items():
            if state >> qubit & 1:
                target |= 1 << clbit
        out[target] += value
    return out


def tuna9_compile(seed: int):
    """The rounded circuit on the six Tuna-9 qubits with every rotation left on the grid.

    Routing is the compiler's at level 3. The translation to ``cz`` is done gate by
    gate, because the compiler's own resynthesis reaches fewer gates only by leaving
    angles off the grid, which the server would then round. A swap is merged with an
    interaction on its pair that commutes up to it: three ``cz`` in place of five.
    """
    from qiskit import transpile
    from qiskit.circuit.library import CZGate, HGate
    from qiskit.converters import circuit_to_dag
    from qiskit.transpiler import CouplingMap, PassManager
    from qiskit.transpiler.passes import InverseCancellation

    index = {q: i for i, q in enumerate(TUNA9_QUBITS)}
    coupling = CouplingMap([[index[a], index[b]] for a, b in TUNA9_EDGES
                            if a in index and b in index])
    coupling.make_symmetric()
    routed = transpile(rounded_circuit(), basis_gates=["rzz", "rz", "rx", "h", "swap"],
                       coupling_map=coupling, optimization_level=3, seed_transpiler=seed)
    nodes = list(circuit_to_dag(routed).topological_op_nodes())
    wires = {q: [n for n in nodes if q in n.qargs] for q in routed.qubits}
    merged = {}

    def diagonal_behind(node, qubit):
        wire, found = wires[qubit], []
        at = wire.index(node) - 1
        while at >= 0 and wire[at].op.name in ("rzz", "rz") and wire[at] not in merged.values():
            found.append(wire[at])
            at -= 1
        return found

    for node in nodes:
        if node.op.name == "swap":
            a, b = node.qargs
            on_b = diagonal_behind(node, b)
            for candidate in diagonal_behind(node, a):
                if candidate.op.name == "rzz" and set(candidate.qargs) == {a, b} and candidate in on_b:
                    merged[node] = candidate
                    break
    out = routed.copy_empty_like()

    def cx(control, target):
        out.h(target)
        out.cz(control, target)
        out.h(target)

    for node in nodes:
        if node in merged.values():
            continue
        if node in merged:
            a, b = node.qargs
            cx(a, b), out.rz(merged[node].op.params[0], b), cx(b, a), cx(a, b)
        elif node.op.name == "rzz":
            a, b = node.qargs
            cx(a, b), out.rz(node.op.params[0], b), cx(a, b)
        elif node.op.name == "swap":
            a, b = node.qargs
            cx(a, b), cx(b, a), cx(a, b)
        else:
            out.append(node.op, node.qargs, node.cargs)
    cancel = PassManager([InverseCancellation([HGate(), CZGate()])])
    return cancel.run(cancel.run(out))


def tuna9_circuit():
    """(circuit, seed): the fewest ``cz`` over the plan's 20 seeds, lowest seed on ties."""
    best = min(((tuna9_compile(seed).num_nonlocal_gates(), seed) for seed in COMPILE_SEEDS))
    return tuna9_compile(best[1]), best[1]


def run_ibm_rounded() -> None:
    """Compile the rounded circuit for ``ibm_kingston`` as the registered arm was, and save it.

    Reads the device's target from IBM; submits nothing and uses no QPU time.
    """
    from qiskit_ibm_runtime import QiskitRuntimeService

    registered = json.loads(eh.PLANS["fractional"]["dryrun"].read_text())
    backend = QiskitRuntimeService().backend(registered["backend"], use_fractional_gates=True)
    record = {"reps": 1, "basis": "cz+rzz"}
    compiled, layout, summary = eh.compile_fractional([record], backend, registered["layout"],
                                                      circuit=rounded_circuit())
    eh.save_circuits([compiled[1, "cz+rzz"]], IBM_ROUNDED)
    print(f"layout {layout}; {summary[0]}")
    print(f"sha256 {hashlib.sha256(IBM_ROUNDED.read_bytes()).hexdigest()}")


# --- targets and the local compile ------------------------------------------------

def run_targets() -> None:
    """Save what each machine publishes. Read-only; spends nothing."""
    _, scheduler = clients()
    out = {"read": time.strftime("%Y-%m-%d", time.gmtime()), "machines": {}}
    for machine, code in {**SHORT_CODE, "IonQ Forte Enterprise": FALLBACK["IonQ Forte-1"]}.items():
        details = scheduler.get_backend_class(code)
        data = details["constraint_data"]
        options = scheduler.configuration_options(code)
        out["machines"][machine] = {
            "short_code": code, "n_qubits": data["n_qubits"], "limits": data["limits"],
            "native_ops": sorted(g["name"] for g in data["native_ops"]),
            "coupling_map": data["topology"]["coupling_map"],
            "configuration_options": sorted(o.key for o in options),
            "calibration_updated_at": details.get("calibration_updated_at"),
        }
    TARGETS.write_text(json.dumps(out, indent=1) + "\n")
    print(f"wrote {TARGETS}")


def native_two_qubit_gate(native_ops) -> str:
    found = [g for g in NATIVE_BASIS if g in native_ops]
    if len(found) != 1:
        raise SystemExit(f"expected exactly one known native two-qubit gate, found {found}")
    return found[0]


def compile_counts(machine: dict) -> dict:
    """Two-qubit gates of T3/cp3 reps=1 in a machine's native gate: 20 seeds, level 3."""
    from qiskit import transpile
    from qiskit.transpiler import CouplingMap

    record = next(r for r in json.loads(eh.PLANS["fractional"]["params"].read_text())
                  if r["reps"] == 1 and r.get("replicate", 1) == 1)
    _, _, ansatz = eh.build_from_record(record)
    circuit = ansatz.assign_parameters(record["params"])
    circuit.measure_all()
    gate = native_two_qubit_gate(machine["native_ops"])
    coupling = CouplingMap(machine["coupling_map"])
    coupling.make_symmetric()
    counts = [transpile(circuit, basis_gates=NATIVE_BASIS[gate], coupling_map=coupling,
                        optimization_level=3, seed_transpiler=seed).num_nonlocal_gates()
              for seed in COMPILE_SEEDS]
    return {"native_two_qubit_gate": gate, "median": statistics.median(counts),
            "min": min(counts), "max": max(counts), "seeds": len(counts)}


def run_compile() -> None:
    targets = json.loads(TARGETS.read_text())
    out = {"targets_read": targets["read"], "method": "20 seeds, optimization_level=3, median",
           "machines": {name: compile_counts(m) for name, m in targets["machines"].items()}}
    COMPILED.write_text(json.dumps(out, indent=1) + "\n")
    for name, row in out["machines"].items():
        print(f"{name:<24} {row['native_two_qubit_gate']:<3} median {row['median']:g} "
              f"(min {row['min']}, max {row['max']})")


# --- the guarded stages ---------------------------------------------------------

def run_stage(stage: str, machines, *, quote: bool, yes_spend_money: bool, circuit_for=None,
              management=None, scheduler=None, ledger_path: Path = LEDGER) -> list[dict]:
    """Price, and only on request quote or send, every task of one stage, in order."""
    tasks = planned_tasks(stage, machines)
    ledger = read_ledger(ledger_path)
    targets = json.loads(TARGETS.read_text())["machines"] if TARGETS.exists() else {}
    for task in tasks:
        floor = targets.get(task["machine"], {}).get("limits", {}).get("min_shots", 1)
        task["shots"] = max(task["shots"], floor)
        task["list_price"] = list_price(task["machine"], task["shots"])
    total = round(sum(t["list_price"] for t in tasks), 2)
    print(f"stage {stage}: {len(tasks)} tasks, list price ${total:.2f}; "
          f"already spent ${spent_so_far(ledger):.2f} of ${plan.CAP:.0f}")
    if not (quote or yes_spend_money):
        for machine in dict.fromkeys(t["machine"] for t in tasks):
            mine = [t for t in tasks if t["machine"] == machine]
            print(f"  {machine:<24} {len(mine):>2} x {mine[0]['shots']:>5} shots  "
                  f"${sum(t['list_price'] for t in mine):.2f}")
        print("PLAN ONLY: nothing sent. --quote reads quotes; --yes-spend-money spends.")
        return tasks
    if management is None:
        management, scheduler = clients()
    organization = management.list_user_organizations()
    organization = getattr(organization, "organizations", organization)[0].id
    backend = {}
    for task in tasks:
        if task["machine"] not in backend:
            backend[task["machine"]] = decide_backend(task["machine"], stage, ledger, management)
        code = backend[task["machine"]]
        balance = management.get_credit_balance(organization)
        credits = balance.spark_credits + balance.full_credits
        active = sum(len(scheduler.list_jobs(organization_id=organization, status=s, limit=50).jobs)
                     for s in ACTIVE_STATUSES)
        JobCreate, JobPreparationCreate = _models()
        upload = scheduler.upload_job_input(file_content=circuit_for(task, code))
        preparation = scheduler.prepare_job(JobPreparationCreate(
            organization_id=organization, backend_class_id=code,
            name=f"{stage} {task['machine']} r{task['replicate']}", upload_endpoint_id=upload,
            job_subcategory_id="oth:oth", shots=task["shots"],
            configuration_data={"shots": task["shots"]}, submitted_with="sdk", input_format="qasm"))
        prepared = scheduler.wait_for_preparation(preparation_id=preparation.id)
        plan_id, priority_id, quoted = public_standard(prepared.quote)
        reasons = refusals(price=task["list_price"], spent=spent_so_far(ledger),
                           quote_credits=quoted, balance_credits=credits, active_jobs=active,
                           machine=task["machine"], shots=task["shots"])
        task.update(short_code=code, quote_credits=quoted, balance_before=credits)
        if reasons:
            raise Refused(f"REFUSING {task['machine']} r{task['replicate']}: " + "; ".join(reasons))
        print(f"  {task['machine']:<24} r{task['replicate']:<2} quote {quoted} credits, "
              f"balance {credits}, list ${task['list_price']:.2f}, to {code}")
        if not yes_spend_money:
            continue
        job = scheduler.create_job(JobCreate(job_preparation_id=preparation.id,
                                             execution_plan_id=plan_id, queue_priority_id=priority_id))
        task.update(job_id=job.id, submitted=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                    provenance=PROVENANCE)
        ledger.append(task)
        # Written after every job, so a crash cannot lose the record of money spent.
        ledger_path.write_text(json.dumps(ledger, indent=1) + "\n")
    if not yes_spend_money:
        print("QUOTES ONLY: no job created, nothing spent.")
    return tasks


def run_withdraw(stage: str, machine: str, *, cancel: bool, management=None, scheduler=None,
                 ledger_path: Path = LEDGER) -> dict:
    """Take a stage's live task for one machine out of its arm, canceling it if asked.

    A withdrawn entry stays in the ledger and still counts toward the cap, but no longer
    fixes which machine the arm uses. Returns the balance before and after and the status.
    """
    if management is None:
        management, scheduler = clients()
    organization = management.list_user_organizations()
    organization = getattr(organization, "organizations", organization)[0].id
    total = lambda: (lambda b: b.spark_credits + b.full_credits)(management.get_credit_balance(organization))
    ledger = read_ledger(ledger_path)
    entry = next(e for e in ledger if (e.get("machine"), e.get("stage")) == (machine, stage)
                 and not e.get("withdrawn"))
    before = total()
    if cancel and not scheduler.get_job(entry["job_id"]).cancel_requested:
        try:
            scheduler.cancel_job(entry["job_id"])
        except ValueError:
            pass    # the platform answers a cancel with an empty body, which the SDK cannot parse
    job = scheduler.get_job(entry["job_id"])
    entry["withdrawn"] = {"status": job.status, "cancel_requested": bool(cancel),
                          "balance_before": before, "balance_after": total(),
                          "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    ledger_path.write_text(json.dumps(ledger, indent=1) + "\n")
    print(f"  {machine}: {job.status}, cancel requested: {bool(cancel)}, "
          f"balance {before} -> {entry['withdrawn']['balance_after']}")
    return entry["withdrawn"]


def scrub(value):
    """A job record with every download link removed: they are pre-signed, so never saved."""
    if isinstance(value, dict):
        return {k: scrub(v) for k, v in value.items() if not k.endswith("_url")}
    if isinstance(value, (list, tuple)):
        return [scrub(v) for v in value]
    if isinstance(value, str) and value.startswith(("http://", "https://")):
        return "<link removed>"
    return value


def as_dict(record) -> dict:
    if record is None or isinstance(record, dict):
        return record or {}
    if hasattr(record, "model_dump"):
        return record.model_dump()
    return dict(vars(record))


def run_collect(stage: str, *, management=None, scheduler=None, ledger_path: Path = LEDGER,
                results_dir: Path = RESULTS) -> list[dict]:
    """Read back every job of a stage: status, results, calibration, proof. Spends nothing.

    Results go beside the ledger; the calibration file is saved whole, one per machine.
    A job that has not finished is reported as it stands and left for a later call.
    """
    if management is None:
        management, scheduler = clients()
    organization = management.list_user_organizations()
    organization = getattr(organization, "organizations", organization)[0].id
    balance = management.get_credit_balance(organization)
    collected = []
    for entry in (e for e in read_ledger(ledger_path) if e.get("stage") == stage):
        job = scheduler.get_job(entry["job_id"])
        record = {**entry, "status": job.status, "message": job.message,
                  "submitted_at": str(job.submitted_at), "transaction_id": job.transaction_id,
                  "has_output": bool(job.output_data_url),
                  "has_calibration": bool(job.calibration_data_url),
                  "proof": scrub(as_dict(job.proof)), "extra": scrub(as_dict(job.extra)),
                  "read": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        if job.output_data_url:
            record["output"] = scrub(scheduler.download_job_output(job))
        if job.calibration_data_url:
            name = f"cross_vendor_{stage.replace('-', '_')}_calibration_{entry['short_code'].replace(':', '_')}.json"
            (results_dir / name).write_text(json.dumps(
                scrub(scheduler.download_job_calibration(job)), indent=1) + "\n")
            record["calibration_file"] = name
        collected.append(record)
        print(f"  {entry['machine']:<24} {job.status}  output: {record['has_output']}  "
              f"calibration: {record['has_calibration']}  proof: {bool(record['proof'])}")
    out = results_dir / f"cross_vendor_{stage.replace('-', '_')}.json"
    out.write_text(json.dumps({"balance_credits": balance.spark_credits + balance.full_credits,
                               "jobs": collected}, indent=1) + "\n")
    print(f"balance {balance.spark_credits + balance.full_credits} credits; wrote {out.name}")
    return collected


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["targets", "compile", "ibm-rounded", *STAGE_MACHINES])
    parser.add_argument("--machine", action="append", choices=list(SHORT_CODE))
    parser.add_argument("--quote", action="store_true")
    parser.add_argument("--yes-spend-money", action="store_true")
    parser.add_argument("--collect", action="store_true", help="read back the stage's jobs; spends nothing")
    parser.add_argument("--withdraw", choices=["failed", "cancel"],
                        help="retire the --machine task of this stage; 'cancel' also cancels it")
    args = parser.parse_args()
    if args.stage == "targets":
        return run_targets()
    if args.stage == "compile":
        return run_compile()
    if args.stage == "ibm-rounded":
        return run_ibm_rounded()
    if args.withdraw:
        if not args.machine or len(args.machine) != 1:
            raise SystemExit("--withdraw needs exactly one --machine")
        run_withdraw(args.stage, args.machine[0], cancel=args.withdraw == "cancel")
        return
    if args.collect:
        run_collect(args.stage)
        return
    if args.stage == "control":
        run_stage(args.stage, args.machine, quote=args.quote, yes_spend_money=args.yes_spend_money,
                  circuit_for=lambda task, code: CONTROL_QASM[task["circuit"]])
        return
    if args.stage != "step-zero" and (args.quote or args.yes_spend_money):
        raise SystemExit("main-run circuits are fixed by the plan's amendment after step zero; "
                         "this stage is not open yet")
    run_stage(args.stage, args.machine, quote=args.quote, yes_spend_money=args.yes_spend_money,
              circuit_for=lambda task, code: step_zero_qasm())


if __name__ == "__main__":
    main()
