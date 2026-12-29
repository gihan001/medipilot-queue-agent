"""Explicit knowledge base: ordered production rules and conflict resolution."""
from dataclasses import dataclass
from typing import Callable

PRIORITY = {"Emergency": 0, "Urgent": 1, "Routine": 2}

def queue_key(p):
    rule, _ = infer("queue", p)
    token = p["visit_token"] if "visit_token" in p.keys() else p["id"]
    return {"Q01":0,"Q02":1,"Q03":2}[rule.id], p["arrival_time"], token or p["id"]

@dataclass(frozen=True)
class Rule:
    id: str
    group: str
    salience: int
    condition: str
    action: str
    matches: Callable

RULES = [
    Rule("Q01","queue",100,"Staff priority is Emergency","Rank as emergency",lambda f:f["priority"]=="Emergency"),
    Rule("Q02","queue",100,"Staff priority is Urgent","Rank as urgent",lambda f:f["priority"]=="Urgent"),
    Rule("Q03","queue",100,"Staff priority is Routine","Rank as routine",lambda f:f["priority"]=="Routine"),
    Rule("Q04","tie",90,"Multiple patients share a priority","Earlier arrival wins; then lower token ID",lambda f:f["same_priority"]>1),
    Rule("Q05","service",120,"A consultation is already in progress","Keep current patient; do not interrupt",lambda f:f["busy"]),
    Rule("Q06","service",110,"No doctor is available","Pause new service and flag staff",lambda f:not f["doctor_available"]),
    Rule("Q07","service",100,"A patient is waiting","Select highest-ranked patient",lambda f:f["waiting"]>0),
    Rule("Q08","service",0,"No higher service rule matches","No patient to call",lambda f:True),
    Rule("A01","booking",150,"Invalid patient, doctor or slot","Reject invalid request",lambda f:not f["valid"]),
    Rule("A02","booking",140,"Doctor unavailable","Recommend available equivalent-specialty slots",lambda f:not f["available"]),
    Rule("A03","booking",130,"Doctor slot already booked","Recommend free slots",lambda f:f["doctor_busy"]),
    Rule("A04","booking",125,"Patient already booked at that time","Recommend conflict-free slots",lambda f:f["patient_busy"]),
    Rule("A05","booking",0,"All higher-priority constraints pass","Book requested slot",lambda f:True),
    Rule("A06","monitor",100,"Future booking has an unavailable doctor","Flag Needs review; suggest alternatives",lambda f:not f["available"]),
    Rule("A08","recommend",100,"Equivalent specialty, available doctor, free future slot","Recommend earliest slot (prefer original doctor on ties)",lambda f:f["eligible"]),
]

def infer(group, facts):
    """Build conflict set, choose highest salience; rule ID resolves exact ties."""
    matched = sorted((r for r in RULES if r.group==group and r.matches(facts)),
                     key=lambda r:(-r.salience,r.id))
    return (matched[0] if matched else None, [r.id for r in matched])

def catalogue():
    return [{"ID":r.id,"Stage":r.group,"Salience":r.salience,"IF":r.condition,"THEN":r.action} for r in RULES]
