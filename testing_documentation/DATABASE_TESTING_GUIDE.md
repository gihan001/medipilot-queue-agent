# MediPilot – Database Testing Guide

This guide explains how to **safely inspect and verify** MediPilot's two SQLite databases using **read-only** PowerShell + Python commands.

> **Golden rule:** Always open live databases with `mode=ro` (`sqlite3.connect("file:...?mode=ro", uri=True)`) when inspecting data. Never run `DROP`, `DELETE`, `TRUNCATE`, or `UPDATE` on `hospital_agent.db` or `medipilot_staff.db` unless you deliberately want to change data and have copied them to a backup first.

---

## 1. Database Files & Table Map

### File 1: `hospital_agent.db` (`database.py`)

| Table | Purpose | Key Columns |
|---|---|---|
| `patients` | Patient identity + current OPD visit state | `id`, `assigned_id` (`P####`), `name`, `priority`, `arrival_time`, `status`, `queue_position`, `checked_in`, `visit_token`, `assigned_doctor_id`, `consultation_room`, `started_at`, `completed_at` |
| `patient_accounts` | Patient login credentials & profile details | `id`, `username`, `patient_id` (FK → `patients.id`), `salt`, `digest`, `failures`, `locked_until`, `date_of_birth`, `gender`, `contact_number` |
| `doctors` | Doctor roster for OPD & appointments | `id`, `name`, `specialty`, `available` (`0`/`1`), `staff_assigned_id` (`D####`) |
| `appointments` | Confirmed/flagged/cancelled/completed clinic bookings | `id`, `patient_id`, `doctor_id`, `appointment_time`, `status` (`Booked`, `Cancelled`, `Needs review`, `Completed`) |
| `appointment_requests` | Patient-submitted booking or reschedule requests | `id`, `patient_id`, `doctor_id`, `appointment_time`, `status` (`Pending`, `Approved`, `Declined`), `appointment_id`, `original_doctor_id`, `original_time`, `clinic_authorization_id` |
| `clinic_authorizations` | Staff-authorized referrals & patient follow-up requests | `id`, `patient_id`, `kind` (`Referral`/`Follow-up`), `specialty`, `note`, `created_at`, `status` (`Pending`, `Authorized`, `Used`, `Declined`) |
| `opd_visit_history` | Archived completed OPD visits before repeat check-in | `token`, `patient_id`, `priority`, `arrival_time`, `started_at`, `completed_at`, `assigned_doctor_id`, `consultation_room` |
| `patient_notifications` | In-app notifications for portal patients | `id`, `patient_id`, `category`, `message`, `created_at`, `read_at` |
| `identity_sequences` | Monotonic ID counters (`P`, `T`) | `prefix`, `last_number` |
| `decisions` | Complete rule-based agent audit log | `id`, `occurred_at`, `event`, `facts`, `matched_rules`, `fired_rule`, `action`, `explanation`, `result` |

### Key Database Constraints (Integrity Rules)

- `one_service` unique index: At most **1** row in `patients` may have `status = 'In service'`.
- `doctor_slot` unique index: A doctor cannot have two `'Booked'` appointments at the same `appointment_time`.
- `patient_slot` unique index: A patient cannot have two `'Booked'` appointments at the same `appointment_time`.
- `visit_token_unique`, `patient_identity_unique`, `doctor_staff_identity`: No duplicate tokens or permanent IDs.
- `PRAGMA foreign_keys=ON` enforced on every transaction.

### File 2: `medipilot_staff.db` (`staff_auth.py`)

| Table | Purpose | Key Columns |
|---|---|---|
| `staff` | Singleton Administrator (`id=1`, `A0001`) | `id`, `username`, `role`, `assigned_id`, `credential_version`, `salt`, `digest`, `failures`, `locked_until` |
| `clinical_staff` | Doctor & Nurse accounts and approval state | `id`, `role`, `full_name`, `staff_id`, `assigned_id`, `department`, `username`, `approved`, `rejected`, `failures`, `locked_until` |
| `identity_sequences` | Monotonic ID counters (`D`, `N`) | `prefix`, `last_number` |

---

## 2. How to Make a Safe Backup Before Manual Testing

```powershell
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$backupDir = "backups\manual-$stamp"
New-Item -ItemType Directory -Path $backupDir -Force | Out-Null
Copy-Item "hospital_agent.db" "$backupDir\hospital_agent.db"
Copy-Item "medipilot_staff.db" "$backupDir\medipilot_staff.db"
Write-Output "Backup saved to $backupDir"
```

---

## 3. Read-Only Verification Queries (Windows PowerShell)

All commands below open the databases in **read-only (`mode=ro`)** mode and use the project's `.venv` Python.

### 3.1 Integrity & Foreign Key Check (Both Databases)

```powershell
@'
import os, sqlite3
for name in ("hospital_agent.db", "medipilot_staff.db"):
    p = os.path.abspath(name).replace("\\", "/")
    con = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
    print(f"=== {name} ===")
    print("  integrity_check:", con.execute("PRAGMA integrity_check").fetchone()[0])
    print("  foreign_key_check:", con.execute("PRAGMA foreign_key_check").fetchall())
    con.close()
'@ | & ".\.venv\Scripts\python.exe" -B -
```

Expected: `integrity_check: ok` and `foreign_key_check: []` for both files.

### 3.2 Verify Patient Registration Data (Excluding Password Hashes)

```powershell
@'
import os, sqlite3
p = os.path.abspath("hospital_agent.db").replace("\\", "/")
con = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
rows = con.execute("""
    SELECT p.assigned_id, p.name, p.checked_in, p.status, p.visit_token,
           a.username, a.date_of_birth, a.gender, a.contact_number
    FROM patients p
    LEFT JOIN patient_accounts a ON a.patient_id = p.id
    ORDER BY p.id
""").fetchall()
for r in rows:
    print(r)
con.close()
'@ | & ".\.venv\Scripts\python.exe" -B -
```

