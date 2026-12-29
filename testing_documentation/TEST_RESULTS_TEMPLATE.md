# MediPilot – Test Results Template

Fill in this sheet as you test each feature and rule manually. Do **not** mark any test `Pass` until you observe the actual expected result yourself.

---

## Test Session Details

- **Tester Name:** 
- **Test Date:** 
- **OS / Python / Streamlit / Pandas:** Windows / Python `3.14.7` / Streamlit `1.69.0` / Pandas `3.1.2`
- **Database Mode Tested:** ☐ Demo Administrator ☐ Live Copy ☐ Real Local DBs (with backup)
- **Backup Location (if used):** 
- **Notes:** 

---

## Summary Counts

| Category | Total | Pass | Fail | Blocked / Not Tested |
|---|---:|---:|---:|---:|
| A. Authentication & Registration | 8 | | | |
| B. Role-Based Access Control | 3 | | | |
| C. OPD Queue Management | 4 | | | |
| D. Doctors & Appointments | 5 | | | |
| E. Patient Workspace | 4 | | | |
| F. Assistant, Labs & Trace | 5 | | | |
| AI Agent Rules (`TC-AI-01` to `10`) | 10 | | | |
| Database Verification Checks | 7 | | | |
| **Grand Total** | **46** | | | |

---

## Feature Test Execution Log

| Test ID | Feature | Role | Actual Result | Status | Evidence / Screenshot |
|---|---|---|---|---|---|
| TC-AUTH-01 | Patient Registration (Valid) | Patient | | Not Tested | |
| TC-AUTH-02 | Patient Registration Validation | Patient | | Not Tested | |
| TC-AUTH-03 | Patient Sign-In (Username & ID) | Patient | | Not Tested | |
| TC-AUTH-04 | Doctor Registration Pending | Doctor | | Not Tested | |
| TC-AUTH-05 | Nurse Registration & Rejection | Nurse / Admin | | Not Tested | |
| TC-AUTH-06 | Login Throttling (5 tries / 30s) | Patient | | Not Tested | |
| TC-AUTH-07 | Demo Admin Isolation | Demo Admin | | Not Tested | |
| TC-AUTH-08 | Admin UI Signup Blocked | Visitor | | Not Tested | |
| TC-RBAC-01 | Nurse Workspace Restrictions | Nurse | | Not Tested | |
| TC-RBAC-02 | Doctor Workspace Restrictions | Doctor | | Not Tested | |
| TC-RBAC-03 | Doctor Self-Availability Persist | Admin / Doctor | | Not Tested | |
| TC-QUEUE-01 | Walk-In Check-In & Checkbox | Admin / Nurse | | Not Tested | |
| TC-QUEUE-02 | Registered & Repeat Check-In | Admin | | Not Tested | |
| TC-QUEUE-03 | Priority Change & Room Assign | Admin / Nurse | | Not Tested | |
| TC-QUEUE-04 | Start & Complete Consultation | Admin / Doctor | | Not Tested | |
| TC-DOC-01 | Add Doctor & Toggle Availability | Admin | | Not Tested | |
| TC-APT-01 | Book New Appointment | Admin / Doctor | | Not Tested | |
| TC-APT-02 | Ask for Alternatives (No Write) | Admin / Doctor | | Not Tested | |
| TC-APT-03 | Referral → Request → Approve | Staff + Patient | | Not Tested | |
| TC-APT-04 | Cancel & Complete Appointment | Admin / Doctor | | Not Tested | |
| TC-PAT-01 | Patient Data Isolation | Patient | | Not Tested | |
| TC-PAT-02 | Follow-Up Request Eligibility | Patient | | Not Tested | |
| TC-PAT-03 | Notifications & Mark Read | Patient | | Not Tested | |
| TC-PAT-04 | Profile Edit (ID Locked) | Patient | | Not Tested | |
| TC-AST-01 | Staff AI Assistant Read-Only | Staff | | Not Tested | |
| TC-AST-02 | Patient AI Assistant Scoped | Patient | | Not Tested | |
| TC-SIM-01 | Simulation Lab Replay | Admin | | Not Tested | |
| TC-EVAL-01 | Evaluation Lab & 8/8 Experiment | Admin | | Not Tested | |
| TC-TRACE-01 | Rule Base & CSV Export | Admin / Doctor | | Not Tested | |

---

## AI Agent Rule Verification Matrix

| Test ID | Scenario | Expected Rule(s) | Observed Rule(s) | Status | Notes |
|---|---|---|---|---|---|
| TC-AI-01 | Emergency priority | `Q01`, `Q07` | | Not Tested | |
| TC-AI-02 | Urgent priority | `Q02` between `Q01` & `Q03` | | Not Tested | |
| TC-AI-03 | Routine priority | `Q03`, `Q07` | | Not Tested | |
| TC-AI-04 | Same-priority tie-break | `Q01/Q02/Q03 + Q04` | | Not Tested | |
| TC-AI-05 | No doctor available | `Q06` beats `Q07` | | Not Tested | |
| TC-AI-06 | Active consultation non-preemption | `Q05` beats `Q07`/`Q06` | | Not Tested | |
| TC-AI-07 | Booking conflicts | `A01`, `A02`, `A03`, `A04` vs `A05` | | Not Tested | |
| TC-AI-08 | Unavailability + alternatives | `A06`, `A08` | | Not Tested | |
| TC-AI-09 | Salience conflict resolution | `A02` (140) beats `A03` (130), `A04` (125), `A05` (0) | | Not Tested | |
| TC-AI-10 | Empty queue fallback | `Q08` | | Not Tested | |

---

## Database Verification Log

| Check | Query Section | Expected | Actual | Status |
|---|---|---|---|---|
| Integrity & foreign keys | Section 3.1 | `ok`, `[]` (both DBs) | | Not Tested |
| Patient registration rows | Section 3.2 | Correct `P####` & `checked_in` | | Not Tested |
| Active queue & history | Section 3.3 | Max 1 `In service`, valid order | | Not Tested |
| Doctor availability | Section 3.4 | Matches UI & `D####` | | Not Tested |
| Appointments / requests / auths | Section 3.5 | No duplicate booked slots | | Not Tested |
| Staff approval states | Section 3.6 | `approved`/`rejected` valid | | Not Tested |
| Decisions & notifications | Section 3.7 | Audit updated only on writes | | Not Tested |

---

## Defect / Bug Log

| Bug ID | Test ID | Severity (Low/Med/High) | Steps to Reproduce | Expected | Actual | Status |
|---|---|---|---|---|---|---|
| BUG-001 | | | | | | Open |
| BUG-002 | | | | | | Open |

---

## Sign-Off

- **Automated Unit Tests (`unittest -v`):** _____ / 41 passed
- **Manual Testing Complete:** ☐ Yes ☐ No
- **Live Databases Preserved:** ☐ Verified by SHA-256 hash ☐ N/A
- **Reviewer Signature / Notes:** 
