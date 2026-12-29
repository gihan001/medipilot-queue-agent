"""Allowed pages and agent events for authenticated staff roles."""
from ui import PAGES

STAFF_ACCESS_PAGE = "Staff approvals"

STAFF_PAGES = {
    "administrator": (*PAGES, STAFF_ACCESS_PAGE),
    "doctor": ("Agent Control Center", "AI Assistant", "Doctors & Availability", "Appointments",
               "Rule Base & Decision Trace"),
    "nurse": ("Agent Control Center", "AI Assistant", "Patient & Queue", "Doctors & Availability"),
}

DASHBOARD_TITLES = {
    "administrator": "Administrator Dashboard",
    "doctor": "Doctor Dashboard",
    "nurse": "Nurse Dashboard",
}

QUEUE_EVENTS = {"patient_arrival", "check_in_patient", "priority_changed", "assign_visit"}
CONSULTATION_EVENTS = {"start_next", "complete_service"}
APPOINTMENT_EVENTS = {"book", "reschedule", "recommend", "cancel", "complete_appointment",
                      "approve_request", "decline_request", "authorize_clinic", "decline_followup"}
STAFF_EVENTS = {
    "administrator": QUEUE_EVENTS | CONSULTATION_EVENTS | APPOINTMENT_EVENTS |
    {"monitor", "doctor_added", "availability_changed"},
    "doctor": CONSULTATION_EVENTS | APPOINTMENT_EVENTS | {"monitor", "set_my_availability"},
    "nurse": QUEUE_EVENTS | {"monitor"},
}


def can_dispatch(role, event):
    return event in STAFF_EVENTS.get(role, ())


def dispatch_staff_event(agent, account, event, **data):
    if not can_dispatch(account.role, event):
        raise PermissionError("This staff role cannot perform that action.")
    if event == "set_my_availability":
        if not account.assigned_id or set(data) != {"available"} or type(data["available"]) is not bool:
            raise PermissionError("Doctors can only update their own availability.")
        return agent.dispatch("availability_changed", staff_assigned_id=account.assigned_id,
                              available=data["available"])
    return agent.dispatch(event, **data)

