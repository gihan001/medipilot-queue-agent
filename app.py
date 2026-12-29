import streamlit as st
import pandas as pd
import json
import os
from datetime import timedelta, time
from agent import HospitalAgent
from rules import catalogue
from evaluation import evaluate, SCENARIO, evaluate_appointment_events
from simulation_lab import SCENARIOS, run_scenario

from appointment_agent import parse_time
from assistant import answer, service_preview
from database import DB_PATH
from decision_inspector import trace
from staff_auth import (
    DemoHospital, approve_demo_application, approve_staff, demo_approvals_enabled,
    ensure_default_admin, logout, pending_staff, reject_staff, require_account,
    sync_approved_doctors,
)
from staff_permissions import (
    DASHBOARD_TITLES, STAFF_ACCESS_PAGE, STAFF_PAGES, can_dispatch, dispatch_staff_event,
)
from patient_portal import PatientPortal
from patient_workspace import render as render_patient
from ui import PAGES, apply_style, heading, table

st.set_page_config(
    page_title="MediPilot",
    layout="wide",
    menu_items={"About": "MediPilot is an educational prototype. Use fictional data only."},
)
apply_style()
db_path = os.environ.get("MEDIPILOT_DB_PATH", DB_PATH)
demo = st.session_state.get("demo_directory")
if demo is not None:
    db_path = DemoHospital(os.path.join(demo.name, "hospital.db"))
else:
    ensure_default_admin()
account = require_account(db_path)
if demo is not None:
    st.sidebar.info("Demo mode | Staff approvals are permanent. Other changes are temporary."
                    if demo_approvals_enabled() else "Demo mode | Changes are temporary.")
if not st.session_state.get("doctor_roster_ready"):
    sync_approved_doctors(db_path)
    st.session_state["doctor_roster_ready"] = True
if account.role == "patient":
    render_patient(PatientPortal(db_path, account))
    st.stop()
if account.role not in STAFF_PAGES:
    st.stop()

allowed_pages = STAFF_PAGES[account.role]
agent = HospitalAgent(db_path)

def act(event, **data):
    st.session_state["feedback"] = dispatch_staff_event(agent, account, event, **data)
    st.rerun()

def picker(label,items,make_label,key):
    if not items: return None
    ids={i["id"]:make_label(i) for i in items}
    return st.selectbox(label,list(ids),format_func=ids.get,key=key)

with st.sidebar:
    st.title("MediPilot")
    st.caption("Educational prototype · Fictional data only")
    page = st.radio("Workspace", allowed_pages, format_func=lambda name: f"{PAGES.get(name, ':material/group_add:')} {name}")
    st.divider()
    st.text(f"{account.role.title()} · {account.username}")
    st.caption(f"Account ID · {account.assigned_id}")
    if st.button("Sign out", icon=":material/logout:"):
        logout()

if page not in allowed_pages:
    st.error("This workspace is restricted.")
    st.stop()

if page == STAFF_ACCESS_PAGE:
    heading("Staff approvals", "Review each Doctor or Nurse application before approving or rejecting access.")
    live_approval = demo is not None and demo_approvals_enabled()
    if live_approval:
        st.warning("Approving activates the original staff account. It stays active after you sign out.")
    elif demo is not None:
        st.info("Demo only. All decisions are temporary.")
    feedback = st.session_state.pop("staff_review_result", None)
    if feedback:
        saved, message = feedback
        if saved and demo is not None and not live_approval:
            st.info("Demo only. " + message + " The original account is unchanged.")
        elif saved:
            st.success(message)
        else:
            st.warning("This application is no longer pending.")
    applications = pending_staff(db_path)
    if applications:
        table(applications, ["role", "full_name", "assigned_id", "department", "username"])
        application_id = picker(
            "Pending staff account", applications,
            lambda item: f'{item["full_name"]} · {item["role"].title()} · {item["assigned_id"]}',
            "staff_application",
        )
        approve, reject = st.columns(2)
        approving = approve.button("Simulate approval" if demo is not None and not live_approval else "Approve staff account", type="primary", key=f"staff_approval_{application_id}")
        rejecting = not live_approval and reject.button("Simulate rejection" if demo is not None else "Reject staff account", key=f"staff_rejection_{application_id}")
        if approving or rejecting:
            if live_approval and approving:
                saved = approve_demo_application(db_path, application_id)
                message = "Staff account approved. The original account can now sign in."
            elif approving:
                saved = approve_staff(db_path, application_id)
                message = "Staff account approved."
            else:
                saved = reject_staff(db_path, application_id)
                message = "Staff application rejected."
            st.session_state["staff_review_result"] = (saved, message)
            st.rerun()
    else:
        st.caption("No staff accounts are waiting for approval.")
    st.stop()

