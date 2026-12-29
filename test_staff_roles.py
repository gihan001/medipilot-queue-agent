"""Registration, approval, dashboard routing and staff permissions."""
from contextlib import closing
import sqlite3
from time import time
from unittest import TestCase
from unittest.mock import Mock, patch

from streamlit.testing.v1 import AppTest

from agent import HospitalAgent

from staff_auth import (
    Account, approve_staff, authenticate, connect, create_account, ensure_default_admin, main,
    password_digest, pending_staff, register_staff, reject_staff,
)
from staff_permissions import dispatch_staff_event
import test_medipilot


class StaffRoleTests(TestCase):
    setUp = test_medipilot.MediPilotTests.setUp
    click = staticmethod(test_medipilot.MediPilotTests.click)

    def test_default_admin_is_created_once_and_uses_four_character_minimum(self):
        app = AppTest.from_file("app.py", default_timeout=15).run()
        self.assertFalse(app.exception)
        app.get("segmented_control")[0].set_value("Medical Staff").run()
        app.selectbox[0].set_value("Administrator").run()
        self.sign_in(app, "Admin", "admin")
        self.assertIn("Administrator Dashboard", [title.value for title in app.title])
        admin = authenticate("administrator", "Admin", "admin")
        self.assertIsNotNone(admin)
        with closing(connect()) as db:
            original = tuple(db.execute("SELECT username, salt, digest FROM staff WHERE id=1").fetchone())
        self.assertFalse(ensure_default_admin())
        self.assertFalse(create_account("replacement", "another password"))
        with closing(connect()) as db:
            self.assertEqual(tuple(db.execute("SELECT username, salt, digest FROM staff WHERE id=1").fetchone()),
                             original)
        with patch.dict("os.environ", {"MEDIPILOT_AUTH_PATH": str(self.path.with_name("four-char.db"))}):
            self.assertTrue(create_account("four-char", "four"))
            self.assertFalse(create_account("too-short", "abc"))

        self.assertTrue(register_staff("nurse", "Nurse A", "Intake", "short-pass-nurse", "four", "four"))
        self.assertIsNone(register_staff("nurse", "Nurse B", "Intake", "short-pass-nurse2", "abc", "abc"))

    def test_stored_roles_require_approval_and_reject_impersonation(self):
        self.assertTrue(create_account("demo-admin", "administrator passphrase"))
        admin = authenticate("administrator", "demo-admin", "administrator passphrase")
        password = "clinical passphrase"
        self.assertFalse(register_staff("administrator", "Admin", "Office",
                                        "new-admin", password, password))
        self.assertFalse(register_staff("doctor", "Doctor A", "General",
                                        "demo-doctor", password, "different passphrase"))
        self.assertTrue(register_staff("doctor", "Doctor A", "General",
                                       "demo-doctor", password, password))
        self.assertFalse(register_staff("nurse", "Nurse A", "Intake",
                                        "N0001", password, password))
        self.assertFalse(register_staff("nurse", "Nurse A", "Intake",
                                        "DEMO-DOCTOR", password, password))
        self.assertTrue(register_staff("nurse", "Nurse A", "Intake",
                                       "demo-nurse", password, password))
        with closing(connect()) as connection:
            rows = list(connection.execute("SELECT salt, digest FROM clinical_staff"))
        self.assertNotEqual(rows[0]["salt"], rows[1]["salt"])
        self.assertNotEqual(rows[0]["digest"], rows[1]["digest"])
        self.assertIsNone(authenticate("doctor", "D0001", password))

        with self.session():
            with self.assertRaises(PermissionError):
                pending_staff(self.path)
            with self.assertRaises(PermissionError):
                approve_staff(self.path, 1)
        with self.session(admin):
            doctor, nurse = pending_staff(self.path)
            self.assertTrue(approve_staff(self.path, doctor["id"]))
            self.assertFalse(approve_staff(self.path, doctor["id"]))
        roster = HospitalAgent(self.path).snapshot()["doctors"]
        self.assertEqual([(d["staff_assigned_id"], d["available"]) for d in roster], [("D0001", 0)])
        doctor_account = authenticate("doctor", "d0001", password)
        self.assertEqual((doctor_account.role, doctor_account.assigned_id), ("doctor", "D0001"))
        with self.session(doctor_account):
            with self.assertRaises(PermissionError):
                pending_staff(self.path)
            with self.assertRaises(PermissionError):
                approve_staff(self.path, nurse["id"])
        self.assertIsNone(authenticate("nurse", "demo-nurse", password))
        with self.session(admin):
            self.assertTrue(approve_staff(self.path, nurse["id"]))
        nurse_account = authenticate("nurse", "demo-nurse", password)
        self.assertEqual(nurse_account.role, "nurse")
        self.assertIsNone(authenticate("nurse", "demo-doctor", password))
        self.assertIsNone(authenticate("doctor", "demo-nurse", password))
        self.assertIsNone(authenticate("administrator", "demo-doctor", password))

        agent = Mock()
        with self.assertRaises(PermissionError):
            dispatch_staff_event(agent, nurse_account, "complete_service")
        with self.assertRaises(PermissionError):
            dispatch_staff_event(agent, doctor_account, "availability_changed")
        with self.assertRaises(PermissionError):
            dispatch_staff_event(agent, nurse_account, "set_my_availability", available=True)
        with self.assertRaises(PermissionError):
            dispatch_staff_event(agent, doctor_account, "set_my_availability", doctor_id=2, available=True)
        agent.dispatch.assert_not_called()
        dispatch_staff_event(agent, doctor_account, "start_next", expected_patient_id=7)
        agent.dispatch.assert_called_once_with("start_next", expected_patient_id=7)

    def test_existing_staff_session_routes_to_administrator(self):
        # Move a populated pre-upgrade database forward without changing credentials or approvals.
        self.assertTrue(create_account("legacy-staff", "legacy staff passphrase"))
        self.assertTrue(register_staff("nurse", "Pending nurse", "Intake",
                                       "pending-nurse", "pending passphrase", "pending passphrase"))
        with closing(sqlite3.connect(self.auth_path)) as db, db:
            old_credentials = db.execute("SELECT salt, digest FROM staff").fetchone()
            db.execute("UPDATE clinical_staff SET staff_id='LEGACY-NURSE'")
            request_query = "SELECT id, username, staff_id, salt, digest, approved, rejected FROM clinical_staff"
            old_request = db.execute(request_query).fetchone()
            db.execute("DROP INDEX clinical_identity_unique")
            db.execute("ALTER TABLE clinical_staff DROP COLUMN assigned_id")
            db.execute("DELETE FROM identity_sequences WHERE prefix='N'")
            db.execute("ALTER TABLE staff DROP COLUMN assigned_id")
            db.execute("ALTER TABLE staff DROP COLUMN role")
            db.execute("ALTER TABLE staff DROP COLUMN credential_version")
            db.execute("ALTER TABLE clinical_staff DROP COLUMN rejected")
        app = AppTest.from_file("app.py", default_timeout=15)
        app.session_state["account_session"] = {
            "account": Account("staff", 1, "legacy-staff"), "started": time(), "seen": time(),
        }
        app.run()
        self.assertFalse(app.exception)
        self.assertIn("Administrator Dashboard", [title.value for title in app.title])

        with closing(sqlite3.connect(self.auth_path)) as db:
            self.assertEqual(db.execute("SELECT salt, digest FROM staff").fetchone(), old_credentials)
            self.assertEqual(db.execute(request_query).fetchone(), old_request)
            self.assertEqual(db.execute("SELECT assigned_id FROM clinical_staff").fetchone()[0], "N0001")
            self.assertEqual(db.execute("SELECT assigned_id FROM staff").fetchone()[0], "A0001")
        self.assertEqual(authenticate("administrator", "legacy-staff", "legacy staff passphrase").role,
                         "administrator")

    def test_setup_is_one_time_and_uses_salted_hash(self):
        with patch("builtins.input", return_value="initial-admin"), patch(
            "staff_auth.getpass", side_effect=["initial secret passphrase", "initial secret passphrase"]
        ), patch("builtins.print"):
            main(["setup-admin"])
        with closing(connect()) as db:
            admin = db.execute("SELECT * FROM staff").fetchone()
        self.assertEqual(admin["role"], "administrator")
        self.assertEqual(len(admin["salt"]), 16)
        self.assertEqual(admin["digest"], password_digest("initial secret passphrase", admin["salt"]))
        self.assertNotIn(b"initial secret passphrase", self.auth_path.read_bytes())
        with patch("builtins.input") as prompt, self.assertRaisesRegex(SystemExit, "already complete"):
            main(["setup-admin"])
        prompt.assert_not_called()

    def test_local_password_reset_preserves_requests_and_expires_sessions(self):
        self.assertTrue(create_account("existing-admin", "original admin passphrase"))
        self.assertTrue(register_staff("nurse", "Demo Nurse", "Intake",
                                       "pending-nurse", "pending passphrase", "pending passphrase"))
        old_session = authenticate("administrator", "existing-admin", "original admin passphrase")
        with closing(connect()) as db, db:
            original_salt = db.execute("SELECT salt FROM staff").fetchone()[0]
            pending = tuple(db.execute("SELECT * FROM clinical_staff").fetchone())
            db.execute("UPDATE staff SET failures=4, locked_until=?", (time() + 600,))
        with patch("builtins.input", return_value="wrong-user"), patch("staff_auth.getpass") as prompt:
            with self.assertRaisesRegex(SystemExit, "does not match"):
                main(["reset-admin-password"])
            prompt.assert_not_called()
        with patch("builtins.input", return_value="existing-admin"), patch(
            "staff_auth.getpass", side_effect=["new admin passphrase", "new admin passphrase"]
        ), patch("builtins.print"):
            main(["reset-admin-password"])
        with closing(connect()) as db:
            admin = db.execute("SELECT * FROM staff").fetchone()
            self.assertNotEqual(admin["salt"], original_salt)
            self.assertEqual(admin["digest"], password_digest("new admin passphrase", admin["salt"]))
            self.assertEqual((admin["failures"], admin["locked_until"]), (0, 0))
            self.assertEqual(tuple(db.execute("SELECT * FROM clinical_staff").fetchone()), pending)
        self.assertEqual((admin["id"], admin["username"]), (old_session.id, old_session.username))
        self.assertIsNone(authenticate("administrator", "existing-admin", "original admin passphrase"))
        new_session = authenticate("administrator", "existing-admin", "new admin passphrase")
        self.assertEqual(new_session.credential_version, old_session.credential_version + 1)
        with self.session(old_session), self.assertRaises(PermissionError):
            pending_staff(self.path)
        with self.session(new_session):
            self.assertEqual(pending_staff(self.path)[0]["assigned_id"], "N0001")

    def test_admin_selection_or_forged_role_cannot_approve(self):
        self.assertTrue(create_account("demo-admin", "administrator passphrase"))
        self.assertTrue(register_staff("nurse", "Demo Nurse", "Intake",
                                       "demo-nurse", "clinical passphrase", "clinical passphrase"))
        app = self.open_login("Administrator")
        self.assertFalse(app.sidebar.radio)
        self.sign_in(app, "demo-nurse", "clinical passphrase")
        self.assertTrue(app.error)
        self.assertFalse(app.sidebar.radio)

        admin = authenticate("administrator", "demo-admin", "administrator passphrase")
        forged_account = Account("administrator", admin.id, "demo-nurse")
        client_role = {"role": "administrator", "id": admin.id, "username": admin.username}
        with self.session(client_role):
            with self.assertRaises(PermissionError):
                approve_staff(self.path, 1)
        for account, expired in ((None, False), (forged_account, False), (admin, True)):
            with self.subTest(account=account, expired=expired), self.session(account, expired=expired):
                with self.assertRaises(PermissionError):
                    approve_staff(self.path, 1)
        with closing(connect()) as db, db:
            self.assertEqual(db.execute("SELECT approved FROM clinical_staff").fetchone()[0], 0)
            # Simulate an out-of-band role change and verify that an existing session loses access.
            db.execute("PRAGMA ignore_check_constraints=ON")
            db.execute("UPDATE staff SET role='nurse'")
        with self.session(admin):
            with self.assertRaises(PermissionError):
                approve_staff(self.path, 1)
        self.assertIsNone(authenticate("administrator", "demo-admin", "administrator passphrase"))

    @staticmethod
    def session(account=None, *, expired=False):
        now = time()
        state = {"staff_role": "Administrator"}
        if account is not None:
            state["account_session"] = {
                "account": account, "started": now, "seen": now - 3600 if expired else now,
            }
        return patch("staff_auth.st.session_state", state)

    def test_registration_approval_and_dashboards(self):
        self.assertTrue(create_account("demo-admin", "administrator passphrase"))
        password = "clinical passphrase"
        for role, identifier, field in (("Doctor", "D0001", "Specialization"),
                                        ("Nurse", "N0001", "Department")):
            app = self.open_login(role)
            self.click(app, "Create an account")
            self.assertEqual(app.text_input[1].label, field)
            for widget, value in zip(app.text_input, (
                f"Demo {role}", "General Medicine", f"demo-{role.lower()}", password, password
            )):
                widget.set_value(value)
            self.click(app, f"Request {role.lower()} account")
            self.assertTrue(any(f"Your staff ID is {identifier}" in msg.value for msg in app.success))
            self.click(app, "Back to sign in")
            self.sign_in(app, "D0001" if role == "Doctor" else "N0001", password)
            self.assertIn("pending approval", app.error[0].value)
            self.assertFalse(app.sidebar.radio)

        app = self.open_login("Administrator")
        self.sign_in(app, "A0001", "administrator passphrase")
        self.assertIn("Administrator Dashboard", [title.value for title in app.title])
        self.assertIn("Evaluation Lab", app.sidebar.radio[0].options[-2])
        app.sidebar.radio[0].set_value("Staff approvals").run()
        for _ in range(2):
            self.click(app, "Approve staff account")
            self.assertFalse(app.exception)
            self.assertTrue(app.success)
        self.assertTrue(any("No staff accounts" in caption.value for caption in app.caption))

        for role in ("Doctor", "Nurse"):
            app = self.open_login(role)
            self.sign_in(app, "D0001" if role == "Doctor" else "N0001", password)
            self.assertIn(f"{role} Dashboard", [title.value for title in app.title])
            pages = " ".join(app.sidebar.radio[0].options)
            self.assertNotIn("Staff approvals", pages)
            self.assertNotIn("Evaluation Lab", pages)
            labels = [button.label for button in app.button]
            if role == "Doctor":
                self.assertIn("Appointments", pages)
                self.assertIn("Complete current consultation", labels)
                self.click(app, "Mark Myself Available")
                self.assertFalse(app.exception)
                app.sidebar.radio[0].set_value("Doctors & Availability").run()
                self.click(app, "Mark Myself Unavailable")
                self.assertFalse(app.exception)
                self.assertIn("Mark Myself Available", [b.label for b in app.button])
            else:
                self.assertNotIn("Mark Myself Available", labels)
                self.assertIn("Patient & Queue", pages)
                self.assertNotIn("Complete current consultation", labels)
                self.assertNotIn("Appointments", pages)
            self.click(app, "Sign out")
            self.assertFalse(app.sidebar.radio)

    def test_rejection_requires_admin_and_blocks_login(self):
        self.assertTrue(create_account("demo-admin", "administrator passphrase"))
        password = "clinical passphrase"
        self.assertTrue(register_staff("nurse", "Demo Nurse", "Intake",
                                        "denied-nurse", password, password))
        with self.session(), self.assertRaises(PermissionError):
            reject_staff(self.path, 1)
        with closing(connect()) as db:
            self.assertEqual(tuple(db.execute("SELECT approved, rejected FROM clinical_staff").fetchone()), (0, 0))

        app = self.open_login("Administrator")
        self.sign_in(app, "A0001", "administrator passphrase")
        app.sidebar.radio[0].set_value("Staff approvals").run()
        self.click(app, "Reject staff account")
        self.assertTrue(any("Staff application rejected." in message.value for message in app.success))
        self.assertTrue(any("No staff accounts are waiting" in caption.value for caption in app.caption))
        with closing(connect()) as db:
            row = db.execute("SELECT assigned_id, approved, rejected FROM clinical_staff").fetchone()
        self.assertEqual(tuple(row), ("N0001", 0, 1))
        admin = authenticate("administrator", "demo-admin", "administrator passphrase")
        with self.session(admin):
            self.assertFalse(approve_staff(self.path, 1))
            self.assertFalse(reject_staff(self.path, 1))

        app = self.open_login("Nurse")
        self.sign_in(app, "denied-nurse", password)
        self.assertTrue(app.error)
        self.assertFalse(app.sidebar.radio)

    @staticmethod
    def open_login(role):
        app = AppTest.from_file("app.py", default_timeout=15).run()
        app.get("segmented_control")[0].set_value("Medical Staff").run()
        app.selectbox[0].set_value(role).run()
        return app

    def sign_in(self, app, username, password):
        app.text_input[0].set_value(username)
        app.text_input[1].set_value(password)
        self.click(app, "Sign in")

