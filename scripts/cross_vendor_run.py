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
from cross_vendor_bridge_iqm import IQM_BLOCK  # noqa: E402  (one constant for every path)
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
#: The file as saved and pinned by the plan's amendment of 2026-12-22: what a main arm sends.
MAIN_SHA256 = "bd98645738488dacd96098a2da6fd1b0e8a5b81a6d7fa2f6e392b37ec8d86da6"
#: Main arms open to quotes and spending: a machine joins once its control and step zero
#: have passed and a dated amendment has fixed its prediction.
MAIN_OPEN = ("Rigetti Cepheus-1-108Q",)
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


def planned_tasks(stage: str, machines=None, circuits=None) -> list[dict]:
    tasks = []
    for machine in machines or STAGE_MACHINES[stage]:
        if stage == "control":
            tasks += [{"machine": machine, "stage": stage, "replicate": k, "circuit": name,
                       "shots": STEP_ZERO_SHOTS} for k, name in enumerate(CONTROL_QASM, 1)
                      if not circuits or name in circuits]
        elif stage == "step-zero":
            tasks.append({"machine": machine, "stage": stage, "replicate": 1, "circuit": "chain",
                          "shots": STEP_ZERO_SHOTS})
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


def pinned_main_qasm(path: Path = MAIN_QASM) -> bytes:
    """The saved circuit file, or a refusal if it is not the one the plan pins."""
    text = path.read_bytes()
    found = hashlib.sha256(text).hexdigest()
    if found != MAIN_SHA256:
        raise Refused(f"{path.name} has SHA-256 {found}, not the pinned {MAIN_SHA256}")
    return text


def step_zero_qasm() -> bytes:
    """X on qubits 0 and 2 of six: the one outcome is 000101 if bit 0 is written last.

    The idle qubits carry an identity: the platform's precompiler rejects a circuit
    whose used qubits are not contiguous.
    """
    return (b'OPENQASM 2.0;\ninclude "qelib1.inc";\nqreg q[6];\ncreg c[6];\n'
            b"x q[0];\nid q[1];\nx q[2];\nid q[3];\nid q[4];\nid q[5];\nmeasure q -> c;\n")


def chain_qasm() -> bytes:
    """A known answer with no idle qubit and no identity: 000111 if bit 0 is written last.

    Rigetti's step zero through Open Quantum returned 111000 (2026-12-21): there, qubit 0
    is written first.
    """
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
              management=None, scheduler=None, ledger_path: Path = LEDGER,
              circuits=None, require_accepting: bool = False) -> list[dict]:
    """Price, and only on request quote or send, every task of one stage, in order."""
    tasks = planned_tasks(stage, machines, circuits)
    if yes_spend_money and IQM_BLOCK and any(t["machine"] == "IQM Emerald" for t in tasks):
        raise Refused(IQM_BLOCK)
    ledger = read_ledger(ledger_path)
    if stage in ("main", "second-day"):
        # A restarted arm sends only what is missing: a replicate already recorded, and not
        # withdrawn, is never sent twice.
        held = {(e["machine"], e["replicate"], e.get("part")) for e in ledger
                if e.get("stage") == stage and not e.get("withdrawn")}
        tasks = [t for t in tasks if (t["machine"], t["replicate"], t.get("part")) not in held]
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
        if require_accepting and yes_spend_money and not accepting_jobs(management, code):
            raise Refused(f"REFUSING {task['machine']} r{task['replicate']}: {code} is not accepting jobs")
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


# --- the direct platforms: IQM Resonance and Quantum Inspire --------------------------
#
# Their SDKs pin a different qiskit, so each lives in its own environment and is
# reached through a bridge script over a pipe. Nothing below sends a job unless
# ``send`` is true, and that is only ever set from ``--yes-submit``.

ROOT = RESULTS.parent.parent
DIRECT = {
    "IQM Emerald": {"platform": "iqm", "route": "IQM Resonance", "alias": "emerald",
                    "python": ROOT / ".venv-iqm" / "bin" / "python",
                    "bridge": ROOT / "scripts" / "cross_vendor_bridge_iqm.py"},
    "QI Tuna-9": {"platform": "qi", "route": "Quantum Inspire", "backend": "Tuna-9",
                  "python": ROOT / ".venv-qi" / "bin" / "python",
                  "bridge": ROOT / "scripts" / "cross_vendor_bridge_qi.py"},
}
#: One known-answer job each at step zero; at most the registered replicates after it.
DIRECT_STAGES = {"direct-step-zero": {"replicates": 1, "shots": STEP_ZERO_SHOTS},
                 "direct-main": {"replicates": 10, "shots": plan.SHOTS},
                 # exploratory, registered nowhere: small known-answer circuits on Tuna-9
                 "direct-diagnostic": {"replicates": 16, "shots": 200}}
#: IQM's candidates: 200 seeds, so its search is nearer the whole-device one IBM's compile makes.
IQM_SEEDS = range(200)
PINNED = RESULTS / "cross_vendor_pinned.json"
#: IQM's options as registered, set explicitly and saved with each job.
IQM_OPTIONS = {"heralding_mode": "none", "dd_mode": "disabled", "active_reset_cycles": None}
#: Quantum Inspire's limits, used when the platform does not state them.
QI_LIMITS = {"max_jobs_per_batch_job": 5, "batchjobs_per_queue_limit": 5,
             "job_execution_time_limit": 300.0}
#: Tuna durations from the vendor's knowledge base, in seconds.
QI_DURATION = {"init": 500e-6, "one_qubit": 20e-9, "cz": 60e-9, "measure": 800e-9}
CHAIN_EXPECTED = "000111"
FINAL = {"DONE", "ERROR", "CANCELLED", "completed", "failed", "cancelled"}


def bridge(machine: str, request: dict) -> dict:
    """One request to a platform's bridge. Its stderr is shown only on failure."""
    import subprocess

    where = DIRECT[machine]
    key = "alias" if where["platform"] == "iqm" else "backend"
    done = subprocess.run([str(where["python"]), str(where["bridge"])],
                          input=json.dumps({**request, key: where[key]}),
                          capture_output=True, text=True, timeout=600)
    if done.returncode != 0:
        raise Refused(f"{where['route']}: {done.stderr.strip().splitlines()[-1][:300]}")
    return json.loads(done.stdout)


def chain_logical():
    """The known-answer circuit: qubits 0, 1, 2 end in 1, so 000111 with bit 0 last."""
    from qiskit import QuantumCircuit

    circuit = QuantumCircuit(6, 6)
    circuit.x(0)
    for control, target in ((0, 1), (1, 2), (3, 4), (4, 5)):
        circuit.cx(control, target)
    circuit.measure(range(6), range(6))
    return circuit


def to_wire(circuit, physical: list) -> dict:
    """A compiled circuit as plain data: operations on the device's own qubit labels."""
    ops = []
    for inst in circuit.data:
        name = inst.operation.name
        if name == "barrier":
            continue
        op = {"name": name, "qubits": [physical[circuit.find_bit(q).index] for q in inst.qubits]}
        if name == "measure":
            op["clbit"] = circuit.find_bit(inst.clbits[0]).index
        elif inst.operation.params:
            op["params"] = [float(x) for x in inst.operation.params]
        ops.append(op)
    used = sorted({q for op in ops for q in op["qubits"]}, key=str)
    counts = {}
    for op in ops:
        counts[op["name"]] = counts.get(op["name"], 0) + 1
    return {"ops": ops, "clbits": circuit.num_clbits, "qubits_used": used, "counts": counts}


def from_wire(wire: dict):
    """The circuit a wire describes, on as many qubits as it uses, for checking it."""
    from qiskit import QuantumCircuit

    at = {q: i for i, q in enumerate(wire["qubits_used"])}
    circuit = QuantumCircuit(len(at), wire["clbits"])
    for op in wire["ops"]:
        qubits = [at[q] for q in op["qubits"]]
        if op["name"] == "measure":
            circuit.measure(qubits[0], op["clbit"])
        else:
            getattr(circuit, op["name"])(*op.get("params", []), *qubits)
    return circuit


