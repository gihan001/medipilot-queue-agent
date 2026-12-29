# MediPilot – Rule-Based AI Agent Test Cases

Every rule, condition, salience value, and conflict-resolution behavior below was **verified directly from [rules.py](../rules.py), [agent.py](../agent.py), and [appointment_agent.py](../appointment_agent.py)**. No rules have been invented.

---

## 1. Exact Rule Base Catalogue (`rules.py`)

> **Important note:** There are **15 rules** total. **`A07` does not exist** in the source code — numbering skips from `A06` to `A08`.

| ID | Stage (Group) | Salience | IF (Condition) | THEN (Action) |
|---|---|---:|---|---|
| **Q01** | `queue` | 100 | Staff priority is Emergency | Rank as emergency |
| **Q02** | `queue` | 100 | Staff priority is Urgent | Rank as urgent |
| **Q03** | `queue` | 100 | Staff priority is Routine | Rank as routine |
| **Q04** | `tie` | 90 | Multiple patients share a priority | Earlier arrival wins; then lower token ID |
| **Q05** | `service` | 120 | A consultation is already in progress | Keep current patient; do not interrupt |
| **Q06** | `service` | 110 | No doctor is available | Pause new service and flag staff |
| **Q07** | `service` | 100 | A patient is waiting | Select highest-ranked patient |
| **Q08** | `service` | 0 | No higher service rule matches | No patient to call |
| **A01** | `booking` | 150 | Invalid patient, doctor or slot | Reject invalid request |
| **A02** | `booking` | 140 | Doctor unavailable | Recommend available equivalent-specialty slots |
| **A03** | `booking` | 130 | Doctor slot already booked | Recommend free slots |
| **A04** | `booking` | 125 | Patient already booked at that time | Recommend conflict-free slots |
| **A05** | `booking` | 0 | All higher-priority constraints pass | Book requested slot |
| **A06** | `monitor` | 100 | Future booking has an unavailable doctor | Flag Needs review; suggest alternatives |
| **A08** | `recommend` | 100 | Equivalent specialty, available doctor, free future slot | Recommend earliest slot (prefer original doctor on ties) |

### How Conflict Resolution Works (`infer()` in `rules.py`)

```python
matched = sorted(
    (r for r in RULES if r.group == group and r.matches(facts)),
    key=lambda r: (-r.salience, r.id),
)
return (matched[0] if matched else None, [r.id for r in matched])
```

- All matching rules in the same `group` form the **conflict set**.
- The rule with the **highest salience** wins.
- Exact salience ties are broken by **ascending Rule ID** (e.g., `Q01` before `Q02`).
- Notice how `Q01`–`Q03` are mutually exclusive (a patient has one priority), so salience ties don't conflict there.
- In `agent.py`, **`Q04`** is evaluated in a separate group (`"tie"`) whenever `same_priority > 1` and logged as a combined label such as `Q03 + Q04`. Actual ordering uses `queue_key()`: `(priority_rank, arrival_time, visit_token or id)`.

---

## 2. Ten Core Intelligent Agent Test Scenarios

> **Recommended safe testing method:** Use **Demo Administrator** or **Agent Simulation Lab** so your live `hospital_agent.db` stays clean.

### TC-AI-01 – Emergency Patient Priority (`Q01` beats `Q02` and `Q03`)
- **Objective:** Verify an arriving Emergency patient jumps ahead of waiting Urgent and Routine patients.
- **Rules Expected:** **`Q01`** (rank 0) ahead of `Q02` (rank 1) and `Q03` (rank 2); **`Q07`** recommends the Emergency token next.
- **Why:** `queue_key()` maps `Q01 -> 0`, `Q02 -> 1`, `Q03 -> 2`, so `0 < 1 < 2` regardless of later arrival time.
- **Best Place to Test:** **Agent Simulation Lab** → `Emergency arrival changes queue` → Step 1 (`Emergency C arrives`).
- **Expected Result:** `Emergency C` moves to **position 1** ahead of `Urgent B` (pos 2) and `Routine A` (pos 3). `Q07` recommends `Emergency C`'s token.
- **Actual Result:** 
- **Status:** Not Tested

