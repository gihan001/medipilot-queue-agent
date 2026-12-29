# MediPilot – Application User Guide

**MediPilot** is a local educational prototype for **Hospital Queue and Appointment Management**, powered by a **deterministic, rule-based intelligent agent** (no Machine Learning or Deep Learning). It runs on **Python, Streamlit, SQLite, Pandas, HTML, CSS, and JavaScript**.

> Use **fictional data only**. Do not enter real patient information or real passwords.

---

## 1. System Overview & Architecture

MediPilot separates **hospital state** and **staff credentials** into two local SQLite databases:

- **`hospital_agent.db`** – Patients, patient login accounts, doctors, OPD queue, visit history, clinic referrals/follow-ups, appointments, appointment requests, patient notifications, ID sequences, and the agent's decision trace.
- **`medipilot_staff.db`** – Administrator account (`A0001`), Doctor/Nurse accounts (`D####`, `N####`), and staff ID sequences.

### Core Pattern: Observe → Decide → Act → Monitor

Every staff action enters `HospitalAgent.dispatch()` inside an atomic SQLite transaction (`agent.py`):

1. **Observe** – Read current SQLite facts (waiting tokens, busy consultation, doctor availability, existing bookings).
2. **Decide** – Evaluate production rules in `rules.py` using `infer(group, facts)`. Competing matches are sorted by **highest salience**, then **lowest rule ID**.
3. **Act** – Apply the permitted database change (issue token, assign priority, book/flag/cancel appointment) and record the decision in `decisions`.
4. **Monitor** – Automatically run `_monitor()`, which flags future bookings for unavailable doctors (`A06` + `A08`), recalculates queue positions (`Q01`–`Q04`), and records the next service recommendation (`Q05`–`Q08`).

### Key ID Formats

| Prefix | Meaning | Example | Where Created |
|---|---|---|---|
| `A` | Permanent Administrator ID | `A0001` | `staff_auth.py setup-admin` |
| `D` | Permanent Doctor ID | `D0001` | Doctor self-registration |
| `N` | Permanent Nurse ID | `N0001` | Nurse self-registration |
| `P` | Permanent Patient ID | `P0001` | Patient signup or walk-in check-in |
| `T` | Per-visit OPD Queue Token | `T001` | Walk-in or registered check-in |
| `APT` | Display reference for an appointment ID | `APT0001` | Formatted from `appointments.id` |

---

## 2. Roles and Accessible Pages

### Role Access Matrix (Verified in `staff_permissions.py` and `patient_workspace.py`)

| Page / Section | Administrator | Doctor | Nurse | Patient |
|---|:---:|:---:|:---:|:---:|
| **Agent Control Center** | Yes | Yes | Yes | — |
| **AI Assistant** (staff version) | Yes | Yes | Yes | — |
| **Agent Simulation Lab** | Yes | — | — | — |
| **Patient & Queue** | Yes | — | Yes | — |
| **Doctors & Availability** | Full | My Availability + read-only roster | Read-only roster | — |
| **Appointments** | Yes | Yes | — | — |
| **Rule Base & Decision Trace** | Yes | Yes | — | — |
| **Evaluation Lab** | Yes | — | — | — |
| **Staff approvals** | Yes | — | — | — |
| **Patient Workspace** (`Overview`, `My Queue`, `Clinic Appointments`, `AI Assistant`, `Notifications`, `My Profile`) | — | — | — | Yes |

### Staff Action Permissions (`STAFF_EVENTS` in `staff_permissions.py`)

- **Administrator:** All queue events (`patient_arrival`, `check_in_patient`, `priority_changed`, `assign_visit`), consultation events (`start_next`, `complete_service`), appointment events (`book`, `reschedule`, `recommend`, `cancel`, `complete_appointment`, `approve_request`, `decline_request`, `authorize_clinic`, `decline_followup`), plus `monitor`, `doctor_added`, `availability_changed`.
- **Doctor:** Consultation events, appointment events, `monitor`, and `set_my_availability` (only their own linked doctor record).
- **Nurse:** Queue events and `monitor` only.
- **Patient:** Own profile, own queue read-only view, own clinic follow-up request, own clinic slot request/reschedule/cancel, own notifications, own assistant.

