"""Verify account realms, ownership, queue estimates and staff confirmation."""
from datetime import date, datetime, timedelta
from contextlib import closing
import sqlite3

from streamlit.testing.v1 import AppTest
import unittest

from agent import HospitalAgent
from database import transaction
from patient_portal import PatientPortal, patient_answer
from staff_auth import Account, authenticate, create_account, create_patient_account
from staff_permissions import dispatch_staff_event
import test_medipilot


class PatientAccessTests(unittest.TestCase):
    setUp = test_medipilot.MediPilotTests.setUp
    click = staticmethod(test_medipilot.MediPilotTests.click)

    def test_patient_sign_in_retry(self):
        self.set_up_accounts()
        app = AppTest.from_file("app.py", default_timeout=15).run()
        app.text_input[0].set_value("first")
        app.button[0].click().run()
        self.assertIn("Enter both", app.error[0].value)
        app.text_input[0].set_value("first")
        app.text_input[1].set_value("incorrect")
        app.button[0].click().run()
        self.assertIn("Patient ID", app.error[0].value)
        app.text_input[0].set_value(self.first.assigned_id)
        app.text_input[1].set_value("first demo passphrase")
        app.button[0].click().run()
        self.assertFalse(app.exception)
        self.assertIn("Sign out", [button.label for button in app.button])

    def set_up_accounts(self):
        for username in ("first", "second"):
            password = f"{username} demo passphrase"
            identifier, errors = create_patient_account(
                self.path, username, f"Demo {username}", password, date_of_birth=date(2000, 6, 15),
                contact_number="0700000000", confirmation=password,
            )
            self.assertTrue(identifier)
            self.assertFalse(errors)
        now = datetime.now().replace(second=0, microsecond=0)
        self.agent = HospitalAgent(self.path, clock=lambda: now)
        self.agent.dispatch("doctor_added", name="Demo Doctor", specialty="General")
        self.assertFalse(self.agent.snapshot()["queue"])
        for patient_id in (1, 2):
            self.assertTrue(self.agent.dispatch("check_in_patient", patient_id=patient_id, priority="Routine")["ok"])
        self.first = authenticate("patient", "first", "first demo passphrase", self.path)
        self.second = authenticate("patient", "second", "second demo passphrase", self.path)
        self.portal = PatientPortal(self.path, self.first, self.agent.clock)
        self.other = PatientPortal(self.path, self.second, self.agent.clock)
        self.slot = (now + timedelta(days=1)).replace(hour=9, minute=0).strftime("%Y-%m-%d %H:%M")

    def authorize_test_clinic(self, patient_id):
        self.assertTrue(self.agent.dispatch("authorize_clinic", patient_id=patient_id, specialty="General")["ok"])
        portal = self.portal if patient_id == 1 else self.other
        return portal.snapshot()["authorizations"][0]["id"]

    def test_credential_realms_and_portal_scope(self):
        self.set_up_accounts()
        self.assertTrue(create_account("staff", "staff demo passphrase"))
        self.assertIsNone(authenticate("administrator", "first", "first demo passphrase", self.path))
        self.assertIsNone(authenticate("patient", "staff", "staff demo passphrase", self.path))
        self.assertIsNone(authenticate("admin", "staff", "staff demo passphrase", self.path))
        identifier, errors = create_patient_account(
            self.path, "FIRST", "Duplicate", "another passphrase",
            date_of_birth=date(2000, 6, 15), contact_number="0700000000", confirmation="another passphrase",
        )
        self.assertIsNone(identifier)
        self.assertIn("already in use", errors["username"])
        self.assertEqual(len(self.agent.snapshot()["patients"]), 2)
        with self.assertRaises(PermissionError):
            PatientPortal(self.path, Account("patient", self.first.id, self.second.username)).snapshot()
        with self.assertRaises(PermissionError):
            staff = authenticate("administrator", "staff", "staff demo passphrase")
            PatientPortal(self.path, staff).request_appointment(1, self.slot, confirmed=True)

        other_auth = self.authorize_test_clinic(2)
        self.assertTrue(self.other.request_appointment(1, self.slot, confirmed=True, authorization_id=other_auth)[0])
        self.assertFalse(self.other.request_appointment(1, self.slot, confirmed=True, authorization_id=other_auth)[0])
        self.assertFalse(self.portal.snapshot()["requests"])
        pending = self.agent.pending_requests()
        self.assertEqual(len(pending), 1)
        self.assertTrue(self.agent.dispatch("approve_request", request_id=pending[0]["id"])["ok"])
        self.assertFalse(self.agent.dispatch("approve_request", request_id=pending[0]["id"])["ok"])
        self.assertFalse(self.portal.snapshot()["appointments"])
        self.assertEqual(len(self.other.snapshot()["appointments"]), 1)
        own_auth = self.authorize_test_clinic(1)
        reply = patient_answer("Find alternatives", self.portal.snapshot(), self.portal, {"authorization_id": own_auth})
        self.assertIn("A08", reply)
        self.assertNotIn("Demo second", reply)

    def test_wait_estimate_and_staff_revalidation(self):
        self.set_up_accounts()
        self.assertEqual(self.portal.snapshot()["patient"]["priority"], "Routine")
        self.assertEqual(self.other.snapshot()["estimated_wait"], 10)
        own_auth = self.authorize_test_clinic(1)
        self.assertTrue(self.portal.request_appointment(1, self.slot, confirmed=True, authorization_id=own_auth)[0])
        pending = self.agent.pending_requests()[0]
        self.assertTrue(self.agent.dispatch("book", patient_id=2, doctor_id=1, slot=self.slot)["ok"])
        self.assertFalse(self.agent.dispatch("approve_request", request_id=pending["id"])["ok"])
        self.assertEqual(self.portal.snapshot()["requests"][0]["status"], "Pending")
        self.assertTrue(self.agent.dispatch("decline_request", request_id=pending["id"])["ok"])
        self.assertEqual(self.portal.snapshot()["requests"][0]["status"], "Declined")
        self.agent.dispatch("start_next")
        clock = lambda: self.agent.clock() + timedelta(minutes=4)
        self.assertEqual(PatientPortal(self.path, self.second, clock).snapshot()["estimated_wait"], 6)
        self.agent.dispatch("availability_changed", doctor_id=1, available=False)
        self.assertIsNone(self.other.snapshot()["estimated_wait"])

    def test_slot_options_reschedule_cancellation_and_private_notifications(self):
        self.set_up_accounts()
        self.agent.dispatch("doctor_added", name="Doctor North", specialty="General")
        own_auth = self.authorize_test_clinic(1)
        self.assertFalse(self.portal.request_appointment(1, self.slot)[0])
        other_auth = self.authorize_test_clinic(2)
        self.assertTrue(self.other.request_appointment(1, self.slot, confirmed=True, authorization_id=other_auth)[0])
        other_request = self.agent.pending_requests()[0]
        self.assertTrue(self.agent.dispatch("approve_request", request_id=other_request["id"])["ok"])
        other_id = self.other.snapshot()["appointments"][0]["id"]
        self.assertFalse(self.portal.request_appointment(1, self.slot, confirmed=True, authorization_id=own_auth)[0])
        self.assertIsNone(self.portal.clinic_options(authorization_id=other_auth))
        self.assertIsNone(self.portal.clinic_options(appointment_id=other_id))
        self.assertFalse(self.portal.cancel_appointment(other_id, confirmed=True)[0])
        self.assertFalse(self.portal.request_appointment(2, self.slot, confirmed=True, appointment_id=other_id)[0])

        self.assertTrue(self.portal.request_appointment(2, self.slot, confirmed=True, authorization_id=own_auth)[0])
        request = self.agent.pending_requests()[0]
        self.assertTrue(self.agent.dispatch("approve_request", request_id=request["id"])["ok"])
        own_id = self.portal.snapshot()["appointments"][0]["id"]
        later = self.slot[:-2] + "15"
        self.assertTrue(self.portal.request_appointment(2, later, confirmed=True, appointment_id=own_id)[0])
        self.assertEqual(self.portal.snapshot()["appointments"][0]["appointment_time"], self.slot)
        change = self.agent.pending_requests()[0]
        self.assertTrue(self.agent.dispatch("approve_request", request_id=change["id"])["ok"])
        updated = self.portal.snapshot()["appointments"][0]
        self.assertEqual((updated["id"], updated["appointment_time"]), (own_id, later))
        self.assertFalse(self.portal.cancel_appointment(own_id)[0])
        self.assertTrue(self.portal.cancel_appointment(own_id, confirmed=True)[0])
        self.assertTrue(self.agent.dispatch("book", patient_id=2, doctor_id=2, slot=later)["ok"])
        own_notes = self.portal.snapshot()["notifications"]
        self.assertTrue(any("moved from" in note["message"] for note in own_notes))
        self.assertTrue(any("cancelled" in note["message"] for note in own_notes))
        self.assertFalse(any("cancelled" in note["message"] for note in self.other.snapshot()["notifications"]))
        self.portal.mark_notifications_read()
        self.assertTrue(all(note["read_at"] for note in self.portal.snapshot()["notifications"]))
        self.assertTrue(any(note["read_at"] is None for note in self.other.snapshot()["notifications"]))

    def test_queue_assignment_turn_delay_and_own_profile(self):
        self.set_up_accounts()
        self.assertIsNone(self.portal.snapshot()["patient"]["consultation_room"])
        self.assertTrue(self.agent.dispatch("assign_visit", patient_id=1, doctor_id=1, room="Test Room 12")["ok"])
        assigned = self.portal.snapshot()["patient"]
        self.assertEqual((assigned["assigned_doctor"], assigned["consultation_room"]), ("Demo Doctor", "Test Room 12"))
        self.agent.dispatch("availability_changed", doctor_id=1, available=False)
        self.assertIsNone(self.portal.snapshot()["estimated_wait"])
        self.assertTrue(any("delay" in note["message"] for note in self.portal.snapshot()["notifications"]))
        self.agent.dispatch("availability_changed", doctor_id=1, available=True)
        self.assertTrue(self.agent.dispatch("start_next", expected_patient_id=1)["ok"])
        self.assertTrue(any("consultation turn" in note["message"] and "Test Room 12" in note["message"]
                            for note in self.portal.snapshot()["notifications"]))
        self.assertFalse(any("Test Room 12" in note["message"] for note in self.other.snapshot()["notifications"]))

        identity = assigned["assigned_id"]
        self.assertTrue(self.portal.update_profile("", date(2000, 6, 15), None, "0700000000"))
        self.assertFalse(self.portal.update_profile("Updated Synthetic Name", date(2001, 5, 1), "Female", "+94700000001"))
        updated = self.portal.snapshot()
        self.assertEqual((updated["patient"]["name"], updated["patient"]["assigned_id"]),
                         ("Updated Synthetic Name", identity))
        self.assertEqual(updated["profile"]["gender"], "Female")
        self.assertNotEqual(self.other.snapshot()["patient"]["name"], updated["patient"]["name"])

    def test_patient_appointment_change_controls(self):
        self.set_up_accounts()
        self.assertTrue(self.agent.dispatch("book", patient_id=1, doctor_id=1, slot=self.slot)["ok"])
        booked = self.portal.snapshot()["appointments"][0]
        appointment_id = booked["id"]
        app = AppTest.from_file("app.py", default_timeout=15).run()
        app.text_input[0].set_value("P0001")
        app.text_input[1].set_value("first demo passphrase")
        self.click(app, "Sign in")
        app.get("pills")[0].set_value("Clinic Appointments").run()
        app.button(key=f"reschedule_{appointment_id}_check").click().run()
        self.click(app, "Confirm clinic request")
        self.assertTrue(any("Request sent" in item.value for item in app.success))
        request = self.agent.pending_requests()[0]
        self.assertEqual(request["appointment_id"], appointment_id)
        self.assertTrue(self.agent.dispatch("approve_request", request_id=request["id"])["ok"])

        next(widget for widget in app.radio if widget.label == "Appointment action").set_value("Cancel").run()
        cancel_button = next(widget for widget in app.button if widget.label == "Confirm cancellation")
        self.assertTrue(cancel_button.disabled)
        app.checkbox(key=f"confirm_cancel_{appointment_id}").check().run()
        self.click(app, "Confirm cancellation")
        self.assertTrue(any("Appointment cancelled" in item.value for item in app.success))
        self.assertEqual(self.portal.snapshot()["appointments"][0]["status"], "Cancelled")
        self.assertFalse(app.exception)

    def test_walk_in_repeat_visit_followup_and_clinic_alternatives(self):
        self.set_up_accounts()
        self.assertFalse(self.portal.request_appointment(1, self.slot, confirmed=True)[0])
        self.assertFalse(self.portal.request_followup()[0])
        with self.assertRaises(PermissionError):
            dispatch_staff_event(self.agent, self.first, "priority_changed", patient_id=1, priority="Emergency")
        self.assertTrue(self.agent.dispatch("assign_visit", patient_id=1, doctor_id=1, room="OPD Room 2")["ok"])
        self.assertTrue(self.agent.dispatch("start_next", expected_patient_id=1)["ok"])
        self.assertFalse(self.agent.dispatch("assign_visit", patient_id=2, doctor_id=1,
                                             use_recorded_room=True)["ok"])
        self.assertTrue(self.agent.dispatch("complete_service", expected_patient_id=1)["ok"])
        self.assertTrue(self.agent.dispatch("assign_visit", patient_id=2, doctor_id=1,
                                            use_recorded_room=True)["ok"])
        self.assertEqual(self.other.snapshot()["patient"]["consultation_room"], "OPD Room 2")
        self.assertTrue(self.portal.request_followup("Synthetic follow-up request")[0])
        self.assertFalse(self.portal.request_followup()[0])
        followup = self.agent.pending_followups()[0]
        self.assertIsNone(self.other.clinic_options(authorization_id=followup["id"]))
        self.assertTrue(self.agent.dispatch("authorize_clinic", followup_id=followup["id"], specialty="General")["ok"])
        self.assertTrue(self.portal.clinic_options(authorization_id=followup["id"]))
        self.assertTrue(self.portal.request_appointment(1, self.slot, confirmed=True, authorization_id=followup["id"])[0])
        request = self.agent.pending_requests()[0]
        self.assertTrue(self.agent.dispatch("approve_request", request_id=request["id"])["ok"])
        self.assertIn("APT", patient_answer("When is my next clinic appointment?", self.portal.snapshot(), self.portal))
        self.assertIsNone(self.portal.clinic_options(authorization_id=followup["id"]))
        self.agent.dispatch("doctor_added", name="Replacement Doctor", specialty="General")
        self.agent.dispatch("doctor_added", name="Other Clinic", specialty="Other")
        self.agent.dispatch("availability_changed", doctor_id=1, available=False)
        booking = self.portal.snapshot()["appointments"][0]
        self.assertEqual(booking["status"], "Needs review")
        offers = self.portal.clinic_options(appointment_id=booking["id"])
        self.assertEqual({option["doctor"] for option in offers}, {"Replacement Doctor"})
        self.assertTrue(self.agent.dispatch("check_in_patient", patient_id=1, priority="Urgent")["ok"])
        visit = self.portal.snapshot()["patient"]
        self.assertEqual((visit["assigned_id"], visit["token"], visit["priority"]), ("P0001", "T003", "Urgent"))
        self.assertIn("T003", patient_answer("What is my OPD queue token?", self.portal.snapshot(), self.portal))
        self.assertIsNone(visit["consultation_room"])
        with transaction(self.path, write=False) as db:
            self.assertEqual(tuple(db.execute("SELECT token, consultation_room FROM opd_visit_history").fetchone()),
                             (1, "OPD Room 2"))

    def test_staff_referral_form_authorizes_only_selected_patient(self):
        self.set_up_accounts()
        self.assertTrue(create_account("referral-admin", "referral passphrase"))
        app = AppTest.from_file("app.py", default_timeout=15).run()
        app.get("segmented_control")[0].set_value("Medical Staff").run()
        app.selectbox[0].set_value("Administrator").run()
        app.text_input[0].set_value("A0001")
        app.text_input[1].set_value("referral passphrase")
        self.click(app, "Sign in")
        app.sidebar.radio[0].set_value("Appointments").run()
        app.selectbox(key="referral_patient").set_value(2)
        self.click(app, "Authorize clinic referral")
        self.assertTrue(any("Clinic referral authorized" in item.value for item in app.success))
        self.assertFalse(self.portal.snapshot()["authorizations"])
        authorization = self.other.snapshot()["authorizations"][0]
        self.assertEqual((authorization["specialty"], authorization["status"]), ("General", "Authorized"))

    def test_registration_validates_future_birth_date_and_contact(self):
        identifier, errors = create_patient_account(
            self.path, "new-patient", "Synthetic Patient", "registration passphrase",
            date_of_birth=date.today() + timedelta(days=1), contact_number="invalid +94 number",
            confirmation="different passphrase",
        )
        self.assertIsNone(identifier)
        self.assertEqual(set(errors), {"date_of_birth", "contact_number", "confirmation"})
        self.assertFalse(self.path.exists())

    def test_patient_password_minimum_is_four_characters(self):
        identifier, errors = create_patient_account(
            self.path, "short-password", "Synthetic Patient", "four",
            date_of_birth=date(2000, 6, 15), contact_number="0700000000", confirmation="four",
        )
        self.assertEqual(identifier, "P0001")
        self.assertFalse(errors)
        identifier, errors = create_patient_account(
            self.path, "too-short", "Synthetic Patient", "abc",
            date_of_birth=date(2000, 6, 15), contact_number="0700000000", confirmation="abc",
        )
        self.assertIsNone(identifier)
        self.assertEqual(errors["password"], "Use a password with 4–256 characters.")

    def test_legacy_profile_fields_migrate_without_changing_identity(self):
        identifier, errors = create_patient_account(
            self.path, "legacy-patient", "Synthetic Patient", "legacy passphrase",
            date_of_birth=date(2000, 6, 15), contact_number="0700000000", confirmation="legacy passphrase",
        )
        self.assertEqual(identifier, "P0001")
        self.assertFalse(errors)
        with closing(sqlite3.connect(self.path)) as db, db:
            for field in ("date_of_birth", "gender", "contact_number"):
                db.execute(f"ALTER TABLE patient_accounts DROP COLUMN {field}")
            old_account = db.execute("SELECT id, username, patient_id, salt, digest FROM patient_accounts").fetchone()
        account = authenticate("patient", identifier, "legacy passphrase", self.path)
        self.assertEqual(account.assigned_id, identifier)
        with transaction(self.path, write=False) as db:
            self.assertEqual(tuple(db.execute("SELECT id, username, patient_id, salt, digest FROM patient_accounts").fetchone()),
                             old_account)
            profile = db.execute("SELECT date_of_birth, gender, contact_number FROM patient_accounts").fetchone()
            self.assertEqual(tuple(profile), (None, None, None))
        self.assertFalse(HospitalAgent(self.path).snapshot()["queue"])

    def test_patient_signup_and_staff_controls_hidden(self):
        app = AppTest.from_file("app.py", default_timeout=15).run()
        self.assertIsNotNone(authenticate("administrator", "Admin", "admin"))
        app.get("segmented_control")[0].set_value("Medical Staff").run()
        self.assertEqual([button.label for button in app.button], ["Sign in", "Create an account"])
        app.selectbox[0].set_value("Administrator").run()
        self.click(app, "Create an account")
        self.assertIn("Medical Staff registration", [heading.value for heading in app.subheader])
        self.assertEqual([button.label for button in app.button], ["Back to sign in"])
        self.assertFalse(app.text_input)
        self.assertTrue(self.auth_path.exists())
        self.click(app, "Back to sign in")
        app.get("segmented_control")[0].set_value("Patient").run()
        self.click(app, "Create an account")
        self.assertIn("Full name *", [field.label for field in app.text_input])
        self.assertIn("Gender (optional)", [field.label for field in app.selectbox])
        self.assertIn("Return to sign-in", [button.label for button in app.button])
        self.click(app, "Create patient account")
        self.assertEqual(
            {message.value for message in app.error},
            {"Enter your full name.", "Enter your date of birth.", "Enter your contact number.",
             "Choose a username.", "Enter a password.", "Re-enter your password."},
        )
        for widget, value in zip(app.text_input, (
            "Fictional Patient", "+94 70 000 0000", "demo-patient", "patient passphrase", "patient passphrase"
        )):
            widget.set_value(value)
        app.date_input[0].set_value(date(2000, 6, 15))
        self.click(app, "Create patient account")
        self.assertFalse(app.exception)
        self.assertIn("Patient workspace", [title.value for title in app.title])
        self.assertFalse(app.sidebar.radio)
        self.assertTrue({"Patient & Queue", "Agent Control Center", "Rule Base & Decision Trace"}
                        .isdisjoint(title.value for title in app.title))
        app.get("pills")[0].set_value("AI Assistant").run()
        app.chat_input[0].set_value("What's my queue token?").run()
        self.assertIn("hospital staff check you in", app.chat_message[-1].markdown[0].value)
        self.assertTrue(any("P0001" in caption.value for caption in app.sidebar.caption))
        self.assertFalse(HospitalAgent(self.path).snapshot()["queue"])
        account = authenticate("patient", "p0001", "patient passphrase", self.path)
        portal = PatientPortal(self.path, account)
        self.assertIsNone(portal.snapshot()["patient"]["token"])
        agent = HospitalAgent(self.path)
        self.assertTrue(agent.dispatch("check_in_patient", patient_id=1, priority="Urgent")["ok"])
        self.assertFalse(agent.dispatch("check_in_patient", patient_id=1, priority="Urgent")["ok"])
        patient = portal.snapshot()["patient"]
        self.assertEqual((patient["assigned_id"], patient["token"], patient["queue_position"]),
                         ("P0001", "T001", 1))
        self.click(app, "Sign out")
        self.assertEqual(app.subheader[-1].value, "Welcome back")
        self.assertFalse(app.chat_message)
        with transaction(self.path, write=False) as db:
            account = db.execute("SELECT * FROM patient_accounts").fetchone()
            self.assertNotEqual(account["digest"], b"patient passphrase")
            self.assertEqual(account["date_of_birth"], "2000-06-15")
            self.assertIsNone(account["gender"])
            self.assertEqual(account["contact_number"], "+94700000000")
            self.assertEqual(account["patient_id"], 1)