What to check:
- Self-registered patient has `assigned_id` = `P####`, `checked_in` = `0`, `visit_token` = `None`, and a non-null `username`.
- Walk-in patient has `checked_in` = `1`, `visit_token` = integer, and `username` = `None`.

### 3.3 Verify OPD Queue Records & Ordering

```powershell
@'
import os, sqlite3
p = os.path.abspath("hospital_agent.db").replace("\\", "/")
con = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
print("--- ACTIVE QUEUE ---")
for r in con.execute("""
    SELECT queue_position, printf('T%03d', visit_token), assigned_id, name,
           priority, status, arrival_time, assigned_doctor_id, consultation_room
    FROM patients
    WHERE checked_in=1 AND status IN ('Waiting', 'In service')
    ORDER BY status='In service' DESC, queue_position
"""):
    print(r)
print("--- VISIT HISTORY ---")
for r in con.execute("SELECT token, patient_id, priority, arrival_time, completed_at, consultation_room FROM opd_visit_history ORDER BY token"):
    print(r)
con.close()
'@ | & ".\.venv\Scripts\python.exe" -B -
```

What to check:
- At most **1** row has `status = 'In service'`.
- Waiting rows are ordered `Emergency` → `Urgent` → `Routine`, then `arrival_time`, then `token`.
- Completed repeat visits appear inside `opd_visit_history`.

### 3.4 Verify Doctor Availability

```powershell
@'
import os, sqlite3
p = os.path.abspath("hospital_agent.db").replace("\\", "/")
con = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
for r in con.execute("SELECT id, staff_assigned_id, name, specialty, available FROM doctors ORDER BY id"):
    print(r)
con.close()
'@ | & ".\.venv\Scripts\python.exe" -B -
```

What to check:
- Newly approved doctors start with `available = 0`.
- `staff_assigned_id` matches `clinical_staff.assigned_id` (`D####`).

### 3.5 Verify Appointments, Requests & Clinic Authorizations

```powershell
@'
import os, sqlite3
p = os.path.abspath("hospital_agent.db").replace("\\", "/")
con = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
print("--- APPOINTMENTS ---")
for r in con.execute("""
    SELECT a.id, p.assigned_id, d.name, d.specialty, a.appointment_time, a.status
    FROM appointments a JOIN patients p ON p.id=a.patient_id JOIN doctors d ON d.id=a.doctor_id
    ORDER BY a.id
"""): print(r)
print("--- APPOINTMENT REQUESTS ---")
for r in con.execute("SELECT id, patient_id, doctor_id, appointment_time, status, appointment_id, clinic_authorization_id FROM appointment_requests ORDER BY id"): print(r)
print("--- CLINIC AUTHORIZATIONS ---")
for r in con.execute("SELECT id, patient_id, kind, specialty, status, created_at FROM clinic_authorizations ORDER BY id"): print(r)
con.close()
'@ | & ".\.venv\Scripts\python.exe" -B -
```

What to check:
- No duplicate `(doctor_id, appointment_time)` or `(patient_id, appointment_time)` with `status='Booked'`.
- When a doctor becomes unavailable, future `'Booked'` rows change to `'Needs review'`.
- After a patient request tied to a referral is approved, `appointment_requests.status = 'Approved'` and `clinic_authorizations.status = 'Used'`.

### 3.6 Verify Staff Records (Excluding Password Hashes)

```powershell
@'
import os, sqlite3
p = os.path.abspath("medipilot_staff.db").replace("\\", "/")
con = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
print("--- ADMIN ---")
for r in con.execute("SELECT id, assigned_id, username, role, credential_version, failures, locked_until FROM staff"): print(r)
print("--- CLINICAL STAFF ---")
for r in con.execute("SELECT id, assigned_id, role, full_name, department, username, approved, rejected, failures FROM clinical_staff ORDER BY id"): print(r)
con.close()
'@ | & ".\.venv\Scripts\python.exe" -B -
```

What to check:
- Pending applications: `approved = 0, rejected = 0`.
- Approved applications: `approved = 1, rejected = 0`.
- Rejected applications: `approved = 0, rejected = 1`.
- Never both `approved = 1` and `rejected = 1` (enforced by CHECK constraint).

### 3.7 Verify Agent Decisions & Notifications (Database Updates)

```powershell
@'
import os, sqlite3
p = os.path.abspath("hospital_agent.db").replace("\\", "/")
con = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
print("--- LATEST 10 DECISIONS ---")
for r in con.execute("SELECT id, occurred_at, event, fired_rule, action, result FROM decisions ORDER BY id DESC LIMIT 10"):
    print(r)
print("--- LATEST 10 NOTIFICATIONS ---")
for r in con.execute("SELECT id, patient_id, category, message, created_at, read_at FROM patient_notifications ORDER BY id DESC LIMIT 10"):
    print(r)
con.close()
'@ | & ".\.venv\Scripts\python.exe" -B -
```

What to check:
- Every mutating staff action adds new row(s) in `decisions`.
- Read-only actions (AI Assistant, Decision Inspector, Simulation Lab, Evaluation Lab) add **zero** rows to `decisions`.
- `read_at` changes from `None` to an ISO timestamp after the patient clicks **Mark all as read**.

---

## 4. Verifying That Live Databases Were Not Modified

Record SHA-256 hashes before and after a read-only test (such as Simulation Lab, Evaluation Lab, or AI Assistant):

```powershell
Get-FileHash "hospital_agent.db", "medipilot_staff.db" -Algorithm SHA256 | Select-Object Path, Hash
```

If both hashes match exactly, the databases are byte-for-byte unchanged.