snap=agent.snapshot()
patients,queue,doctors,appointments,decisions=(snap[k] for k in ("patients","queue","doctors","appointments","decisions"))
busy=next((p for p in patients if p["status"]=="In service"),None)
available=[d for d in doctors if d["available"]]
review=[a for a in appointments if a["status"]=="Needs review"]
feedback=st.session_state.pop("feedback",None)
if feedback:
    if feedback["ok"]:
        st.success(feedback["message"])
    else:
        st.warning(feedback["message"])
    if feedback.get("options"):
        st.session_state["suggestions"]=feedback["options"]
    elif page=="Appointments":
        st.session_state.pop("suggestions",None)

def queue_table():
    table(queue,["queue_position","token","name","priority","arrival_time"])

def state_panel(state):
    q = state["queue"]
    active = next((p for p in state["patients"] if p["status"] == "In service"), None)
    st.write("**In service:**", active["token"] if active else "None")
    st.write("**Waiting queue**")
    table(q, ["queue_position", "token", "name", "priority"])
    st.write("**Doctor availability**")
    table([dict(d, available="Available" if d["available"] else "Unavailable") for d in state["doctors"]],
          ["name", "specialty", "available"])
    st.write("**Appointments**")
    table(state["appointments"], ["patient", "doctor", "appointment_time", "status"])

def my_availability():
    if not can_dispatch(account.role, "set_my_availability"):
        return
    doctor = next((d for d in doctors if d["staff_assigned_id"] == account.assigned_id), None)
    if doctor is None:
        st.warning("No doctor record is linked to your account. Contact an administrator.")
        return
    with st.container(border=True):
        status, control = st.columns([3, 2])
        status.markdown("**My Availability**")
        status.write("Available" if doctor["available"] else "Unavailable")
        label = "Mark Myself Unavailable" if doctor["available"] else "Mark Myself Available"
        if control.button(label, key=f"my_availability_{doctor['available']}", use_container_width=True):
            act("set_my_availability", available=not doctor["available"])
        if doctor["available"]:
            st.caption("Going unavailable flags affected future bookings for review.")

