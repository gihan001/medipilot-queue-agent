# MediPilot – Manual Feature Test Cases

All test cases use **fictional data only**. Leave **Actual Result** blank until you execute the test, and update **Status** to `Pass` or `Fail`.

> **Safety tip:** Before testing destructive or state-changing flows (like approving staff or adding patients), either use **Demo Administrator** (for non-approval workflows) or keep track of the fictional test records you create. Remember: in default Demo Administrator mode on loopback (`127.0.0.1`), **approving pending Doctor/Nurse accounts permanently updates `medipilot_staff.db`**. Set `$env:MEDIPILOT_DEMO_APPROVALS="0"` before launching Streamlit if you want demo approvals to stay temporary too.

---

## A. Authentication, Registration & Security

### TC-AUTH-01 – Patient Self-Registration (Valid)
- **Feature Name:** Patient Registration
- **Test Objective:** Verify a new patient can register, receives a permanent `P####` ID, and does **not** join the OPD queue automatically.
- **User Role:** Visitor / Patient
- **Preconditions:** App running at `http://127.0.0.1:8501`; username `fictional_pat_01` not already used.
- **Sample Input Data:**
  - Full name: `Test Patient Maya`
  - Date of birth: `1998-05-14`
  - Gender: `Female`
  - Contact number: `+94 77 111 2233`
  - Username: `fictional_pat_01`
  - Password / Confirm: `SafeDemoPass123!`
- **Step-by-Step Instructions:**
  1. On the sign-in screen, keep **Patient** selected.
  2. Click **Create an account**.
  3. Fill in all required fields using the sample data above.
  4. Click **Create patient account**.
- **Expected Result:** Automatically signed into Patient workspace; green banner displays `"Account created. Your patient ID is P####."`; **Visit status** = `Not checked in`; **Your queue token** = `—`.
- **Actual Result:** 
- **Status:** Not Tested
- **Related Source Code File:** `staff_auth.py`, `patient_profile.py`, `patient_workspace.py`, `agent.py`

### TC-AUTH-02 – Patient Registration Validation Errors
- **Feature Name:** Patient Registration Validation
- **Test Objective:** Verify invalid fields are rejected with clear messages.
- **User Role:** Visitor / Patient
- **Preconditions:** On **Create your patient account** form.
- **Sample Input Data:**
  - Username: `P9999` (looks like an assigned ID)
  - Contact: `abc123`
  - Password: `abc`
  - Confirmation: `different`
- **Step-by-Step Instructions:**
  1. Enter the invalid values above (leave Date of birth empty if possible, or pick a valid date).
  2. Click **Create patient account**.
- **Expected Result:** Form rejects submission; shows inline errors under username (`does not look like an assigned account ID`), contact (`7–15 digits`), password (`4–256 characters`), and confirmation (`do not match`). No account is created.
- **Actual Result:** 
- **Status:** Not Tested
- **Related Source Code File:** `staff_auth.py`, `patient_profile.py`, `identity.py`

### TC-AUTH-03 – Patient Sign-In with Username and Assigned ID
- **Feature Name:** Patient Authentication
- **Test Objective:** Verify a patient can sign in using either their username or their `P####` ID.
- **User Role:** Patient
- **Preconditions:** TC-AUTH-01 completed; signed out.
- **Sample Input Data:** Username `fictional_pat_01` (then repeat with `P####`), password `SafeDemoPass123!`.
- **Step-by-Step Instructions:**
  1. Select **Patient**, enter `fictional_pat_01` and password, click **Sign in**.
  2. Confirm access, then click **Sign out**.
  3. Repeat using the assigned `P####` ID in lowercase (e.g., `p0004`).
- **Expected Result:** Both logins succeed and open the same Patient workspace.
- **Actual Result:** 
- **Status:** Not Tested
- **Related Source Code File:** `staff_auth.py`

### TC-AUTH-04 – Doctor Registration Starts Pending
- **Feature Name:** Doctor Registration
- **Test Objective:** Verify a newly registered Doctor cannot sign in before Administrator approval.
- **User Role:** Visitor / Doctor
- **Preconditions:** Username `doc_test_kiran` unused.
- **Sample Input Data:**
  - Role: `Doctor`
  - Full name: `Dr Kiran Perera`
  - Specialization: `General Medicine`
  - Username: `doc_test_kiran`
  - Password / Confirm: `DocDemoPass123!`
