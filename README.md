# MediPilot

MediPilot is a local Streamlit educational prototype for a hospital queue and appointment management agent. Use fictional data only. The existing hospital records and decision history live in `hospital_agent.db`. Staff credentials are stored separately in `medipilot_staff.db`.

## Doctor availability

Approved doctors start unavailable. In Agent Control Center or Doctors & Availability, use My Availability to mark yourself available or unavailable. The status persists after sign-out. Going unavailable flags affected future bookings for review. Administrators can still manage the full roster.

## Demo Administrator

Select Medical Staff, then Administrator, then Sign in as Demo Administrator. Anyone with access to the login screen can view a snapshot of the current hospital and staff records without entering a password. Use fictional data only. On the local loopback server, anyone who can open the demo can permanently approve pending Doctor and Nurse accounts without an administrator password. Keep this educational app private. Set MEDIPILOT_DEMO_APPROVALS=0 before starting the app to disable this permission. Other demo changes are discarded at sign-out.

## Run in VS Code on Windows

From the project folder, run these commands in PowerShell. If the virtual environment already exists, start with the last command.

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py
```

Open the printed Local URL, typically `http://localhost:8501`. Choose **Patient** or **Medical Staff** at sign-in. Under Medical Staff, choose **Doctor**, **Nurse**, or **Administrator**.

- **Patient.** Choose **Create an account** and enter a synthetic full name, date of birth and contact number, plus a unique username and a password of 4–256 characters. Gender is optional. Signup creates a linked patient record and a permanent ID such as `P0001`. At the hospital, staff confirm check-in and priority before the agent issues a separate `T` queue token.
- **Doctor and Nurse.** Choose your role and select **Create an account**. Submit your fictional name, username, specialization or department, and passphrase. Registration automatically issues a permanent ID such as `D0001` for a Doctor or `N0001` for a Nurse. Wait for administrator approval, then sign in using the role you registered.
- **Administrator.** On a new installation, the app creates a starter account on first launch: username `Admin`, password `admin`. Change this shared starter password immediately using the local reset command below. Existing administrator credentials are never replaced. Alternatively, before the first app launch, an authorized local operator can provision a different initial account with `.\.venv\Scripts\python.exe staff_auth.py setup-admin`. Passwords for all account types must be 4–256 characters. The web interface provides no administrator signup. Open **Staff approvals** to approve or reject staff applications. Rejected applications stay on record and cannot sign in.

For a forgotten administrator password, run `.\.venv\Scripts\python.exe staff_auth.py reset-admin-password` in the local project terminal. Enter the existing administrator username and confirm the new password at the hidden prompts. A reset signs out existing administrator sessions and preserves registrations and other records.


Doctors can manage consultations and appointments. Nurses can register patients and update queue priorities. Both can review agent recommendations and doctor availability. Administrators oversee staff workflows, manage doctor availability, and retain access to simulations and evaluation. The Administrator ID is `A0001`. Sign in with your username or assigned ID and password.

The default server binds to loopback. Accounts use scrypt with per-account random salts and a 30-second pause after five failed attempts. A session expires on the next interaction after 30 minutes of inactivity or after eight hours total. Signing out clears the session and its conversation.

## Patient workspace

**Overview** shows the patient's name, permanent ID, visit status and unread updates. General OPD is walk-in. Patients do not choose a visit date or doctor online. Authorized staff check patients in, record clinical priority and issue a new token for each visit. Returning patients keep the same permanent ID, and completed visits are retained.

In **Clinic Appointments**, the patient can request an appointment from a medical staff referral or an authorized follow-up. Follow-up requests become available after completed OPD or clinic care. The agent offers eligible slots for the authorized specialty. Patients confirm a preferred slot, and medical staff recheck scheduling rules before final approval. When a doctor becomes unavailable, the agent offers same-clinic alternatives and leaves the current appointment on record until an authorized change is confirmed.

**My Queue** displays the current token, position, recorded doctor and room, and the estimated wait when the queue supports an estimate. Staff assign rooms and doctors in the OPD workflow. The estimate uses the current queue and a 10-minute per-consultation assumption. **AI Assistant** answers from personal queue and clinic records. **Notifications** records clinic and consultation updates. **My Profile** keeps editable personal details separate from the permanent ID.

## Using the agent