# IQM: the candidate with the lowest registered estimate, from the calibration record.

def coupler(a: str, b: str) -> str:
    return "__".join(sorted((a, b)))


def iqm_estimate(wire: dict, calibration: dict) -> float:
    """The registered estimate over each used coupler's and qubit's own figures.

    1 - prod(1 - e2 of the coupler, per ``cz``) * prod(1 - readout error, per measured qubit).
    """
    survive = 1.0
    for op in wire["ops"]:
        if op["name"] == "cz":
            survive *= 1.0 - calibration["cz_error"][coupler(*op["qubits"])]
        elif op["name"] == "measure":
            survive *= 1.0 - calibration["readout_error"][op["qubits"][0]]
    return 1.0 - survive


def iqm_coupling(calibration: dict, only=None):
    """Couplers that are calibrated and have both a gate figure and readout figures."""
    from qiskit.transpiler import CouplingMap

    names = calibration["qubits"]
    index = {q: i for i, q in enumerate(names)}
    edges = []
    for key in calibration["cz_error"]:
        a, b = key.split("__")
        if all(q in calibration["readout_error"] for q in (a, b)) and (only is None or {a, b} <= set(only)):
            edges.append([index[a], index[b]])
    coupling = CouplingMap(edges)
    coupling.make_symmetric()
    return coupling


def iqm_compile(circuit, calibration: dict, seed: int, only=None) -> dict:
    from qiskit import transpile

    compiled = transpile(circuit, basis_gates=["r", "cz"], optimization_level=3,
                         coupling_map=iqm_coupling(calibration, only), seed_transpiler=seed)
    return to_wire(compiled, calibration["qubits"])


def iqm_select(calibration: dict, candidates=None, seeds=IQM_SEEDS) -> dict:
    """Of the candidates, the lowest estimate; ties to fewer ``cz``, then seed."""
    if candidates is None:
        registered = logical_circuit()
        candidates = {seed: iqm_compile(registered, calibration, seed) for seed in seeds}
    rows = [(round(iqm_estimate(wire, calibration), 12), wire["counts"].get("cz", 0), seed)
            for seed, wire in candidates.items()]
    estimate, cz, seed = min(rows)
    return {"seed": seed, "estimate": estimate, "cz": cz, "candidates": len(rows),
            "qubits": candidates[seed]["qubits_used"], "circuit": candidates[seed],
            "estimates": {str(s): e for e, _, s in sorted(rows, key=lambda r: r[2])}}


def wire_sha256(wire: dict) -> str:
    return hashlib.sha256(json.dumps(wire["ops"], sort_keys=True).encode()).hexdigest()


def estimate_from(figures: dict) -> float:
    """The registered estimate from saved figures: one entry per gate and per measured qubit."""
    survive = 1.0
    for kind in figures.values():
        for error, uses in kind.values():
            survive *= (1.0 - error) ** uses
    return 1.0 - survive


def iqm_figures(wire: dict, calibration: dict) -> dict:
    """Each used coupler's and qubit's figure, with how many times the circuit uses it."""
    figures = {"cz": {}, "measure": {}}
    for op in wire["ops"]:
        if op["name"] == "cz":
            key = coupler(*op["qubits"])
            figures["cz"][key] = [calibration["cz_error"][key], figures["cz"].get(key, [0, 0])[1] + 1]
        elif op["name"] == "measure":
            figures["measure"][op["qubits"][0]] = [calibration["readout_error"][op["qubits"][0]], 1]
    return figures


def ibm_figures(circuit, target) -> dict:
    """The same for an IBM circuit, from the device's reported gate and readout errors."""
    figures = {}
    for inst in circuit.data:
        name = inst.operation.name
        if inst.operation.num_qubits == 2 or name == "measure":
            qubits = tuple(circuit.find_bit(q).index for q in inst.qubits)
            kind = figures.setdefault(name, {})
            key = ",".join(map(str, qubits))
            kind[key] = [target[name][qubits].error, kind.get(key, [0, 0])[1] + 1]
    return figures


def ibm_registered_circuit():
    """The saved registered circuit for ``ibm_kingston`` at one layer, and where it sits."""
    cfg = eh.PLANS["fractional"]
    records = eh.expand_fractional(json.loads(cfg["params"].read_text()))
    index = next(i for i, r in enumerate(records) if (r["reps"], r["basis"]) == (1, "cz+rzz"))
    return eh.load_circuits(cfg["circuits"])[index], index, cfg["circuits"]


def run_pin(call=bridge) -> None:
    """Read both calibration records, choose IQM's circuit, and save what the plan pins.

    Reads only: nothing is submitted and no QPU time is used.
    """
    from qiskit_ibm_runtime import QiskitRuntimeService

    now = lambda: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())  # noqa: E731
    circuit, index, saved = ibm_registered_circuit()
    backend = QiskitRuntimeService().backend("ibm_kingston", use_fractional_gates=True)
    figures = ibm_figures(circuit, backend.target)
    ibm = {"machine": "ibm_kingston", "read": now(),
           "calibration": str(backend.properties().last_update_date),
           "file": saved.name, "circuit_index": index,
           "sha256": hashlib.sha256(saved.read_bytes()).hexdigest(),
           "source": "reported rzz and cz gate errors and readout errors of the device target",
           "figures": figures, "estimate": estimate_from(figures)}
    calibration = call("IQM Emerald", {"action": "calibration"})
    chosen = iqm_select(calibration)
    figures = iqm_figures(chosen["circuit"], calibration)
    iqm = {"machine": "IQM Emerald", "read": now(),
           "calibration_set_id": calibration["calibration_set_id"],
           "metrics_from": calibration["metrics_from"], "source": calibration["source"],
           "seed": chosen["seed"], "candidates": chosen["candidates"], "cz": chosen["cz"],
           "qubits": chosen["qubits"], "gates": chosen["circuit"]["counts"],
           "sha256": wire_sha256(chosen["circuit"]), "figures": figures,
           "estimate": estimate_from(figures), "estimates_by_seed": chosen["estimates"],
           "circuit": chosen["circuit"]}
    wire, seed = tuna9_native(tuna9_circuit()[0]), tuna9_circuit()[1]
    checked = call("QI Tuna-9", {"action": "validate", "circuit": wire, "shots": plan.SHOTS})
    tuna = {"machine": "QI Tuna-9", "seed": seed, "qubits": wire["qubits_used"],
            "gates": wire["counts"], "sha256": checked["cqasm_sha256"], "cqasm": checked["cqasm"]}
    kept = json.loads(PINNED.read_text()) if PINNED.exists() else {}
    PINNED.write_text(json.dumps({**kept, "ibm": ibm, "iqm": iqm, "tuna9": tuna}, indent=1) + "\n")
    print(f"IBM  estimate {ibm['estimate']:.4f}  file sha256 {ibm['sha256']}")
    print(f"IQM  estimate {iqm['estimate']:.4f}  seed {iqm['seed']}, {iqm['cz']} cz on {iqm['qubits']}, "
          f"set {iqm['calibration_set_id']}  sha256 {iqm['sha256']}")
    print(f"Tuna-9 cQASM sha256 {tuna['sha256']}")
    print(f"wrote {PINNED.name}")


def iqm_chain(calibration: dict, qubits: list) -> dict:
    """The chain circuit on the selected six qubits: fewest ``cz`` over the 20 seeds."""
    rows = [(wire["counts"].get("cz", 0), seed, wire)
            for seed in COMPILE_SEEDS
            for wire in [iqm_compile(chain_logical(), calibration, seed, only=qubits)]]
    return min(rows, key=lambda r: r[:2])[2]


# Quantum Inspire: native gates on the registered six qubits, every angle on the grid.