---

## 3. Feature Implementation Status

| Status | Feature | Notes from Source Code |
|---|---|---|
| **Implemented** | Patient self-registration & login | Creates `P####` ID without joining queue; supports username or ID login |
| **Implemented** | Doctor & Nurse registration + Admin approval/rejection | New accounts start pending; approved doctors sync to `doctors` with `available=0` |
| **Implemented** | Administrator local CLI setup & password reset | `staff_auth.py setup-admin` and `reset-admin-password` |
| **Implemented** | Demo Administrator mode | Clones both DBs into a temp folder; by default (`MEDIPILOT_DEMO_APPROVALS=1` on loopback), pending staff approvals still persist to the real `medipilot_staff.db` |
| **Implemented** | Role-based access control & auth throttling | `scrypt` password hashing, 30s lock after 5 failures, 30-min idle / 8-hr max session |
| **Implemented** | Walk-in & repeat OPD check-in | Permanent `P####` kept; repeat visit archives old visit to `opd_visit_history` and issues new `T###` token |
| **Implemented** | Rule-based queue sorting & consultation control | `Q01`–`Q08` rules; single non-preemptive consultation desk (`one_service` unique index) |
| **Implemented** | Doctor availability tracking & self-toggle | Marks future bookings `Needs review` (`A06`) and computes alternatives (`A08`) |
| **Implemented** | Clinic referrals, follow-ups, booking, rescheduling, cancellation | 15-min slots 09:00–16:45; 7-day search window; 5 alternatives max |
| **Implemented** | Staff & Patient deterministic AI Assistants | Keyword-routed over SQLite data and live `rules.py` previews (no LLM/ML) |
| **Implemented** | Decision Inspector & CSV trace export | Shows observed facts, applied rules, salience, reasoning, raw JSON, CSV download |
| **Implemented** | Agent Simulation Lab | 4 deterministic scenarios on isolated temporary SQLite databases |
| **Implemented** | Evaluation Lab | Compares FCFS vs Rule-based agent + 8-case appointment experiment + CSV download |
| **Partially Implemented** | Room assignment & reuse | Free-text room name + optional reuse of doctor's previously recorded free room; no structured room directory or room management screen |
| **Partially Implemented** | Patient/doctor dropdown labels before check-in | On `AI Assistant` and `Appointments` pages, patients who never checked in show `None · <name>` because `token` is `NULL` |
| **Partially Implemented** | Demo data loader (`demo.py`) | Function `load_demo()` exists in code but has **no button in the UI** |
| **Missing** | Self-service password reset for Patients, Doctors, Nurses | Only Administrator has a local CLI password reset command |
| **Missing** | Edit/delete doctor or patient records by staff | Staff can add/toggle doctors and check in/prioritize patients, not rename/delete them |
| **Missing** | Email / SMS / push notifications | Notifications are strictly in-app (`patient_notifications`) |
| **Missing** | Multi-room parallel consultations | Database unique index `one_service` enforces **1 active consultation hospital-wide** even if multiple doctors are available |
| **Missing** | Starvation / aging boost for Routine patients | Strict priority order can delay Routine patients indefinitely under continuous Urgent/Emergency load |

---

## 4. Detailed Feature Explanations

### 4.1 Sign-In & Registration Screen

1. **What is this feature?** The unified entry screen for Patients, Doctors, Nurses, and Administrators, plus a **Demo Administrator** button.
2. **Why is it used?** Protects hospital workflows by authenticating users and routing each role to its permitted workspace.
3. **Who can use it?** Everyone (unauthenticated visitors).
4. **How does it work?**
   - Switch between **Patient** and **Medical Staff** using the segmented control.
   - Passwords must be **4–256 characters**, stored with `scrypt` (`n=2**15, r=8, p=1`) and a random 16-byte salt.
   - A fresh install creates an Administrator account (`Admin` / `admin`) at first launch. Change this shared starter password immediately; existing credentials are not overwritten.
   - After **5 failed attempts**, the account pauses for **30 seconds**.
   - **Sessions** expire after **30 minutes idle** or **8 hours total**.
   - **Username or ID:** Users can sign in using either their username or their assigned ID (`P0001`, `D0001`, `N0001`, `A0001`), case-insensitive.
   - **Demo Administrator** creates temporary copies of both DBs and scrambles password hashes in the copy. By default on `localhost`/`127.0.0.1`/`::1`, approving pending staff accounts **permanently** updates the real `medipilot_staff.db` (set `MEDIPILOT_DEMO_APPROVALS=0` to disable).
