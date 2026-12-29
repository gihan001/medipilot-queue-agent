"""Patient-only MediPilot screens and scheduling controls."""
from datetime import date

import streamlit as st

from appointment_agent import appointment_reference
from patient_portal import SERVICE_MINUTES, patient_answer
from patient_profile import PATIENT_GENDERS
from staff_auth import logout
from ui import table

SECTIONS = ("Overview", "My Queue", "Clinic Appointments", "AI Assistant", "Notifications", "My Profile")


def render(portal):
    state = portal.snapshot()
    patient = state["patient"]
    unread = sum(item["read_at"] is None for item in state["notifications"])
    with st.sidebar:
        st.title("MediPilot")
        st.caption("Patient workspace")
        st.text(portal.account.username)
        st.caption(f"Patient ID · {patient['assigned_id']}")
        if st.button("Sign out", icon=":material/logout:"):
            logout()

    with st.container(key="patient_workspace"):
        st.title("Patient workspace")
        st.caption("Educational prototype · Fictional data only")
        with st.container(border=True, key="patient_identity"):
            st.text(patient["name"])
            st.caption(f"Patient ID · {patient['assigned_id']}")
        new_id = st.session_state.pop("new_patient_id", None)
        if new_id:
            st.success(f"Account created. Your patient ID is {new_id}.")
        section = st.pills("Patient sections", SECTIONS, default="Overview",
                           label_visibility="collapsed", key="patient_section") or "Overview"
        handler = {
            "Overview": overview, "Clinic Appointments": clinic_appointments,
            "My Queue": queue, "AI Assistant": assistant, "Notifications": notifications, "My Profile": profile,
        }[section]
        handler(state, portal, unread)


def overview(state, portal, unread):
    st.subheader("Overview")
    patient = state["patient"]
    upcoming = sorted(editable_appointments(state, portal), key=lambda row: row["appointment_time"])
    first, second, third = st.columns(3, gap="small")
    first.metric("Visit status", patient["status"])
    second.metric("Your queue token", patient["token"] or "—")
    third.metric("Unread notifications", unread)
    if upcoming:
        item = upcoming[0]
        st.write(f"**Next appointment** · {appointment_reference(item['id'])} · {item['doctor']} · {item['appointment_time']}")
        st.caption(item["status"])
    else:
        st.caption("No upcoming appointments.")
    if not patient["checked_in"] or patient["status"] == "Completed":
        st.info("For walk-in OPD care, bring your Patient ID. Staff issue your queue token at check-in.")


def editable_appointments(state, portal):
    now = portal.clock().strftime("%Y-%m-%d %H:%M")
    return [item for item in state["appointments"]
            if item["status"] in ("Booked", "Needs review") and item["appointment_time"] > now]