def tuna9_native(circuit, physical=None) -> dict:
    """``h`` written as rz(180) then ry(90), which is exact; everything else passes."""
    out = circuit.copy_empty_like()
    for inst in circuit.data:
        if inst.operation.name == "h":
            out.rz(math.pi, inst.qubits[0])
            out.ry(math.pi / 2, inst.qubits[0])
        elif inst.operation.name == "cx":
            control, target = inst.qubits
            out.rz(math.pi, target), out.ry(math.pi / 2, target)
            out.cz(control, target)
            out.rz(math.pi, target), out.ry(math.pi / 2, target)
        else:
            out.append(inst.operation, inst.qubits, inst.clbits)
    if off_grid(out):
        raise Refused("a Tuna-9 rotation is off the 5-degree grid")
    wire = to_wire(out, physical or TUNA9_QUBITS)
    edges = {tuple(sorted(e)) for e in TUNA9_EDGES}
    if any(tuple(sorted(op["qubits"])) not in edges for op in wire["ops"] if op["name"] == "cz"):
        raise Refused("a Tuna-9 cz is not on a coupler: the platform does no routing")
    return {**wire, "num_qubits": 9}


#: Logical qubit k of the chain sits on TUNA9_QUBITS[k]: Q1-Q0-Q2 and Q4-Q6-Q8 are paths.
TUNA9_CHAIN_ORDER = [1, 0, 2, 4, 6, 8]


def tuna9_chain() -> dict:
    return tuna9_native(chain_logical(), TUNA9_CHAIN_ORDER)


def qi_seconds(wire: dict, shots: int) -> float:
    """An upper estimate of one job's run time from the vendor's stated durations."""
    counts = wire["counts"]
    one = sum(n for name, n in counts.items() if name not in ("cz", "measure"))
    per_shot = (QI_DURATION["init"] + one * QI_DURATION["one_qubit"]
                + counts.get("cz", 0) * QI_DURATION["cz"] + QI_DURATION["measure"])
    return shots * per_shot


def direct_refusals(machine: str, stage: str, ledger: list, *, sending: int = 1,
                    seconds: float = 0.0, limits=None, status: str = "") -> list:
    """Every reason not to send. IQM has no balance call, so its cap is a count."""
    live = [e for e in ledger if (e.get("machine"), e.get("stage")) == (machine, stage)
            and not e.get("withdrawn")]
    allowed = DIRECT_STAGES[stage]["replicates"]
    reasons = [IQM_BLOCK] if IQM_BLOCK and DIRECT[machine]["platform"] == "iqm" else []
    if len(live) + sending > allowed:
        reasons.append(f"{len(live)} already recorded for {machine} at {stage}; "
                       f"{sending} more would pass the {allowed} allowed")
    if DIRECT[machine]["platform"] == "qi":
        limits = {**QI_LIMITS, **(limits or {})}
        if sending > limits["max_jobs_per_batch_job"]:
            reasons.append(f"{sending} jobs in one batch; the limit is {limits['max_jobs_per_batch_job']}")
        queued = {e.get("batch_job_id", e.get("about_to_submit")) for e in ledger if e.get("machine") == machine
                  and not e.get("withdrawn") and e.get("status") not in FINAL}
        if len(queued) >= limits["batchjobs_per_queue_limit"]:
            reasons.append(f"{len(queued)} batches not yet finished; the limit is "
                           f"{limits['batchjobs_per_queue_limit']}")
        if seconds > limits["job_execution_time_limit"]:
            reasons.append(f"about {seconds:.0f} s a job; the limit is "
                           f"{limits['job_execution_time_limit']:.0f}")
        if status not in ("idle", "executing"):
            reasons.append(f"{machine} is {status or 'of unknown status'}")
    elif status != "online":
        reasons.append(f"{machine} is {status or 'of unknown status'}")
    return reasons


def bit_order(counts: dict, expected: str = CHAIN_EXPECTED) -> dict:
    """Whether the commonest outcome is the known answer, its mirror image, or neither."""
    if not counts:
        return {"verdict": "no counts"}
    top = max(counts, key=counts.get)
    plain = top.replace(" ", "")
    verdict = ("as expected" if plain == expected else
               "reversed" if plain == expected[::-1] else "unclear")
    return {"verdict": verdict, "top": top, "share": counts[top] / sum(counts.values())}


def direct_plan(machine: str, stage: str, call=bridge) -> dict:
    """What one direct machine would be sent at step zero, and its status now. Read-only."""
    shots = DIRECT_STAGES[stage]["shots"]
    if DIRECT[machine]["platform"] == "iqm":
        health = call(machine, {"action": "status"})
        calibration = call(machine, {"action": "calibration"})
        chosen = iqm_select(calibration)
        wire = iqm_chain(calibration, chosen["qubits"])
        return {"machine": machine, "status": health["health"].get("operational_status", ""),
                "shots": shots, "circuit": wire, "options": IQM_OPTIONS,
                "calibration_set_id": calibration["calibration_set_id"],
                "selection": {k: chosen[k] for k in ("seed", "estimate", "cz", "qubits", "candidates")},
                "estimate_source": calibration["source"], "limits": None, "seconds": 0.0}
    health = call(machine, {"action": "status"})
    wire = tuna9_chain()
    return {"machine": machine, "status": health["status"], "shots": shots, "circuit": wire,
            "options": None, "limits": health["limits"], "seconds": qi_seconds(wire, shots),
            "notice": health.get("messages")}


