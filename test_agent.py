import tempfile
import unittest
from pathlib import Path
from datetime import datetime
from agent import HospitalAgent
from evaluation import evaluate, simulate, SCENARIO
from rules import infer

class AgentTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.agent=HospitalAgent(Path(self.tmp.name)/"test.db",clock=lambda:datetime(2030,1,1,8))
        self.addCleanup(self.tmp.cleanup)
        self.slot="2030-01-01 09:00"
    def act(self,event,**data): return self.agent.dispatch(event,**data)
    def patient(self,name,priority="Routine"):
        self.assertTrue(self.act("patient_arrival",name=name,priority=priority)["ok"])
        return self.agent.snapshot()["patients"][-1]["id"]
    def doctor(self,name,specialty="General"):
        self.act("doctor_added",name=name,specialty=specialty)
        return self.agent.snapshot()["doctors"][-1]["id"]
    def book(self,p,d,slot=None):
        return self.act("book",patient_id=p,doctor_id=d,slot=slot or self.slot)
    def test_priority_and_tie(self):
        a=self.patient("A"); b=self.patient("B","Urgent"); c=self.patient("C","Emergency"); d=self.patient("D","Emergency")
        self.assertEqual([p["id"] for p in self.agent.snapshot()["queue"]],[c,d,b,a])
        self.assertTrue(any("Q04" in x["fired_rule"] for x in self.agent.snapshot()["decisions"]))
    def test_priority_change(self):
        a=self.patient("A"); b=self.patient("B","Urgent")
        self.act("priority_changed",patient_id=a,priority="Emergency")
        self.assertEqual(self.agent.snapshot()["queue"][0]["id"],a)
    def test_no_doctor(self):
        self.patient("A")
        self.assertFalse(self.act("start_next")["ok"])
    def test_non_preemption_and_completion(self):
        a=self.patient("A"); self.doctor("D")
        self.assertTrue(self.act("start_next")["ok"])
        b=self.patient("B","Emergency")
        self.assertFalse(self.act("start_next")["ok"])
        self.assertTrue(self.act("complete_service")["ok"])
        self.assertTrue(self.act("start_next")["ok"])
        self.assertEqual(next(p["id"] for p in self.agent.snapshot()["patients"] if p["status"]=="In service"),b)
    def test_doctor_conflict_and_alternative(self):
        a=self.patient("A"); b=self.patient("B"); d=self.doctor("D")
        self.assertTrue(self.book(a,d)["ok"])
        response=self.book(b,d)
        self.assertFalse(response["ok"]); self.assertTrue(response["options"])
        self.assertNotEqual(response["options"][0]["slot"],self.slot)
        self.assertEqual(len(self.agent.snapshot()["appointments"]),1)
    def test_patient_conflict(self):
        a=self.patient("A"); d=self.doctor("D"); e=self.doctor("E")
        self.book(a,d); self.assertFalse(self.book(a,e)["ok"])
    def test_cancel_releases(self):
        a=self.patient("A"); b=self.patient("B"); d=self.doctor("D")
        self.book(a,d); self.act("cancel",appointment_id=1); self.assertTrue(self.book(b,d)["ok"])
    def test_invalid_and_off_grid_slot(self):
        a=self.patient("A"); d=self.doctor("D")
        for slot in ["2030-01-01 09:07","2030-01-01 07:00","bad","2030-01-01 17:00"]:
            self.assertFalse(self.book(a,d,slot)["ok"])
    def test_availability_monitor_and_reschedule(self):
        a=self.patient("A"); d=self.doctor("D"); e=self.doctor("E"); self.doctor("Other","Other")
        self.book(a,d); self.act("availability_changed",doctor_id=d,available=False)
        self.assertEqual(self.agent.snapshot()["appointments"][0]["status"],"Needs review")
        resp=self.act("recommend",patient_id=a,doctor_id=d,slot=self.slot,appointment_id=1)
        self.assertTrue(resp["options"]); self.assertTrue(all(x["doctor_id"]==e for x in resp["options"]))
        self.assertTrue(self.act("reschedule",patient_id=a,doctor_id=e,slot=self.slot,appointment_id=1)["ok"])
        self.assertEqual(self.agent.snapshot()["appointments"][0]["doctor_id"],e)
    def test_no_alternative(self):
        a=self.patient("A"); d=self.doctor("D"); self.act("availability_changed",doctor_id=d,available=False)
        self.assertEqual(self.book(a,d)["options"],[])
    def test_inference_conflict_resolution(self):
        f={"valid":True,"available":False,"doctor_busy":True,"patient_busy":True}
        rule,matches=infer("booking",f)
        self.assertEqual(rule.id,"A02")
        self.assertEqual(matches,["A02","A03","A04","A05"])
    def test_persisted_trace(self):
        self.patient("A")
        self.assertTrue(self.agent.snapshot()["decisions"])
        reopened=HospitalAgent(self.agent.path)
        self.assertEqual(len(reopened.snapshot()["queue"]),1)
    def test_evaluation(self):
        summary,details=evaluate()
        vals={(s["Method"],s["Priority"]):s["Average wait"] for s in summary}
        self.assertLess(vals[("Rule-based agent","Emergency")],vals[("FCFS","Emergency")])
        self.assertEqual(len(details),2*len(SCENARIO))
        self.assertTrue(all(r["Start"]>=r["Arrival"] for r in details))
        self.assertEqual(simulate([]),[])

if __name__=="__main__": unittest.main(verbosity=2)