5. **What information is required?**
   - *Sign-in:* Role, username or assigned ID, password.
   - *Patient registration:* Full name (1–100 chars), date of birth (not future), optional gender, contact number (7–15 digits, optional `+`), unique username (3–64 chars `[A-Za-z0-9_.-]`, cannot look like an assigned ID like `P0001`), password + confirmation (4–256 chars).
   - *Doctor/Nurse registration:* Role (`Doctor` or `Nurse`), full name, specialization/department, unique username, password + confirmation.
6. **What output should I expect?**
   - Patient signup signs in automatically and shows a success banner with the new `P####` ID (no queue token is issued).
   - Staff signup shows `"Registration submitted for administrator approval. Your staff ID is D####/N####."`
   - Invalid credentials show an error message without revealing whether the account exists.
7. **Source code files:** `staff_auth.py`, `patient_profile.py`, `identity.py`, `ui.py`, `app.py`.
8. **Database tables:** `patients`, `patient_accounts`, `identity_sequences` (`hospital_agent.db`); `staff`, `clinical_staff`, `identity_sequences` (`medipilot_staff.db`).

---

### 4.2 Staff Approvals (`Staff approvals`)

1. **What is this feature?** Review queue for pending Doctor and Nurse applications.
2. **Why is it used?** Prevents unverified users from gaining clinical staff access.
3. **Who can use it?** **Administrator** only (real or Demo Administrator).
4. **How does it work?** Lists `clinical_staff` rows where `approved=0 AND rejected=0`. Approving sets `approved=1` and (for doctors) inserts a matching row into `doctors` with `available=0` (unavailable until toggled on). Rejecting sets `rejected=1` and keeps the record permanently blocked from sign-in.
5. **What information is required?** Selecting a pending staff application and clicking **Approve staff account** (or **Simulate approval**) or **Reject staff account** (or **Simulate rejection**).
6. **What output should I expect?** Confirmation banner; the application disappears from the pending list. Approved doctors appear on **Doctors & Availability** as `Unavailable`.
7. **Source code files:** `app.py`, `staff_auth.py`.
8. **Database tables:** `clinical_staff`, `staff` (`medipilot_staff.db`); `doctors` (`hospital_agent.db`).

---

### 4.3 Agent Control Center

1. **What is this feature?** The main operational dashboard showing the agent's current service recommendation, observed facts, matched rules, queue table, activity log, and decision inspector.
2. **Why is it used?** Gives staff a single screen to monitor the queue, confirm consultations, trigger monitoring checks, and inspect reasoning.
3. **Who can use it?** **Administrator**, **Doctor**, **Nurse** (buttons vary by role).
4. **How does it work?**
   - Calls `service_preview()` to compute live facts (`busy`, `waiting`, `doctor_available`) and run `infer("service", facts)`.
   - Doctors also see the **My Availability** card.
   - Admin and Doctor can click **Confirm start of next consultation** (`start_next`) and **Complete current consultation** (`complete_service`). `start_next` verifies `expected_patient_id` and `expected_token` so stale clicks cannot start the wrong patient.
   - All staff can click **Run monitoring check** (`monitor`).
   - Three tabs: **Waiting queue**, **Recorded activity** (latest 12 decisions + queue position changes + unavailable doctors), **Decision inspector**.
5. **What information is required?** Button clicks only (no form inputs).
6. **What output should I expect?** Updated service recommendation (`Q05`, `Q06`, `Q07`, or `Q08`), updated patient status (`In service` / `Completed`), new entries in `decisions`, and in-app notifications sent to the patient if they have a portal account.
7. **Source code files:** `app.py`, `agent.py`, `assistant.py`, `decision_inspector.py`, `rules.py`, `staff_permissions.py`.
8. **Database tables:** `patients`, `doctors`, `appointments`, `decisions`, `patient_notifications`.

