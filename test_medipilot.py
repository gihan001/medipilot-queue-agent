"""Exercise the real Streamlit pages against temporary local data."""
from datetime import datetime
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from agent import HospitalAgent
from assistant import answer
from demo import load_demo
from staff_auth import create_account, verify, register_staff, connect
from contextlib import closing


class MediPilotTests(unittest.TestCase):
    def setUp(self):
        directory = Path(self.enterContext(TemporaryDirectory()))
        self.path = directory / "hospital.db"
        self.auth_path = directory / "staff.db"
        self.enterContext(patch.dict(os.environ, {
            "MEDIPILOT_DB_PATH": str(self.path),
            "MEDIPILOT_AUTH_PATH": str(self.auth_path),
        }))

    def test_demo_staff_activation(self):
        load_demo(HospitalAgent(self.path))
        password = "temporary test password"
        create_account("original", password)
        register_staff("nurse", "Example Nurse", "General", "example", password, password)
        app = AppTest.from_file("app.py", default_timeout=20).run()
        self.assertFalse(any("Demo" in b.label for b in app.button))
        app.get("segmented_control")[0].set_value("Medical Staff").run()
        for role in ("Doctor", "Nurse"):
            app.selectbox[0].set_value(role).run()
            self.assertFalse(any("Demo" in b.label for b in app.button))
        app.selectbox[0].set_value("Administrator").run()
        app.button(key="demo_administrator").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(app.session_state["account_session"]["account"].role, "administrator")
        folder = Path(app.session_state["demo_directory"].name)
        self.assertEqual(HospitalAgent(folder / "hospital.db").snapshot()["patients"],
                         HospitalAgent(self.path).snapshot()["patients"])
        app.sidebar.radio[0].set_value("Staff approvals").run()
        self.click(app, "Approve staff account")
        self.assertTrue(any("original account can now sign in" in msg.value for msg in app.success))
        self.assertFalse(app.exception)
        self.click(app, "Sign out")
        self.assertFalse(folder.exists())
        with closing(connect()) as db:
            self.assertEqual(db.execute("SELECT approved FROM clinical_staff").fetchone()[0], 1)
        app.get("segmented_control")[0].set_value("Medical Staff").run()
        app.selectbox[0].set_value("Nurse").run()
        app.text_input[0].set_value("example")
        app.text_input[1].set_value(password)
        self.click(app, "Sign in")
        self.assertIn("Nurse Dashboard", [title.value for title in app.title])
        self.assertTrue(verify("original", password))

    def test_staff_workflow_and_labs(self):
        self.assertTrue(create_account("demo-staff", "local demo passphrase"))
        app = AppTest.from_file("app.py", default_timeout=15).run()
        self.assertFalse(app.exception)
        self.assertFalse(self.path.exists())
        app.get("segmented_control")[0].set_value("Medical Staff").run()
        app.selectbox[0].set_value("Administrator").run()
        self.assertEqual(app.subheader[-1].value, "Welcome back")
        self.assertEqual([button.label for button in app.button], ["Sign in", "Sign in as Demo Administrator", "Create an account"])
        app.text_input[0].set_value("demo-staff")
        app.text_input[1].set_value("incorrect password")
        app.button[0].click().run()
        self.assertTrue(app.error)
        app.text_input[0].set_value("demo-staff")
        app.text_input[1].set_value("local demo passphrase")
        app.button[0].click().run()
        self.assertFalse(app.exception)
        self.assertIn("Administrator Dashboard", [title.value for title in app.title])
        self.assertNotIn("Load fictional demo", [button.label for button in app.button])
        self.assertTrue(load_demo(HospitalAgent(self.path))["ok"])
        app.run()
        self.assertFalse(any("DeltaGenerator" in element.value for element in app.markdown))
        self.assertTrue(any("T003" in item.value for item in app.markdown))
        self.assertTrue(any(item.value.startswith("Historical decision #") for item in app.caption))
        fact_tables = [item.value for item in app.dataframe if list(item.value.columns) == ["Fact", "Value"]]
        self.assertTrue(any("Consultation in progress" in list(frame["Fact"]) for frame in fact_tables))

        app.sidebar.radio[0].set_value("AI Assistant").run()
        app.chat_input[0].set_value("Who is next?").run()
        self.assertFalse(app.exception)
        self.assertIn("Q07", app.chat_message[-1].markdown[0].value)
        self.assertIn("T003", app.chat_message[-1].markdown[0].value)
        app.checkbox[0].check()
        app.chat_input[0].set_value("Check appointment conflicts").run()
        self.assertIn("A03", app.chat_message[-1].markdown[0].value)

        app.sidebar.radio[0].set_value("Agent Simulation Lab").run()
        self.click(app, "Next event")
        self.assertFalse(app.exception)
        self.assertTrue(any(item.value.startswith("Recorded simulation decision #") for item in app.caption))
        self.assertIn("**Applied rules**", [item.value for item in app.markdown])
        advanced = next(item for item in app.get("expander") if item.label == "Advanced Details")
        self.assertFalse(advanced.proto.expanded)
        self.assertTrue(advanced.get("json"))
        self.assertEqual(len(app.json), len(advanced.get("json")))
        next(field for field in app.selectbox if field.label == "Scenario").set_value("Double-booking conflict").run()
        self.click(app, "Next event")
        self.assertTrue(any("Available date and time" in frame.value.columns for frame in app.dataframe))
        app.sidebar.radio[0].set_value("Evaluation Lab").run()
        self.click(app, "Run repeatable appointment experiment")
        self.assertIn("8/8", [item.value for item in app.metric])
        for name in ("Appointments", "Patient & Queue", "Doctors & Availability", "Rule Base & Decision Trace"):
            app.sidebar.radio[0].set_value(name).run()
            self.assertFalse(app.exception)
        self.click(app, "Sign out")
        self.assertEqual(app.subheader[-1].value, "Welcome back")
        self.assertFalse(app.sidebar.radio)

    def test_appointment_answers_use_rules_without_writes(self):
        agent = HospitalAgent(self.path, clock=lambda: datetime(2030, 1, 1, 8))
        agent.dispatch("patient_arrival", name="A", priority="Routine")
        agent.dispatch("doctor_added", name="Doctor A", specialty="General")
        request = dict(patient_id=1, doctor_id=1, slot="2030-01-01 09:00")
        agent.dispatch("book", **request)
        before = agent.snapshot()
        reply = answer("Find alternatives", before, request, agent.preview_appointment)
        self.assertIn("A03", reply)
        self.assertIn("A04", reply)
        self.assertIn("A08", reply)
        self.assertIn("09:15", reply)
        self.assertEqual(agent.snapshot(), before)

    def test_authentication_throttles_and_account_is_singleton(self):
        self.assertTrue(create_account("staff", "my local passphrase"))
        self.assertFalse(create_account("other", "another passphrase"))
        self.assertNotIn(b"my local passphrase", self.auth_path.read_bytes())
        with patch("staff_auth.time", return_value=100):
            for _ in range(5):
                self.assertFalse(verify("staff", "incorrect password"))
            self.assertFalse(verify("staff", "my local passphrase"))
        with patch("staff_auth.time", return_value=131):
            self.assertTrue(verify("staff", "my local passphrase"))

    def test_stale_token_cannot_start_different_consultation(self):
        agent = HospitalAgent(self.path)
        agent.dispatch("doctor_added", name="Doctor A", specialty="General")
        agent.dispatch("patient_arrival", name="Routine A", priority="Routine")
        agent.dispatch("patient_arrival", name="Urgent B", priority="Urgent")
        self.assertFalse(agent.dispatch("start_next", expected_patient_id=1)["ok"])
        self.assertTrue(agent.dispatch("start_next", expected_patient_id=2)["ok"])
        self.assertFalse(agent.dispatch("complete_service", expected_patient_id=1)["ok"])

    @staticmethod
    def click(app, label):
        next(button for button in app.button if button.label == label).click().run()

