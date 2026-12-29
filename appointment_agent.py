"""Appointment perception and candidate generation; no database writes here."""
from datetime import datetime, timedelta
from rules import infer

SLOT_MINUTES = 15
OPEN_HOUR, CLOSE_HOUR = 9, 17

def parse_time(value):
    try:
        t = datetime.strptime(value, "%Y-%m-%d %H:%M")
        return t if t.strftime("%Y-%m-%d %H:%M")==value else None
    except (TypeError,ValueError):
        return None

def valid_slot(value, now):
    t = parse_time(value)
    return bool(t and t > now and OPEN_HOUR <= t.hour < CLOSE_HOUR and t.minute % SLOT_MINUTES == 0)

def booking_facts(c, patient_id,doctor_id,slot,now,exclude=None):
    patient=c.execute("SELECT id FROM patients WHERE id=?",(patient_id,)).fetchone()
    doctor=c.execute("SELECT * FROM doctors WHERE id=?",(doctor_id,)).fetchone()
    def busy(column, ident):
        return bool(c.execute(f"SELECT 1 FROM appointments WHERE {column}=? AND appointment_time=? AND status='Booked' AND id!=?",(ident,slot,exclude or -1)).fetchone())
    return {"patient_id":patient_id,"doctor_id":doctor_id,"slot":slot,
            "valid":bool(patient and doctor and valid_slot(slot,now)),
            "available":bool(doctor and doctor["available"]),
            "doctor_busy":busy("doctor_id",doctor_id),"patient_busy":busy("patient_id",patient_id)}

def recommend(c, patient_id, doctor_id, requested, now, exclude=None, limit=5):
    doctor=c.execute("SELECT * FROM doctors WHERE id=?",(doctor_id,)).fetchone()
    if not doctor or not c.execute("SELECT 1 FROM patients WHERE id=?",(patient_id,)).fetchone(): return []
    doctors=c.execute("SELECT * FROM doctors WHERE available=1 AND lower(specialty)=lower(?) ORDER BY id",(doctor["specialty"],)).fetchall()
    base=max(parse_time(requested) or now, now)
    day=base.replace(hour=OPEN_HOUR,minute=0,second=0,microsecond=0)
    candidates=[]
    booked={(r["doctor_id"],r["appointment_time"]) for r in c.execute("SELECT doctor_id, appointment_time FROM appointments WHERE status='Booked' AND id!=?",(exclude or -1,))}
    patient_slots={r[0] for r in c.execute("SELECT appointment_time FROM appointments WHERE patient_id=? AND status='Booked' AND id!=?",(patient_id,exclude or -1))}
    for d in range(7):
        start=day+timedelta(days=d)
        for m in range(0,(CLOSE_HOUR-OPEN_HOUR)*60,SLOT_MINUTES):
            t=start+timedelta(minutes=m)
            if t<base or t<=now: continue
            slot=t.strftime("%Y-%m-%d %H:%M")
            if slot in patient_slots: continue
            for doc in doctors:
                if (doc["id"],slot) not in booked:
                    candidates.append({"doctor_id":doc["id"],"doctor":doc["name"],"slot":slot,
                       "reason":"A08: available, same specialty, future slot, no doctor/patient conflict"})
        if len(candidates)>=limit: break
    return sorted(candidates,key=lambda x:(x["slot"],x["doctor_id"]!=doctor_id,x["doctor_id"]))[:limit]

def inspect_booking(connection, patient_id, doctor_id, slot, now, appointment_id=None):
    """Return rule results and ranked candidates without changing records."""
    facts = booking_facts(connection, patient_id, doctor_id, slot, now, appointment_id)
    rule, matched = infer("booking", facts)
    options = recommend(connection, patient_id, doctor_id, slot, now, appointment_id)
    recommendation, _ = infer("recommend", {"eligible": bool(options)})
    return {"rule": rule, "matched": matched, "options": options,
            "recommendation": recommendation}

def appointment_reference(appointment_id):
    return f"APT{appointment_id:04}"