def run_direct(stage: str, machines=None, *, yes_submit: bool = False, call=bridge,
               ledger_path: Path = LEDGER) -> list:
    """Show, and only with ``yes_submit`` send, a direct stage. One record per vendor job."""
    if stage != "direct-step-zero":
        raise Refused("main-run circuits are pinned by the amendment after step zero; "
                      "this stage is not open yet")
    planned = []
    for machine in machines or list(DIRECT):
        ledger = read_ledger(ledger_path)
        found = direct_plan(machine, stage, call)
        wire, where = found["circuit"], DIRECT[machine]
        request = {"circuit": wire, "shots": found["shots"]}
        if where["platform"] == "iqm":
            request.update(options=IQM_OPTIONS, calibration_set_id=found["calibration_set_id"])
        checked = call(machine, {"action": "validate", **request})
        reasons = direct_refusals(machine, stage, ledger, seconds=found["seconds"],
                                  limits=found["limits"], status=found["status"])
        entry = {"machine": machine, "route": where["route"], "stage": stage, "replicate": 1,
                 "shots": found["shots"], "list_price": 0.0, "expected": CHAIN_EXPECTED,
                 "qubits": wire["qubits_used"], "gates": wire["counts"],
                 "circuit_sha256": wire_sha256(wire),
                 "provenance": f"run through {where['route']}"}
        if where["platform"] == "iqm":
            entry.update(options=IQM_OPTIONS, calibration_set_id=found["calibration_set_id"],
                         selection=found["selection"])
        else:
            entry.update(cqasm_sha256=checked["cqasm_sha256"])
        print(f"  {machine} ({where['route']}): status {found['status']}; {found['shots']} shots on "
              f"{wire['qubits_used']}; gates {wire['counts']}")
        print(f"    would record: {json.dumps(entry)[:600]}")
        if reasons:
            print(f"    WOULD REFUSE: {'; '.join(reasons)}")
        planned.append({**entry, "refusals": reasons})
        if not yes_submit:
            continue
        if reasons:
            raise Refused(f"REFUSING {machine}: " + "; ".join(reasons))
        # Written before anything is sent, so a crash mid-submit cannot leave a job that
        # the record does not know to look for; the vendor's job ID is added the moment
        # it exists.
        entry["about_to_submit"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        ledger.append(entry)
        ledger_path.write_text(json.dumps(ledger, indent=1) + "\n")
        sent = call(machine, {"action": "submit", "send": True, **request})
        entry["submitted"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        if where["platform"] == "iqm":
            entry["job_id"] = sent["job_id"]
        else:
            entry.update(job_id=str(sent["job_ids"][0]), batch_job_id=sent["batch_job_id"])
        ledger_path.write_text(json.dumps(ledger, indent=1) + "\n")
        print(f"    sent: vendor job {entry['job_id']}")
    if not yes_submit:
        print("DRY RUN: nothing sent. --yes-submit sends.")
    return planned


#: Tuna-9's main arm: ten replicates as two batch jobs of five, the platform's batch limit.
TUNA9_BATCHES = (5, 5)


def run_tuna9_main(*, yes_submit: bool = False, call=bridge, ledger_path: Path = LEDGER) -> list:
    """Show, and only with ``yes_submit`` send, Tuna-9's pinned circuit as two batches of five."""
    machine, stage, where = "QI Tuna-9", "direct-main", DIRECT["QI Tuna-9"]
    shots = DIRECT_STAGES[stage]["shots"]
    pinned = json.loads(PINNED.read_text())["tuna9"]
    wire = tuna9_native(tuna9_circuit()[0])
    request = {"circuit": wire, "shots": shots}
    checked = call(machine, {"action": "validate", **request})
    seconds = qi_seconds(wire, shots)

    def refusals() -> list:
        health = call(machine, {"action": "status"})
        reasons = direct_refusals(machine, stage, read_ledger(ledger_path), sending=TUNA9_BATCHES[0],
                                  seconds=seconds, limits=health["limits"], status=health["status"])
        if checked["cqasm_sha256"] != pinned["sha256"]:
            reasons.append("the circuit is not the pinned one: cQASM SHA-256 differs")
        return reasons

    reasons = refusals()
    template = {"machine": machine, "route": where["route"], "stage": stage, "shots": shots,
                "list_price": 0.0, "qubits": wire["qubits_used"], "gates": wire["counts"],
                "circuit_sha256": wire_sha256(wire), "cqasm_sha256": checked["cqasm_sha256"],
                "provenance": f"run through {where['route']}"}
    print(f"  {machine}: {sum(TUNA9_BATCHES)} replicates of {shots} shots in batches of {TUNA9_BATCHES}; "
          f"gates {wire['counts']}; cQASM {checked['cqasm_sha256'][:12]} "
          f"({'matches' if checked['cqasm_sha256'] == pinned['sha256'] else 'DOES NOT MATCH'} the pin); "
          f"about {seconds:.2f} s a job")
    if reasons:
        print(f"    WOULD REFUSE: {'; '.join(reasons)}")
    if not yes_submit:
        print("DRY RUN: nothing sent. --yes-submit sends.")
        return reasons
    sent_entries, replicate = [], 0
    for number, size in enumerate(TUNA9_BATCHES, start=1):
        reasons = refusals()
        if reasons:
            raise Refused(f"REFUSING {machine}, batch {number}: " + "; ".join(reasons))
        ledger = read_ledger(ledger_path)
        stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        entries = [{**template, "replicate": replicate + k, "batch": number, "about_to_submit": stamp}
                   for k in range(1, size + 1)]
        replicate += size
        ledger += entries
        ledger_path.write_text(json.dumps(ledger, indent=1) + "\n")       # before anything is sent
        sent = call(machine, {"action": "submit", "send": True, "copies": size, **request})
        if len(sent["job_ids"]) != size:
            raise Refused(f"batch {number}: {len(sent['job_ids'])} job IDs for {size} jobs")
        for entry, job in zip(entries, sent["job_ids"]):
            entry.update(job_id=str(job), batch_job_id=sent["batch_job_id"],
                         submitted=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
        ledger_path.write_text(json.dumps(ledger, indent=1) + "\n")
        print(f"    batch {number} sent: batch job {sent['batch_job_id']}, jobs {sent['job_ids']}")
        sent_entries += entries
    return sent_entries


# --- IQM Emerald's main arm ------------------------------------------------------------
#: Measured, not listed: the step-zero job ran 1 second and cost 0.75 credits, read from the
#: IQM dashboard on 2026-12-21. How a part second is rounded is not known; a started second
#: is counted whole here.
IQM_CREDITS_PER_SECOND = 0.75
#: Ten replicates are sent only where they are projected to cost under this many credits.
IQM_CREDIT_CAP = 20.0
IQM_MINIMUM = 5                 # fewer replicates than this is INCOMPLETE
IQM_BILLED = "billed, read from the IQM dashboard 2026-12-21"      # never replaced by an estimate
IQM_RUN = ("execution_started", "execution_ended")


def iqm_pin(path: Path = PINNED) -> dict:
    """The IQM selection in force: the repeat made after a calibration change, else the pin."""
    pinned = json.loads(path.read_text())
    return pinned.get("iqm_reselected") or pinned["iqm"]


def run_iqm_reselect(call=bridge, path: Path = PINNED) -> dict:
    """Re-read IQM's calibration set; where it has changed, repeat the registered selection.

    Reads only. The repeat is saved beside the first selection, which stays as registered.
    """
    pinned = json.loads(path.read_text())
    calibration = call("IQM Emerald", {"action": "calibration"})
    current = iqm_pin(path)
    if calibration["calibration_set_id"] == current["calibration_set_id"]:
        print(f"IQM calibration set unchanged: {current['calibration_set_id']}")
        return current
    chosen = iqm_select(calibration)
    figures = iqm_figures(chosen["circuit"], calibration)
    again = {"machine": "IQM Emerald", "read": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
             "replaces_calibration_set_id": current["calibration_set_id"],
             "calibration_set_id": calibration["calibration_set_id"],
             "metrics_from": calibration["metrics_from"], "source": calibration["source"],
             "seed": chosen["seed"], "candidates": chosen["candidates"], "cz": chosen["cz"],
             "qubits": chosen["qubits"], "gates": chosen["circuit"]["counts"],
             "sha256": wire_sha256(chosen["circuit"]), "figures": figures,
             "estimate": estimate_from(figures), "estimates_by_seed": chosen["estimates"],
             "circuit": chosen["circuit"]}
    pinned["iqm_reselected"] = again
    path.write_text(json.dumps(pinned, indent=1) + "\n")
    print(f"IQM calibration set changed: {current['calibration_set_id']} -> {again['calibration_set_id']}")
    print(f"IQM  estimate {again['estimate']:.4f}  seed {again['seed']}, {again['cz']} cz on "
          f"{again['qubits']}  sha256 {again['sha256']}")
    return again


def iqm_seconds(timeline: list):
    """A job's runtime from its own timestamps: execution started to execution ended."""
    from datetime import datetime

    at = {t["status"].split(".")[-1].lower(): datetime.fromisoformat(t["timestamp"]) for t in timeline}
    if not all(mark in at for mark in IQM_RUN):
        return None
    return (at[IQM_RUN[1]] - at[IQM_RUN[0]]).total_seconds()


def iqm_credits(seconds: float) -> float:
    """Cost at the measured rate, each started second counted whole."""
    return math.ceil(seconds) * IQM_CREDITS_PER_SECOND


def iqm_allowance(live: list) -> int:
    """How many replicates in total may be sent, given what the record holds.

    One alone first. After it has read back: ten where ten are projected under the cap,
    else as many as fit under it; fewer than the minimum is refused.
    """
    if not live:
        return 1
    known = [e["credits"] for e in live if "credits" in e]
    if not known:
        raise Refused("replicate 1 has not read back: its runtime and cost are not known")
    each = max(known)
    total = DIRECT_STAGES["direct-main"]["replicates"]
    while total * each >= IQM_CREDIT_CAP:
        total -= 1
    if total < IQM_MINIMUM:
        raise Refused(f"at {each:.2f} credits a replicate only {total} fit under {IQM_CREDIT_CAP:.0f} "
                      f"credits; fewer than {IQM_MINIMUM} is INCOMPLETE")
    return total


def run_iqm_main(*, yes_submit: bool = False, call=bridge, ledger_path: Path = LEDGER,
                 pinned_path: Path = PINNED) -> list:
    """Show, and only with ``yes_submit`` send, IQM Emerald's selected circuit.

    One job a replicate: the first alone, the rest once its cost has been read back.
    """
    machine, stage, where = "IQM Emerald", "direct-main", DIRECT["IQM Emerald"]
    shots = DIRECT_STAGES[stage]["shots"]
    chosen = iqm_pin(pinned_path)
    wire = chosen["circuit"]
    health = call(machine, {"action": "status"})
    ledger = read_ledger(ledger_path)
    live = [e for e in ledger if (e.get("machine"), e.get("stage")) == (machine, stage)
            and not e.get("withdrawn")]
    total = iqm_allowance(live)
    sending = total - len(live)
    reasons = direct_refusals(machine, stage, ledger, sending=max(sending, 1),
                              status=health["health"].get("operational_status", ""))
    if wire_sha256(wire) != chosen["sha256"]:
        reasons.append("the circuit is not the selected one: SHA-256 differs")
    if health["calibration_set_id"] != chosen["calibration_set_id"]:
        reasons.append(f"the calibration set is now {health['calibration_set_id']}, not the selection's "
                       f"{chosen['calibration_set_id']}: the selection is repeated and noted first")
    if sending <= 0:
        reasons.append(f"{len(live)} of {total} replicates are already in the record")
    request = {"circuit": wire, "shots": shots, "options": IQM_OPTIONS,
               "calibration_set_id": chosen["calibration_set_id"]}
    if health["calibration_set_id"] == chosen["calibration_set_id"]:
        call(machine, {"action": "validate", **request})
    spent = sum(e.get("credits", e.get("projected_credits", 0.0)) for e in live)
    each = max([e["credits"] for e in live if "credits" in e], default=None)
    print(f"  {machine}: {max(sending, 0)} more of {total} replicates of {shots} shots on {chosen['qubits']}; "
          f"gates {chosen['gates']}; circuit {chosen['sha256'][:12]}; set {chosen['calibration_set_id']}; "
          f"options {IQM_OPTIONS}")
    print(f"    credits so far in the record {spent:.2f}"
          + (f"; projected for {total}: {total * each:.2f}" if each is not None else "; cost not yet measured"))
    if reasons:
        print(f"    WOULD REFUSE: {'; '.join(reasons)}")
    if not yes_submit:
        print("DRY RUN: nothing sent. --yes-submit sends.")
        return reasons
    if reasons:
        raise Refused(f"REFUSING {machine}: " + "; ".join(reasons))
    sent_entries = []
    for replicate in range(len(live) + 1, total + 1):
        entry = {"machine": machine, "route": where["route"], "stage": stage, "replicate": replicate,
                 "shots": shots, "list_price": 0.0, "qubits": chosen["qubits"], "gates": chosen["gates"],
                 "circuit_sha256": chosen["sha256"], "options": IQM_OPTIONS,
                 "calibration_set_id": chosen["calibration_set_id"],
                 "provenance": f"run through {where['route']}",
                 "about_to_submit": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        if each is not None:
            entry["projected_credits"] = each
        ledger.append(entry)
        ledger_path.write_text(json.dumps(ledger, indent=1) + "\n")       # before anything is sent
        sent = call(machine, {"action": "submit", "send": True, **request})
        entry.update(job_id=sent["job_id"], submitted=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
        ledger_path.write_text(json.dumps(ledger, indent=1) + "\n")
        print(f"    replicate {replicate} sent: vendor job {entry['job_id']}")
        sent_entries.append(entry)
    return sent_entries


# --- Tuna-9 diagnostics: exploratory, registered nowhere -------------------------------

DIAGNOSTICS = RESULTS / "cross_vendor_tuna9_diagnostics.json"
POSTHOC = RESULTS / "cross_vendor_tuna9_posthoc.json"
#: The six couplers the main circuit uses.
TUNA9_USED_COUPLERS = [(0, 1), (0, 2), (1, 4), (2, 4), (4, 6), (6, 8)]
CONVENTION_QUBIT = 0
RIGHT, THIRTY = math.pi / 2, math.pi / 6


def _one_qubit(name: str, steps: list) -> dict:
    q = CONVENTION_QUBIT
    ops = [{"name": gate, "qubits": [q], "params": [angle]} for gate, angle in steps]
    ops.append({"name": "measure", "qubits": [q], "clbit": 0})
    return {"name": name, "kind": "convention", "tested": q, "steps": steps,
            "wire": {"ops": ops, "clbits": 1, "num_qubits": 9, "qubits_used": [q]}}


def _share_of_ones(wire: dict, *, rz: float = 1.0, rx: float = 1.0) -> float:
    """P(1) on classical bit 0 under standard gate definitions, angles scaled as given."""
    scaled = {**wire, "ops": [{**op, "params": [op["params"][0] * {"rz": rz, "rx": rx}.get(op["name"], 1.0)]}
                              if "params" in op else op for op in wire["ops"]]}
    p = outcome_probabilities(from_wire(scaled))
    return float(sum(weight for outcome, weight in enumerate(p) if outcome & 1))


def tuna9_diagnostics() -> list:
    """Sixteen small circuits and the answer each should give, fixed before sending."""
    circuits = []
    for a, b in TUNA9_USED_COUPLERS:
        for tested, partner in ((a, b), (b, a)):
            ops = [{"name": "ry", "qubits": [tested], "params": [RIGHT]},
                   {"name": "cz", "qubits": [tested, partner]},
                   {"name": "ry", "qubits": [tested], "params": [-RIGHT]},
                   {"name": "measure", "qubits": [tested], "clbit": 0},
                   {"name": "measure", "qubits": [partner], "clbit": 1}]
            wire = {"ops": ops, "clbits": 2, "num_qubits": 9, "qubits_used": sorted((tested, partner))}
            circuits.append({"name": f"stray-phase coupler {a}-{b}, qubit {tested}", "kind": "stray-phase",
                             "coupler": [a, b], "tested": tested, "partner": partner, "wire": wire,
                             "expected_outcome": "00", "expected_share_of_ones": _share_of_ones(wire),
                             "if_stray_rz": "share of 1s on the tested qubit is sin^2(phase/2)"})
    conventions = [
        _one_qubit("Rz(30) once: Ry(90), Rz(30), Rx(90)", [("ry", RIGHT), ("rz", THIRTY), ("rx", RIGHT)]),
        _one_qubit("Rz(30) three times: Ry(90), 3 x Rz(30), Rx(90)",
                   [("ry", RIGHT)] + [("rz", THIRTY)] * 3 + [("rx", RIGHT)]),
        _one_qubit("Rx(-30) three times", [("rx", -THIRTY)] * 3),
        _one_qubit("Rx(-30) six times", [("rx", -THIRTY)] * 6)]
    for circuit in conventions:
        factor = "rz" if "Rz" in circuit["name"] else "rx"
        circuit["expected_share_of_ones"] = _share_of_ones(circuit["wire"])
        circuit["share_of_ones_if"] = {label: _share_of_ones(circuit["wire"], **{factor: value})
                                       for label, value in (("sign reversed", -1.0), ("angle doubled", 2.0),
                                                            ("angle halved", 0.5), ("rotation ignored", 0.0))}
    circuits += conventions
    for circuit in circuits:
        if any(abs(p / ANGLE_STEP - round(p / ANGLE_STEP)) > 1e-9
               for op in circuit["wire"]["ops"] for p in op.get("params", [])):
            raise Refused(f"{circuit['name']}: a rotation is off the 5-degree grid")
        counts = {}
        for op in circuit["wire"]["ops"]:
            counts[op["name"]] = counts.get(op["name"], 0) + 1
        circuit["wire"]["counts"] = counts
    return circuits


def run_tuna9_diagnostic(*, yes_submit: bool = False, call=bridge, ledger_path: Path = LEDGER,
                         out: Path = DIAGNOSTICS) -> list:
    """Write the expectations, and only with ``yes_submit`` send the circuits in batches."""
    machine, stage, where = "QI Tuna-9", "direct-diagnostic", DIRECT["QI Tuna-9"]
    cap, shots = DIRECT_STAGES[stage]["replicates"], DIRECT_STAGES[stage]["shots"]
    circuits = tuna9_diagnostics()
    if len(circuits) > cap:
        raise Refused(f"{len(circuits)} circuits; at most {cap}")
    out.write_text(json.dumps({"exploratory": "registered nowhere; decides no verdict", "machine": machine,
                               "shots": shots, "circuits": circuits}, indent=1) + "\n")
    for circuit in circuits:
        print(f"  {circuit['name']:<52} expected share of 1s {circuit['expected_share_of_ones']:.3f}")
    batches = [circuits[i:i + QI_LIMITS["max_jobs_per_batch_job"]]
               for i in range(0, len(circuits), QI_LIMITS["max_jobs_per_batch_job"])]

    def refusals(sending: int) -> list:
        health = call(machine, {"action": "status"})
        return direct_refusals(machine, stage, read_ledger(ledger_path), sending=sending,
                               seconds=shots * (QI_DURATION["init"] + 1e-6), limits=health["limits"],
                               status=health["status"])

    reasons = refusals(len(batches[0]))
    if any(e.get("stage") == stage and not e.get("withdrawn") for e in read_ledger(ledger_path)):
        reasons.append("the diagnostics were already sent")
    if reasons:
        print(f"    WOULD REFUSE: {'; '.join(reasons)}")
    if not yes_submit:
        print(f"wrote {out.name}. DRY RUN: nothing sent. --yes-submit sends.")
        return reasons
    if reasons:
        raise Refused(f"REFUSING {machine}: " + "; ".join(reasons))
    sent_entries = []
    for number, batch in enumerate(batches, start=1):
        if number > 1 and (reasons := refusals(len(batch))):
            raise Refused(f"REFUSING {machine}, batch {number}: " + "; ".join(reasons))
        ledger = read_ledger(ledger_path)
        stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        entries = [{"machine": machine, "route": where["route"], "stage": stage, "shots": shots,
                    "list_price": 0.0, "name": c["name"], "replicate": circuits.index(c) + 1,
                    "batch": number, "circuit_sha256": wire_sha256(c["wire"]),
                    "provenance": f"run through {where['route']}; exploratory", "about_to_submit": stamp}
                   for c in batch]
        ledger += entries
        ledger_path.write_text(json.dumps(ledger, indent=1) + "\n")       # before anything is sent
        sent = call(machine, {"action": "submit", "send": True, "shots": shots,
                              "circuits": [c["wire"] for c in batch]})
        if len(sent["job_ids"]) != len(batch):
            raise Refused(f"batch {number}: {len(sent['job_ids'])} job IDs for {len(batch)} jobs")
        for entry, job in zip(entries, sent["job_ids"]):
            entry.update(job_id=str(job), batch_job_id=sent["batch_job_id"],
                         submitted=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
        ledger_path.write_text(json.dumps(ledger, indent=1) + "\n")
        print(f"    batch {number} sent: batch job {sent['batch_job_id']}, jobs {sent['job_ids']}")
        sent_entries += entries
    return sent_entries


def tuna9_diagnostic_report(*, expectations: Path = DIAGNOSTICS, posthoc: Path = POSTHOC,
                            collected: Path = RESULTS / "cross_vendor_direct_diagnostic.json") -> list:
    """Each circuit's share of 1s on the tested qubit beside what was expected."""
    circuits = json.loads(expectations.read_text())["circuits"]
    jobs = {job["replicate"]: job for job in json.loads(collected.read_text())["jobs"]}
    phases = json.loads(posthoc.read_text())["c"]["phases_degrees"] if posthoc.exists() else {}
    rows = []
    for number, circuit in enumerate(circuits, start=1):
        counts = jobs.get(number, {}).get("counts")
        row = {"name": circuit["name"], "expected": circuit["expected_share_of_ones"],
               "job_id": jobs.get(number, {}).get("job_id"), "counts": counts}
        if counts:
            total = sum(counts.values())
            row["observed"] = sum(n for key, n in counts.items() if key[-1] == "1") / total
            if circuit["kind"] == "stray-phase":
                row["partner_ones"] = sum(n for key, n in counts.items() if key[0] == "1") / total
        if circuit["kind"] == "stray-phase":
            a, b = circuit["coupler"]
            phase = phases.get(f"({a}, {b}):{circuit['tested']}")
            if phase is not None:
                row["fit_phase_degrees"] = phase
                row["fit_implies"] = math.sin(math.radians(phase) / 2) ** 2
        else:
            row["if"] = circuit["share_of_ones_if"]
        rows.append(row)
        print(f"  {row['name']:<52} expected {row['expected']:.3f}  observed "
              + (f"{row['observed']:.3f}" if "observed" in row else "  -  ")
              + (f"  fit implies {row['fit_implies']:.3f} ({row['fit_phase_degrees']:+.0f} deg)"
                 if "fit_implies" in row else "")
              + (f"  partner 1s {row['partner_ones']:.3f}" if "partner_ones" in row else ""))
    return rows


# --- ibm_kingston: the registered and the rounded circuit in one job ------------------

IBM_STAGE = "ibm-main"
IBM_REPLICATES = 10
IBM_ROUNDED_SHA256 = "560827214bf4b9d086217f77ad560245588c054995d3d9954a616ba86b554193"
IBM_COUNTS = RESULTS / "cross_vendor_ibm_main.json"
IBM_ARMS = ("registered", "rounded")


def ibm_main_circuits() -> tuple:
    """Both saved circuits, the order they are sent in, their hashes, and any mismatch."""
    registered, _, saved = ibm_registered_circuit()
    (rounded,) = eh.load_circuits(IBM_ROUNDED)
    hashes = {"registered": hashlib.sha256(saved.read_bytes()).hexdigest(),
              "rounded": hashlib.sha256(IBM_ROUNDED.read_bytes()).hexdigest()}
    expected = {"registered": json.loads(PINNED.read_text())["ibm"]["sha256"],
                "rounded": IBM_ROUNDED_SHA256}
    problems = [f"the {arm} circuit file is not the registered one: SHA-256 {hashes[arm][:12]}, "
                f"registered {expected[arm][:12]}" for arm in IBM_ARMS if hashes[arm] != expected[arm]]
    order = [(arm, replicate) for replicate in range(1, IBM_REPLICATES + 1) for arm in IBM_ARMS]
    return {"registered": registered, "rounded": rounded}, order, hashes, problems


def ibm_connect():
    from qiskit_ibm_runtime import QiskitRuntimeService, SamplerV2

    service = QiskitRuntimeService()
    return service, service.backend("ibm_kingston", use_fractional_gates=True), SamplerV2


def run_ibm_main(*, yes_submit: bool = False, connect=ibm_connect, ledger_path: Path = LEDGER):
    """Show, and only with ``yes_submit`` send, IBM's two arms as one job. Does not wait."""
    circuits, order, hashes, problems = ibm_main_circuits()
    service, backend, sampler_class = connect()
    shots = plan.SHOTS
    pubs = [(circuits[arm], None, shots) for arm, _ in order]
    estimate = eh._coarse_qpu_seconds(len(pubs), shots, [c.depth() for c, _, _ in pubs])
    remaining = service.usage().get("usage_remaining_seconds")
    ledger = read_ledger(ledger_path)
    reasons = list(problems)
    if not backend.status().operational:
        reasons.append(f"{backend.name} is not operational")
    if any(e.get("stage") == IBM_STAGE and not e.get("withdrawn") for e in ledger):
        reasons.append(f"an {IBM_STAGE} job is already recorded")
    if remaining is None or remaining < estimate:
        reasons.append(f"about {estimate:.0f} QPU s needed; {remaining} stated as remaining")
    entry = {"machine": backend.name, "route": "IBM Open Plan", "stage": IBM_STAGE, "shots": shots,
             "replicates": IBM_REPLICATES, "circuits": len(pubs),
             "order": "registered then rounded, alternating, ten times", "list_price": 0.0,
             "sha256": hashes,
             "two_qubit_gates": {arm: circuits[arm].num_nonlocal_gates() for arm in IBM_ARMS},
             "estimated_qpu_seconds": round(estimate, 1), "qpu_seconds_remaining": remaining,
             "options": {"dynamical_decoupling": False, "twirling_gates": False,
                         "twirling_measure": False},
             "calibration": eh._calibration_snapshot(backend), "provenance": "run on IBM Open Plan"}
    print(f"  {backend.name}: one job, {len(pubs)} circuits of {shots} shots, "
          f"{' / '.join(IBM_ARMS)} alternating; two-qubit gates {entry['two_qubit_gates']}")
    for arm in IBM_ARMS:
        print(f"    {arm:<10} SHA-256 {hashes[arm]}  "
              + ("matches" if not any(arm in p for p in problems) else "DOES NOT MATCH"))
    print(f"    about {estimate:.0f} QPU s (coarse); {remaining} remaining")
    if reasons:
        print(f"    WOULD REFUSE: {'; '.join(reasons)}")
    if not yes_submit:
        print("DRY RUN: nothing sent. --yes-submit sends.")
        return entry
    if reasons:
        raise Refused(f"REFUSING {backend.name}: " + "; ".join(reasons))
    sampler = sampler_class(mode=backend)
    sampler.options.dynamical_decoupling.enable = False
    sampler.options.twirling.enable_gates = False
    sampler.options.twirling.enable_measure = False
    entry["about_to_submit"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    ledger.append(entry)
    ledger_path.write_text(json.dumps(ledger, indent=1) + "\n")           # before anything is sent
    job = sampler.run(pubs)
    entry.update(job_id=job.job_id(), submitted=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    ledger_path.write_text(json.dumps(ledger, indent=1) + "\n")
    print(f"    sent: job {entry['job_id']}")
    return entry


def run_ibm_collect(*, counts: bool = True, connect=ibm_connect, ledger_path: Path = LEDGER,
                    out: Path = IBM_COUNTS):
    """IBM's job: its status, and with ``counts`` its twenty count tables. Sends nothing."""
    ledger = read_ledger(ledger_path)
    entry = next((e for e in ledger if e.get("stage") == IBM_STAGE and not e.get("withdrawn")), None)
    if entry is None or "job_id" not in entry:
        print(f"  no {IBM_STAGE} job with an ID in the record")
        return None
    service, _, _ = connect()
    job = service.job(entry["job_id"])
    status = str(getattr(job.status(), "name", job.status()))
    entry["status"] = status
    ledger_path.write_text(json.dumps(ledger, indent=1) + "\n")
    print(f"  {entry['machine']:<12} job {entry['job_id']}: {status}")
    if not counts or status != "DONE":
        return {"status": status}
    result = job.result()
    _, order, _, _ = ibm_main_circuits()
    if len(result) != len(order):
        raise Refused(f"{len(result)} results for {len(order)} circuits")
    try:
        metrics = job.metrics()
        timestamps = metrics.get("timestamps", {})
    except Exception:                                        # never lose counts to a diagnostic
        timestamps = {}
    record = {"backend": entry["machine"], "job_id": entry["job_id"], "status": status,
              "submitted": entry.get("submitted"), "timestamps": timestamps,
              "actual_qpu_seconds": eh.settled_qpu_seconds(job),
              "calibration_at_submission": entry.get("calibration"), "sha256": entry["sha256"],
              "two_qubit_gates": entry["two_qubit_gates"], "options": entry["options"],
              "results": [{"arm": arm, "replicate": replicate, "position": position,
                           "shots": entry["shots"], "counts": result[position].join_data().get_counts()}
                          for position, (arm, replicate) in enumerate(order)]}
    out.write_text(json.dumps(record, indent=1) + "\n")
    print(f"wrote {out.name}")
    return record


def unrecorded_jobs(ledger: list, call=bridge) -> list:
    """Quantum Inspire jobs on the account that the record does not hold."""
    known = {str(e["job_id"]) for e in ledger if "job_id" in e}
    return [{"job_id": str(job), **{k: batch[k] for k in ("batch_job_id", "status", "created_on")}}
            for batch in call("QI Tuna-9", {"action": "list"})["batches"]
            for job in batch["job_ids"] if str(job) not in known]


def run_direct_collect(stage: str, *, call=bridge, ledger_path: Path = LEDGER,
                       results_dir: Path = RESULTS, counts: bool = True) -> list:
    """Read back a direct stage: status, counts, bit order, what returned. Sends nothing."""
    ledger = read_ledger(ledger_path)
    out = results_dir / f"cross_vendor_{stage.replace('-', '_')}.json"
    kept = ({str(j["job_id"]): j for j in json.loads(out.read_text())["jobs"] if j.get("counts")}
            if stage == "direct-main" and out.exists() else {})
    collected = []
    for entry in ledger:
        if entry.get("stage") != stage or entry.get("machine") not in DIRECT:
            continue
        if "job_id" not in entry:
            collected.append({**entry, "status": "no vendor job ID recorded"})
            print(f"  {entry['machine']:<12} about to submit at {entry.get('about_to_submit')}, "
                  "and no vendor job ID was recorded: check the account")
            continue
        if counts and str(entry["job_id"]) in kept:          # read back before: kept as read then
            collected.append(kept[str(entry["job_id"])])
            continue
        back = scrub(call(entry["machine"], {"action": "collect", "job_id": entry["job_id"],
                                             "counts": counts}))
        entry["status"] = back["status"]
        seconds = iqm_seconds(back.get("timeline") or [])
        if seconds is not None and entry.get("credits_basis") != IQM_BILLED:      # IQM: no balance call, so spend is tracked here
            entry.update(runtime_seconds=seconds, credits=iqm_credits(seconds),
                         credits_basis=f"{IQM_CREDITS_PER_SECOND} a started second, measured at step zero")
        record = {**entry, **back, "read": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        if back.get("counts") and "expected" in entry:
            record["bit_order"] = bit_order(back["counts"], entry.get("expected", CHAIN_EXPECTED))
        collected.append(record)
        print(f"  {entry['machine']:<12} vendor job {entry['job_id']}: {back['status']}"
              + (f"; bit order {record['bit_order']['verdict']}" if "bit_order" in record else ""))
    ledger_path.write_text(json.dumps(ledger, indent=1) + "\n")
    if not counts:                                           # statuses only: no counts are read or saved
        return collected
    unrecorded = unrecorded_jobs(ledger, call)
    for job in unrecorded:
        print(f"  NOT IN THE RECORD: Quantum Inspire job {job['job_id']} "
              f"(batch {job['batch_job_id']}, {job['status']}, created {job['created_on']})")
    out.write_text(json.dumps({"jobs": collected, "unrecorded": unrecorded,
                               "unrecorded_note": "Quantum Inspire only: IQM's client has no "
                                                  "call that lists an account's jobs"}, indent=1) + "\n")
    print(f"wrote {out.name}")
    return collected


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


def device_codes(management, scheduler, organization) -> dict:
    """Job id to the short code of the device the platform holds against that job.

    A job's own record names no device. The account's job list gives each job's
    backend class, and the backend list gives that class's short code.
    """
    listed = management.list_backend_classes()
    code = {}
    for item in getattr(listed, "backend_classes", listed):
        item = as_dict(item)
        code[item.get("id")] = item.get("short_code")
    found = {}
    for status in (*ACTIVE_STATUSES, "Completed", "Failed", "Canceled"):
        for job in scheduler.list_jobs(organization_id=organization, status=status, limit=50).jobs:
            job = as_dict(job)
            if job.get("id") and code.get(job.get("backend_class_id")):
                found[job["id"]] = code[job["backend_class_id"]]
    return found


#: Devices whose Open Quantum counts are keyed with qubit 0 first, each shown by its own
#: step zero: Rigetti's chain circuit returned 111000 on 16 of 20 shots (job 2e0c1f51,
#: 2026-12-21), IonQ Forte Enterprise's on 100 of 100 (job df9e57b7, sent 2026-12-22).
#: A device absent from here has no step-zero answer, so its order is unknown.
OPEN_QUANTUM_QUBIT_0_FIRST = {"rigetti:cepheus-1-108q", "ionq:forte-ent"}


def open_quantum_counts(counts: dict, short_code: str) -> dict:
    """Counts as Open Quantum returned them, rekeyed with bit 0 written last.

    That is the order every score in this repository reads. A device whose order no
    step zero has shown is refused, never guessed.
    """
    if short_code not in OPEN_QUANTUM_QUBIT_0_FIRST:
        raise ValueError(f"no step zero has shown the bit order of {short_code}; its counts are not scored")
    rekeyed = {}
    for key, n in counts.items():
        key = key.replace(" ", "")[::-1]
        rekeyed[key] = rekeyed.get(key, 0) + n
    return rekeyed


def open_quantum_replicates(jobs: list) -> dict:
    """Machine -> one counts table per replicate, bit 0 last, the parts of a replicate pooled."""
    pooled = {}
    for job in sorted((j for j in jobs if j.get("output")),
                      key=lambda j: (j["replicate"], j.get("part", 1))):
        code = job.get("device_short_code") or job["short_code"]
        table = pooled.setdefault(job["machine"], {}).setdefault(job["replicate"], {})
        for key, n in open_quantum_counts(job["output"], code).items():
            table[key] = table.get(key, 0) + n
    return {machine: list(by_replicate.values()) for machine, by_replicate in pooled.items()}


def open_quantum_figures(calibration: dict, two_qubit_gates: int, qubits: int = 6) -> dict:
    """The registered estimate's inputs for a machine whose qubits the platform chooses.

    No coupler or qubit is ours to name there, so each figure is the device median:
    the median two-qubit error, used once per compiled gate, and the median readout
    error, once per measured qubit.
    """
    gate = sorted(1.0 - g["fidelity"]["value"] for g in calibration["gates"] if len(g["qubits"]) == 2)
    readout = sorted(1.0 - q["readout"]["fidelity"]["value"] for q in calibration["qubits"].values()
                     if "readout" in q)
    return {"cz": {f"median of {len(gate)} couplers": [statistics.median(gate), two_qubit_gates]},
            "measure": {f"median of {len(readout)} qubits": [statistics.median(readout), qubits]}}


def run_pin_open_quantum(machine: str, *, results_dir: Path = RESULTS, path: Path = PINNED) -> dict:
    """Pin one Open Quantum machine's estimate from its step-zero calibration file. Offline."""
    code = SHORT_CODE[machine]
    source = results_dir / f"cross_vendor_step_zero_calibration_{code.replace(':', '_')}.json"
    calibration = json.loads(source.read_text())
    compiled = json.loads(COMPILED.read_text())["machines"][machine]
    figures = open_quantum_figures(calibration, int(compiled["median"]))
    pinned = json.loads(path.read_text())
    pinned[code] = {"machine": machine, "through": "Open Quantum Public Compute",
                    "calibration_captured": calibration["snapshot"]["captured_at"],
                    "calibration_source": calibration["snapshot"]["source"],
                    "source": "step zero's calibration file: interleaved-benchmarking cz fidelity and "
                              "readout fidelity, device medians; local compile median of 20 seeds",
                    "circuit_file": MAIN_QASM.name, "sha256": MAIN_SHA256,
                    "figures": figures, "estimate": estimate_from(figures)}
    path.write_text(json.dumps(pinned, indent=1) + "\n")
    print(f"{machine}: estimate {pinned[code]['estimate']:.4f} against ibm_kingston "
          f"{pinned['ibm']['estimate']:.4f}; wrote {path.name}")
    return pinned[code]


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
    ledger = read_ledger(ledger_path)
    devices = device_codes(management, scheduler, organization)
    for entry in (e for e in ledger if e.get("stage") == stage):
        job = scheduler.get_job(entry["job_id"])
        if entry["job_id"] in devices:
            entry["device_short_code"] = devices[entry["job_id"]]
        record = {**entry, "status": job.status, "message": job.message,
                  "submitted_at": str(job.submitted_at), "transaction_id": job.transaction_id,
                  "has_output": bool(job.output_data_url),
                  "has_calibration": bool(job.calibration_data_url),
                  "proof": scrub(as_dict(job.proof)), "extra": scrub(as_dict(job.extra)),
                  "read": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        if job.output_data_url:
            record["output"] = scrub(scheduler.download_job_output(job))
            code = entry.get("device_short_code") or entry["short_code"]
            if entry.get("circuit") == "chain":
                record["bit_order_as_returned"] = bit_order(record["output"])
            if code in OPEN_QUANTUM_QUBIT_0_FIRST:
                record["counts"] = open_quantum_counts(record["output"], code)
        if job.calibration_data_url:
            name = f"cross_vendor_{stage.replace('-', '_')}_calibration_{entry['short_code'].replace(':', '_')}.json"
            (results_dir / name).write_text(json.dumps(
                scrub(scheduler.download_job_calibration(job)), indent=1) + "\n")
            record["calibration_file"] = name
        collected.append(record)
        print(f"  {entry['machine']:<24} {job.status}  device: {entry.get('device_short_code')}  "
              f"output: {record['has_output']}  "
              f"calibration: {record['has_calibration']}  proof: {bool(record['proof'])}")
    ledger_path.write_text(json.dumps(ledger, indent=1) + "\n")
    out = results_dir / f"cross_vendor_{stage.replace('-', '_')}.json"
    out.write_text(json.dumps({"balance_credits": balance.spark_credits + balance.full_credits,
                               "jobs": collected}, indent=1) + "\n")
    print(f"balance {balance.spark_credits + balance.full_credits} credits; wrote {out.name}")
    return collected


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["targets", "compile", "ibm-rounded", "pin", "pin-open-quantum", "iqm-reselect", IBM_STAGE, *STAGE_MACHINES,
                                          *DIRECT_STAGES])
    parser.add_argument("--machine", action="append", choices=[*SHORT_CODE, *DIRECT])
    parser.add_argument("--yes-submit", action="store_true",
                        help="send a direct stage to IQM Resonance or Quantum Inspire")
    parser.add_argument("--status", action="store_true",
                        help="statuses only for a direct or IBM stage: no counts are read")
    parser.add_argument("--circuit", action="append", choices=list(CONTROL_QASM),
                        help="send only this circuit of the control stage")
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
    if args.stage == "pin":
        return run_pin()
    if args.stage == "pin-open-quantum":
        if not args.machine or len(args.machine) != 1 or args.machine[0] not in SHORT_CODE:
            raise SystemExit("pin-open-quantum needs exactly one Open Quantum --machine")
        run_pin_open_quantum(args.machine[0])
        return
    if args.stage == "iqm-reselect":
        run_iqm_reselect()
        return
    if args.stage == IBM_STAGE:
        if args.collect or args.status:
            run_ibm_collect(counts=not args.status)
        else:
            run_ibm_main(yes_submit=args.yes_submit)
        return
    if args.stage in DIRECT_STAGES:
        if args.collect or args.status:
            run_direct_collect(args.stage, counts=not args.status)
        elif args.stage == "direct-diagnostic":
            run_tuna9_diagnostic(yes_submit=args.yes_submit)
        elif args.stage == "direct-main":
            if args.machine == ["IQM Emerald"]:
                run_iqm_main(yes_submit=args.yes_submit)
            elif args.machine == ["QI Tuna-9"]:
                run_tuna9_main(yes_submit=args.yes_submit)
            else:
                raise SystemExit("direct-main sends one machine at a time: name it with --machine")
        else:
            run_direct(args.stage, args.machine, yes_submit=args.yes_submit)
        return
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
                  circuit_for=lambda task, code: CONTROL_QASM[task["circuit"]], circuits=args.circuit,
                  require_accepting=True)
        return
    if args.stage == "main":
        closed = sorted(set(args.machine or STAGE_MACHINES["main"]) - set(MAIN_OPEN))
        if (args.quote or args.yes_spend_money) and closed:
            raise SystemExit(f"the main arm is open for {', '.join(MAIN_OPEN)} alone: name it with --machine "
                             f"(not open: {', '.join(closed)})")
        run_stage(args.stage, args.machine, quote=args.quote, yes_spend_money=args.yes_spend_money,
                  circuit_for=lambda task, code: pinned_main_qasm(), require_accepting=True)
        return
    if args.stage != "step-zero" and (args.quote or args.yes_spend_money):
        raise SystemExit("this stage is not open: no dated amendment of the plan has fixed its circuits")
    run_stage(args.stage, args.machine, quote=args.quote, yes_spend_money=args.yes_spend_money,
              circuit_for=lambda task, code: chain_qasm(),    # since the plan note of 2026-12-21
              require_accepting=True)


if __name__ == "__main__":
    main()