if page=="Agent Control Center":
    heading(DASHBOARD_TITLES[account.role], "Agent Control Center · Review recommendations, queue changes, and reasoning.")
    my_availability()
    facts, selected_rule, matches = service_preview(snap)
    with st.container(border=True):
        decision, observations = st.columns([3, 2], gap="large")
        with decision:
            st.caption("CURRENT SERVICE RECOMMENDATION")
            st.subheader(selected_rule.action)
            st.write(selected_rule.condition)
            st.caption(f"Selected {selected_rule.id} · Salience {selected_rule.salience}")
            if selected_rule.id == "Q07":
                st.write(f'**{queue[0]["token"]}** · {queue[0]["name"]} · {queue[0]["priority"]}')
            if selected_rule.id == "Q06":
                st.warning("Service is paused until a doctor is available.")
        with observations:
            st.markdown("**Observed facts**")
            st.write(f'Consultation in progress · {busy["token"] if busy else "None"}')
            st.write(f'Waiting tokens · {facts["waiting"]}')
            st.write(f'Available doctors · {len(available)} of {len(doctors)}')
            st.markdown("**Matched rules**")
            st.write(", ".join(matches))
    start, complete, monitor = st.columns(3)
    next_id = queue[0]["visit_token"] if queue and selected_rule.id == "Q07" else None
    if can_dispatch(account.role, "start_next") and start.button("Confirm start of next consultation", type="primary", disabled=next_id is None,
                    key=f"start_{next_id}"):
        act("start_next", expected_patient_id=queue[0]["id"], expected_token=next_id)
    active_id = busy["visit_token"] if busy else None
    if can_dispatch(account.role, "complete_service") and complete.button("Complete current consultation", disabled=not busy, key=f"complete_{active_id}"):
        act("complete_service", expected_patient_id=busy["id"], expected_token=active_id)
    if monitor.button("Run monitoring check"):
        act("monitor")
    st.caption("Recommendations use current facts. Monitoring runs after staff events and on request.")
    if review:
        detail = " Open Appointments to assess replacements." if "Appointments" in allowed_pages else ""
        st.warning(f"{len(review)} appointment(s) need staff review.{detail}")

    waiting, activity, inspection = st.tabs(["Waiting queue", "Recorded activity", "Decision inspector"])
    with waiting:
        queue_table()
    with activity:
        st.subheader("Latest recorded actions")
        table(decisions[:12], ["occurred_at","event","fired_rule","action"])
        st.subheader("Queue position changes")
        table([d for d in decisions if d["action"] == "Assign queue position"][:12],
              ["occurred_at","event","fired_rule","result"])
        unavailable = [d for d in doctors if not d["available"]]
        if unavailable:
            st.subheader("Unavailable doctors")
            table(unavailable, ["name", "specialty"])
    with inspection:
        trace(decisions, "control_trace")

elif page=="AI Assistant":
    heading("AI Assistant", "Ask the rule-based agent about the queue, availability, appointments, or recorded decisions.")
    appointment_request = None
    with st.expander("Appointment context"):
        if not patients or not doctors:
            st.caption("Register a fictional patient and doctor to inspect a slot.")
        else:
            active = [a for a in appointments if a["status"] in ("Booked", "Needs review")]
            by_id = {a["id"]: a for a in active}
            reference = st.selectbox(
                "Appointment to review", [None, *by_id],
                format_func=lambda aid: (
                    f'#{aid} · {by_id[aid]["patient"]} · {by_id[aid]["appointment_time"]}'
                    if aid else "New request"
                ),
            )
            existing = by_id.get(reference)
            pid = existing["patient_id"] if existing else picker(
                "Patient", patients, lambda p: f'{p["token"]} · {p["name"]}', "assistant_patient")
            doctor_ids = {doctor["id"]: doctor["name"] for doctor in doctors}
            did = st.selectbox(
                "Doctor", list(doctor_ids),
                index=list(doctor_ids).index(existing["doctor_id"]) if existing else 0,
                format_func=doctor_ids.get, key=f"assistant_doctor_{reference}",
            )
            default = parse_time(existing["appointment_time"]) if existing else None
            default = default or (agent.clock() + timedelta(days=1)).replace(hour=9, minute=0)
            date = st.date_input("Date", default.date(), key=f"assistant_date_{reference}")
            slot_time = st.time_input("Time", default.time(), step=900, key=f"assistant_time_{reference}")
            if st.checkbox("Use this context for appointment questions"):
                appointment_request = dict(patient_id=pid, doctor_id=did,
                                           slot=f"{date:%Y-%m-%d} {slot_time:%H:%M}",
                                           appointment_id=reference)

    history = st.session_state.setdefault("assistant_history", [])
    if history and st.button("Clear conversation"):
        history.clear()
    for role, message in history:
        with st.chat_message(role):
            st.markdown(message)
    prompts = ["Who is next?", "What changed in the queue?", "Which doctors are available?"]
    suggestion = None
    if not history:
        for col, prompt in zip(st.columns(len(prompts)), prompts):
            if col.button(prompt):
                suggestion = prompt
    question = st.chat_input("Ask MediPilot", max_chars=500) or suggestion
    if question and question.strip():
        reply = answer(question.strip(), snap, appointment_request, agent.preview_appointment)
        history.extend([("user", question.strip()), ("assistant", reply)])
        del history[:-40]
        for role, message in history[-2:]:
            with st.chat_message(role):
                st.markdown(message)