---

### 4.4 Patient & Queue

1. **What is this feature?** Walk-in OPD check-in, registered patient check-in, priority updates, and consultation doctor/room assignment.
2. **Why is it used?** Registers arriving patients into the waiting queue and lets staff record clinical urgency and consultation room details.
3. **Who can use it?** **Administrator** and **Nurse**.
4. **How does it work?**
   - **Registered patient check-in:** Shows patients who are `Not checked in` or `Completed`. If `Completed`, archives their previous visit into `opd_visit_history`, then assigns a new `T###` token and resets status to `Waiting`.
   - **Walk-in check-in:** Creates a new `patients` record with a new `P####` ID and issues a `T###` token immediately.
   - **Both forms require** checking the confirmation box acknowledging arrival and staff-assigned priority.
   - **Update priority:** Changes a waiting patient's priority (`Routine`, `Urgent`, `Emergency`) and triggers queue re-sorting.
   - **Assign consultation details:** Assigns an **available** doctor and optional free-text room name (max 80 chars). Can optionally reuse the doctor's last free recorded room.
5. **What information is required?** Patient selection or walk-in name, staff-assigned priority (`Routine`/`Urgent`/`Emergency`), confirmation checkbox; optional doctor and room.
6. **What output should I expect?** Confirmation message with `P####` and `T###`, updated **Agent-sorted waiting queue**, patient notified if pushed back in queue position (`old_position < new_position`), and audit entries in `decisions`.
7. **Source code files:** `app.py`, `agent.py`, `rules.py`, `database.py`, `identity.py`.
8. **Database tables:** `patients`, `opd_visit_history`, `doctors`, `identity_sequences`, `decisions`, `patient_notifications`.

---

### 4.5 Doctors & Availability

1. **What is this feature?** Doctor roster and availability management.
2. **Why is it used?** Controls which doctors are available for OPD service and clinic appointment scheduling.
3. **Who can use it?**
   - **Administrator:** Add doctors, view full roster, toggle any doctor's availability.
   - **Doctor:** View full roster and toggle **My Availability** only.
   - **Nurse:** View full roster (read-only).
4. **How does it work?**
   - Adding a doctor inserts into `doctors` with `available=1` (by SQL default).
   - Doctors created via staff approval start with `available=0`.
   - Setting a doctor `Unavailable` triggers `_monitor()`: any future `Booked` appointment for that doctor flips to `Needs review` (`A06`), alternatives are calculated (`A08`), affected waiting/booked patients receive in-app notifications.
5. **What information is required?** Doctor name and specialty (Admin add form); button click to toggle availability.
6. **What output should I expect?** Updated availability status, warning banner if bookings need review, logged `A06`/`A08` decisions in `decisions`.
7. **Source code files:** `app.py`, `agent.py`, `staff_permissions.py`.
8. **Database tables:** `doctors`, `appointments`, `patients`, `decisions`, `patient_notifications`.

---

### 4.6 Appointments (`Clinic Appointment Intelligence`)

1. **What is this feature?** Manages clinic referrals, follow-up authorizations, patient booking/reschedule requests, direct staff bookings, reschedules, cancellations, completions, and automatic unavailability alerts.
2. **Why is it used?** Enforces deterministic scheduling constraints (`A01`–`A05`), protects against double-booking, and finds same-specialty alternatives (`A08`).
3. **Who can use it?** **Administrator** and **Doctor**.
4. **How does it work?**
   - **Fixed slot grid:** Daily `09:00–16:45` (15-minute intervals, future timestamps only).
   - **Clinic referrals and follow-ups:** Authorize a referral for any patient to a clinic specialty, or approve/decline a patient's pending follow-up request.
   - **Patient appointment requests:** Approve (re-runs `A01`–`A05` checks at approval time!) or decline pending patient requests.
   - **New appointment / Review & reschedule:** Choose patient, doctor, date, time. Click **Ask agent for alternatives** (`recommend`, no write) or **Confirm requested slot** (`book` / `reschedule`). If alternatives are returned, pick one and click **Confirm recommended slot**.
   - **Cancel / Complete:** Cancels `Booked`/`Needs review` appointments (releasing the slot and declining pending reschedule requests) or marks `Booked` appointments `Completed`.
   - **Automatic availability alerts:** Displays historical `A06` alternatives for every `Needs review` booking.
