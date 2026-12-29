"""Patient-scoped operations used by the workspace and assistant."""
from datetime import datetime
import math
import re

from agent import HospitalAgent
from appointment_agent import appointment_reference, booking_facts, recommend
from database import notify_patient, rows, transaction
from patient_profile import validate_profile
from rules import infer

SERVICE_MINUTES = 10


class PatientPortal:
    def __init__(self, path, account, clock=datetime.now):
        self.path = path
        self.account = account
        self.clock = clock

    def _patient_id(self, db):
        if self.account.role != "patient":
            raise PermissionError("Patient account required")
        link = db.execute(
            "SELECT patient_id FROM patient_accounts WHERE id=? AND username=?",
            (self.account.id, self.account.username),
        ).fetchone()
        if link is None:
            raise PermissionError("Patient account is unavailable")
        return link["patient_id"]

    def _editable_appointment(self, db, patient_id, appointment_id):
        if appointment_id is None:
            return None
        return db.execute("""
            SELECT * FROM appointments WHERE id=? AND patient_id=?
            AND status IN ('Booked','Needs review') AND appointment_time>?
        """, (appointment_id, patient_id, self.clock().strftime("%Y-%m-%d %H:%M"))).fetchone()

    def snapshot(self):
        with transaction(self.path, write=False) as db:
            patient_id = self._patient_id(db)
            patient = dict(db.execute("""
                SELECT p.*, CASE WHEN p.checked_in=1 THEN printf('T%03d',p.visit_token) END token,
                       d.name assigned_doctor, d.available assigned_doctor_available
                FROM patients p LEFT JOIN doctors d ON d.id=p.assigned_doctor_id
                WHERE p.id=?
            """, (patient_id,)).fetchone())
            if not patient["checked_in"]:
                patient["status"] = "Not checked in"
            doctors = rows(db, "SELECT id, name, specialty, available FROM doctors ORDER BY available DESC, name, id")
            appointments = rows(db, """
                SELECT a.id, a.doctor_id, d.name doctor, d.specialty, a.appointment_time, a.status
                FROM appointments a JOIN doctors d ON d.id=a.doctor_id
                WHERE a.patient_id=? ORDER BY a.appointment_time DESC, a.id DESC
            """, (patient_id,))
            requests = rows(db, """
                SELECT d.name doctor, r.appointment_time, r.status, r.appointment_id, r.clinic_authorization_id
                FROM appointment_requests r JOIN doctors d ON d.id=r.doctor_id
                WHERE r.patient_id=? ORDER BY r.id DESC
            """, (patient_id,))
            authorizations = rows(db, """
                SELECT id, kind, specialty, status, created_at FROM clinic_authorizations
                WHERE patient_id=? ORDER BY id DESC
            """, (patient_id,))
            notifications = rows(db, """
                SELECT id, category, message, created_at, read_at FROM patient_notifications
                WHERE patient_id=? ORDER BY id DESC
            """, (patient_id,))
            profile = dict(db.execute("""
                SELECT date_of_birth, gender, contact_number FROM patient_accounts WHERE patient_id=?
            """, (patient_id,)).fetchone())
            return dict(patient=patient, doctors=doctors, appointments=appointments, requests=requests,
                        notifications=notifications, profile=profile, authorizations=authorizations,
                        estimated_wait=self._estimate(db, patient, doctors))

    def _estimate(self, db, patient, doctors):
        doctor_available = (bool(patient["assigned_doctor_available"]) if patient["assigned_doctor_id"] is not None
                            else any(doctor["available"] for doctor in doctors))
        position = patient["queue_position"]
        if patient["status"] != "Waiting" or position is None or not doctor_available:
            return None
        paused_ahead = db.execute("""
            SELECT 1 FROM patients p JOIN doctors d ON d.id=p.assigned_doctor_id
            WHERE p.checked_in=1 AND p.status='Waiting' AND p.queue_position<=? AND d.available=0
        """, (position,)).fetchone()
        if paused_ahead:
            return None
        ahead = db.execute("""
            SELECT COUNT(*) FROM patients WHERE checked_in=1 AND status='Waiting' AND queue_position < ?
        """, (position,)).fetchone()[0]
        current = db.execute("SELECT started_at FROM patients WHERE status='In service'").fetchone()
        if current and not current["started_at"]:
            return None
        remaining = 0
        if current:
            elapsed = (self.clock() - datetime.fromisoformat(current["started_at"])).total_seconds() / 60
            remaining = max(0, SERVICE_MINUTES - max(0, elapsed))
        return math.ceil(ahead * SERVICE_MINUTES + remaining)

    def _clinic_authorization(self, db, patient_id, authorization_id):
        return db.execute("""
            SELECT * FROM clinic_authorizations WHERE id=? AND patient_id=? AND status='Authorized'
        """, (authorization_id, patient_id)).fetchone()

    def request_followup(self, note=""):
        note = note.strip()
        if len(note) > 300:
            return False, "Use 300 characters or fewer for a follow-up note."
        with transaction(self.path) as db:
            patient_id = self._patient_id(db)
            prior_care = db.execute("""
                SELECT id FROM appointments WHERE patient_id=? AND status='Completed'
                UNION ALL SELECT id FROM patients WHERE id=? AND status='Completed'
                UNION ALL SELECT token FROM opd_visit_history WHERE patient_id=?
            """, (patient_id, patient_id, patient_id)).fetchone()
            if prior_care is None:
                return False, "Staff can review a follow-up after you have completed an OPD or clinic visit."
            stamp = self.clock().isoformat(timespec="seconds")
            created = db.execute("""
                INSERT OR IGNORE INTO clinic_authorizations(patient_id, kind, note, created_at, status)
                VALUES (?, 'Follow-up', ?, ?, 'Pending')
            """, (patient_id, note or None, stamp)).rowcount
            if not created:
                return False, "Your follow-up request is already waiting for staff review."
            notify_patient(db, patient_id, "Appointment", "Clinic follow-up request submitted.", stamp)
            return True, "Your follow-up request was sent to medical staff."

    def clinic_options(self, *, authorization_id=None, appointment_id=None):
        with transaction(self.path, write=False) as db:
            patient_id = self._patient_id(db)
            if (authorization_id is None) == (appointment_id is None):
                return None
            if appointment_id is not None:
                original = self._editable_appointment(db, patient_id, appointment_id)
                if original is None:
                    return None
                doctor_id, after = original["doctor_id"], original["appointment_time"]
            else:
                authorization = self._clinic_authorization(db, patient_id, authorization_id)
                if authorization is None:
                    return None
                doctor = db.execute("""
                    SELECT id FROM doctors WHERE lower(specialty)=lower(?) ORDER BY available DESC, id
                """, (authorization["specialty"],)).fetchone()
                if doctor is None:
                    return []
                doctor_id, after = doctor["id"], None
            options = recommend(db, patient_id, doctor_id, after, self.clock(), appointment_id)
            if appointment_id is not None:
                options = [option for option in options if (option["doctor_id"], option["slot"]) != (doctor_id, after)]
            return options

    def request_appointment(self, doctor_id, slot, *, confirmed=False, appointment_id=None, authorization_id=None):
        with transaction(self.path) as db:
            patient_id = self._patient_id(db)
            if not confirmed:
                return False, "Confirm the clinic slot before submitting."
            if (appointment_id is None) == (authorization_id is None):
                return False, "A staff-authorized clinic referral or follow-up is required for new appointments."
            old = self._editable_appointment(db, patient_id, appointment_id)
            if appointment_id is not None:
                if old is None:
                    return False, "This appointment is unavailable for rescheduling."
                if (doctor_id, slot) == (old["doctor_id"], old["appointment_time"]):
                    return False, "Choose a different clinic slot."
                specialty = db.execute("SELECT specialty FROM doctors WHERE id=?", (old["doctor_id"],)).fetchone()[0]
            else:
                authorization = self._clinic_authorization(db, patient_id, authorization_id)
                if authorization is None:
                    return False, "This clinic authorization is unavailable."
                specialty = authorization["specialty"]
            if not db.execute("""
                SELECT 1 FROM doctors WHERE id=? AND lower(specialty)=lower(?)
            """, (doctor_id, specialty)).fetchone():
                return False, "Choose a slot for the authorized clinic."
            rule, _ = infer("booking", booking_facts(db, patient_id, doctor_id, slot, self.clock(), appointment_id))
            if rule.id != "A05":
                return False, f"{rule.condition}. Check the available clinic alternatives."
            created = db.execute("""
                INSERT OR IGNORE INTO appointment_requests
                (patient_id, doctor_id, appointment_time, appointment_id, original_doctor_id, original_time,
                 clinic_authorization_id)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (patient_id, doctor_id, slot, appointment_id, old["doctor_id"] if old else None,
                  old["appointment_time"] if old else None, authorization_id)).rowcount
            if not created:
                return False, "A request for this clinic authorization, slot or appointment is already pending."
            label = appointment_reference(appointment_id) + " reschedule" if old else "Clinic appointment"
            notify_patient(db, patient_id, "Appointment", f"{label} request submitted for {slot}.",
                           self.clock().isoformat(timespec="seconds"))
            return True, "Request sent to Hospital Staff for review."

    def cancel_appointment(self, appointment_id, *, confirmed=False):
        with transaction(self.path, write=False) as db:
            patient_id = self._patient_id(db)
        if not confirmed:
            return False, "Confirm cancellation first."
        result = HospitalAgent(self.path, clock=self.clock).dispatch(
            "cancel", appointment_id=appointment_id, owner_patient_id=patient_id,
        )
        return result["ok"], result["message"]

    def mark_notifications_read(self):
        with transaction(self.path) as db:
            db.execute("UPDATE patient_notifications SET read_at=? WHERE patient_id=? AND read_at IS NULL",
                       (self.clock().isoformat(timespec="seconds"), self._patient_id(db)))

    def update_profile(self, name, date_of_birth, gender, contact_number):
        name, contact, errors = validate_profile(name, date_of_birth, gender, contact_number)
        with transaction(self.path) as db:
            patient_id = self._patient_id(db)
            if not errors:
                db.execute("UPDATE patients SET name=? WHERE id=?", (name, patient_id))
                db.execute("UPDATE patient_accounts SET date_of_birth=?, gender=?, contact_number=? WHERE patient_id=?",
                           (date_of_birth.isoformat(), gender, contact, patient_id))
        return errors


def patient_answer(question, state, portal, context=None):
    words = set(re.findall(r"[a-z]+", question.casefold()))
    patient = state["patient"]
    if words & {"alternative", "alternatives", "conflict", "conflicts", "slot", "slots", "reschedule"}:
        if not context:
            return "Select a clinic referral, authorized follow-up or existing appointment in Clinic Appointments."
        candidates = portal.clinic_options(**context)
        if candidates is None:
            return "This clinic authorization or appointment is no longer eligible."
        if not candidates:
            return "The agent found no eligible clinic slots in its search window."
        rule, _ = infer("recommend", {"eligible": bool(candidates)})
        return f"Eligible clinic alternatives ({rule.id}):\n" + "\n".join(
            f"- {option['doctor']} · {option['slot']}" for option in candidates)
    queue_words = {"queue", "token", "wait", "waiting", "position", "room", "assigned", "turn"}
    booking_words = {"appointment", "appointments", "booking", "bookings", "requests", "request"}
    if words & {"opd", "walk", "walkin"} and not words & queue_words:
        return "OPD visits are walk-in. Bring your Patient ID and check in with hospital staff to receive your queue token."
    if words & {"referral", "referrals", "follow", "followup"} or ("clinic" in words and not words & (booking_words | queue_words)):
        authorized = sum(item["status"] == "Authorized" for item in state["authorizations"])
        return f"You have {authorized} authorized clinic referral(s) or follow-up(s). Staff review clinic requests."
    if words & booking_words:
        booked = sorted([item for item in state["appointments"]
                         if item["status"] == "Booked"
                         and item["appointment_time"] > portal.clock().strftime("%Y-%m-%d %H:%M")],
                        key=lambda item: item["appointment_time"])
        if booked:
            first = booked[0]
            return f"Your next booking is **{appointment_reference(first['id'])}**, with {first['doctor']} on {first['appointment_time']}."
        pending = sum(item["status"] == "Pending" for item in state["requests"])
        return f"You have no upcoming confirmed bookings and {pending} pending request(s)."
    if words & (queue_words | {"next"}):
        if not patient["checked_in"]:
            return "You will receive a queue token when hospital staff check you in."
        reply = f"Your token is **{patient['token']}**. Visit status is **{patient['status']}**."
        if patient["queue_position"] is not None:
            reply += f" Your queue position is **{patient['queue_position']}**."
            wait = state["estimated_wait"]
            reply += (" An estimated wait is currently unavailable." if wait is None
                      else f" Estimated wait **{wait} min**, using {SERVICE_MINUTES} minutes per consultation.")
        if words & {"room", "doctor", "assigned", "turn"}:
            reply += f" Assigned doctor: {patient['assigned_doctor'] or 'Not assigned'}. Room: {patient['consultation_room'] or 'Not assigned'}."
        return reply
    if words & {"doctor", "doctors", "available", "availability", "unavailable", "specialization"}:
        matches = [doctor for doctor in state["doctors"] if doctor["available"]]
        if not matches:
            return "No doctors are currently marked available."
        return "Doctors marked available:\n" + "\n".join(
            f"- {doctor['name']} · {doctor['specialty']}" for doctor in matches)
    if words & {"notification", "notifications", "delay", "delays", "update", "updates"}:
        notices = state["notifications"]
        return notices[0]["message"] if notices else "You have no recorded notifications."
    return "Ask about your own queue, appointments, notifications, or available doctors."

