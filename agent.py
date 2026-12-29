"""Event-driven intelligent agent: Observe -> Decide -> Act -> Monitor."""
from datetime import datetime
from identity import next_sequence
import json
from database import DB_PATH, initialize, notify_patient, patient_identity, rows, transaction
from rules import infer, queue_key, PRIORITY
from appointment_agent import appointment_reference, booking_facts, inspect_booking, recommend

class HospitalAgent:
    def __init__(self,path=DB_PATH,clock=datetime.now):
        self.path=path
        self.clock=clock
        initialize(path)

    def _log(self,c,event,facts,rule,matched,action,reason,result):
        c.execute("INSERT INTO decisions(occurred_at,event,facts,matched_rules,fired_rule,action,explanation,result) VALUES(?,?,?,?,?,?,?,?)",
                  (self.clock().isoformat(timespec="seconds"),event,json.dumps(facts,default=str),", ".join(matched),rule,action,reason,result))

    def _notice(self, connection, patient_id, category, message):
        notify_patient(connection, patient_id, category, message, self.clock().isoformat(timespec="seconds"))

    def _queue(self,c,event):
        waiting=rows(c,"SELECT * FROM patients WHERE checked_in=1 AND status='Waiting'")
        ordered=sorted(waiting,key=queue_key)
        for i,p in enumerate(ordered,1):
            if p["queue_position"]!=i:
                facts={"token":p["visit_token"],"priority":p["priority"],"arrival":p["arrival_time"],
                       "old_position":p["queue_position"],"new_position":i,
                       "same_priority":sum(q["priority"]==p["priority"] for q in ordered)}
                rule,matched=infer("queue",facts)
                tie,ties=infer("tie",facts)
                c.execute("UPDATE patients SET queue_position=? WHERE id=?",(i,p["id"]))
                if p["queue_position"] is not None and i > p["queue_position"]:
                    self._notice(c, p["id"], "Queue", f"Your queue position changed from {p['queue_position']} to {i}.")
                self._log(c,event,facts,rule.id+(" + "+tie.id if tie else ""),matched+ties,
                    "Assign queue position",f"Staff priority {p['priority']}; arrival time and token resolve ties.",f"T{p['visit_token']:03} -> position {i}")
        c.execute("UPDATE patients SET queue_position=NULL WHERE checked_in=0 OR status!='Waiting'")
        return ordered

    def _service_decision(self,c,event):
        facts={"busy":bool(c.execute("SELECT 1 FROM patients WHERE status='In service'").fetchone()),
               "waiting":c.execute("SELECT COUNT(*) FROM patients WHERE checked_in=1 AND status='Waiting'").fetchone()[0],
               "doctor_available":bool(c.execute("SELECT 1 FROM doctors WHERE available=1").fetchone())}
        rule,matched=infer("service",facts)
        p=c.execute("SELECT * FROM patients WHERE checked_in=1 AND status='Waiting' ORDER BY queue_position LIMIT 1").fetchone()
        result=f"Next recommended token T{p['visit_token']:03}" if rule.id=="Q07" else rule.action
        self._log(c,event,facts,rule.id,matched,rule.action,rule.condition,result)
        return rule,p,result

    def _monitor(self,c,event):
        now=self.clock().strftime("%Y-%m-%d %H:%M")
        for a in rows(c,"SELECT a.*,d.available FROM appointments a JOIN doctors d ON a.doctor_id=d.id WHERE a.status='Booked' AND a.appointment_time>? AND d.available=0",(now,)):
            facts={"appointment_id":a["id"],"doctor_id":a["doctor_id"],"available":False}
            rule,matched=infer("monitor",facts)
            c.execute("UPDATE appointments SET status='Needs review' WHERE id=?",(a["id"],))
            self._notice(c, a["patient_id"], "Appointment",
                         f"{appointment_reference(a['id'])} needs review because the doctor is unavailable.")
            options=recommend(c,a["patient_id"],a["doctor_id"],a["appointment_time"],self.clock(),a["id"])
            self._log(c,event,facts,rule.id,matched,rule.action,"Doctor availability changed; staff must confirm any replacement.",json.dumps(options))
            if options:
                candidate, matches = infer("recommend", {"eligible": True})
                self._log(c,event,{"appointment_id":a["id"],"candidate_count":len(options)},candidate.id,matches,candidate.action,candidate.condition,json.dumps(options))
        self._queue(c,event)
        return self._service_decision(c,event)[2]

    def dispatch(self,event,**data):
        """Every staff event is processed atomically, then monitored automatically."""
        with transaction(self.path) as c:
            now=self.clock()
            stamp=now.isoformat(sep=" ",timespec="seconds")
            success=True; message=""; options=[]
            if event=="patient_arrival":
                name=str(data.get("name","")).strip(); priority=data.get("priority")
                if not name or priority not in PRIORITY: return {"ok":False,"message":"Enter a name and staff-confirmed priority.","options":[]}
                identifier = patient_identity(c)
                token = next_sequence(c, "T")
                c.execute(
                    "INSERT INTO patients(name,priority,arrival_time,assigned_id,visit_token) VALUES(?,?,?,?,?)",
                    (name, priority, stamp, identifier, token),
                )
                message = f"Patient {identifier} checked in. Token T{token:03} issued."
            elif event == "check_in_patient":
                if data.get("priority") not in PRIORITY:
                    return {"ok": False, "message": "Enter a staff-confirmed priority.", "options": []}
                patient_id = data["patient_id"]
                patient = c.execute("SELECT * FROM patients WHERE id=?", (patient_id,)).fetchone()
                if patient is None or (patient["checked_in"] and patient["status"] != "Completed"):
                    return {"ok": False, "message": "This patient already has an active visit or is unavailable.", "options": []}
                if patient["status"] == "Completed" and patient["visit_token"] is not None:
                    c.execute("""
                        INSERT INTO opd_visit_history(token, patient_id, priority, arrival_time,
                                                      started_at, completed_at, assigned_doctor_id, consultation_room)
                        SELECT visit_token, id, priority, arrival_time, started_at, completed_at,
                               assigned_doctor_id, consultation_room
                        FROM patients WHERE id=?
                    """, (patient_id,))
                token = next_sequence(c, "T")
                c.execute("""
                    UPDATE patients SET checked_in=1, priority=?, arrival_time=?, visit_token=?,
                        status='Waiting', queue_position=NULL, started_at=NULL, completed_at=NULL,
                        assigned_doctor_id=NULL, consultation_room=NULL
                    WHERE id=?
                """, (data["priority"], stamp, token, patient_id))
                message = f"Patient {patient['assigned_id']} checked in. Token T{token:03} issued."
                if not c.execute("SELECT 1 FROM doctors WHERE available=1").fetchone():
                    self._notice(c, patient_id, "Queue", "Your visit is waiting because no doctor is available.")
            elif event == "assign_visit":
                doctor_id = data.get("doctor_id")
                room = str(data.get("room") or "").strip()
                if len(room) > 80 or (doctor_id is not None and not c.execute(
                    "SELECT 1 FROM doctors WHERE id=? AND available=1", (doctor_id,)
                ).fetchone()):
                    return {"ok": False, "message": "Choose an available doctor and a valid recorded room.", "options": []}
                if not room and data.get("use_recorded_room"):
                    recorded = c.execute("""
                        SELECT consultation_room FROM (
                            SELECT consultation_room, arrival_time FROM patients
                            WHERE assigned_doctor_id=? AND consultation_room IS NOT NULL
                            UNION ALL
                            SELECT consultation_room, arrival_time FROM opd_visit_history
                            WHERE assigned_doctor_id=? AND consultation_room IS NOT NULL
                        )
                        WHERE consultation_room NOT IN (
                            SELECT consultation_room FROM patients
                            WHERE status='In service' AND consultation_room IS NOT NULL
                        )
                        ORDER BY arrival_time DESC, consultation_room LIMIT 1
                    """, (doctor_id, doctor_id)).fetchone()
                    if recorded is None:
                        return {"ok": False, "message": "No free, previously recorded room for this doctor.", "options": []}
                    room = recorded["consultation_room"]
                success = c.execute("""
                    UPDATE patients SET assigned_doctor_id=?, consultation_room=?
                    WHERE id=? AND checked_in=1 AND status='Waiting'
                """, (doctor_id, room or None, data["patient_id"])).rowcount == 1
                message = "Visit assignment saved." if success else "Only waiting visits can be assigned."
            elif event=="priority_changed":
                if data.get("priority") not in PRIORITY: return {"ok":False,"message":"Invalid priority.","options":[]}
                success=c.execute("UPDATE patients SET priority=? WHERE id=? AND checked_in=1 AND status='Waiting'",(data["priority"],data["patient_id"])).rowcount==1
                message="Staff priority updated." if success else "Only waiting patients may be updated."
            elif event=="doctor_added":
                name=str(data.get("name","")).strip(); specialty=str(data.get("specialty","")).strip()
                if not name or not specialty: return {"ok":False,"message":"Name and specialty required.","options":[]}
                c.execute("INSERT INTO doctors(name,specialty) VALUES(?,?)",(name,specialty)); message="Doctor added."
            elif event=="availability_changed":
                available = int(bool(data["available"]))
                if "staff_assigned_id" in data:
                    previous = c.execute("SELECT id, available FROM doctors WHERE staff_assigned_id=?",
                                         (data["staff_assigned_id"],)).fetchone()
                else:
                    previous = c.execute("SELECT id, available FROM doctors WHERE id=?", (data["doctor_id"],)).fetchone()
                success = previous is not None
                doctor_id = previous["id"] if success else None
                if success and previous["available"] != available:
                    c.execute("UPDATE doctors SET available=? WHERE id=?", (available, doctor_id))
                    if not available:
                        any_available = c.execute("SELECT 1 FROM doctors WHERE available=1").fetchone() is not None
                        for patient in c.execute("""
                            SELECT id FROM patients WHERE checked_in=1 AND status='Waiting'
                            AND (assigned_doctor_id=? OR (assigned_doctor_id IS NULL AND ?=0))
                        """, (doctor_id, any_available)):
                            self._notice(c, patient["id"], "Queue", "Doctor unavailability may delay your consultation.")
                message="Availability updated; affected bookings monitored." if success else "Doctor not found."
            elif event=="start_next":
                self._queue(c,event)
                rule,p,message=self._service_decision(c,event)
                expected = data.get("expected_patient_id")
                expected_token = data.get("expected_token")
                success = (rule.id == "Q07" and (expected is None or p["id"] == expected)
                           and (expected_token is None or p["visit_token"] == expected_token))
                if rule.id == "Q07" and not success:
                    message = "The next token changed. Review the updated queue before confirming."
                if success and p["assigned_doctor_id"] is not None and not c.execute(
                    "SELECT 1 FROM doctors WHERE id=? AND available=1", (p["assigned_doctor_id"],)
                ).fetchone():
                    success = False
                    message = "The assigned doctor is unavailable. Review the visit assignment."
                if success:
                    c.execute("UPDATE patients SET status='In service',started_at=?,queue_position=NULL WHERE id=?",(stamp,p["id"]))
                    message=f"Started T{p['visit_token']:03} (staff confirmed)."
                    where = f" Go to room {p['consultation_room']}." if p["consultation_room"] else " Follow staff instructions."
                    self._notice(c, p["id"], "Queue", "It is your consultation turn." + where)
            elif event=="complete_service":
                expected = data.get("expected_patient_id")
                expected_token = data.get("expected_token")
                success = c.execute(
                    "UPDATE patients SET status='Completed',completed_at=? WHERE status='In service' AND (? IS NULL OR id=?) AND (? IS NULL OR visit_token=?)",
                    (stamp, expected, expected, expected_token, expected_token),
                ).rowcount == 1
                message="Consultation completed." if success else "The consultation is no longer active."
            elif event == "authorize_clinic":
                specialty = str(data.get("specialty") or "").strip()
                clinic = c.execute("""
                    SELECT specialty FROM doctors WHERE lower(specialty)=lower(?) ORDER BY id
                """, (specialty,)).fetchone()
                if not clinic:
                    return {"ok": False, "message": "Select a specialty from the clinic roster.", "options": []}
                specialty = clinic["specialty"]
                followup_id = data.get("followup_id")
                if followup_id is not None:
                    updated = c.execute("""
                        UPDATE clinic_authorizations SET specialty=?, status='Authorized'
                        WHERE id=? AND kind='Follow-up' AND status='Pending' RETURNING patient_id
                    """, (specialty, followup_id)).fetchone()
                    if updated is None:
                        return {"ok": False, "message": "This follow-up is no longer pending.", "options": []}
                    patient_id, message = updated["patient_id"], "Clinic follow-up authorized."
                else:
                    patient_id = data.get("patient_id")
                    if not c.execute("SELECT 1 FROM patients WHERE id=?", (patient_id,)).fetchone():
                        return {"ok": False, "message": "Select an existing patient.", "options": []}
                    c.execute("""
                        INSERT INTO clinic_authorizations(patient_id, kind, specialty, created_at, status)
                        VALUES (?, 'Referral', ?, ?, 'Authorized')
                    """, (patient_id, specialty, stamp))
                    message = "Clinic referral authorized."
                self._notice(c, patient_id, "Appointment", f"Staff authorized a clinic appointment for {specialty}.")
            elif event == "decline_followup":
                declined = c.execute("""
                    UPDATE clinic_authorizations SET status='Declined'
                    WHERE id=? AND kind='Follow-up' AND status='Pending' RETURNING patient_id
                """, (data["followup_id"],)).fetchone()
                success = declined is not None
                if success:
                    self._notice(c, declined["patient_id"], "Appointment", "Staff declined your clinic follow-up request.")
                message = "Clinic follow-up declined." if success else "This follow-up is no longer pending."
            elif event in ("book","reschedule","recommend","approve_request"):
                request = None
                if event == "approve_request":
                    request = c.execute(
                        "SELECT * FROM appointment_requests WHERE id=? AND status='Pending'", (data["request_id"],)
                    ).fetchone()
                    if request is None:
                        return {"ok": False, "message": "This request is no longer pending.", "options": []}
                    pid, did, slot = request["patient_id"], request["doctor_id"], request["appointment_time"]
                    exclude = request["appointment_id"]
                else:
                    pid, did, slot = data["patient_id"], data["doctor_id"], data["slot"]
                    exclude = data.get("appointment_id") if event in ("reschedule", "recommend") else None
                clinic_id = request["clinic_authorization_id"] if request else None
                if clinic_id is not None and not c.execute("""
                    SELECT 1 FROM clinic_authorizations a JOIN doctors d ON lower(d.specialty)=lower(a.specialty)
                    WHERE a.id=? AND a.patient_id=? AND a.status='Authorized' AND d.id=?
                """, (clinic_id, pid, did)).fetchone():
                    return {"ok": False, "message": "The clinic authorization is no longer valid for this slot.", "options": []}
                old = None
                if exclude is not None or event == "reschedule":
                    old = c.execute("""
                        SELECT * FROM appointments
                        WHERE id=? AND patient_id=? AND status IN ('Booked','Needs review')
                    """, (exclude, pid)).fetchone()
                    stale = request is not None and old is not None and (
                        request["original_time"] != old["appointment_time"]
                        or request["original_doctor_id"] != old["doctor_id"]
                        or old["appointment_time"] <= now.strftime("%Y-%m-%d %H:%M")
                    )
                    if old is None or stale:
                        return {"ok": False, "message": "The original appointment is no longer eligible.", "options": []}
                facts=booking_facts(c,pid,did,slot,now,exclude)
                rule,matched=infer("booking",facts)
                if event=="recommend" or rule.id!="A05":
                    options=recommend(c,pid,did,slot,now,exclude)
                    success=event=="recommend" and bool(options)
                    message=rule.action if event!="recommend" else ("Review these candidate slots." if options else "No eligible slots in the 7-day search window.")
                    self._log(c,event,facts,rule.id,matched,"Recommend only",rule.condition,json.dumps(options))
                    if options:
                        recommendation, candidates = infer("recommend", {"eligible": True})
                        self._log(c,event,{"candidate_count":len(options)},recommendation.id,candidates,recommendation.action,recommendation.condition,json.dumps(options))
                else:
                    doctor_name = c.execute("SELECT name FROM doctors WHERE id=?", (did,)).fetchone()[0]
                    if old is not None:
                        appointment_id = old["id"]
                        c.execute("UPDATE appointments SET doctor_id=?,appointment_time=?,status='Booked' WHERE id=?",
                                  (did, slot, appointment_id))
                        if old["appointment_time"] == slot and old["doctor_id"] != did:
                            info = f"reassigned to {doctor_name} for {slot}"
                        else:
                            info = f"moved from {old['appointment_time']} to {slot} with {doctor_name}"
                    else:
                        appointment_id = c.execute(
                            "INSERT INTO appointments(patient_id,doctor_id,appointment_time) VALUES(?,?,?)",
                            (pid, did, slot),
                        ).lastrowid
                        info = f"booked with {doctor_name} for {slot}"
                    if request is not None:
                        c.execute("UPDATE appointment_requests SET status='Approved' WHERE id=?", (request["id"],))
                    if clinic_id is not None:
                        c.execute("UPDATE clinic_authorizations SET status='Used' WHERE id=?", (clinic_id,))
                    self._notice(c, pid, "Appointment", f"{appointment_reference(appointment_id)} {info}.")
                    message="Appointment confirmed."
                    self._log(c,event,facts,rule.id,matched,rule.action,rule.condition,message)
            elif event == "decline_request":
                declined = c.execute("""
                    UPDATE appointment_requests SET status='Declined' WHERE id=? AND status='Pending'
                    RETURNING patient_id, appointment_time
                """, (data["request_id"],)).fetchone()
                success = declined is not None
                if success:
                    self._notice(c, declined["patient_id"], "Appointment",
                                 f"Staff declined your request for {declined['appointment_time']}.")
                message = "Appointment request declined." if success else "This request is no longer pending."
            elif event in ("cancel","complete_appointment"):
                status = "Cancelled" if event == "cancel" else "Completed"
                allowed = ("Booked", "Needs review") if event == "cancel" else ("Booked",)
                placeholders = ",".join("?" for _ in allowed)
                owner = data.get("owner_patient_id")
                changed = c.execute(f"""
                    UPDATE appointments SET status=? WHERE id=? AND status IN ({placeholders})
                    AND (? IS NULL OR (patient_id=? AND appointment_time>?))
                    RETURNING patient_id
                """, (status, data["appointment_id"], *allowed, owner, owner, now.strftime("%Y-%m-%d %H:%M"))).fetchone()
                success = changed is not None
                if owner is not None and not success:
                    return {"ok": False, "message": "Appointment not eligible.", "options": []}
                if success:
                    c.execute("UPDATE appointment_requests SET status='Declined' WHERE appointment_id=? AND status='Pending'",
                              (data["appointment_id"],))
                    self._notice(c, changed["patient_id"], "Appointment",
                                 f"{appointment_reference(data['appointment_id'])} {status.lower()}.")
                message = f"Appointment {status.lower()}." if success else "Appointment not eligible."
            elif event=="monitor":
                message="Hospital state observed and rules re-evaluated."
            else: raise ValueError("Unknown event")
            next_action=self._monitor(c,event)
            return {"ok":success,"message":message,"options":options,"next_action":next_action}

    def preview_appointment(self, patient_id, doctor_id, slot, appointment_id=None):
        """Inspect a request using booking rules and the same candidate search."""
        with transaction(self.path, write=False) as connection:
            if appointment_id is not None and not connection.execute(
                "SELECT 1 FROM appointments WHERE id=? AND patient_id=? AND status IN ('Booked','Needs review')",
                (appointment_id, patient_id),
            ).fetchone():
                return None
            return inspect_booking(connection, patient_id, doctor_id, slot, self.clock(), appointment_id)

    def register_patient_account(self, username, name, salt, digest, *, date_of_birth, gender, contact_number):
        """Create the account and patient ID without starting a queue visit."""
        with transaction(self.path) as connection:
            if connection.execute("SELECT 1 FROM patient_accounts WHERE username=?", (username,)).fetchone():
                return None
            identifier = patient_identity(connection)
            stamp = self.clock().isoformat(sep=" ", timespec="seconds")
            patient_id = connection.execute(
                "INSERT INTO patients(name, priority, arrival_time, checked_in, assigned_id) VALUES (?, 'Routine', ?, 0, ?)",
                (name, stamp, identifier),
            ).lastrowid
            connection.execute(
                """INSERT INTO patient_accounts
                (username, patient_id, salt, digest, date_of_birth, gender, contact_number)
                VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (username, patient_id, salt, digest, date_of_birth, gender, contact_number),
            )
            return identifier

    def pending_requests(self):
        with transaction(self.path) as connection:
            return rows(connection, """
                SELECT r.id, p.name patient, d.name doctor, r.appointment_time, r.appointment_id
                FROM appointment_requests r
                JOIN patients p ON p.id=r.patient_id JOIN doctors d ON d.id=r.doctor_id
                WHERE r.status='Pending' ORDER BY r.id
            """)

    def pending_followups(self):
        with transaction(self.path, write=False) as db:
            return rows(db, """
                SELECT f.id, p.name patient, p.assigned_id, f.note, f.created_at
                FROM clinic_authorizations f JOIN patients p ON p.id=f.patient_id
                WHERE f.kind='Follow-up' AND f.status='Pending' ORDER BY f.id
            """)

    def snapshot(self):
        with transaction(self.path) as c:
            patients = rows(c, """
                SELECT *, CASE WHEN checked_in=1 THEN printf('T%03d',visit_token) END token
                FROM patients ORDER BY id
            """)
            for patient in patients:
                if not patient["checked_in"]:
                    patient["status"] = "Not checked in"
            return {"patients": patients,
                "queue":rows(c,"SELECT *, printf('T%03d',visit_token) token FROM patients WHERE checked_in=1 AND status='Waiting' ORDER BY queue_position"),
                "doctors":rows(c,"SELECT * FROM doctors ORDER BY id"),
                "appointments":rows(c,"SELECT a.*,p.name patient,d.name doctor,d.specialty FROM appointments a JOIN patients p ON p.id=a.patient_id JOIN doctors d ON d.id=a.doctor_id ORDER BY a.appointment_time"),
                "decisions":rows(c,"SELECT * FROM decisions ORDER BY id DESC LIMIT 200")}