elif page=="Agent Simulation Lab":
    st.title("Agent Simulation Lab")
    st.caption("Interactive event replay • real inference engine • isolated fictional database")
    st.info("Choose a scenario and advance one event at a time. Each scenario runs on a fresh temporary SQLite database, so your main hospital records are never changed.")
    scenario = st.selectbox("Scenario", list(SCENARIOS))
    if st.session_state.get("sim_name") != scenario:
        st.session_state["sim_name"] = scenario
        st.session_state["sim_records"] = run_scenario(scenario)
        st.session_state["sim_step"] = 0
    records = st.session_state["sim_records"]
    step = st.session_state["sim_step"]
    st.progress(step / len(records), text=f"Events revealed: {step} / {len(records)}")
    left, middle, right = st.columns(3)
    if left.button("Previous event", disabled=step==0):
        st.session_state["sim_step"] -= 1
        st.rerun()
    if middle.button("Next event", type="primary", disabled=step==len(records)):
        st.session_state["sim_step"] += 1
        st.rerun()
    if right.button("Restart simulation"):
        st.session_state["sim_step"] = 0
        st.rerun()
    if step == 0:
        st.subheader("Initial environment")
        state_panel(records[0]["before"])
        st.caption("Click Next event to observe the first change.")
    else:
        record = records[step-1]
        st.subheader(f"Event {step}: {record['label']}")
        st.code(json.dumps(dict(event=record["event"], **record["data"]), indent=2), language="json")
        response = record["response"]
        if response["ok"]:
            st.success(response["message"])
        else:
            st.warning(response["message"])
        st.write("**Agent's next service recommendation:**", response.get("next_action", "None"))
        if response["options"]:
            st.write("**Generated alternatives (staff confirmation required)**")
            table(response["options"])
        before, after = st.columns(2)
        with before:
            st.markdown("### Before event")
            state_panel(record["before"])
        with after:
            st.markdown("### After event")
            state_panel(record["after"])
        st.subheader("Inference trace from this event")
        table(record["trace"], ["fired_rule", "action"])
        trace(record["trace"], f"sim_trace_{scenario}_{step}", simulation=True)
    with st.expander("Scenario event sequence"):
        for index, record in enumerate(records, 1):
            st.write(f"{index}. {record['label']}" + (" — revealed" if index <= step else ""))

