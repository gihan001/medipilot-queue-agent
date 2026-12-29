"""Repeatable discrete-event experiment using identical arrivals and service times."""
from rules import queue_key

SCENARIO = [
    {"id":1,"priority":"Routine","arrival_time":0},
    {"id":2,"priority":"Routine","arrival_time":1},
    {"id":3,"priority":"Urgent","arrival_time":2},
    {"id":4,"priority":"Emergency","arrival_time":4},
    {"id":5,"priority":"Routine","arrival_time":6},
    {"id":6,"priority":"Urgent","arrival_time":12},
    {"id":7,"priority":"Emergency","arrival_time":18},
    {"id":8,"priority":"Routine","arrival_time":23},
]

def simulate(patients, service_minutes=10, intelligent=True):
    if service_minutes<=0: raise ValueError("Service time must be positive")
    pending=[dict(p) for p in patients]
    clock=0; result=[]
    while pending:
        waiting=[p for p in pending if p["arrival_time"]<=clock]
        if not waiting:
            clock=min(p["arrival_time"] for p in pending)
            waiting=[p for p in pending if p["arrival_time"]<=clock]
        p=min(waiting,key=queue_key if intelligent else lambda p:(p["arrival_time"],p["id"]))
        pending.remove(p)
        result.append({"Patient":p["id"],"Priority":p["priority"],"Arrival":p["arrival_time"],"Start":clock,"Wait (min)":clock-p["arrival_time"],"Finish":clock+service_minutes})
        clock+=service_minutes
    return result

def evaluate(patients=SCENARIO, service_minutes=10):
    details=[]; summary=[]
    for method, intelligent in [("FCFS",False),("Rule-based agent",True)]:
        result=simulate(patients,service_minutes,intelligent)
        details.extend([dict(r,Method=method) for r in result])
        for priority in ["Emergency","Urgent","Routine","All"]:
            waits=[r["Wait (min)"] for r in result if priority=="All" or r["Priority"]==priority]
            summary.append({"Method":method,"Priority":priority,"Count":len(waits),"Average wait":round(sum(waits)/len(waits),2) if waits else None,"Maximum wait":max(waits) if waits else None})
    return summary, details

def evaluate_appointment_events():
    """Observe controlled appointment outcomes through the same live agent."""
    from tempfile import TemporaryDirectory
    from pathlib import Path
    from datetime import datetime
    from time import perf_counter
    from agent import HospitalAgent
    with TemporaryDirectory() as temp:
        a=HospitalAgent(Path(temp)/"experiment.db",clock=lambda:datetime(2030,1,1,8))
        for n in ("P1","P2"): a.dispatch("patient_arrival",name=n,priority="Routine")
        for n in ("D1","D2"): a.dispatch("doctor_added",name=n,specialty="General")
        slot="2030-01-01 09:00"
        results=[]
        def record(name,event,expected,**kwargs):
            t=perf_counter()
            response=a.dispatch(event,**kwargs)
            elapsed=(perf_counter()-t)*1000
            outcome=expected(response,a.snapshot())
            results.append({"Scenario":name,"Observed":response["message"],"Alternatives":len(response["options"]),"Event processing (ms)":round(elapsed,2),"Pass":bool(outcome)})
        record("Valid booking","book",lambda r,s:r["ok"] and len(s["appointments"])==1,patient_id=1,doctor_id=1,slot=slot)
        record("Doctor conflict","book",lambda r,s:not r["ok"] and bool(r["options"]),patient_id=2,doctor_id=1,slot=slot)
        record("Patient conflict","book",lambda r,s:not r["ok"] and bool(r["options"]),patient_id=1,doctor_id=2,slot=slot)
        record("Doctor unavailable","availability_changed",lambda r,s:s["appointments"][0]["status"]=="Needs review",doctor_id=1,available=False)
        record("Recommend alternative","recommend",lambda r,s:r["ok"] and r["options"][0]["doctor_id"]==2,patient_id=1,doctor_id=1,slot=slot,appointment_id=1)
        record("Reschedule","reschedule",lambda r,s:r["ok"] and s["appointments"][0]["doctor_id"]==2,patient_id=1,doctor_id=2,slot=slot,appointment_id=1)
        record("Cancel","cancel",lambda r,s:r["ok"] and s["appointments"][0]["status"]=="Cancelled",appointment_id=1)
        record("Reuse released slot","book",lambda r,s:r["ok"],patient_id=2,doctor_id=2,slot=slot)
        return results