- **Step-by-Step Instructions:**
  1. Select **Medical Staff** → **Doctor** → **Create an account**.
  2. Fill in sample data and click **Request doctor account**.
  3. Click **Back to sign in**.
  4. Try signing in with `doc_test_kiran` / `DocDemoPass123!`.
- **Expected Result:** Registration succeeds with `"Registration submitted for administrator approval. Your staff ID is D####."`. Sign-in attempt fails with `"Your account is pending approval. Ask an administrator to review your request under Staff approvals."`.
- **Actual Result:** 
- **Status:** Not Tested
- **Related Source Code File:** `staff_auth.py`

### TC-AUTH-05 – Nurse Registration & Rejection Flow
- **Feature Name:** Nurse Registration & Staff Rejection
- **Test Objective:** Verify a rejected Nurse application cannot sign in and disappears from pending list.
- **User Role:** Visitor / Nurse, then Administrator
- **Preconditions:** Username `nurse_test_nimali` unused.
- **Sample Input Data:** Role `Nurse`, Full name `Nimali Silva`, Department `OPD`, Username `nurse_test_nimali`, Password `NurseDemoPass123!`.
- **Step-by-Step Instructions:**
  1. Register the nurse account under **Medical Staff** → **Nurse** → **Create an account**.
  2. Sign in as **Administrator** (or Demo Administrator if you want to simulate rejection temporarily).
  3. Open **Staff approvals**.
  4. Select `Nimali Silva · Nurse · N####` and click **Reject staff account** (or **Simulate rejection**).
  5. *(If real rejection)* Sign out and try signing in as `nurse_test_nimali`.
- **Expected Result:** Application removed from pending list; confirmation shown. A genuinely rejected nurse cannot sign in and sees the standard unsuccessful sign-in error.
- **Actual Result:** 
- **Status:** Not Tested
- **Related Source Code File:** `app.py`, `staff_auth.py`

### TC-AUTH-06 – Failed Login Throttling (5 Attempts → 30s Lock)
- **Feature Name:** Authentication Rate Limiting
- **Test Objective:** Verify 5 consecutive wrong passwords trigger a 30-second lock.
- **User Role:** Patient (use your disposable fictional account)
- **Preconditions:** `fictional_pat_01` exists.
- **Sample Input Data:** Wrong password `WrongPassword999!` (5 times), then correct password `SafeDemoPass123!`.
- **Step-by-Step Instructions:**
  1. Attempt sign-in 5 times with the wrong password.
  2. Immediately attempt sign-in with the **correct** password.
  3. Wait 35 seconds, then sign in with the correct password again.
- **Expected Result:** Correct password is rejected during the 30-second lock window; succeeds after 35 seconds.
- **Actual Result:** 
- **Status:** Not Tested
- **Related Source Code File:** `staff_auth.py`

### TC-AUTH-07 – Demo Administrator Mode & Isolation
- **Feature Name:** Demo Administrator Mode
- **Test Objective:** Verify Demo Administrator changes to hospital data are discarded on sign-out.
- **User Role:** Demo Administrator
- **Preconditions:** On sign-in screen.
- **Sample Input Data:** Add walk-in patient `Temp Demo Patient`, priority `Routine`.
- **Step-by-Step Instructions:**
  1. Select **Medical Staff** → **Administrator** → **Sign in as Demo Administrator**.
  2. Verify sidebar displays `"Demo mode"`.
  3. Go to **Patient & Queue**, check in `Temp Demo Patient` (`Routine`).
  4. Confirm the patient appears in the waiting queue.
  5. Click **Sign out**, then click **Sign in as Demo Administrator** again.
- **Expected Result:** `Temp Demo Patient` is **not** present in the new demo session (nor in the live DB).
- **Actual Result:** 
- **Status:** Not Tested
- **Related Source Code File:** `app.py`, `staff_auth.py`