### TC-AI-02 – Urgent Patient Priority (`Q02` ahead of `Q03`, behind `Q01`)
- **Objective:** Verify Urgent ranks strictly between Emergency and Routine.
- **Rules Expected:** **`Q02`** (rank 1) between **`Q01`** (rank 0) and **`Q03`** (rank 2).
- **Best Place to Test:** **Demo Administrator** → **Patient & Queue**.
- **Steps:** Check in `Pat Routine` (`Routine`), then `Pat Urgent` (`Urgent`), then `Pat Emergency` (`Emergency`).
- **Expected Result:** Waiting queue order is **1. `Pat Emergency` (`Q01`)**, **2. `Pat Urgent` (`Q02`)**, **3. `Pat Routine` (`Q03`)**.
- **Actual Result:** 
- **Status:** Not Tested

### TC-AI-03 – Routine Patient Priority (`Q03`)
- **Objective:** Verify Routine patients receive rank 2 and are recommended (`Q07`) when no higher-priority patient is waiting.
- **Rules Expected:** **`Q03`** (`queue`, salience 100) + **`Q07`** (`service`, salience 100).
- **Steps:** Check in only `Pat Routine` (`Routine`) with an available doctor and no active consultation.
- **Expected Result:** Position 1, rule `Q03` logged for queue assignment, `Q07` recommends `Pat Routine`'s token.
- **Actual Result:** 
- **Status:** Not Tested

### TC-AI-04 – Same-Priority Tie-Breaking (`Q04`: Earlier Arrival, Then Lower Token)
- **Objective:** Verify multiple patients with the same priority are ordered by earlier arrival time, then lower token ID.
- **Rules Expected:** **`Q01 + Q04`** (or `Q02 + Q04` / `Q03 + Q04`).
- **Why:** `same_priority > 1` triggers `Q04` (salience 90, group `"tie"`). `queue_key()` breaks ties by `(arrival_time, visit_token)`.
- **Best Place to Test:** **Agent Simulation Lab** → `Emergency arrival changes queue` → Step 3 (`Another emergency arrives` while `Emergency C` is in service). Also test with two Routine walk-ins in Demo Administrator.
- **Expected Result:** First-arriving same-priority patient stays ahead of the second. Decision inspector shows `Q03 + Q04` (or `Q01 + Q04`) with `same_priority >= 2`.
- **Actual Result:** 
- **Status:** Not Tested

### TC-AI-05 – Doctor Availability Pauses Service (`Q06` beats `Q07`)
- **Objective:** Verify that when no doctor is available, service pauses even when patients are waiting.
- **Rules Expected:** **`Q06`** (salience 110) beats **`Q07`** (salience 100).
- **Why:** `Q06` and `Q07` both match when `doctor_available=False` and `waiting>0`. Because `110 > 100`, **`Q06` wins the conflict set**.
- **Best Place to Test:** **Agent Simulation Lab** → `No doctor available` → Steps 1–4.
- **Expected Result:**
  - Step 1 (Doctor unavailable): `Q06` fires, matched rules = `Q06, Q07`.
  - Step 2 (Try start consultation): Refused (`ok=False`).
  - Step 3 (Doctor available again): `Q07` fires.
  - Step 4 (Start consultation): Succeeds (`Q05` fires next).
- **Actual Result:** 
- **Status:** Not Tested

### TC-AI-06 – Queue Position Updates & Active Consultation Protection (`Q05` beats `Q06` and `Q07`)
- **Objective:** Verify an active consultation is **never interrupted** even if a new Emergency arrives.
- **Rules Expected:** **`Q05`** (salience 120) beats **`Q07`** (salience 100) and **`Q06`** (salience 110). Also **`Q01`** updates waiting queue positions.
- **Best Place to Test:** **Agent Simulation Lab** → `Emergency arrival changes queue` → Steps 2–4.
- **Expected Result:**
  - Step 2: `Emergency C` moves to `In service`; `Urgent B` shifts to pos 1, `Routine A` to pos 2; `Q05` fires.
  - Step 3: `Emergency D` arrives → jumps to **pos 1** ahead of `Urgent B` (now pos 2) and `Routine A` (now pos 3). **Does NOT preempt `Emergency C`** (`Q05` remains active, matched rules include `Q05, Q07`).
  - Step 4: `Emergency C` completes → `Q07` selects `Emergency D`.
- **Actual Result:** 
- **Status:** Not Tested

