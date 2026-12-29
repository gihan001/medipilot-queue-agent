"""Populate an empty database with fictional cases; no real patient data."""
from datetime import timedelta
from appointment_agent import OPEN_HOUR

def load_demo(agent):
    if any(agent.snapshot()[key] for key in ("patients","doctors","appointments")):
        return {"ok":False,"message":"Demo data can only be loaded into an empty database.","options":[]}
    for name in ("Dr Demo A","Dr Demo B"):
        agent.dispatch("doctor_added",name=name,specialty="General Medicine")
    for name,priority in [("Demo Patient 01","Routine"),("Demo Patient 02","Urgent"),("Demo Patient 03","Emergency"),("Demo Patient 04","Routine")]:
        agent.dispatch("patient_arrival",name=name,priority=priority)
    snap=agent.snapshot()
    slot=(agent.clock()+timedelta(days=1)).replace(hour=OPEN_HOUR,minute=0,second=0,microsecond=0).strftime("%Y-%m-%d %H:%M")
    agent.dispatch("book",patient_id=snap["patients"][0]["id"],doctor_id=snap["doctors"][0]["id"],slot=slot)
    return {"ok":True,"message":"Demo cases loaded. Try making Dr Demo A unavailable.","options":[]}