### TC-AUTH-08 – Administrator Registration Blocked in Web UI
- **Feature Name:** Admin Provisioning Security
- **Test Objective:** Verify no one can register a new Administrator account through the browser.
- **User Role:** Visitor
- **Preconditions:** On sign-in screen.
- **Sample Input Data:** N/A
- **Step-by-Step Instructions:**
  1. Select **Medical Staff** → **Administrator**.
  2. Click **Create an account**.
- **Expected Result:** No form appears; message states `"Administrator registration is available only through local setup."`.
- **Actual Result:** 
- **Status:** Not Tested
- **Related Source Code File:** `staff_auth.py`

---

## B. Role-Based Access Control (RBAC)

### TC-RBAC-01 – Nurse Workspace Restrictions
- **Feature Name:** Nurse Role Permissions
- **Test Objective:** Verify Nurse sees only permitted pages and cannot start consultations or toggle doctors.
- **User Role:** Nurse
- **Preconditions:** Approved Nurse account signed in.
- **Sample Input Data:** N/A
- **Step-by-Step Instructions:**
  1. Inspect sidebar **Workspace** options.
  2. Open **Agent Control Center**.
  3. Open **Doctors & Availability**.
- **Expected Result:** Sidebar shows only **Agent Control Center**, **AI Assistant**, **Patient & Queue**, **Doctors & Availability**. No **Confirm start of next consultation** or **Complete current consultation** buttons on Control Center. Doctors & Availability is read-only (no add form, no toggle button).
- **Actual Result:** 
- **Status:** Not Tested
- **Related Source Code File:** `staff_permissions.py`, `app.py`

### TC-RBAC-02 – Doctor Workspace Restrictions
- **Feature Name:** Doctor Role Permissions
- **Test Objective:** Verify Doctor sees only permitted pages and can toggle only their own availability.
- **User Role:** Doctor
- **Preconditions:** Approved Doctor account signed in.
- **Sample Input Data:** N/A
- **Step-by-Step Instructions:**
  1. Inspect sidebar **Workspace** options.
  2. Open **Doctors & Availability**.
- **Expected Result:** Sidebar shows **Agent Control Center**, **AI Assistant**, **Doctors & Availability**, **Appointments**, **Rule Base & Decision Trace**. No **Patient & Queue**, **Agent Simulation Lab**, **Evaluation Lab**, or **Staff approvals**. Doctor sees **My Availability** only (no Add doctor form or other-doctor toggle).
- **Actual Result:** 
- **Status:** Not Tested
- **Related Source Code File:** `staff_permissions.py`, `app.py`

### TC-RBAC-03 – Approved Doctor Starts Unavailable & Self-Toggle Persists
- **Feature Name:** Doctor Self-Availability (`set_my_availability`)
- **Test Objective:** Verify an approved doctor starts `Unavailable`, can mark themselves `Available`, and status persists across sign-out.
- **User Role:** Administrator + Doctor
- **Preconditions:** Pending doctor `doc_test_kiran` exists (TC-AUTH-04). *(Use Demo Admin with `MEDIPILOT_DEMO_APPROVALS=0`? No, to test real doctor login use a real approval on a test copy or acknowledge it persists to `medipilot_staff.db`.)*
- **Sample Input Data:** N/A
- **Step-by-Step Instructions:**
  1. Admin approves `doc_test_kiran` in **Staff approvals**.
  2. Check **Doctors & Availability** — verify `Dr Kiran Perera` is `Unavailable`.
  3. Sign in as `doc_test_kiran`, verify **My Availability** shows `Unavailable`.
  4. Click **Mark Myself Available**.
  5. Sign out and sign back in as `doc_test_kiran`.
- **Expected Result:** Status remains `Available` after re-login.
- **Actual Result:** 
- **Status:** Not Tested
- **Related Source Code File:** `app.py`, `staff_auth.py`, `staff_permissions.py`, `agent.py`

---

## C. OPD Queue Management

### TC-QUEUE-01 – Walk-In Check-In & Confirmation Checkbox
- **Feature Name:** Walk-In Patient Check-In
- **Test Objective:** Verify checkbox enforcement and token issuance for a walk-in patient.
- **User Role:** Demo Administrator / Administrator / Nurse
- **Preconditions:** On **Patient & Queue**.
- **Sample Input Data:** Name `Walkin Sam`, Priority `Routine`.
- **Step-by-Step Instructions:**
  1. Enter `Walkin Sam` and choose `Routine`.
  2. Click **Check in walk-in and issue token** *without* checking the confirmation box.
  3. Check the confirmation box and click **Check in walk-in and issue token** again.
