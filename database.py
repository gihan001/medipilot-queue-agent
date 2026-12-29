"""Local SQLite working memory. Only fictional demo data belongs here."""
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

from identity import SEQUENCE_SCHEMA, is_assigned_id, next_identity
from rules import queue_key

DB_PATH = Path(__file__).with_name("hospital_agent.db")
PATIENT_PROFILE_FIELDS = ("date_of_birth", "gender", "contact_number")

PATIENT_MODULE_COLUMNS = {
    "patients": {
        "assigned_doctor_id": "INTEGER REFERENCES doctors(id)",
        "consultation_room": "TEXT",
        "visit_token": "INTEGER",
    },
    "doctors": {"staff_assigned_id": "TEXT"},
    "appointment_requests": {
        "appointment_id": "INTEGER REFERENCES appointments(id)",
        "original_doctor_id": "INTEGER REFERENCES doctors(id)",
        "original_time": "TEXT",
        "clinic_authorization_id": "INTEGER REFERENCES clinic_authorizations(id)",
    },
}
PATIENT_MODULE_INDEXES = """
CREATE UNIQUE INDEX IF NOT EXISTS doctor_staff_identity ON doctors(staff_assigned_id);
CREATE UNIQUE INDEX IF NOT EXISTS pending_reschedule
 ON appointment_requests(appointment_id) WHERE status='Pending' AND appointment_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS visit_token_unique ON patients(visit_token);
CREATE UNIQUE INDEX IF NOT EXISTS pending_clinic_booking ON appointment_requests(clinic_authorization_id)
 WHERE status='Pending' AND clinic_authorization_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS patient_identity_unique ON patients(assigned_id);
"""

SCHEMA = """
CREATE TABLE IF NOT EXISTS patients (
 id INTEGER PRIMARY KEY, name TEXT NOT NULL,
 priority TEXT NOT NULL CHECK(priority IN ('Emergency','Urgent','Routine')),
 arrival_time TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'Waiting' CHECK(status IN ('Waiting','In service','Completed')),
 queue_position INTEGER, started_at TEXT, completed_at TEXT,
 checked_in INTEGER NOT NULL DEFAULT 1 CHECK(checked_in IN (0,1)), assigned_id TEXT
);
CREATE TABLE IF NOT EXISTS doctors (
 id INTEGER PRIMARY KEY, name TEXT NOT NULL, specialty TEXT NOT NULL,
 available INTEGER NOT NULL DEFAULT 1 CHECK(available IN (0,1))
);
CREATE TABLE IF NOT EXISTS appointments (
 id INTEGER PRIMARY KEY, patient_id INTEGER NOT NULL REFERENCES patients(id),
 doctor_id INTEGER NOT NULL REFERENCES doctors(id), appointment_time TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'Booked' CHECK(status IN ('Booked','Cancelled','Needs review','Completed'))
);
CREATE UNIQUE INDEX IF NOT EXISTS doctor_slot ON appointments(doctor_id,appointment_time) WHERE status='Booked';
CREATE UNIQUE INDEX IF NOT EXISTS patient_slot ON appointments(patient_id,appointment_time) WHERE status='Booked';
CREATE UNIQUE INDEX IF NOT EXISTS one_service ON patients(status) WHERE status='In service';
CREATE TABLE IF NOT EXISTS patient_accounts (
 id INTEGER PRIMARY KEY, username TEXT NOT NULL UNIQUE COLLATE NOCASE,
 patient_id INTEGER NOT NULL UNIQUE REFERENCES patients(id),
 salt BLOB NOT NULL, digest BLOB NOT NULL,
 failures INTEGER NOT NULL DEFAULT 0, locked_until REAL NOT NULL DEFAULT 0,
 date_of_birth TEXT, gender TEXT, contact_number TEXT
);
CREATE TABLE IF NOT EXISTS appointment_requests (
 id INTEGER PRIMARY KEY, patient_id INTEGER NOT NULL REFERENCES patients(id),
 doctor_id INTEGER NOT NULL REFERENCES doctors(id), appointment_time TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'Pending' CHECK(status IN ('Pending','Approved','Declined'))
);
CREATE UNIQUE INDEX IF NOT EXISTS pending_request
 ON appointment_requests(patient_id, doctor_id, appointment_time) WHERE status='Pending';
CREATE TABLE IF NOT EXISTS clinic_authorizations (
 id INTEGER PRIMARY KEY, patient_id INTEGER NOT NULL REFERENCES patients(id),
 kind TEXT NOT NULL CHECK(kind IN ('Referral','Follow-up')),
 specialty TEXT, note TEXT, created_at TEXT NOT NULL,
 status TEXT NOT NULL CHECK(status IN ('Pending','Authorized','Used','Declined'))
);
CREATE UNIQUE INDEX IF NOT EXISTS patient_pending_followup ON clinic_authorizations(patient_id)
 WHERE kind='Follow-up' AND status='Pending';
CREATE TABLE IF NOT EXISTS opd_visit_history (
 token INTEGER PRIMARY KEY, patient_id INTEGER NOT NULL REFERENCES patients(id),
 priority TEXT NOT NULL, arrival_time TEXT NOT NULL, started_at TEXT, completed_at TEXT,
 assigned_doctor_id INTEGER REFERENCES doctors(id), consultation_room TEXT
);
CREATE TABLE IF NOT EXISTS patient_notifications (
 id INTEGER PRIMARY KEY, patient_id INTEGER NOT NULL REFERENCES patients(id),
 category TEXT NOT NULL, message TEXT NOT NULL, created_at TEXT NOT NULL, read_at TEXT
);
CREATE INDEX IF NOT EXISTS patient_notification_feed ON patient_notifications(patient_id,id);
CREATE TABLE IF NOT EXISTS decisions (
 id INTEGER PRIMARY KEY, occurred_at TEXT NOT NULL, event TEXT NOT NULL,
 facts TEXT NOT NULL, matched_rules TEXT NOT NULL, fired_rule TEXT NOT NULL,
 action TEXT NOT NULL, explanation TEXT NOT NULL, result TEXT NOT NULL
);
"""

