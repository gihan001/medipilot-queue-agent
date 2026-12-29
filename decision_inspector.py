"""Readable audit views for recorded and simulated agent decisions."""
import json

import streamlit as st

from rules import catalogue
from ui import table

RULES_BY_ID = {rule["ID"]: rule for rule in catalogue()}
LABELS = {
    "appointment_id": "Appointment ID",
    "arrival": "Arrival time",
    "available": "Requested doctor available",
    "busy": "Consultation in progress",
    "candidate_count": "Eligible alternatives",
    "doctor_available": "Any doctor available",
    "doctor_busy": "Doctor already booked at this time",
    "doctor_id": "Doctor record ID",
    "new_position": "New queue position",
    "old_position": "Previous queue position",
    "patient_busy": "Patient already booked at this time",
    "patient_id": "Patient record ID",
    "priority": "Staff-assigned priority",
    "same_priority": "Patients with this priority",
    "slot": "Requested date and time",
    "token": "Queue token",
    "valid": "Valid patient, doctor and slot",
    "waiting": "Patients waiting",
}


def decode(raw):
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return raw


def readable_value(value):
    if value is None:
        return "—"
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, list):
        return ", ".join(readable_value(item) for item in value) or "—"
    if isinstance(value, dict):
        return " · ".join(f'{LABELS.get(key, key.replace("_", " ").capitalize())}: {readable_value(item)}'
                          for key, item in value.items())
    return str(value)


def fact_rows(facts):
    return [
        {"Fact": LABELS.get(key, key.replace("_", " ").capitalize()),
         "Value": f"T{value:03}" if key == "token" and type(value) is int else readable_value(value)}
        for key, value in facts.items()
    ]


def result_summary(result):
    if isinstance(result, list) and result and all(isinstance(item, dict) for item in result):
        labels = {**LABELS, "slot": "Available date and time"}
        table([{labels.get(key, key.replace("_", " ").capitalize()): readable_value(value)
                for key, value in item.items()} for item in result])
    elif isinstance(result, dict):
        table(fact_rows(result))
    elif result == []:
        st.caption("No alternatives were recorded.")
    elif result is None or result == "":
        st.caption("No result was recorded.")
    else:
        st.write(readable_value(result))


def render_decision(decision, *, simulation=False):
    facts = decode(decision["facts"])
    result = decode(decision["result"])
    applied = [rule.strip() for rule in decision["fired_rule"].split("+") if rule.strip()]
    matched = [rule.strip() for rule in decision["matched_rules"].split(",") if rule.strip()]
    event = decision["event"].replace("_", " ").capitalize()
    recorded_time = decision["occurred_at"].replace("T", " ", 1)
    label = "Recorded simulation decision" if simulation else "Historical decision"
    st.caption(f'{label} #{decision["id"]} · {event} · {recorded_time}')

    observed, rules = st.columns(2)
    with observed:
        st.markdown("**Observed facts**")
        if isinstance(facts, dict):
            table(fact_rows(facts), empty="No facts were recorded.")
        else:
            st.caption("A readable fact list is unavailable for this record.")
    with rules:
        st.markdown("**Applied rules**")
        table([{"Rule": rule,
                "Condition": RULES_BY_ID.get(rule, {}).get("IF", "Rule definition unavailable")}
               for rule in applied], empty="No applied rules were recorded.")

    st.markdown("**Reasoning**")
    st.write(decision["explanation"])
    st.markdown("**Action**")
    st.write(decision["action"])
    st.markdown("**Result**")
    result_summary(result)

    with st.expander("Advanced Details"):
        st.markdown("**Rule matches and salience**")
        st.caption("Salience values come from the current rule catalogue.")
        table([{"Rule": rule, "Salience": RULES_BY_ID.get(rule, {}).get("Salience"),
                "Outcome": "Applied" if rule in applied else "Matched",
                "Condition": RULES_BY_ID.get(rule, {}).get("IF", "Rule definition unavailable")}
               for rule in dict.fromkeys([*matched, *applied])],
              empty="No rule matches were recorded.")
        st.markdown("**Raw facts**")
        if isinstance(facts, (dict, list)):
            st.json(facts, expanded=False)
        else:
            st.code(decision["facts"], language="json")
        if isinstance(result, (dict, list)):
            st.markdown("**Raw result**")
            st.json(result, expanded=False)


def trace(entries, key, *, simulation=False):
    if not entries:
        st.info("Recorded decisions appear here after the agent processes a staff event.")
        return
    choices = {decision["id"]: decision for decision in entries}
    selected = st.selectbox(
        "Inspect a decision", list(choices),
        format_func=lambda i: f'#{i} · {choices[i]["fired_rule"]} · {choices[i]["action"]}',
        key=key,
    )
    render_decision(choices[selected], simulation=simulation)