- **Expected Result:** Step 2 shows warning `"Confirm the patient's arrival and priority first."`. Step 3 succeeds with `"Patient P#### checked in. Token T### issued."` and adds `Walkin Sam` to the waiting queue.
- **Actual Result:** 
- **Status:** Not Tested
- **Related Source Code File:** `app.py`, `agent.py`

### TC-QUEUE-02 – Registered Patient Check-In & Repeat Visit History
- **Feature Name:** Registered Patient Check-In & Visit History
- **Test Objective:** Verify a registered patient keeps their permanent `P####` ID and receives a new `T###` token on a repeat visit.
- **User Role:** Demo Administrator / Administrator
- **Preconditions:** Registered patient `Test Patient Maya` (`Not checked in`) exists; at least one doctor is `Available`.
- **Sample Input Data:** Priority `Urgent` (Visit 1), then `Routine` (Visit 2).
- **Step-by-Step Instructions:**
  1. On **Patient & Queue**, select `P#### · Test Patient Maya` under **Registered patient**, set `Urgent`, check confirm, click **Confirm hospital check-in**. Record Token #1.
  2. Complete the patient's consultation on **Agent Control Center** (`start_next` → `complete_service`).
  3. Return to **Patient & Queue**, check in `Test Patient Maya` again as `Routine`. Record Token #2.
- **Expected Result:** `P####` ID stays identical; Token #2 is higher than Token #1; Visit 1 is archived in `opd_visit_history`.
- **Actual Result:** 
- **Status:** Not Tested
- **Related Source Code File:** `app.py`, `agent.py`, `database.py`

### TC-QUEUE-03 – Priority Change & Consultation Room Assignment
- **Feature Name:** Priority Update & Visit Assignment
- **Test Objective:** Verify staff can change a waiting patient's priority and assign an available doctor and room.
- **User Role:** Demo Administrator / Administrator / Nurse
- **Preconditions:** At least one waiting patient and one available doctor.
- **Sample Input Data:** Priority → `Emergency`; Room → `Room 204`.
- **Step-by-Step Instructions:**
  1. On **Patient & Queue**, pick the waiting patient under **Waiting patient**, select `Emergency`, click **Confirm staff priority change**.
  2. Expand **Assign consultation details**, pick the waiting token, select an available doctor, type `Room 204`, click **Save consultation details**.
- **Expected Result:** Patient moves to top of waiting queue; `"Visit assignment saved."` banner shown. Patient's **My Queue** view displays the doctor and `Room 204`.
- **Actual Result:** 
- **Status:** Not Tested
- **Related Source Code File:** `app.py`, `agent.py`

### TC-QUEUE-04 – Start & Complete Consultation (Non-Preemptive)
- **Feature Name:** Consultation Lifecycle
- **Test Objective:** Verify only one patient can be `In service` at a time and completing advances the queue.
- **User Role:** Demo Administrator / Administrator / Doctor
- **Preconditions:** At least 2 waiting patients and 1 available doctor.
- **Sample Input Data:** N/A
- **Step-by-Step Instructions:**
  1. On **Agent Control Center**, click **Confirm start of next consultation**.
  2. Verify the button **Confirm start of next consultation** is now **disabled** while the first patient is `In service`.
  3. Click **Complete current consultation**.
- **Expected Result:** Step 1 moves top patient to `In service` (`Q05` activates next). Step 2 confirms button disabled. Step 3 marks patient `Completed` and recommends next waiting token (`Q07`).
- **Actual Result:** 
- **Status:** Not Tested
- **Related Source Code File:** `app.py`, `agent.py`, `rules.py`, `database.py`

---

## D. Doctors, Appointments, Referrals & Follow-Ups

### TC-DOC-01 – Add Doctor & Toggle Availability
- **Feature Name:** Doctors & Availability Management
- **Test Objective:** Verify Admin can add a fictional doctor (starts available) and toggle availability.
- **User Role:** Demo Administrator / Administrator
- **Preconditions:** On **Doctors & Availability**.
- **Sample Input Data:** Name `Dr Demo Cardio`, Specialty `Cardiology`.
- **Step-by-Step Instructions:**
  1. Enter name and specialty, click **Add doctor**.
  2. Select `Dr Demo Cardio · Cardiology`, click **Mark unavailable**.
  3. Click **Mark available**.