def clinic_appointments(state, portal, _):
    st.subheader("Clinic Appointments")
    st.caption("Walk-in OPD visits do not require an appointment. Clinic scheduling needs a staff-authorized referral or follow-up.")
    feedback = st.session_state.pop("patient_booking_feedback", None)
    if feedback:
        ok, message = feedback
        if ok:
            st.success(message)
        else:
            st.warning(message)

    authorizations = {item["id"]: item for item in state["authorizations"] if item["status"] == "Authorized"}
    if authorizations:
        st.markdown("**Authorized clinic care**")
        reference = st.selectbox(
            "Clinic authorization", list(authorizations),
            format_func=lambda i: f"{authorizations[i]['specialty']} · {authorizations[i]['kind']} #{i}",
        )
        clinic_slot_offer(portal, {"authorization_id": reference}, f"referral_{reference}")
    else:
        st.info("You have no clinic referral or follow-up ready for scheduling.")

    with st.expander("Request clinic follow-up"):
        st.caption("Medical staff review follow-up requests after completed OPD or clinic care.")
        with st.form("patient_followup"):
            note = st.text_area("Note for clinic staff (optional)", max_chars=300)
            if st.form_submit_button("Request follow-up"):
                st.session_state["patient_booking_feedback"] = portal.request_followup(note)
                st.rerun()
    if state["authorizations"]:
        table([{"Type": item["kind"], "Specialty": item["specialty"] or "Awaiting staff review",
                "Status": item["status"]} for item in state["authorizations"]])

    eligible = {item["id"]: item for item in editable_appointments(state, portal)}
    if eligible:
        with st.expander("Reschedule or cancel a clinic appointment"):
            appointment_id = st.selectbox(
                "Appointment to manage", list(eligible),
                format_func=lambda i: f"{appointment_reference(i)} · {eligible[i]['doctor']} · {eligible[i]['appointment_time']}",
            )
            appointment = eligible[appointment_id]
            if appointment["status"] == "Needs review":
                st.warning("This appointment needs staff review. Check same-clinic alternatives.")
            operation = st.radio("Appointment action", ["Reschedule", "Cancel"], horizontal=True)
            if operation == "Reschedule":
                st.caption("Staff review the replacement before changing the current appointment.")
                clinic_slot_offer(portal, {"appointment_id": appointment_id}, f"reschedule_{appointment_id}")
            else:
                confirmed = st.checkbox(f"Cancel {appointment_reference(appointment_id)}", key=f"confirm_cancel_{appointment_id}")
                if st.button("Confirm cancellation", disabled=not confirmed):
                    st.session_state["patient_booking_feedback"] = portal.cancel_appointment(
                        appointment_id, confirmed=confirmed)
                    st.rerun()

    st.subheader("Booking history")
    table([{"Appointment ID": appointment_reference(item["id"]), "Doctor": item["doctor"],
            "Specialization": item["specialty"], "Date and time": item["appointment_time"],
            "Status": item["status"]} for item in state["appointments"]], empty="No clinic appointments booked yet.")
    st.subheader("Requests")
    table([{"Request": (f"Reschedule {appointment_reference(item['appointment_id'])}" if item["appointment_id"]
                        else "New clinic appointment"), "Doctor": item["doctor"], "Date and time": item["appointment_time"],
            "Status": item["status"]} for item in state["requests"]], empty="No clinic appointment requests yet.")
    changes = [item for item in state["notifications"] if item["category"] == "Appointment"]
    if changes:
        with st.expander("Appointment activity"):
            table(changes, ["created_at", "message"])


def clinic_slot_offer(portal, context, key):
    if st.button("Check clinic slots", key=f"{key}_check"):
        st.session_state[f"{key}_preview"] = True
        st.session_state["patient_appointment_context"] = context
    if not st.session_state.get(f"{key}_preview"):
        return
    options = portal.clinic_options(**context)
    if not options:
        st.info("The agent found no eligible slots for this clinic in its current search window.")
        return
    slot = st.selectbox(
        "Eligible clinic slots", options,
        format_func=lambda item: f"{item['slot']} · {item['doctor']}", key=f"{key}_slots",
    )
    st.caption("Your selected slot is checked again when you submit and when staff approve.")
    if st.button("Confirm clinic request", key=f"{key}_{slot['doctor_id']}_{slot['slot']}", type="primary"):
        result = portal.request_appointment(slot["doctor_id"], slot["slot"], confirmed=True, **context)
        st.session_state["patient_booking_feedback"] = result
        if result[0]:
            st.session_state.pop(f"{key}_preview", None)
        st.rerun()