5. **What information is required?** Patient, doctor, date, 15-minute slot time (or pending request/referral ID).
6. **What output should I expect?** Confirmation message (or rejection reason + up to 5 ranked `A08` alternatives), updated `appointments` table, patient notification, and decision trace entries.
7. **Source code files:** `app.py`, `agent.py`, `appointment_agent.py`, `rules.py`.
8. **Database tables:** `appointments`, `appointment_requests`, `clinic_authorizations`, `patients`, `doctors`, `decisions`, `patient_notifications`.

---

### 4.7 AI Assistant (Staff Version)

1. **What is this feature?** Deterministic, read-only question-answering chat using keyword routing (`assistant.py`). **Not an LLM or ML chatbot.**
2. **Why is it used?** Lets staff query queue status, queue changes, doctor availability, appointment conflict previews, and decision explanations in plain English.
3. **Who can use it?** **Administrator**, **Doctor**, **Nurse**.
4. **How does it work?** Matches lowercase keywords in the question against 5 handlers in order:
   1. `decision` / `explain` / `reasoning` / `why` → Explains decision `#N` (or latest).
   2. `conflict` / `alternative` / `slot` / `appointment` / `booking` / `reschedule` → Runs live `inspect_booking()` preview **only if** *Use this context for appointment questions* is checked inside **Appointment context**.
   3. `doctor` / `available` / `unavailable` → Lists all doctors and availability.
   4. `queue` + (`changes`/`change`/`changed`/`moved`/`history`) → Lists latest 5 queue position changes.
   5. `next` / `queue` / `waiting` / `patient` / `consultation` → Runs live `service_preview()`.
   - Keeps the last 40 chat messages in `st.session_state["assistant_history"]` (cleared on sign-out or **Clear conversation**).
5. **What information is required?** Text question (max 500 chars) or quick-prompt button; optional Appointment context fields.
6. **What output should I expect?** Read-only explanation grounded in live SQLite records and `rules.py`. **Zero database writes.**
7. **Source code files:** `assistant.py`, `app.py`, `appointment_agent.py`, `rules.py`.
8. **Database tables:** Read-only access to `patients`, `doctors`, `appointments`, `decisions`.

---

### 4.8 Agent Simulation Lab

1. **What is this feature?** Interactive, step-by-step replay of 4 built-in scenarios using the real `HospitalAgent` on a **temporary SQLite database**.
2. **Why is it used?** Safe way to learn and demonstrate how rules fire without changing live hospital records.
3. **Who can use it?** **Administrator** only.
4. **How does it work?** Pre-runs the selected scenario on a fresh `TemporaryDirectory` database with a frozen clock (`2030-01-01 08:00`) and lets you step **Previous event**, **Next event**, or **Restart simulation**, showing JSON event payload, Before vs After snapshots, rule trace, and Decision Inspector.
   - Four scenarios:
     1. *Emergency arrival changes queue* (4 events)
     2. *Doctor becomes unavailable* (3 events)
     3. *Double-booking conflict* (2 events)
     4. *No doctor available* (4 events)
5. **What information is required?** Selecting a scenario and stepping with buttons.
6. **What output should I expect?** Progress bar, Before/After tables, matched/fired rules, generated alternatives (if any). **Zero live DB writes.**
7. **Source code files:** `simulation_lab.py`, `app.py`, `decision_inspector.py`, `agent.py`, `rules.py`.
8. **Database tables:** None on live DB (uses temporary `simulation.db`).

---

### 4.9 Rule Base & Decision Trace