- **Expected Result:** New doctor starts `Available`, toggles to `Unavailable`, then back to `Available`. Decision trace records `availability_changed` events.
- **Actual Result:** 
- **Status:** Not Tested
- **Related Source Code File:** `app.py`, `agent.py`

### TC-APT-01 – Book New Appointment (Valid Slot)
- **Feature Name:** Clinic Appointment Booking
- **Test Objective:** Verify a valid future slot books cleanly with `A05`.
- **User Role:** Demo Administrator / Administrator / Doctor
- **Preconditions:** At least 1 patient and 1 available doctor.
- **Sample Input Data:** Tomorrow's date, `10:00`.
- **Step-by-Step Instructions:**
  1. Open **Appointments**, select **New appointment**.
  2. Pick patient, available doctor, tomorrow, `10:00`.
  3. Click **Confirm requested slot**.
- **Expected Result:** `"Appointment confirmed."` appears; row with status `Booked` appears in **Appointment records**.
- **Actual Result:** 
- **Status:** Not Tested
- **Related Source Code File:** `app.py`, `agent.py`, `appointment_agent.py`

### TC-APT-02 – Ask for Alternatives (No DB Change)
- **Feature Name:** Appointment Candidate Search
- **Test Objective:** Verify **Ask agent for alternatives** suggests up to 5 free slots without creating a booking.
- **User Role:** Demo Administrator / Administrator / Doctor
- **Preconditions:** Tomorrow `10:00` booked for Patient A with Doctor A (TC-APT-01).
- **Sample Input Data:** Patient B, Doctor A, tomorrow `10:00`.
- **Step-by-Step Instructions:**
  1. Select **New appointment**, pick Patient B, Doctor A, tomorrow `10:00`.
  2. Click **Ask agent for alternatives**.
- **Expected Result:** `"Review these candidate slots."` appears with up to 5 `A08` alternatives; no new row added to `appointments`.
- **Actual Result:** 
- **Status:** Not Tested
- **Related Source Code File:** `app.py`, `agent.py`, `appointment_agent.py`

### TC-APT-03 – Clinic Referral Authorization & Patient Request Approval
- **Feature Name:** End-to-End Referral Workflow
- **Test Objective:** Verify staff authorize a referral, patient selects a slot and submits a request, and staff approve it.
- **User Role:** Administrator/Doctor + Patient
- **Preconditions:** Registered patient `Test Patient Maya` (`P####`) and at least one available `General Medicine` doctor.
- **Sample Input Data:** Referral clinic `General Medicine`.
- **Step-by-Step Instructions:**
  1. Staff open **Appointments** → expand **Clinic referrals and follow-ups** → choose `Test Patient Maya` and `General Medicine` → click **Authorize clinic referral**.
  2. Sign in as `Test Patient Maya` → open **Clinic Appointments** → select the authorized referral → click **Check clinic slots** → choose a slot → click **Confirm clinic request**.
  3. Staff open **Appointments** → **Patient appointment requests** → select the pending request → click **Approve and book**.
- **Expected Result:** Request moves to `Approved`, referral status moves to `Used`, appointment appears as `Booked` for both staff and patient, patient receives notification.
- **Actual Result:** 
- **Status:** Not Tested
- **Related Source Code File:** `app.py`, `agent.py`, `patient_portal.py`, `patient_workspace.py`

### TC-APT-04 – Cancel & Complete Appointment
- **Feature Name:** Appointment Cancellation & Completion
- **Test Objective:** Verify cancelling releases the slot and marking completed finishes the booking.
- **User Role:** Demo Administrator / Administrator / Doctor
- **Preconditions:** At least one `Booked` appointment.
- **Sample Input Data:** N/A
- **Step-by-Step Instructions:**
  1. Open **Appointments** → **Review / reschedule** → select the `Booked` appointment.
  2. Click **Cancel selected appointment** (verify status becomes `Cancelled`).
  3. On a second `Booked` appointment, click **Mark appointment completed** (verify status becomes `Completed`).