def queue(state, portal, _):
    st.subheader("My Queue")
    patient = state["patient"]
    cols = st.columns(3, gap="small")
    cols[0].metric("Your queue token", patient["token"] or "—")
    cols[1].metric("Queue position", patient["queue_position"] or "—")
    wait = state["estimated_wait"]
    cols[2].metric("Estimated waiting time", f"{wait} min" if wait is not None else "Unavailable")
    table([
        {"Visit detail": "Status", "Recorded value": patient["status"]},
        {"Visit detail": "Assigned doctor", "Recorded value": patient["assigned_doctor"] or "Not assigned"},
        {"Visit detail": "Consultation room", "Recorded value": patient["consultation_room"] or "Not assigned"},
    ])
    if not patient["checked_in"]:
        st.info("Hospital staff issue your queue token at check-in.")
    elif patient["status"] == "Waiting" and patient["assigned_doctor"] and not patient["assigned_doctor_available"]:
        st.warning("Your assigned doctor is currently unavailable. Staff can review your visit assignment.")
    elif patient["status"] == "Waiting" and not any(item["available"] for item in state["doctors"]):
        st.warning("Consultations are paused while no doctor is available.")
    if wait is not None:
        st.caption(f"Estimate uses the current queue and a {SERVICE_MINUTES}-minute consultation assumption. It can change.")


def assistant(state, portal, _):
    st.subheader("Ask MediPilot")
    context = st.session_state.get("patient_appointment_context")
    with st.expander("Clinic context"):
        sources = {
            f"{entry['specialty']} · {entry['kind']} #{entry['id']}": {"authorization_id": entry["id"]}
            for entry in state["authorizations"] if entry["status"] == "Authorized"
        }
        sources.update({
            f"{appointment_reference(entry['id'])} · {entry['specialty']}": {"appointment_id": entry["id"]}
            for entry in editable_appointments(state, portal)
        })
        if sources:
            selected = st.selectbox("Choose a clinic record", list(sources), index=None)
            if selected is not None and st.button("Use this clinic context"):
                context = sources[selected]
                st.session_state["patient_appointment_context"] = context
        else:
            st.caption("No active clinic authorization or appointment is available.")
    suggestion = None
    first, second, third = st.columns(3, gap="small")
    for col, prompt in zip((first, second, third),
                           ("How long is my wait?", "What is my next booking?", "Find alternative clinic slots")):
        if col.button(prompt):
            suggestion = prompt
    history = st.session_state.setdefault("patient_chat", [])
    for role, message in history:
        with st.chat_message(role):
            st.markdown(message)
    question = st.chat_input("Ask about your queue or appointments", max_chars=500) or suggestion
    if question and question.strip():
        reply = patient_answer(question, state, portal, context)
        history.extend([("user", question.strip()), ("assistant", reply)])
        del history[:-40]
        for role, message in history[-2:]:
            with st.chat_message(role):
                st.markdown(message)


def notifications(state, portal, unread):
    st.subheader("Notifications")
    if unread and st.button("Mark all as read"):
        portal.mark_notifications_read()
        st.rerun()
    table([{"Status": "Unread" if item["read_at"] is None else "Read", "Category": item["category"],
            "Update": item["message"], "Recorded at": item["created_at"].replace("T", " ", 1)}
           for item in state["notifications"]], empty="No notifications yet.")


def profile(state, portal, _):
    st.subheader("My Profile")
    patient = state["patient"]
    fields = state["profile"]
    if st.session_state.pop("patient_profile_saved", False):
        st.success("Profile updated.")
    st.caption(f"Permanent Patient ID · {patient['assigned_id']} · Username · {portal.account.username}")
    birthday = date.fromisoformat(fields["date_of_birth"]) if fields["date_of_birth"] else None
    gender = fields["gender"]
    with st.form("update_patient_profile"):
        full_name = st.text_input("Full name", value=patient["name"], max_chars=100)
        birth_date = st.date_input("Date of birth", value=birthday, min_value=date(1900, 1, 1),
                                   max_value=date.today(), format="YYYY-MM-DD")
        gender = st.selectbox("Gender (optional)", PATIENT_GENDERS,
                              index=PATIENT_GENDERS.index(gender) if gender in PATIENT_GENDERS else None)
        phone = st.text_input("Contact number", value=fields["contact_number"] or "", max_chars=32)
        submitted = st.form_submit_button("Save profile", type="primary")
    if submitted:
        errors = portal.update_profile(full_name, birth_date, gender, phone)
        if errors:
            for message in errors.values():
                st.error(message)
        else:
            st.session_state["patient_profile_saved"] = True
            st.rerun()

