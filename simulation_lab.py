"""Repeatable, isolated event scenarios using the real HospitalAgent."""
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from agent import HospitalAgent

SCENARIOS = {
    "Emergency arrival changes queue": {
        "setup": [
            ("doctor_added", dict(name="Dr Demo A", specialty="General")),
            ("patient_arrival", dict(name="Routine A", priority="Routine")),
            ("patient_arrival", dict(name="Urgent B", priority="Urgent")),
        ],
        "steps": [
            ("Emergency C arrives", "patient_arrival", dict(name="Emergency C", priority="Emergency")),
            ("Staff confirms next consultation", "start_next", {}),
            ("Another emergency arrives", "patient_arrival", dict(name="Emergency D", priority="Emergency")),
            ("Current consultation finishes", "complete_service", {}),
        ],
    },
    "Doctor becomes unavailable": {
        "setup": [
            ("doctor_added", dict(name="Dr Demo A", specialty="General")),
            ("doctor_added", dict(name="Dr Demo B", specialty="General")),
            ("patient_arrival", dict(name="Demo Patient A", priority="Routine")),
            ("book", dict(patient_id=1, doctor_id=1, slot="2030-01-01 09:00")),
        ],
        "steps": [
            ("Original doctor becomes unavailable", "availability_changed", dict(doctor_id=1, available=False)),
            ("Staff asks for alternatives", "recommend", dict(patient_id=1, doctor_id=1, slot="2030-01-01 09:00", appointment_id=1)),
            ("Staff confirms replacement slot", "reschedule", dict(patient_id=1, doctor_id=2, slot="2030-01-01 09:00", appointment_id=1)),
        ],
    },
    "Double-booking conflict": {
        "setup": [
            ("doctor_added", dict(name="Dr Demo A", specialty="General")),
            ("patient_arrival", dict(name="Demo Patient A", priority="Routine")),
            ("patient_arrival", dict(name="Demo Patient B", priority="Routine")),
            ("book", dict(patient_id=1, doctor_id=1, slot="2030-01-01 09:00")),
        ],
        "steps": [
            ("Request an occupied slot", "book", dict(patient_id=2, doctor_id=1, slot="2030-01-01 09:00")),
            ("Staff confirms free alternative", "book", dict(patient_id=2, doctor_id=1, slot="2030-01-01 09:15")),
        ],
    },
    "No doctor available": {
        "setup": [
            ("doctor_added", dict(name="Dr Demo A", specialty="General")),
            ("patient_arrival", dict(name="Demo Patient A", priority="Urgent")),
        ],
        "steps": [
            ("Doctor becomes unavailable", "availability_changed", dict(doctor_id=1, available=False)),
            ("Staff tries to start consultation", "start_next", {}),
            ("Doctor becomes available", "availability_changed", dict(doctor_id=1, available=True)),
            ("Staff confirms consultation", "start_next", {}),
        ],
    },
}


def run_scenario(name):
    """Return before/after snapshots and actual rule traces, no live DB writes."""
    scenario = SCENARIOS[name]
    with TemporaryDirectory() as temp:
        agent = HospitalAgent(Path(temp) / "simulation.db",
                              clock=lambda: datetime(2030, 1, 1, 8))
        for event, data in scenario["setup"]:
            response = agent.dispatch(event, **data)
            if not response["ok"]:
                raise RuntimeError(f"Scenario setup failed: {response['message']}")
        records = []
        for label, event, data in scenario["steps"]:
            before = agent.snapshot()
            response = agent.dispatch(event, **data)
            after = agent.snapshot()
            watermark = max((d["id"] for d in before["decisions"]), default=0)
            trace = sorted((d for d in after["decisions"] if d["id"] > watermark),
                           key=lambda d: d["id"])
            records.append(dict(label=label, event=event, data=data, before=before,
                                after=after, response=response, trace=trace))
        return records