- **Expected Result:** Cancelled slot becomes bookable again; completed booking displays `Completed`.
- **Actual Result:** 
- **Status:** Not Tested
- **Related Source Code File:** `app.py`, `agent.py`

---

## E. Patient Workspace

### TC-PAT-01 – Patient Isolation (Privacy Check)
- **Feature Name:** Patient Data Isolation
- **Test Objective:** Verify a patient sees only their own queue, appointments, notifications, and profile.
- **User Role:** Patient
- **Preconditions:** Two separate patients exist with different tokens/bookings.
- **Sample Input Data:** N/A
- **Step-by-Step Instructions:**
  1. Sign in as Patient A.
  2. Check **Overview**, **My Queue**, **Clinic Appointments**, **Notifications**, and **AI Assistant**.
- **Expected Result:** No other patient's name, ID, token, booking, or notification is visible anywhere.
- **Actual Result:** 
- **Status:** Not Tested
- **Related Source Code File:** `patient_portal.py`, `patient_workspace.py`

### TC-PAT-02 – Follow-Up Request Eligibility
- **Feature Name:** Clinic Follow-Up Request
- **Test Objective:** Verify follow-up is blocked before completed care and allowed afterward.
- **User Role:** Patient
- **Preconditions:** Freshly registered patient (no completed visit/appointment).
- **Sample Input Data:** Note: `"Need blood test review."`
- **Step-by-Step Instructions:**
  1. In **Clinic Appointments** → expand **Request clinic follow-up**, enter note, click **Request follow-up**.
  2. After staff complete an OPD visit or clinic appointment for this patient, repeat step 1.
- **Expected Result:** Step 1 warns `"Staff can review a follow-up after you have completed an OPD or clinic visit."`. Step 2 succeeds and displays `Pending` under authorizations.
- **Actual Result:** 
- **Status:** Not Tested
- **Related Source Code File:** `patient_portal.py`, `patient_workspace.py`

### TC-PAT-03 – Notifications & Mark All as Read
- **Feature Name:** Patient Notifications
- **Test Objective:** Verify unread count clears when marking all as read.
- **User Role:** Patient
- **Preconditions:** Patient has at least 1 unread notification (e.g., from referral or queue turn).
- **Sample Input Data:** N/A
- **Step-by-Step Instructions:**
  1. Check **Unread notifications** metric on **Overview**.
  2. Open **Notifications** and click **Mark all as read**.
  3. Return to **Overview**.
- **Expected Result:** All rows show `Read`; **Unread notifications** metric becomes `0`.
- **Actual Result:** 
- **Status:** Not Tested
- **Related Source Code File:** `patient_workspace.py`, `patient_portal.py`

### TC-PAT-04 – Profile Editing (Permanent ID Unchanged)
- **Feature Name:** My Profile
- **Test Objective:** Verify profile fields update while `P####` ID and username remain locked.
- **User Role:** Patient
- **Preconditions:** Signed in as `Test Patient Maya`.
- **Sample Input Data:** Contact number → `+94 71 999 8877`.
- **Step-by-Step Instructions:**
  1. Open **My Profile**, update contact number, click **Save profile**.
  2. Refresh or sign out and back in.
- **Expected Result:** `"Profile updated."` shown; new contact persists; `P####` ID and username unchanged.
- **Actual Result:** 
- **Status:** Not Tested
- **Related Source Code File:** `patient_workspace.py`, `patient_portal.py`, `patient_profile.py`

---

## F. AI Assistant, Inspector, Simulation & Evaluation Labs

### TC-AST-01 – Staff AI Assistant Read-Only Queries
- **Feature Name:** Staff AI Assistant
- **Test Objective:** Verify keyword-routed questions return accurate live answers without writing to DB.
- **User Role:** Demo Administrator / Administrator / Doctor / Nurse
- **Preconditions:** Existing queue, doctors, and at least 1 decision in `decisions`.
- **Sample Input Data:**
  1. `Who is next?`
  2. `What changed in the queue?`
  3. `Which doctors are available?`
  4. `Explain decision #1`
  5. `Check appointment conflicts` (with **Appointment context** checked)
