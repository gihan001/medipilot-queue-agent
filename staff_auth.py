"""Local staff provisioning, role-specific credentials and Streamlit sessions."""
import argparse
import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import warnings
from tempfile import TemporaryDirectory
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import date
from getpass import GetPassWarning, getpass
from pathlib import Path
from time import time

import streamlit as st

from agent import HospitalAgent
from database import DB_PATH, initialize, transaction
from identity import SEQUENCE_SCHEMA, is_assigned_id, next_identity
from patient_profile import PATIENT_GENDERS, validate_profile
from ui import apply_auth_style

AUTH_PATH = Path(__file__).with_name("medipilot_staff.db")
IDLE_SECONDS = 30 * 60
MAX_SESSION_SECONDS = 8 * 60 * 60
CLINICAL_ROLES = ("doctor", "nurse")


@dataclass(frozen=True)
class Account:
    role: str
    id: int
    username: str
    credential_version: int = 0
    assigned_id: str = ""


class DemoHospital(str):
    """A temporary hospital with its own adjacent staff database."""


def connect(hospital=None):
    path = (Path(hospital).with_name("staff.db") if isinstance(hospital, DemoHospital)
            else os.environ.get("MEDIPILOT_AUTH_PATH", AUTH_PATH))
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("""CREATE TABLE IF NOT EXISTS staff (
        id INTEGER PRIMARY KEY CHECK (id = 1), username TEXT NOT NULL,
        role TEXT NOT NULL DEFAULT 'administrator' CHECK(role='administrator'),
        salt BLOB NOT NULL, digest BLOB NOT NULL,
        failures INTEGER NOT NULL DEFAULT 0, locked_until REAL NOT NULL DEFAULT 0
    )""")
    ensure_column(db, "staff", "role",
                  "TEXT NOT NULL DEFAULT 'administrator' CHECK(role='administrator')")
    ensure_column(db, "staff", "credential_version", "INTEGER NOT NULL DEFAULT 0")
    ensure_column(db, "staff", "assigned_id", "TEXT NOT NULL DEFAULT 'A0001' CHECK(assigned_id='A0001')")
    db.execute("""CREATE TABLE IF NOT EXISTS clinical_staff (
        id INTEGER PRIMARY KEY,
        role TEXT NOT NULL CHECK(role IN ('doctor','nurse')),
        full_name TEXT NOT NULL, staff_id TEXT NOT NULL UNIQUE COLLATE NOCASE,
        department TEXT NOT NULL, username TEXT NOT NULL UNIQUE COLLATE NOCASE,
        salt BLOB NOT NULL, digest BLOB NOT NULL, approved INTEGER NOT NULL DEFAULT 0 CHECK(approved IN (0,1)),
        failures INTEGER NOT NULL DEFAULT 0, locked_until REAL NOT NULL DEFAULT 0,
        rejected INTEGER NOT NULL DEFAULT 0 CHECK(rejected IN (0,1) AND (rejected=0 OR approved=0))
    )""")
    ensure_column(db, "clinical_staff", "rejected",
                  "INTEGER NOT NULL DEFAULT 0 CHECK(rejected IN (0,1) AND (rejected=0 OR approved=0))")
    db.execute(SEQUENCE_SCHEMA)
    ensure_column(db, "clinical_staff", "assigned_id", "TEXT")
    if db.execute("SELECT 1 FROM clinical_staff WHERE assigned_id IS NULL").fetchone():
        with db:
            db.execute("BEGIN IMMEDIATE")
            for record in list(db.execute("SELECT id, role FROM clinical_staff WHERE assigned_id IS NULL ORDER BY id")):
                db.execute("UPDATE clinical_staff SET assigned_id=? WHERE id=?",
                           (clinical_identity(db, record["role"]), record["id"]))
    db.execute("CREATE UNIQUE INDEX IF NOT EXISTS clinical_identity_unique ON clinical_staff(assigned_id)")
    return db


def ensure_column(db, table, name, definition):
    """Apply an additive migration using trusted schema constants."""
    columns = f"PRAGMA table_info({table})"
    if any(column["name"] == name for column in db.execute(columns)):
        return
    with db:
        db.execute("BEGIN IMMEDIATE")
        if not any(column["name"] == name for column in db.execute(columns)):
            db.execute(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")

def clinical_identity(db, role):
    reserved = [value for row in db.execute("SELECT username, staff_id FROM clinical_staff")
                for value in row if is_assigned_id(value)]
    prefix = "D" if role == "doctor" else "N"
    return next_identity(db, prefix, reserved)

def password_digest(password, salt):
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**15, r=8,
                          p=1, maxmem=64 * 1024 * 1024)