elif page=="Patient & Queue":
    st.title("Patient & Queue")
    st.caption("Walk-in OPD check-in. A clinic appointment is not required.")
    to_check_in = [patient for patient in patients if not patient["checked_in"] or patient["status"] == "Completed"]
    priorities = ["Routine", "Urgent", "Emergency"]
    if to_check_in:
        with st.form("registered_check_in"):
            patient_id = picker(
                "Registered patient", to_check_in, lambda p: f'{p["assigned_id"]} · {p["name"]}', "check_in_patient"
            )
            priority = st.selectbox("Staff-assigned urgency", priorities)
            confirmed = st.checkbox("I confirm the patient has arrived and staff assigned this priority")
            if st.form_submit_button("Confirm hospital check-in", type="primary"):
                if confirmed:
                    act("check_in_patient", patient_id=patient_id, priority=priority)
                else:
                    st.warning("Confirm the patient's arrival and priority first.")
    with st.form("register"):
        name = st.text_input("Fictional walk-in patient name")
        priority = st.selectbox("Walk-in staff-assigned urgency", priorities)
        confirmed = st.checkbox("I confirm the walk-in has arrived and staff assigned this priority")
        if st.form_submit_button("Check in walk-in and issue token"):
            if confirmed:
                act("patient_arrival", name=name, priority=priority)
            else:
                st.warning("Confirm the patient's arrival and priority first.")
    st.subheader("Agent-sorted waiting queue")
    queue_table()
    if queue:
        pid=picker("Waiting patient",queue,lambda p:f'{p["token"]} · {p["name"]}',"priority_pid")
        level=st.selectbox("Updated staff priority",["Routine","Urgent","Emergency"])
        if st.button("Confirm staff priority change"): act("priority_changed",patient_id=pid,priority=level)
    if queue:
        with st.expander("Assign consultation details"):
            patient_id = picker("Waiting token", queue, lambda p: f'{p["token"]} · {p["name"]}', "assignment_patient")
            visit = next(patient for patient in queue if patient["id"] == patient_id)
            doctor_names = {d["id"]: d["name"] for d in doctors if d["available"]}
            doctor_ids = [None, *doctor_names]
            assigned = visit["assigned_doctor_id"]
            with st.form(f"visit_assignment_{patient_id}"):
                doctor_id = st.selectbox("Assigned doctor", doctor_ids,
                                         index=doctor_ids.index(assigned) if assigned in doctor_ids else 0,
                                         format_func=lambda i: doctor_names.get(i, "Unassigned"))
                room = st.text_input("Consultation room", value=visit["consultation_room"] or "", max_chars=80,
                                     placeholder="Enter the room confirmed by staff")
                use_recorded = st.checkbox("Use a free recorded room for the selected doctor if left blank")
                if st.form_submit_button("Save consultation details"):
                    act("assign_visit", patient_id=patient_id, doctor_id=doctor_id, room=room,
                        use_recorded_room=use_recorded)
    st.subheader("Patient records")
    table(patients,["assigned_id","token","name","priority","status","arrival_time","started_at","completed_at"])

elif page=="Doctors & Availability":
    st.title("Doctors & Availability")
    my_availability()
    if can_dispatch(account.role, "doctor_added"):
        with st.form("doctor"):
            name=st.text_input("Fictional doctor name")
            specialty=st.text_input("Specialty",value="General Medicine")
            if st.form_submit_button("Add doctor"): act("doctor_added",name=name,specialty=specialty)
    table([dict(d, available="Available" if d["available"] else "Unavailable") for d in doctors])
    if doctors and can_dispatch(account.role, "availability_changed"):
        did=picker("Doctor",doctors,lambda d:f'{d["name"]} · {d["specialty"]} (#{d["id"]})',"availability_doc")
        doc=next(d for d in doctors if d["id"]==did)
        if st.button("Mark unavailable" if doc["available"] else "Mark available"):
            act("availability_changed",doctor_id=did,available=not doc["available"])
        st.caption("Future bookings of an unavailable doctor are flagged automatically; no silent rebooking.")

