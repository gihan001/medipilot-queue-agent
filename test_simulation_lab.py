import unittest
from simulation_lab import SCENARIOS, run_scenario


class SimulationTests(unittest.TestCase):
    def test_every_scenario_has_real_trace_and_is_repeatable(self):
        for name, scenario in SCENARIOS.items():
            with self.subTest(name=name):
                records = run_scenario(name)
                self.assertEqual(len(records), len(scenario["steps"]))
                self.assertEqual(records, run_scenario(name))
                for record in records:
                    self.assertTrue(record["trace"])
                    self.assertTrue(all(d["event"] == record["event"] for d in record["trace"]))
                    prior = max((d["id"] for d in record["before"]["decisions"]), default=0)
                    self.assertTrue(all(d["id"] > prior for d in record["trace"]))

    def test_emergency_and_non_preemption(self):
        records = run_scenario("Emergency arrival changes queue")
        self.assertEqual(records[0]["after"]["queue"][0]["priority"], "Emergency")
        self.assertEqual(records[1]["response"]["ok"], True)
        self.assertEqual(next(p["name"] for p in records[2]["after"]["patients"]
                              if p["status"] == "In service"), "Emergency C")
        self.assertTrue(any(d["fired_rule"] == "Q05" for d in records[2]["trace"]))
        self.assertEqual(records[3]["after"]["queue"][0]["name"], "Emergency D")

    def test_doctor_unavailable_and_staff_confirmed_recovery(self):
        records = run_scenario("Doctor becomes unavailable")
        self.assertEqual(records[0]["after"]["appointments"][0]["status"], "Needs review")
        self.assertTrue(any(d["fired_rule"] == "A06" for d in records[0]["trace"]))
        self.assertTrue(all(x["doctor_id"] == 2 for x in records[1]["response"]["options"]))
        self.assertEqual(records[1]["after"]["appointments"][0]["doctor_id"], 1)
        self.assertEqual(records[2]["after"]["appointments"][0]["doctor_id"], 2)
        self.assertEqual(records[2]["after"]["appointments"][0]["status"], "Booked")

    def test_conflict_and_alternative(self):
        records = run_scenario("Double-booking conflict")
        self.assertFalse(records[0]["response"]["ok"])
        self.assertTrue(any(d["fired_rule"] == "A03" for d in records[0]["trace"]))
        self.assertEqual(len(records[0]["after"]["appointments"]), 1)
        self.assertEqual(records[0]["response"]["options"][0]["slot"], "2030-01-01 09:15")
        self.assertTrue(records[1]["response"]["ok"])
        self.assertEqual(len(records[1]["after"]["appointments"]), 2)

    def test_no_doctor_blocks_service(self):
        records = run_scenario("No doctor available")
        self.assertFalse(records[1]["response"]["ok"])
        self.assertTrue(any(d["fired_rule"] == "Q06" for d in records[1]["trace"]))
        self.assertTrue(records[3]["response"]["ok"])


if __name__ == "__main__":
    unittest.main()