@contextmanager
def transaction(path=DB_PATH, *, write=True):
    c = sqlite3.connect(path, timeout=10)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    try:
        c.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield c
        c.commit()
    except Exception:
        c.rollback()
        raise
    finally:
        c.close()

def patient_identity(db):
    reserved = [row[0] for row in db.execute("SELECT username FROM patient_accounts") if is_assigned_id(row[0])]
    return next_identity(db, "P", reserved)


def renumber_waiting(db):
    waiting = sorted(db.execute("SELECT * FROM patients WHERE checked_in=1 AND status='Waiting'"), key=queue_key)
    db.executemany("UPDATE patients SET queue_position=? WHERE id=?",
                   ((position, patient["id"]) for position, patient in enumerate(waiting, 1)))


def missing_columns(db, definitions):
    for table, columns in definitions.items():
        fields = {row[1] for row in db.execute(f"PRAGMA table_info({table})")}
        for field, definition in columns.items():
            if field not in fields:
                yield table, field, definition


def initialize(path=DB_PATH):
    definitions = {
        **PATIENT_MODULE_COLUMNS,
        "patients": {
            **PATIENT_MODULE_COLUMNS["patients"],
            "checked_in": "INTEGER NOT NULL DEFAULT 1 CHECK(checked_in IN (0,1))",
            "assigned_id": "TEXT",
        },
        "patient_accounts": dict.fromkeys(PATIENT_PROFILE_FIELDS, "TEXT"),
    }
    with closing(sqlite3.connect(path, timeout=10)) as db:
        db.executescript(SCHEMA)
        db.execute(SEQUENCE_SCHEMA)
        needs_migration = bool(list(missing_columns(db, definitions)))
    if needs_migration:
        with transaction(path) as db:
            missing = list(missing_columns(db, definitions))
            for table, field, definition in missing:
                db.execute(f"ALTER TABLE {table} ADD COLUMN {field} {definition}")
            if any(table == "patients" and field == "checked_in" for table, field, _ in missing):
                # Legacy account signups automatically joined the queue.
                db.execute("""
                    UPDATE patients SET checked_in=0, queue_position=NULL
                    WHERE status='Waiting' AND id IN (SELECT patient_id FROM patient_accounts)
                """)
                renumber_waiting(db)
            if any(table == "patients" and field == "visit_token" for table, field, _ in missing):
                db.execute("UPDATE patients SET visit_token=id WHERE checked_in=1")
                db.execute("""
                    INSERT INTO identity_sequences(prefix, last_number)
                    SELECT 'T', MAX(id) FROM patients WHERE id>0 HAVING MAX(id)>0
                    ON CONFLICT(prefix) DO UPDATE SET last_number=MAX(last_number, excluded.last_number)
                """)
            if any(table == "patients" and field == "assigned_id" for table, field, _ in missing):
                for patient in list(db.execute("SELECT id FROM patients WHERE assigned_id IS NULL ORDER BY id")):
                    db.execute("UPDATE patients SET assigned_id=? WHERE id=?", (patient_identity(db), patient["id"]))
    with closing(sqlite3.connect(path, timeout=10)) as db:
        db.executescript(PATIENT_MODULE_INDEXES)


def notify_patient(db, patient_id, category, message, timestamp):
    """Persist an in-app notice only for a patient with a portal account."""
    db.execute("""
        INSERT INTO patient_notifications(patient_id, category, message, created_at)
        SELECT patient_id, ?, ?, ? FROM patient_accounts WHERE patient_id=?
    """, (category, message, timestamp, patient_id))

def rows(c, sql, params=()):
    return [dict(row) for row in c.execute(sql, params)]
