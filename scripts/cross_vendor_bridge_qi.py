"""Quantum Inspire side of the cross-vendor script. Runs under ``.venv-qi``.

One JSON request on stdin, one JSON answer on stdout, as for the IQM bridge. There
is no token file: the platform's own ``qi login`` state is used and never read here.

Requests: ``status``, ``validate`` (converts to cQASM and sends nothing), ``submit``
(only with ``"send": true``), ``collect``, ``list`` (every batch job on the account).
"""
import hashlib
import json
import sys


def backend_type(name: str):
    from qi2_shared.utils import run_async
    from qiskit_quantuminspire.qi_provider import QIProvider
    provider = QIProvider()
    found = [t for t in run_async(provider._fetch_qi_backend_types()) if t.name == name]
    if len(found) != 1:
        raise SystemExit(f"expected one backend named {name}, found {len(found)}")
    return provider, found[0]


def build(wire: dict):
    """The circuit as sent: native gates on the device's own qubit numbers."""
    from qiskit import QuantumCircuit
    circuit = QuantumCircuit(wire["num_qubits"], wire["clbits"])
    for op in wire["ops"]:
        if op["name"] == "measure":
            circuit.measure(op["qubits"][0], op["clbit"])
        elif op["name"] in ("rx", "ry", "rz"):
            getattr(circuit, op["name"])(op["params"][0], op["qubits"][0])
        elif op["name"] in ("x", "cz"):
            getattr(circuit, op["name"])(*op["qubits"])
        else:
            raise SystemExit(f"not a native Tuna operation: {op['name']}")
    return circuit


def cqasm_of(circuit) -> str:
    from opensquirrel import Circuit
    from qiskit_quantuminspire import cqasm
    text = cqasm.dumps(circuit)
    Circuit.from_string(text)                                # it parses, or this raises
    return text


async def read_job(job_id: int, counts: bool = True) -> dict:
    from compute_api_client import ApiClient, BatchJobsApi, JobsApi, ResultsApi
    from qi2_shared.client import config
    async with ApiClient(config()) as client:
        job = await JobsApi(client).read_job_jobs_id_get(id=job_id)
        answer = {"job_id": job.id, "batch_job_id": job.batch_job_id, "status": job.status.value,
                  "message": job.message, "session_id": job.session_id,
                  "queued_at": job.queued_at, "finished_at": job.finished_at,
                  "number_of_shots": job.number_of_shots}
        page = await BatchJobsApi(client).read_batch_jobs_batch_jobs_get(id=job.batch_job_id)
        if page.items:
            batch = page.items[0]
            answer.update(batch_status=batch.status.value, backend_id=batch.backend_id,
                          reserved_at=batch.reserved_at)
        if counts and job.status.value == "completed":
            results = await ResultsApi(client).read_results_by_job_id_results_job_job_id_get(job_id=job_id)
            if results.items:
                found = results.items[0]
                answer.update(counts=found.results, shots_done=found.shots_done,
                              shots_requested=found.shots_requested,
                              execution_time_in_seconds=found.execution_time_in_seconds,
                              returned=sorted(found.model_dump()))
        return answer


async def list_batches() -> list:
    """Every batch job on the account, newest first, with the jobs in each."""
    from compute_api_client import ApiClient, BatchJobsApi
    from qi2_shared.client import config
    found, page = [], 1
    async with ApiClient(config()) as client:
        while True:
            got = await BatchJobsApi(client).read_batch_jobs_batch_jobs_get(page=page, size=100)
            found += [{"batch_job_id": b.id, "status": b.status.value, "created_on": b.created_on,
                       "job_ids": list(b.job_ids)} for b in got.items]
            if not got.items or page >= (got.pages or 1):
                return found
            page += 1


def handle(request: dict) -> dict:
    from qi2_shared.utils import run_async
    action = request["action"]
    if action == "collect":
        return run_async(read_job(int(request["job_id"]), request.get("counts", True)))
    if action == "list":
        return {"batches": run_async(list_batches())}
    provider, kind = backend_type(request["backend"])
    limits = {"max_jobs_per_batch_job": kind.max_jobs_per_batch_job,
              "batchjobs_per_queue_limit": kind.batchjobs_per_queue_limit,
              "job_execution_time_limit": kind.job_execution_time_limit,
              "max_number_of_shots": kind.max_number_of_shots}
    if action == "status":
        return {"status": kind.status.value, "qubits": kind.nqubits, "limits": limits,
                "messages": {k: v.content for k, v in kind.messages.items()},
                "topology": kind.topology}
    if action in ("validate", "submit") and "circuits" in request:
        # several different circuits as one batch job, one job each
        circuits = [build(wire) for wire in request["circuits"]]
        texts = [cqasm_of(circuit) for circuit in circuits]
        answer = {"cqasm": texts, "shots": request["shots"], "status": kind.status.value, "limits": limits}
        if action == "submit":
            if request.get("send") is not True:
                raise SystemExit("submit without send: nothing sent")
            job = provider.get_backend(request["backend"]).run(circuits, shots=request["shots"], memory=False)
            answer.update(batch_job_id=job.batch_job_id,
                          job_ids=[data.job_id for data in job.circuits_run_data])
        return answer
    if action in ("validate", "submit"):
        circuit = build(request["circuit"])
        text = cqasm_of(circuit)
        answer = {"cqasm_sha256": hashlib.sha256(text.encode()).hexdigest(), "cqasm": text,
                  "cqasm_lines": len(text.splitlines()), "shots": request["shots"],
                  "status": kind.status.value, "limits": limits}
        if action == "submit":
            if request.get("send") is not True:
                raise SystemExit("submit without send: nothing sent")
            copies = int(request.get("copies", 1))             # one batch job, one job a copy
            job = provider.get_backend(request["backend"]).run(
                circuit if copies == 1 else [circuit] * copies, shots=request["shots"], memory=False)
            answer.update(batch_job_id=job.batch_job_id,
                          job_ids=[data.job_id for data in job.circuits_run_data])
        return answer
    raise SystemExit(f"unknown action {action}")


def main() -> None:
    request = json.loads(sys.stdin.read())
    print(json.dumps(handle(request), default=str))


if __name__ == "__main__":
    main()