- **Step-by-Step Instructions:**
  1. Open **AI Assistant**, ask each question above in order.
  2. Check **Rule Base & Decision Trace** afterward to confirm no new decision rows were added.
- **Expected Result:** Each question returns accurate data matching the live dashboard; zero new audit rows written.
- **Actual Result:** 
- **Status:** Not Tested
- **Related Source Code File:** `assistant.py`, `app.py`

### TC-AST-02 – Patient AI Assistant Scoped Answers
- **Feature Name:** Patient AI Assistant
- **Test Objective:** Verify patient assistant answers only from the signed-in patient's own data.
- **User Role:** Patient
- **Preconditions:** Signed in as a patient.
- **Sample Input Data:** Click **How long is my wait?**, **What is my next booking?**, **Find alternative clinic slots**.
- **Step-by-Step Instructions:**
  1. Open **AI Assistant** in Patient workspace.
  2. Click each quick prompt button.
- **Expected Result:** Replies reflect only the signed-in patient's token/wait/booking/clinic context.
- **Actual Result:** 
- **Status:** Not Tested
- **Related Source Code File:** `patient_portal.py`, `patient_workspace.py`

### TC-SIM-01 – Agent Simulation Lab Replay (Isolated)
- **Feature Name:** Agent Simulation Lab
- **Test Objective:** Verify step-by-step replay works and never changes live records.
- **User Role:** Demo Administrator / Administrator
- **Preconditions:** Note current row count of `decisions` on **Rule Base & Decision Trace**.
- **Sample Input Data:** Scenario `Emergency arrival changes queue` (4 steps).
- **Step-by-Step Instructions:**
  1. Open **Agent Simulation Lab**.
  2. Select `Emergency arrival changes queue`.
  3. Click **Next event** 4 times, inspecting **Before event**, **After event**, and **Inference trace**.
  4. Click **Previous event**, then **Restart simulation**.
  5. Check **Rule Base & Decision Trace** — verify decision count did not change.
- **Expected Result:** Progress bar updates `1/4` → `4/4`; live database untouched.
- **Actual Result:** 
- **Status:** Not Tested
- **Related Source Code File:** `simulation_lab.py`, `app.py`, `decision_inspector.py`

### TC-EVAL-01 – Evaluation Lab FCFS vs Agent & Appointment Experiment
- **Feature Name:** Evaluation Lab
- **Test Objective:** Verify metrics, CSV export, and 8-case appointment experiment pass.
- **User Role:** Demo Administrator / Administrator
- **Preconditions:** On **Evaluation Lab**.
- **Sample Input Data:** Consultation duration = `10` min.
- **Step-by-Step Instructions:**
  1. Confirm slider is at `10`. Verify metric cards and bar chart.
  2. Change slider to `15` and verify numbers recalculate.
  3. Click **Download simulation results** (`simulation_results.csv`).
  4. Click **Run repeatable appointment experiment**.
- **Expected Result:** At `10` min: FCFS Emergency = `34.0` min, Agent Emergency = `4.0` min, Overall = `26.75` min. Experiment shows **`8/8`** expected outcomes matched (`Pass = True` for every row).
- **Actual Result:** 
- **Status:** Not Tested
- **Related Source Code File:** `evaluation.py`, `app.py`

### TC-TRACE-01 – Rule Base & Decision Trace CSV Export
- **Feature Name:** Rule Base & Decision Trace
- **Test Objective:** Verify all 15 rules appear, Decision Inspector renders **Advanced Details**, and CSV downloads.
- **User Role:** Demo Administrator / Administrator / Doctor
- **Preconditions:** At least 1 decision recorded.
- **Sample Input Data:** N/A
- **Step-by-Step Instructions:**
  1. Open **Rule Base & Decision Trace**.
  2. Count rules in **Knowledge base** table (should be 15: `Q01`–`Q08`, `A01`–`A06`, `A08`).
  3. Select a decision in **Interactive decision inspector**, expand **Advanced Details**.
  4. Click **Export decision trace CSV**.
- **Expected Result:** All 15 rules shown accurately; salience & raw JSON visible; `agent_trace.csv` downloads cleanly.
- **Actual Result:** 
- **Status:** Not Tested
- **Related Source Code File:** `rules.py`, `decision_inspector.py`, `app.py`