| Workspace | What to demonstrate |
|---|---|
| Agent Control Center | Compare the current service recommendation and its matched rules with recorded actions and queue movements. Select an audit entry to inspect facts and results. Use **Run monitoring check** to trigger an explicit event. |
| AI Assistant | Try “Who is next?”, “What changed in the queue?”, “Which doctors are available?”, or “Explain decision #12” using a real decision ID. To ask “Check appointment conflicts” or “Find alternatives”, enable **Appointment context** and select a patient, doctor and slot. |
| Patient & Queue | Check in a registered patient or walk-in, assign staff-confirmed priority, and see the queue change. |
| Doctors & Availability | Add fictional doctors or change availability. Future bookings for an unavailable doctor enter staff review. |
| Appointments | Review the original booking, ask for alternatives and explicitly confirm a slot. Confirmation checks current availability and conflicts again. |
| Agent Simulation Lab | Replay four deterministic scenarios with before and after state, feedback, and the actual trace. |
| Evaluation Lab | Compare FCFS and rule-based wait times with identical arrivals and run the eight-case appointment experiment. |

The assistant uses deterministic question routing over current SQLite data and the same production rules used by the staff workflows. Appointment previews run the booking checks and candidate search without changing records or adding audit entries. Staff confirm medical priorities, consultation starts, and appointment changes.

## Viva explanation

MediPilot is an event-driven, rule-based agent with internal working memory. SQLite holds the agent's environment state and records its decision trace. Staff events such as a patient arrival, doctor availability change or booking request enter `HospitalAgent.dispatch()`. The dispatcher derives the facts needed for each rule group and calls `infer()`. The inference engine finds matching rules and selects the highest salience, using the rule ID to resolve exact ties. The dispatcher applies permitted changes and monitors the updated state within a transaction.

- **Queue rules Q01–Q04.** Staff assign urgency. The agent ranks Emergency, Urgent and Routine, then uses arrival time and token ID for ties.
- **Service rules Q05–Q08.** An active consultation takes precedence. With no available doctor, service pauses. Otherwise, the highest-ranked waiting token can be recommended for staff confirmation.
- **Booking rules A01–A05.** The engine checks slot validity, doctor availability, doctor conflicts and patient conflicts. A request can be booked when the constraints pass.
- **Adaptation rules A06 and A08.** Monitoring flags future bookings for an unavailable doctor. Candidate search uses available doctors with the same specialty and free future slots, ranked by time with the original doctor preferred on ties.

**PEAS.** Performance covers correct ordering, conflict detection, response to unavailability and waiting times per priority. The environment is a fictional hospital with one consultation desk and a separate appointment workflow. Sensors are staff events and stored state. Actuators issue tokens, update queue positions, record confirmed changes, flag appointments and recommend alternatives.

### Five-minute demonstration

1. Replay **Emergency arrival changes queue** in the Simulation Lab. Show how an emergency moves ahead in the waiting queue and how Q05 protects an active consultation.
2. Replay **Doctor becomes unavailable**. Identify A06, compare the before and after booking status, and show where staff confirms the A08 alternative.
3. In the Control Center, compare the current recommendation with a saved audit decision. Ask the assistant about the next token or explain a decision by ID.
4. Open the Evaluation Lab and compare Emergency and Routine results. At a 10-minute consultation duration, mean Emergency wait changes from 34 to 4 minutes, Routine from 22.5 to 37.5 minutes, and overall stays at 26.75 minutes. This is a fixed simulation of how strict priority redistributes waits. Sustained urgent arrivals can delay routine patients.

## Implementation and tests

| File | Role |
|---|---|
| `app.py`, `ui.py` | Streamlit pages, shared styles and presentation |
| `staff_auth.py` | Local staff setup, patient sign-up, role verification, throttling, sessions and logout |
| `patient_portal.py` | Patient ownership, scheduling, queue estimates, assistant and notifications |
| `patient_workspace.py` | Responsive patient screens and explicit appointment confirmation |
| `assistant.py` | Read-only question routing, real rule previews and audit explanations |
| `agent.py`, `rules.py` | Event processing, salience, monitoring and decision trace |
| `appointment_agent.py`, `database.py` | Booking facts, candidate search and SQLite storage |
| `simulation_lab.py`, `evaluation.py` | Isolated replay, appointment experiment and FCFS comparison |

```powershell
.\.venv\Scripts\python.exe -m unittest -v
```

The tests use temporary SQLite databases. Authorization coverage includes credential isolation, account-to-patient ownership, patient UI gating, staff approval and revalidation, and queue estimates. Demo assumptions include fixed 15-minute slots from 09:00 to 17:00, up to seven calendar days per alternative search, matching specialty text and a single non-preemptive consultation desk. Monitoring runs after staff events and on demand.

On Windows, run the browser smoke test for all roles with Node.js 22+ and Microsoft Edge. It starts a loopback Streamlit server and an isolated browser profile with temporary databases.

```powershell
node browser_smoke.cjs
```