elif page=="Appointments":
    st.title("Clinic Appointment Intelligence")
    st.caption("Simulated daily slots 09:00–17:00, 15 minutes each. Recommendations inspect the next seven calendar days from the request.")
    with st.expander("Clinic referrals and follow-ups"):
        specialties = sorted({doctor["specialty"] for doctor in doctors}, key=str.casefold)
        if patients and specialties:
            with st.form("authorize_clinic_referral"):
                patient_id = picker("Referral patient", patients,
                                    lambda p: f'{p["assigned_id"]} · {p["name"]}', "referral_patient")
                specialty = st.selectbox("Referral clinic", specialties)
                if st.form_submit_button("Authorize clinic referral"):
                    act("authorize_clinic", patient_id=patient_id, specialty=specialty)
        followups = agent.pending_followups()
        if followups:
            table(followups, ["assigned_id", "patient", "note", "created_at"])
            followup_id = picker("Pending follow-up", followups,
                                 lambda p: f'{p["assigned_id"]} · {p["patient"]}', "pending_followup")
            if specialties:
                specialty = st.selectbox("Follow-up clinic", specialties)
                if st.button("Authorize clinic follow-up", key=f"authorize_followup_{followup_id}"):
                    act("authorize_clinic", followup_id=followup_id, specialty=specialty)
            else:
                st.caption("Add a clinic to the roster before authorizing follow-ups.")
            if st.button("Decline clinic follow-up", key=f"decline_followup_{followup_id}"):
                act("decline_followup", followup_id=followup_id)
        else:
            st.caption("No follow-up requests awaiting review.")
    with st.expander("Patient appointment requests", expanded=True):
        pending = agent.pending_requests()
        if pending:
            request_id = picker(
                "Pending request", pending,
                lambda r: f'#{r["id"]} · {r["patient"]} · {r["doctor"]} · {r["appointment_time"]}' + (" · Reschedule" if r["appointment_id"] else ""),
                "staff_request",
            )
            approve, decline = st.columns(2)
            if approve.button("Approve and book", key=f"approve_{request_id}", type="primary"):
                st.session_state.pop("suggestion_context", None)
                act("approve_request", request_id=request_id)
            if decline.button("Decline request", key=f"decline_{request_id}"):
                st.session_state.pop("suggestion_context", None)
                act("decline_request", request_id=request_id)
        else:
            st.caption("No pending patient requests.")
    if not patients or not doctors: st.info("Register a patient and add a doctor first.")
    else:
        active=[a for a in appointments if a["status"] in ("Booked","Needs review")]
        mode=st.radio("Workflow",["New appointment","Review / reschedule"],horizontal=True)
        selected=None
        if mode=="Review / reschedule":
            aid=picker("Appointment",active,lambda a:f'#{a["id"]} · {a["patient"]} · {a["doctor"]} · {a["status"]}',"review_id")
            selected=next((a for a in active if a["id"]==aid),None)
            if not selected: st.info("No active appointment to review.")
        if mode=="New appointment" or selected:
            pid=selected["patient_id"] if selected else picker("Patient",patients,lambda p:f'{p["token"]} · {p["name"]}',"book_patient")
            if selected: st.write("Patient:",selected["patient"])
            did=picker("Requested doctor",doctors,lambda d:f'{d["name"]} · {d["specialty"]} · '+("available" if d["available"] else "unavailable"),"book_doctor_"+str(selected["id"] if selected else "new"))
            default=agent.clock()+timedelta(days=1)
            if selected:
                default=parse_time(selected["appointment_time"]) or default
            date=st.date_input("Requested date",value=default.date(),key="date_"+str(selected["id"] if selected else "new"))
            times=[time(h,m) for h in range(9,17) for m in (0,15,30,45)]
            slot_index = times.index(default.time()) if default.time() in times else 0
            t = st.selectbox("Requested time", times, index=slot_index,
                             format_func=lambda value: value.strftime("%H:%M"),
                             key=f"booking_time_{selected['id'] if selected else 'new'}")
            slot=f"{date:%Y-%m-%d} {t:%H:%M}"
            args=dict(patient_id=pid,doctor_id=did,slot=slot)
            if selected: args["appointment_id"]=selected["id"]
            c1,c2=st.columns(2)
            if c1.button("Ask agent for alternatives"): 
                st.session_state["suggestion_context"] = (pid, did, slot, args.get("appointment_id"))
                act("recommend",**args)
            if c2.button("Confirm requested slot"):
                st.session_state["suggestion_context"] = (pid, did, slot, args.get("appointment_id"))
                act("reschedule" if selected else "book",**args)
            opts=st.session_state.get("suggestions",[])
            if opts and st.session_state.get("suggestion_context")== (pid, did, slot, args.get("appointment_id")):
                st.subheader("Agent recommended alternatives")
                table(opts)
                choice=st.selectbox("Choose recommendation",list(range(len(opts))),format_func=lambda i:f'{opts[i]["doctor"]} · {opts[i]["slot"]}')
                if st.button("Confirm recommended slot"):
                    opt=opts[choice]; args.update(doctor_id=opt["doctor_id"],slot=opt["slot"])
                    act("reschedule" if selected else "book",**args)
            if selected:
                if st.button("Cancel selected appointment"): act("cancel",appointment_id=selected["id"])
                if selected["status"]=="Booked" and st.button("Mark appointment completed"): act("complete_appointment",appointment_id=selected["id"])
    if review:
        st.subheader("Automatic availability alerts")
        for booking in review:
            st.warning(f'Appointment #{booking["id"]} — {booking["patient"]}: original doctor unavailable at last monitor. Staff review required.')
            event=next((d for d in decisions if d["fired_rule"]=="A06" and json.loads(d["facts"]).get("appointment_id")==booking["id"]),None)
            if event:
                st.caption("Alternatives found when availability changed (historical; recheck before confirming):")
                options=json.loads(event["result"])
                if options: table(options)
                else: st.info("No equivalent-specialty slot found at the time.")
    st.subheader("Appointment records")
    table(appointments,["id","patient","doctor","specialty","appointment_time","status"])