### TC-AI-07 – Appointment Conflicts (`A01`, `A02`, `A03`, `A04` vs `A05`)
- **Objective:** Verify each booking constraint rule blocks invalid/conflicting bookings and triggers alternatives.
- **Rules Expected:**
  - Invalid patient, doctor, past time, outside `09:00–16:45`, or non-15-min slot → **`A01`** (salience 150)
  - Doctor unavailable → **`A02`** (salience 140)
  - Doctor already booked at same slot → **`A03`** (salience 130)
  - Patient already booked at same slot with a different doctor → **`A04`** (salience 125)
  - All checks pass → **`A05`** (salience 0)
- **Best Place to Test:**
  - **Agent Simulation Lab** → `Double-booking conflict` (tests `A03` → `A05`).
  - **Evaluation Lab** → **Run repeatable appointment experiment** (tests `A05`, `A03`, `A04`, `A06`, `A08`).
  - **Demo Administrator** → **Appointments** (manually test `A02` by booking an unavailable doctor).
- **Expected Result:** Conflicts are rejected with a clear rule action and `A08` alternatives (when eligible). Valid requests fire `A05` and save `Booked`.
- **Actual Result:** 
- **Status:** Not Tested

### TC-AI-08 – Alternative Appointment Recommendations (`A06` + `A08`)
- **Objective:** Verify doctor unavailability flags future bookings for review (`A06`) and ranks same-specialty free future slots (`A08`), preferring the original doctor on time ties.
- **Rules Expected:** **`A06`** (`monitor`, salience 100) + **`A08`** (`recommend`, salience 100).
- **Best Place to Test:** **Agent Simulation Lab** → `Doctor becomes unavailable` → Steps 1–3.
- **Expected Result:**
  - Step 1: Dr Demo A marked unavailable → existing booking flips from `Booked` to **`Needs review`** (`A06`); `A08` proposes `Dr Demo B` at `2030-01-01 09:00` (same specialty `General`).
  - Step 2: Staff requests alternatives (`recommend`) → returns `Dr Demo B` at `09:00` (plus subsequent 15-min slots up to 5 total).
  - Step 3: Staff confirms replacement → booking returns to **`Booked`** with `Dr Demo B` (`A05`).
- **Actual Result:** 
- **Status:** Not Tested

### TC-AI-09 – Rule Priority / Salience Conflict Resolution (Booking Stack)
- **Objective:** Verify higher-salience booking rules beat lower-salience ones when multiple problems occur simultaneously.
- **Rules Expected:** **`A01` (150) > `A02` (140) > `A03` (130) > `A04` (125) > `A05` (0)**.
- **Test Setup (in Demo Administrator → AI Assistant or Appointments):**
  1. Book Patient A with Doctor A at tomorrow `10:00`.
  2. Mark Doctor A **Unavailable**.
  3. Ask **AI Assistant** (with Appointment context enabled for Patient A, Doctor A, tomorrow `10:00`): `"Check appointment conflicts"`.
- **Why:** Here Doctor A is **both** unavailable (`A02`, 140) **and** already booked (`A03`, 130), and Patient A is already booked (`A04`, 125), plus `A05` (0) always matches.
- **Expected Result:** Matched rules include `A02, A03, A04, A05`, and **selected rule is `A02`** (highest salience: `140`).
- **Actual Result:** 
- **Status:** Not Tested

### TC-AI-10 – Empty Queue Fallback (`Q08`) & No-Alternative Case
- **Objective:** Verify `Q08` fires when a doctor is available, no consultation is active, and zero patients are waiting; and verify `recommend` returns empty cleanly when no same-specialty doctor is available.
- **Rules Expected:** **`Q08`** (salience 0) on empty queue.
- **Steps:**
  1. Complete all waiting/active consultations while at least one doctor is `Available` (check **Agent Control Center**).
  2. In **Doctors & Availability**, mark the only doctor of a unique specialty `Unavailable` and check alternatives for their future booking.
- **Expected Result:**
  1. Control Center displays **`Q08` · No patient to call** (matched rules: `Q08`).
  2. Warning says no equivalent-specialty slot found; no silent rebooking occurs.
- **Actual Result:** 
- **Status:** Not Tested

---

## 3. Automated Proof Command (Optional Cross-Check)

The project includes 41 automated unit tests that verify these exact rules against temporary SQLite databases (does not modify live data):

```powershell
& ".\.venv\Scripts\python.exe" -B -m unittest test_agent test_simulation_lab -v
```