1. **What is this feature?** Full catalogue of all 15 rules (`rules.py`), interactive Decision Inspector (`decision_inspector.py`), full audit trail table, and CSV export.
2. **Why is it used?** Transparency, debugging, and academic/viva explanation of every agent decision.
3. **Who can use it?** **Administrator** and **Doctor**.
4. **How does it work?** Reads `catalogue()` from `rules.py` and the latest 200 rows of `decisions` from SQLite. Selecting a decision displays observed facts, applied rules, reasoning, action, result, and an **Advanced Details** expander with salience and raw JSON.
5. **What information is required?** Select a decision ID from dropdown; optional **Export decision trace CSV** click.
6. **What output should I expect?** Rule table (15 rows), decision breakdown, downloadable `agent_trace.csv`.
7. **Source code files:** `rules.py`, `decision_inspector.py`, `app.py`.
8. **Database tables:** `decisions` (read-only).

---

### 4.10 Evaluation Lab

1. **What is this feature?** Controlled simulation comparing **FCFS** (First-Come, First-Served) vs **Rule-based agent** across 8 fixed arrivals, plus an 8-case live appointment experiment.
2. **Why is it used?** Demonstrates the measurable trade-off of strict priority scheduling (lower Emergency wait, higher Routine wait, same overall mean) and verifies all 8 appointment/adaptation behaviors.
3. **Who can use it?** **Administrator** only.
4. **How does it work?**
   - Slider adjusts assumed consultation duration (`1–30` minutes, default `10`).
   - At default `10` min: Emergency average wait drops from `34.0` min (FCFS) to `4.0` min (Agent); Routine rises from `22.5` to `37.5` min; overall stays `26.75` min.
   - Clicking **Run repeatable appointment experiment** runs 8 scripted checks (`Valid booking`, `Doctor conflict`, `Patient conflict`, `Doctor unavailable`, `Recommend alternative`, `Reschedule`, `Cancel`, `Reuse released slot`) on a temporary SQLite DB and measures processing time in ms.
5. **What information is required?** Consultation duration slider; button click for appointment experiment.
6. **What output should I expect?** Metric cards, bar chart, summary & detail tables, downloadable `simulation_results.csv`, and `8/8` experiment results.
7. **Source code files:** `evaluation.py`, `app.py`.
8. **Database tables:** None on live DB (in-memory & temporary `experiment.db`).

---

### 4.11 Patient Workspace (6 Sections)

Only authenticated **Patients** can access this isolated workspace. Every query filters strictly by the signed-in account's `patient_id`.

| Section | What It Does | Inputs | Output | Source Files | DB Tables |
|---|---|---|---|---|---|
| **Overview** | Shows visit status, current `T###` token, unread notification count, and next upcoming appointment | None (view only) | Metric cards + walk-in info banner | `patient_workspace.py`, `patient_portal.py` | `patients`, `appointments`, `patient_notifications` |
| **My Queue** | Shows token, queue position, estimated wait (10 min/consultation rule, hidden if assigned doctor unavailable or no doctor available), assigned doctor & room | None (view only) | 3 metric cards + visit detail table + pause/delay warnings | `patient_workspace.py`, `patient_portal.py` | `patients`, `doctors` |
| **Clinic Appointments** | View authorized referrals/follow-ups, check eligible `A08` slots, submit booking/reschedule requests for staff approval, request follow-up (only after completed care), cancel own future appointment, view history & requests | Authorization/appointment choice, slot selection, optional follow-up note (≤300 chars), cancel checkbox | Confirmation message, `Pending` request row, notification | `patient_workspace.py`, `patient_portal.py`, `appointment_agent.py` | `clinic_authorizations`, `appointments`, `appointment_requests`, `doctors`, `patient_notifications` |
| **AI Assistant** | Patient-scoped deterministic chat about own queue, wait, token, room, next booking, available doctors, notifications, or alternative clinic slots (with Clinic context) | Text question (≤500 chars) or 3 prompt buttons | Personal read-only answer | `patient_workspace.py`, `patient_portal.py` | Read-only scoped to `patient_id` + `doctors` |
| **Notifications** | Shows patient's own queue & appointment updates (Unread/Read) | **Mark all as read** button | Table of updates; marks `read_at` timestamp | `patient_workspace.py`, `patient_portal.py` | `patient_notifications` |
| **My Profile** | Edit full name, DOB, optional gender, contact number. Permanent `P####` ID and username cannot be changed | Profile form fields | Validation errors or `"Profile updated."` | `patient_workspace.py`, `patient_portal.py`, `patient_profile.py` | `patients`, `patient_accounts` |