elif page=="Rule Base & Decision Trace":
    st.title("Rule Base & Decision Trace")
    st.write("Every event triggers the agent. The inference engine checks facts against production rules, ranks competing matches by salience, and executes the winning decision. The trace explains the outcome.")
    st.subheader("Knowledge base")
    table(catalogue())
    st.subheader("Interactive decision inspector")
    trace(decisions, "audit_trace")
    st.subheader("Audit trail")
    table(decisions,["occurred_at","event","fired_rule","action","explanation"])
    if decisions: st.download_button("Export decision trace CSV",pd.DataFrame(decisions).to_csv(index=False),"agent_trace.csv","text/csv")

else:
    st.title("Evaluation Lab")
    st.caption("Controlled one-server, non-preemptive simulation. Identical arrivals and service duration for both methods. Not clinical evidence.")
    minutes=st.slider("Assumed consultation duration (minutes)",1,30,10)
    st.subheader("Fixed scenario inputs")
    table(SCENARIO)
    summary,details=evaluate(service_minutes=minutes)
    df=pd.DataFrame(summary)
    fcfs = next(r["Average wait"] for r in summary if r["Priority"]=="Emergency" and r["Method"]=="FCFS")
    ai = next(r["Average wait"] for r in summary if r["Priority"]=="Emergency" and r["Method"]=="Rule-based agent")
    overall = next(r["Average wait"] for r in summary if r["Priority"]=="All" and r["Method"]=="Rule-based agent")
    c1,c2,c3=st.columns(3)
    c1.metric("FCFS emergency wait (min)", fcfs)
    c2.metric("Agent emergency wait (min)", ai, delta=f"{ai-fcfs:+.2f} min vs FCFS", delta_color="inverse")
    c3.metric("Agent overall wait (min)", overall)
    st.subheader("Average waiting time by priority")
    st.bar_chart(df[df.Priority!="All"].pivot(index="Priority",columns="Method",values="Average wait"))
    table(summary)
    st.info("Priority scheduling may reduce urgent-case waiting but increase routine waiting. It does not guarantee a lower overall mean or prevent starvation.")
    st.subheader("Service sequence & waiting times")
    table(details)
    st.download_button("Download simulation results",pd.DataFrame(details).to_csv(index=False),"simulation_results.csv","text/csv")

    st.subheader("Appointment & adaptation experiment")
    st.caption("Isolated temporary database. This experiment does not change dashboard records.")
    if st.button("Run repeatable appointment experiment"):
        st.session_state["appointment_experiment"]=evaluate_appointment_events()
    if "appointment_experiment" in st.session_state:
        result=st.session_state["appointment_experiment"]
        for col,(label,value) in zip(st.columns(3),[("Expected outcomes matched",f'{sum(x["Pass"] for x in result)}/{len(result)}'),("Conflict rejections",sum(x["Scenario"] in ("Doctor conflict","Patient conflict") and x["Pass"] for x in result)),("Unavailability flagged",sum(x["Scenario"]=="Doctor unavailable" and x["Pass"] for x in result))]):
            col.metric(label,value)
        table(result)