def ensure_default_admin():
    """Create the starter administrator once without changing existing credentials."""
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM staff WHERE id=1").fetchone():
            return False
        salt = secrets.token_bytes(16)
        digest = password_digest("admin", salt)
        result = db.execute(
            "INSERT INTO staff (id, username, salt, digest, role) "
            "VALUES (1, 'Admin', ?, ?, 'administrator')",
            (salt, digest),
        )
        return result.rowcount == 1


def create_account(username, password, *, hospital=None):
    """Provision the initial administrator from a trusted local process."""
    if not 3 <= len(username) <= 64 or not 4 <= len(password) <= 256:
        return False
    salt = secrets.token_bytes(16)
    digest = password_digest(password, salt)
    with closing(connect(hospital)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        result = db.execute(
            "INSERT OR IGNORE INTO staff (id, username, salt, digest, role) VALUES (1, ?, ?, ?, 'administrator')",
            (username, salt, digest),
        )
        return result.rowcount == 1


def reset_admin_password(username, password):
    """Rotate the existing administrator's credentials from the local terminal."""
    if not 4 <= len(password) <= 256:
        return False
    salt = secrets.token_bytes(16)
    digest = password_digest(password, salt)
    with closing(connect()) as db, db:
        return db.execute("""
            UPDATE staff
            SET salt=?, digest=?, failures=0, locked_until=0, credential_version=credential_version+1
            WHERE id=1 AND username=? AND role='administrator'
        """, (salt, digest, username)).rowcount == 1

def create_patient_account(
    path, username, name, password, *, date_of_birth, contact_number, confirmation, gender=None
):
    """Validate each field and create an account without issuing a queue token."""
    username = username.strip()
    name, contact, errors = validate_profile(name, date_of_birth, gender, contact_number)
    if not username:
        errors["username"] = "Choose a username."
    elif not re.fullmatch(r"[A-Za-z0-9_.-]{3,64}", username):
        errors["username"] = "Use 3–64 letters, numbers, dots, underscores or hyphens."
    elif is_assigned_id(username):
        errors["username"] = "Choose a username that does not look like an assigned account ID."
    if not password:
        errors["password"] = "Enter a password."
    elif not 4 <= len(password) <= 256:
        errors["password"] = "Use a password with 4–256 characters."
    if not confirmation:
        errors["confirmation"] = "Re-enter your password."
    elif password != confirmation:
        errors["confirmation"] = "The passwords do not match."
    if errors:
        return None, errors

    salt = secrets.token_bytes(16)
    identifier = HospitalAgent(path).register_patient_account(
        username, name, salt, password_digest(password, salt),
        date_of_birth=date_of_birth.isoformat(), gender=gender, contact_number=contact,
    )
    if not identifier:
        return None, {"username": "This username is already in use. Choose another username."}
    return identifier, {}


def register_staff(role, full_name, department, username, password, confirmation):
    """Assign an ID and record a Doctor or Nurse application for review."""
    if role not in CLINICAL_ROLES:
        return None
    full_name, department, username = (value.strip() for value in (full_name, department, username))
    if (not 1 <= len(full_name) <= 100 or not 1 <= len(department) <= 100
            or not re.fullmatch(r"[A-Za-z0-9_.-]{3,64}", username) or is_assigned_id(username)
            or not 4 <= len(password) <= 256 or password != confirmation):
        return None
    salt = secrets.token_bytes(16)
    digest = password_digest(password, salt)
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("""
            SELECT username FROM staff WHERE username=? COLLATE NOCASE
            UNION ALL SELECT username FROM clinical_staff WHERE username=?
        """, (username, username)).fetchone():
            return None
        identifier = clinical_identity(db, role)
        # Keep the legacy staff_id field populated for compatibility with older rows.
        db.execute("""
            INSERT INTO clinical_staff
                (role, full_name, staff_id, department, username, salt, digest, assigned_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (role, full_name, identifier, department, username, salt, digest, identifier))
        return identifier


def administrator_session(path):
    account = current_account(path)
    if account is None or account.role != "administrator":
        raise PermissionError("Administrator sign-in required")
    return account


def pending_staff(path):
    account = administrator_session(path)
    with closing(connect(path)) as db:
        return [dict(row) for row in db.execute("""
            SELECT id, role, full_name, staff_id, assigned_id, department, username
            FROM clinical_staff
            WHERE approved=0 AND rejected=0 AND EXISTS (
                SELECT 1 FROM staff WHERE id=? AND username=? AND role='administrator' AND credential_version=?
            )
            ORDER BY id
        """, (account.id, account.username, account.credential_version))]


def demo_approvals_enabled():
    return (st.get_option("server.address") in ("127.0.0.1", "::1", "localhost")
            and os.environ.get("MEDIPILOT_DEMO_APPROVALS", "1") == "1")


def approve_demo_application(path, application_id):
    administrator_session(path)
    directory = st.session_state.get("demo_directory")
    if (not demo_approvals_enabled() or directory is None or not isinstance(path, DemoHospital)
            or Path(path) != Path(directory.name) / "hospital.db"):
        raise PermissionError("Local demo administrator required")
    # Only activate the same pending application reviewed in this snapshot.
    with closing(connect(path)) as db, db:
        db.execute("ATTACH DATABASE ? AS original", (str(os.environ.get("MEDIPILOT_AUTH_PATH", AUTH_PATH)),))
        updated = db.execute("""
            UPDATE original.clinical_staff AS live SET approved=1
            WHERE live.id=? AND live.approved=0 AND live.rejected=0 AND EXISTS (
                SELECT 1 FROM main.clinical_staff AS copy
                WHERE copy.id=live.id AND copy.assigned_id=live.assigned_id
                  AND copy.username=live.username AND copy.role=live.role AND copy.salt=live.salt
                  AND copy.approved=0 AND copy.rejected=0
            )
        """, (application_id,))
        if updated.rowcount != 1:
            return False
        db.execute("UPDATE main.clinical_staff SET approved=1 WHERE id=?", (application_id,))
    # The regular sign-in flow synchronizes newly approved doctors.
    return True


def approve_staff(path, application_id):
    return decide_staff(path, application_id, approve=True)


def reject_staff(path, application_id):
    return decide_staff(path, application_id, approve=False)


def register_approved_doctors(db):
    """Add approved accounts to the scheduling roster, unavailable until staff set availability."""
    db.execute("""
        INSERT INTO hospital.doctors(name, specialty, available, staff_assigned_id)
        SELECT full_name, department, 0, assigned_id FROM clinical_staff
        WHERE role='doctor' AND approved=1 AND rejected=0 AND assigned_id IS NOT NULL
        ON CONFLICT(staff_assigned_id) DO NOTHING
    """)


def sync_approved_doctors(path):
    with closing(connect(path)) as db, db:
        if db.execute("SELECT 1 FROM clinical_staff WHERE role='doctor' AND approved=1 AND rejected=0").fetchone():
            initialize(path)
            db.execute("ATTACH DATABASE ? AS hospital", (str(path),))
            register_approved_doctors(db)


def decide_staff(path, application_id, *, approve):
    account = administrator_session(path)
    if approve:
        initialize(path)
    with closing(connect(path)) as db, db:
        if approve:
            db.execute("ATTACH DATABASE ? AS hospital", (str(path),))
        updated = db.execute("""
            UPDATE clinical_staff SET approved=?, rejected=?
            WHERE id=? AND approved=0 AND rejected=0 AND EXISTS (
                SELECT 1 FROM staff WHERE id=? AND username=? AND role='administrator' AND credential_version=?
            )
            RETURNING role
        """, (int(approve), int(not approve), application_id, account.id, account.username,
              account.credential_version)).fetchone()
        if updated is not None and approve and updated["role"] == "doctor":
            register_approved_doctors(db)
        return updated is not None

@contextmanager
def account_store(role, path, write=False):
    if role in ("administrator", *CLINICAL_ROLES):
        with closing(connect(path)) as db, db:
            if write:
                db.execute("BEGIN IMMEDIATE")
            table = "staff" if role == "administrator" else "clinical_staff"
            yield db, table
    elif role == "patient":
        initialize(path)
        with transaction(path, write=write) as db:
            yield db, "patient_accounts"
    else:
        raise ValueError("Unknown account role")


def find_account(db, table, role, column, value, *, include_pending=False):
    if table == "patient_accounts":
        statement = "SELECT a.*, p.assigned_id FROM patient_accounts a JOIN patients p ON p.id=a.patient_id"
        assigned_id = "p.assigned_id"
    else:
        statement = f"SELECT a.* FROM {table} a"
        assigned_id = "a.assigned_id"
    if column == "id":
        statement += " WHERE a.id=?"
        params = (value,)
    else:
        statement += f" WHERE (a.username=? OR {assigned_id}=? COLLATE NOCASE)"
        params = (value, value)
    if table != "patient_accounts":
        statement += " AND a.role=?"
        params += (role,)
    if table == "clinical_staff":
        statement += " AND a.rejected=0"
        if not include_pending:
            statement += " AND a.approved=1"
    return db.execute(statement, params).fetchone()


def authenticate(role, username, password, path=DB_PATH, *, on_pending=None):
    if role not in ("administrator", "patient", *CLINICAL_ROLES) or len(username) > 64 or len(password) > 256:
        return None
    with account_store(role, path, write=True) as (db, table):
        account = find_account(db, table, role, "login", username, include_pending=on_pending is not None)
        now = time()
        if not account or account["locked_until"] > now:
            return None
        ok = hmac.compare_digest(password_digest(password, account["salt"]), account["digest"])
        failures = 0 if ok else account["failures"] + 1
        lock = now + 30 if failures >= 5 else 0
        db.execute(f"UPDATE {table} SET failures=?, locked_until=? WHERE id=?",
                   (0 if lock else failures, lock, account["id"]))
        if table == "clinical_staff" and not account["approved"]:
            if ok and on_pending is not None:
                on_pending()
            return None
        stored_role = "patient" if table == "patient_accounts" else account["role"]
        version = account["credential_version"] if table == "staff" else 0
        return Account(stored_role, account["id"], account["username"], version, account["assigned_id"]) if ok else None


def verify(username, password):
    return authenticate("administrator", username, password) is not None


def current_account(path):
    now = time()
    session = st.session_state.get("account_session")
    if session is None:
        return None
    if not isinstance(session, dict) or not isinstance(session.get("account"), Account):
        st.session_state.clear()
        return None
    account = session["account"]
    if account.role == "staff":
        account = Account("administrator", account.id, account.username)
    if now - session["seen"] < IDLE_SECONDS and now - session["started"] < MAX_SESSION_SECONDS:
        with account_store(account.role, path) as (db, table):
            record = find_account(db, table, account.role, "id", account.id)
        if record and record["username"] == account.username and (
            account.role != "administrator" or record["credential_version"] == account.credential_version
        ):
            account = Account(account.role, account.id, account.username, account.credential_version, record["assigned_id"])
            session["account"] = account
            session["seen"] = now
            return account
    st.session_state.clear()
    return None


def require_account(path):
    account = current_account(path)
    if account:
        return account

    if isinstance(path, DemoHospital):
        st.session_state.clear()
        st.rerun()
    apply_auth_style()
    view = st.session_state.setdefault("login_view", secrets.token_hex(8))
    with st.container(key="access_shell"):
        brand, panel = st.columns([44, 56], gap=None)
        with brand, st.container(key="access_brand"):
            st.markdown("""
                <div class="access-wordmark">
                    <span aria-hidden="true"></span><h1>MediPilot</h1>
                </div>
                <div class="access-intro">
                    <h2>Better care.<br><span class="access-tagline-accent">Less waiting.</span></h2>
                    <p>Intelligent hospital queue and appointment management.</p>
                </div>
            """, unsafe_allow_html=True)
            with st.container(key="access_features"):
                st.markdown(":material/calendar_month: :material/format_list_bulleted: :material/monitor_heart:")
            st.caption("Queue · Appointments · Intelligent assistant")
        with panel, st.container(key="access_panel"):
            render_access_panel(path, view)
    st.stop()


def render_access_panel(path, view):
    role_key = f"login_role_{view}"
    registering = st.session_state.get("registering", False)
    staff_selected = st.session_state.get(role_key) == "Medical Staff"
    if registering:
        staff_role = st.session_state.get(f"staff_role_{view}", "Doctor")
        label = "Medical Staff" if staff_role == "Administrator" else staff_role
        st.subheader(f"{label} registration" if staff_selected else "Create your patient account")
    else:
        st.subheader("Welcome back")
        st.caption("Sign in to your workspace.")

    choice = st.segmented_control(
        "Choose your workspace", ["Patient", "Medical Staff"], default="Patient",
        label_visibility="collapsed", key=role_key,
    )
    if choice is None:
        st.caption("Choose a workspace to continue.")
    elif choice == "Medical Staff":
        role_label = st.selectbox("Staff role", ["Doctor", "Nurse", "Administrator"], key=f"staff_role_{view}")
        role = role_label.lower()
        if registering and role == "administrator":
            st.write("Ask the authorized local operator to provision your staff account.")
            st.caption("Administrator registration is available only through local setup.")
        elif registering:
            staff_registration_form(role, view)
        else:
            access_form(path, role, view)
            if role == "administrator":
                if st.button("Sign in as Demo Administrator", key="demo_administrator", use_container_width=True):
                    with st.spinner("Preparing demo..."):
                        launch_demo(path)
                st.caption("No password required. Staff approvals activate original accounts. Other changes are temporary."
                           if demo_approvals_enabled() else "No password required. Changes are temporary.")
    elif registering:
        patient_registration_form(path, view)
    else:
        access_form(path, "patient", view)

    with st.container(key="access_footer" if registering else "access_footer_login"):
        if registering:
            link = "Return to sign-in" if choice == "Patient" else "Back to sign in"
        else:
            link = "Create an account"
        if st.button(link, key=f"access_mode_{view}", type="tertiary"):
            st.session_state["registering"] = not registering
            st.rerun()
    st.caption("© 2026 MediPilot")


def staff_registration_form(role, view):
    st.caption("Your account will be active after an administrator approves it.")
    with st.form(f"staff_registration_{view}_{role}", clear_on_submit=True, border=False):
        name = st.text_input("Full name", max_chars=100)
        department = st.text_input("Specialization" if role == "doctor" else "Department", max_chars=100)
        username = st.text_input("Username", max_chars=64)
        password = st.text_input("Password", type="password", max_chars=256)
        confirmation = st.text_input("Confirm password", type="password", max_chars=256)
        submitted = st.form_submit_button(f"Request {role} account", type="primary", use_container_width=True)
    if submitted:
        identifier = register_staff(role, name, department, username, password, confirmation)
        if identifier:
            st.success(f"Registration submitted for administrator approval. Your staff ID is {identifier}.")
        else:
            st.error("Enter your full name and specialization or department, use a unique username "
                     "with at least 3 characters, and confirm a password of at least 4 characters.")


def patient_registration_form(path, view):
    with st.container(key="patient_signup"):
        st.caption("Create your Patient ID here. Hospital staff issue your queue token at check-in.")
        st.caption("Academic prototype · Use synthetic data only. * Required fields.")
        messages = {}
        with st.form(f"patient_signup_{view}", border=False):
            with st.container(key="signup_field_name"):
                name = st.text_input("Full name *", max_chars=100, placeholder="Enter your full name")
                messages["name"] = st.empty()
            left, right = st.columns(2, gap="small")
            with left, st.container(key="signup_field_date_of_birth"):
                birthday = st.date_input(
                    "Date of birth *", value=None, min_value=date(1900, 1, 1),
                    max_value=date.today(), format="YYYY-MM-DD",
                )
                messages["date_of_birth"] = st.empty()
            with right, st.container(key="signup_field_gender"):
                gender = st.selectbox("Gender (optional)", PATIENT_GENDERS, index=None)
                messages["gender"] = st.empty()
            with st.container(key="signup_field_contact_number"):
                contact = st.text_input("Contact number *", max_chars=32, placeholder="e.g. +94 77 123 4567")
                messages["contact_number"] = st.empty()
            with st.container(key="signup_field_username"):
                username = st.text_input("Username *", max_chars=64)
                messages["username"] = st.empty()
            left, right = st.columns(2, gap="small")
            with left, st.container(key="signup_field_password"):
                password = st.text_input("Password *", type="password", max_chars=256, help="At least 4 characters.")
                messages["password"] = st.empty()
            with right, st.container(key="signup_field_confirmation"):
                confirmation = st.text_input("Confirm password *", type="password", max_chars=256)
                messages["confirmation"] = st.empty()
            submitted = st.form_submit_button("Create patient account", type="primary", use_container_width=True)
        if not submitted:
            return
        identifier, errors = create_patient_account(
            path, username, name, password, date_of_birth=birthday, contact_number=contact,
            confirmation=confirmation, gender=gender,
        )
        if errors:
            for field, message in errors.items():
                messages[field].error(message)
            return
        account = authenticate("patient", identifier, password, path)
        if account:
            start_session(account, new_patient=True)
        st.success(f"Account created. Your Patient ID is {identifier}. Return to sign-in to access your account.")


def access_form(path, role, view):
    if role in CLINICAL_ROLES:
        st.caption("An administrator must approve new Doctor and Nurse accounts before sign-in.")
    with st.form(f"account_access_{view}_{role}_False", clear_on_submit=True, border=False):
        username = st.text_input("Username or ID", max_chars=64, placeholder="Enter your username or assigned ID")
        password = st.text_input("Password", type="password", max_chars=256, placeholder="Enter your password")
        feedback = st.empty()
        submitted = st.form_submit_button("Sign in", type="primary", use_container_width=True)
    if not submitted:
        return
    username = username.strip()
    if not username or not password:
        feedback.error("Enter both your username or assigned ID and your password.")
        return
    feedback.info("Signing in...")
    def pending_notice():
        feedback.error("Sign-in unsuccessful. Your account is pending approval. Ask an administrator to review your request under Staff approvals.")

    pending = False

    def mark_pending():
        nonlocal pending
        pending = True

    account = authenticate(role, username, password, path, on_pending=mark_pending)
    if pending:
        pending_notice()
        return
    if not account:
        hint = ("Use your patient username or Patient ID, not a queue token."
                if role == "patient" else f"Check that {role.title()} is the correct staff role.")
        feedback.error(f"Sign-in unsuccessful. {hint} Check your password. After five failed attempts, wait 30 seconds.")
        return
    feedback.empty()
    start_session(account)


def copy_for_demo(source, target):
    source = Path(source).resolve()
    if source.is_file():
        with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as original:
            with closing(sqlite3.connect(target)) as snapshot:
                original.backup(snapshot)


def launch_demo(source):
    directory = TemporaryDirectory(prefix="medipilot-demo-")
    path = DemoHospital(Path(directory.name) / "hospital.db")
    role = "administrator"
    password = secrets.token_urlsafe(24)
    username = "demo-administrator"
    try:
        copy_for_demo(source, path)
        copy_for_demo(os.environ.get("MEDIPILOT_AUTH_PATH", AUTH_PATH), Path(directory.name) / "staff.db")
        initialize(path)
        with transaction(path) as db:
            db.execute("UPDATE patient_accounts SET digest=randomblob(32)")
        with closing(connect(path)) as db, db:
            db.execute("DELETE FROM staff")
            db.execute("UPDATE clinical_staff SET digest=randomblob(32)")
    except (OSError, sqlite3.Error):
        directory.cleanup()
        st.error("Unable to copy the current records for demo access.")
        return
    create_account(username, password, hospital=path)
    account = authenticate(role, username, password, path)
    if not account:
        directory.cleanup()
        st.error("Demo setup failed. Please try again.")
        return
    start_session(account, demo=directory)


def start_session(account, *, new_patient=False, demo=None):
    st.session_state.clear()
    now = time()
    st.session_state["account_session"] = {"account": account, "started": now, "seen": now}
    if demo is not None:
        st.session_state["demo_directory"] = demo
    if new_patient:
        st.session_state["new_patient_id"] = account.assigned_id
    st.rerun()


def logout():
    demo = st.session_state.get("demo_directory")
    st.session_state.clear()
    if demo is not None:
        demo.cleanup()
    st.rerun()


def main(argv=None):
    parser = argparse.ArgumentParser(description="Manage the local MediPilot administrator.")
    parser.add_argument("command", choices=["setup-admin", "reset-admin-password"])
    args = parser.parse_args(argv)
    resetting = args.command == "reset-admin-password"

    with closing(connect()) as db:
        existing = db.execute("SELECT username, role FROM staff WHERE id=1").fetchone()
    if not resetting and existing:
        raise SystemExit("Administrator setup is already complete.")
    if resetting and (existing is None or existing["role"] != "administrator"):
        raise SystemExit("No administrator account is configured.")

    username = input("Administrator username: ").strip()
    if resetting and username != existing["username"]:
        raise SystemExit("The username does not match the existing administrator.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", GetPassWarning)
            prompt = "New administrator password" if resetting else "Administrator password"
            password = getpass(f"{prompt} (4+ characters): ")
            confirmation = getpass("Confirm password: ")
    except GetPassWarning:
        raise SystemExit("Run setup in an interactive terminal with hidden password input.") from None
    operation = reset_admin_password if resetting else create_account
    if password != confirmation or not operation(username, password):
        raise SystemExit("No password was saved. Check the username and confirm a password of 4–256 characters.")
    print("Administrator password reset." if resetting else "Administrator account created. Your ID is A0001.")


if __name__ == "__main__":
    main()