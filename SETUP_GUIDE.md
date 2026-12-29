# MediPilot – Local Setup Guide (Windows PowerShell)

**MediPilot** is a **Rule-Based Intelligent Agent for Hospital Queue and Appointment Management** built with Python, Streamlit, SQLite, Pandas, HTML, CSS, and JavaScript.

Use **fictional data only** when running or testing this educational prototype.

---

## 1. Required Software

- **Windows 10 / 11** with **Windows PowerShell**
- **Python 3.14 (64-bit)** (recommended; matches the project's verified environment)
  - On this computer, **two** Python versions are installed:
    - **Python 3.14.7** (used for `.venv`): `C:\Users\gihan\AppData\Local\Python\pythoncore-3.14-64\python.exe`
    - **Python 3.15.2** (default `py` launcher): `C:\Python315\python.exe`
- **Editor:** VS Code or Google Antigravity
- **Optional (only for browser smoke tests):** Node.js 22+ and Microsoft Edge
  - Installed on this computer: Node.js `v26.13.1`
- **Internet connection** (required once to download packages from PyPI)

SQLite is built into Python (`.venv` uses **SQLite 3.50.4**), so no separate database server installation is required.

---

## 2. Project Entry Point & Key Files

| File / Folder | Purpose |
|---|---|
| `app.py` | **Main Streamlit entry point** |
| `requirements.txt` | Python dependencies (`streamlit>=1.40,<2`, `pandas>=2.0,<4`) |
| `.streamlit/config.toml` | Theme, loopback server (`127.0.0.1`), and telemetry settings |
| `start.bat` | Windows shortcut launcher (creates `.venv` if missing, installs deps, runs `app.py`) |
| `hospital_agent.db` | SQLite database for patients, doctors, queue state, appointments, and rule decision trace |
| `medipilot_staff.db` | SQLite database for administrator and clinical staff accounts |
| `backups/` | Existing pre-migration database backup snapshots |
| `staff_auth.py` | Authentication, session handling, and CLI commands for admin setup/reset |
| `database.py` | SQLite schema, migrations, and helper functions |
| `agent.py`, `rules.py`, `appointment_agent.py` | Core rule-based intelligent agent logic |

---

## 3. Environment Creation Commands (Windows PowerShell)

Open PowerShell in the project folder:

```powershell
cd "D:\6th sem\AI project\HospitalQueueAgent_Pro"
```

### Important: Do Not Reuse a Copied `.venv`

A `.venv` folder copied from another computer contains hardcoded paths to that computer's Python executable and will fail to run. If `.venv` was copied from another PC, remove it and create a fresh one on this machine:

```powershell
Remove-Item -LiteralPath ".venv" -Recurse -Force
& "C:\Users\gihan\AppData\Local\Python\pythoncore-3.14-64\python.exe" -m venv .venv
```

> On another computer where Python 3.14 is registered with the `py` launcher, you can run `py -3.14 -m venv .venv` (or `py -m venv .venv`).

Verify the virtual environment Python version:

```powershell
& ".\.venv\Scripts\python.exe" --version
```

Expected output:

```text
Python 3.14.7
```

*(Calling `.\.venv\Scripts\python.exe` directly avoids PowerShell script activation errors.)*

---

## 4. Dependency Installation & Verification

Install all required packages from `requirements.txt` into `.venv`:

```powershell
& ".\.venv\Scripts\python.exe" -m pip install -r requirements.txt
```

*(Optional)* Upgrade `pip`:

```powershell
& ".\.venv\Scripts\python.exe" -m pip install --upgrade pip
```

Verify that **Streamlit** and **Pandas** are installed correctly:

```powershell
& ".\.venv\Scripts\python.exe" -c "import streamlit, pandas, sqlite3; print('Streamlit:', streamlit.__version__); print('Pandas:', pandas.__version__); print('SQLite:', sqlite3.sqlite_version)"
```

Verified versions in this environment:

- **Python:** `3.14.7`
- **Streamlit:** `1.69.0`
- **Pandas:** `3.1.2`
- **SQLite:** `3.50.4`

---

## 5. Database Setup Instructions

MediPilot uses **two local SQLite database files** in the project root:

1. **`hospital_agent.db`** – Stores `patients`, `patient_accounts`, `doctors`, `appointments`, `appointment_requests`, `clinic_authorizations`, `opd_visit_history`, `patient_notifications`, `identity_sequences`, and `decisions`.
2. **`medipilot_staff.db`** – Stores `staff` (Administrator `A0001`), `clinical_staff` (Doctors and Nurses), and `identity_sequences`.

### Existing Databases Status

Both existing database files are **already initialized**, **up to date**, and passed SQLite integrity and foreign-key checks:

- `hospital_agent.db` (110,592 bytes) – `integrity_check: ok`, `foreign_key_check: []`, no missing columns.
  - Existing records: 3 patients, 3 patient accounts, 2 doctors, 4 decisions.
- `medipilot_staff.db` (32,768 bytes) – `integrity_check: ok`, `foreign_key_check: []`, all expected columns present.
  - Existing records: 1 administrator account, 3 clinical staff records.

> **Do not delete or overwrite** `hospital_agent.db`, `medipilot_staff.db`, or the `backups/` folder if you want to preserve existing patient, staff, and decision history data.

### First-Time Setup on a Brand-New Copy (No Existing Databases)

If you ever run MediPilot in a clean folder without `.db` files:

- `hospital_agent.db` is created and initialized automatically on first launch by `database.initialize()`.
- The initial Administrator account (`A0001`) is created on first app launch with username `Admin` and password `admin`. Change this shared starter password immediately with the reset command below. Existing administrator credentials are not overwritten.
- To provision a different initial Administrator before launching the app, run this once from PowerShell:

  ```powershell
  & ".\.venv\Scripts\python.exe" staff_auth.py setup-admin
  ```

### Resetting a Forgotten Administrator Password

```powershell
& ".\.venv\Scripts\python.exe" staff_auth.py reset-admin-password
```

This updates only the administrator password and signs out active administrator sessions without deleting any patient or staff records.
Passwords must be 4–256 characters.

### Checking Database Integrity (Read-Only)

```powershell
@'
import sqlite3, os
for name in ("hospital_agent.db", "medipilot_staff.db"):
    p = os.path.abspath(name).replace("\\", "/")
    con = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
    print(name, "integrity:", con.execute("PRAGMA integrity_check").fetchone()[0],
          "fk:", con.execute("PRAGMA foreign_key_check").fetchall())
    con.close()
'@ | & ".\.venv\Scripts\python.exe" -B -
```

---

## 6. Running the Application Locally

From the project folder in PowerShell:

```powershell
& ".\.venv\Scripts\python.exe" -m streamlit run app.py
```

By default, `.streamlit/config.toml` binds the server to `127.0.0.1` (loopback only). Open the printed URL in your browser:

```text
http://127.0.0.1:8501
```

Stop the server at any time with **`Ctrl + C`** in the PowerShell window.

### Running via `start.bat`

You can also double-click `start.bat` or run `.\start.bat` in PowerShell.

> **Note:** On this machine, because `py` defaults to Python 3.15.2 while `.venv` is already built with Python 3.14.7, `start.bat` will safely reuse the existing `.venv` and launch `app.py`. If `.venv` is ever deleted, recreate it with Python 3.14.7 before running `start.bat`.

### Running in VS Code / Google Antigravity

1. Open the folder `D:\6th sem\AI project\HospitalQueueAgent_Pro`.
2. Select the Python interpreter: **`.\.venv\Scripts\python.exe`** (Python 3.14.7).
3. Open the integrated PowerShell terminal and run:

   ```powershell
   & ".\.venv\Scripts\python.exe" -m streamlit run app.py
   ```

---

## 7. Running Tests (Safe — Uses Temporary Databases)

Run the automated Python test suite (does **not** modify `hospital_agent.db` or `medipilot_staff.db`):

```powershell
& ".\.venv\Scripts\python.exe" -B -m unittest -v
```

Verified result: **41 tests passed (`OK`)**.

Optional end-to-end browser smoke test (requires Node.js 22+ and Microsoft Edge; uses temporary databases):

```powershell
node browser_smoke.cjs
```

---

## 8. Common Errors and Solutions

| Error / Problem | Cause | Solution |
|---|---|---|
| `did not find executable at 'C:\Users\Vivo A1605\...'` | `.venv` was copied from another computer | Delete `.venv` and create a fresh one using local Python 3.14.7 (see Section 3). |
| `running scripts is disabled on this system` | PowerShell execution policy blocks `Activate.ps1` | Call `& ".\.venv\Scripts\python.exe" ...` directly instead of activating `.venv`. |
| `No module named streamlit` or `No module named pandas` | Running global Python instead of `.venv`, or dependencies not installed | Use `& ".\.venv\Scripts\python.exe" -m streamlit run app.py` and run `pip install -r requirements.txt` inside `.venv`. |
| `Failed to resolve 'pypi.org'` | No internet access or blocked network during install | Connect to the internet (or exit an offline sandbox) and re-run `pip install -r requirements.txt`. |
| `Port 8501 is already in use` | Another Streamlit instance is still running | Stop the old terminal (`Ctrl + C`), or start on another port: `& ".\.venv\Scripts\python.exe" -m streamlit run app.py --server.port 8502`. |
| `sqlite3.OperationalError: database is locked` | Two app instances or a DB viewer holds a write lock | Close other Streamlit servers and SQLite viewer tools, then refresh or restart. |
| `py -m venv .venv` selects Python 3.15 instead of 3.14 | Both Python 3.14 and 3.15 are installed on this PC | Explicitly invoke `& "C:\Users\gihan\AppData\Local\Python\pythoncore-3.14-64\python.exe" -m venv .venv`. |
| Forgotten administrator password | Local admin credential lost | Run `& ".\.venv\Scripts\python.exe" staff_auth.py reset-admin-password` in PowerShell. |
| `missing ScriptRunContext` warning during unit tests | Expected when Streamlit `AppTest` runs in headless test mode | Safe to ignore when all tests report `OK`. |
| PowerShell error with `&&` | Windows PowerShell 5.1 does not support `&&` | Run commands on separate lines or separate them with `;`. |

---

## 9. Important Notes

- MediPilot is an **educational prototype** implementing a **rule-based intelligent agent** with deterministic rules (`Q01–Q08`, `A01–A08`).
- Do **not** store real patient data or real hospital credentials in the local databases.
- `.streamlit/config.toml` keeps the server bound to `127.0.0.1` (local computer only).
- Demo Administrator mode allows temporary exploration; by default, pending Doctor/Nurse approvals performed in demo mode persist unless `MEDIPILOT_DEMO_APPROVALS=0` is set before launching Streamlit.
