"""IQM Resonance side of the cross-vendor script. Runs under ``.venv-iqm``.

``cross_vendor_run.py`` runs in the main environment, whose qiskit the IQM client
cannot share, so it talks to this file over a pipe: one JSON request on stdin, one
JSON answer on stdout. The token is read from ``~/.iqm.env`` and never written
anywhere: any error text is scrubbed of it before it leaves.

Requests: ``status``, ``calibration``, ``validate`` (builds the job definition and
sends nothing), ``submit`` (only with ``"send": true``), ``collect``.
"""
import json
import re
import sys
from pathlib import Path

URL = "https://resonance.meetiqm.com"
CREDENTIALS = Path.home() / ".iqm.env"
#: While this is not None, nothing is sent to IQM on any path. Only the account owner lifts it.
IQM_BLOCK = "IQM submissions are blocked by the account owner: balance -53.25 credits, a charge in question"
CZ_METRIC, READOUT_METRIC = "fidelity:par=d2", "assignment_error"


def token() -> str:
    match = re.search(r'IQM_TOKEN=["\']?([^"\'\s]+)', CREDENTIALS.read_text())
    if not match:
        raise SystemExit(f"{CREDENTIALS.name}: no IQM_TOKEN")
    return match.group(1)


def backend_for(alias: str):
    from iqm.qiskit_iqm import IQMProvider
    return IQMProvider(URL, quantum_computer=alias, token=token()).get_backend()


def options(registered: dict):
    """The registered options, set one by one: nothing is left to a default."""
    from iqm.iqm_client import CircuitCompilationOptions, DDMode, HeraldingMode
    return CircuitCompilationOptions(
        heralding_mode=HeraldingMode(registered["heralding_mode"]),
        dd_mode=DDMode(registered["dd_mode"]),
        active_reset_cycles=registered["active_reset_cycles"])


def build(backend, wire: dict):
    """The circuit as sent: ``r``, ``cz`` and ``measure`` on named physical qubits."""
    from qiskit import QuantumCircuit
    circuit = QuantumCircuit(backend.num_qubits, wire["clbits"])
    at = backend.qubit_name_to_index
    for op in wire["ops"]:
        qubits = [at(q) for q in op["qubits"]]
        if op["name"] == "r":
            circuit.r(*op["params"], qubits[0])
        elif op["name"] == "cz":
            circuit.cz(*qubits)
        elif op["name"] == "measure":
            circuit.measure(qubits[0], op["clbit"])
        else:
            raise SystemExit(f"not a native IQM operation: {op['name']}")
    return circuit


def calibration(backend) -> dict:
    """Each calibrated coupler's ``cz`` error and each qubit's readout error."""
    record = backend.client.get_calibration_quality_metrics()["metrics"]
    cz, stamps = {}, set()
    for implementation in record["irb"]["cz"].values():
        for locus, fields in implementation.items():
            found = fields.get(CZ_METRIC)
            if found is not None and not found.invalid:
                cz["__".join(sorted(locus.split("__")))] = 1.0 - float(found.value)
                stamps.add(str(found.created_timestamp))
    readout = {}
    for qubit, fields in record["ssro"]["measure"]["constant"].items():
        found = fields.get(READOUT_METRIC)
        if found is not None and not found.invalid:
            readout[qubit] = float(found.value)
    architecture = backend.client.get_dynamic_quantum_architecture()
    calibrated = {"__".join(sorted(locus)) for locus in architecture.gates["cz"].loci}
    return {"calibration_set_id": str(architecture.calibration_set_id),
            "metrics_from": min(stamps) if stamps else None,
            "qubits": [backend.index_to_qubit_name(i) for i in range(backend.num_qubits)],
            "cz_error": {k: v for k, v in sorted(cz.items()) if k in calibrated},
            "readout_error": dict(sorted(readout.items())),
            "source": {"cz": f"metrics.irb.cz.*.{CZ_METRIC}",
                       "readout": f"metrics.ssro.measure.constant.*.{READOUT_METRIC}"}}


def handle(request: dict) -> dict:
    if request["action"] == "submit" and IQM_BLOCK:
        raise SystemExit(IQM_BLOCK)
    backend = backend_for(request["alias"])
    action = request["action"]
    if action == "status":
        return {"health": backend.client.get_health(), "qubits": backend.num_qubits,
                "calibration_set_id": str(backend._calibration_set_id)}
    if action == "calibration":
        return calibration(backend)
    if action in ("validate", "submit"):
        if str(backend._calibration_set_id) != request["calibration_set_id"]:
            raise SystemExit("the calibration set has changed since the circuit was chosen; "
                             f"now {backend._calibration_set_id}")
        circuit, chosen = build(backend, request["circuit"]), options(request["options"])
        definition = backend.create_circuit_job_definition(
            circuit, shots=request["shots"], circuit_compilation_options=chosen)
        answer = {"circuits": len(definition.circuits),
                  "instructions": len(definition.circuits[0].instructions),
                  "shots": request["shots"], "options": request["options"],
                  "calibration_set_id": str(backend._calibration_set_id)}
        if action == "submit":
            if request.get("send") is not True:
                raise SystemExit("submit without send: nothing sent")
            job = backend.run(circuit, shots=request["shots"],
                              circuit_compilation_options=chosen, memory=False)
            answer["job_id"] = str(job.job_id())
        return answer
    if action == "collect":
        job = backend.retrieve_job(request["job_id"], memory=False)
        status = job.status().name
        answer = {"job_id": request["job_id"], "status": status}
        try:
            answer["queue_position"] = job.queue_position(refresh=True)
        except Exception:                                    # not every state has one
            answer["queue_position"] = None
        answer["timeline"] = [{"source": str(t.source), "status": str(t.status), "timestamp": str(t.timestamp)}
                              for t in backend.client.get_job(request["job_id"]).job_data.timeline]
        if status == "DONE" and request.get("counts", True):
            result = job.result()
            answer["counts"] = dict(result.get_counts())
            answer["returned"] = sorted(result.to_dict())
            answer["timestamps"] = {k: str(v) for k, v in (getattr(result, "timestamps", None) or {}).items()}
        elif status == "ERROR":
            answer["message"] = job.error_message()
        return answer
    raise SystemExit(f"unknown action {action}")


def main() -> None:
    request = json.loads(sys.stdin.read())
    try:
        print(json.dumps(handle(request), default=str))
    except BaseException as error:                           # scrubbed, then re-raised as text
        secret = token()
        raise SystemExit(f"{type(error).__name__}: {error}".replace(secret, "<token>")) from None


if __name__ == "__main__":
    main()
