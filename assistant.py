"""Deterministic chat routing over MediPilot's real rules and records."""
import re

from rules import infer


def service_preview(snapshot):
    facts = {
        "busy": any(p["status"] == "In service" for p in snapshot["patients"]),
        "waiting": len(snapshot["queue"]),
        "doctor_available": any(d["available"] for d in snapshot["doctors"]),
    }
    rule, matches = infer("service", facts)
    return facts, rule, matches


def answer(question, snapshot, appointment_request=None, preview_appointment=None):
    words = set(re.findall(r"[a-z]+", question.casefold()))
    decisions = snapshot.get("decisions", [])
    if words & {"decision", "explain", "reasoning"} or ("why" in words and not words & {"next", "available", "unavailable", "conflict"}):
        reference = re.search(r"(?:#|\bdecision\s+)(\d+)", question, re.IGNORECASE)
        entry = next((d for d in decisions if d["id"] == int(reference[1])), None) if reference else (
            decisions[0] if decisions else None)
        if entry is None:
            return "That decision is unavailable in the current audit history."
        return (f"Decision #{entry['id']} selected **{entry['fired_rule']}** for "
                f"`{entry['event']}`. {entry['explanation']}\n\n"
                f"Matched rules {entry['matched_rules']}. Action recorded as {entry['action']}.")
    if words & {"conflict", "conflicts", "alternative", "alternatives", "slot", "slots",
                "appointment", "appointments", "booking", "bookings", "reschedule"}:
        if appointment_request is None:
            review = sum(a["status"] == "Needs review" for a in snapshot["appointments"])
            return (f"{review} appointment(s) currently need staff review. "
                    "Open Appointment context above and select the patient, doctor and slot "
                    "to check a specific request or find alternatives.")
        preview = preview_appointment(**appointment_request)
        if preview is None:
            return "The referenced appointment is no longer eligible for review."
        rule, match = preview["rule"], preview["matched"]
        outcome = ("The selected slot passes booking checks." if rule.id == "A05"
                   else f"{rule.condition}. {rule.action}.")
        lines = [outcome, f"Selected rule **{rule.id}**. Matched rules {', '.join(match)}."]
        if preview["recommendation"]:
            candidate_rule = preview["recommendation"]
            lines.append(f"**{candidate_rule.id}** ranked these eligible alternatives.")
            lines.extend(f"- {item['doctor']} · {item['slot']}" for item in preview["options"])
        else:
            lines.append("No eligible alternatives in the search window.")
        lines.append("Staff can confirm a change on the Appointments page.")
        return "\n\n".join(lines)
    if words & {"doctor", "doctors", "available", "availability", "unavailable"}:
        doctors = snapshot["doctors"]
        if not doctors:
            return "No doctors are registered."
        return "\n".join(
            f"- {d['name']} · {d['specialty']} · {'Available' if d['available'] else 'Unavailable'}"
            for d in doctors
        )
    if "queue" in words and words & {"changes", "change", "changed", "moved", "history"}:
        changes = [d for d in decisions if d["action"] == "Assign queue position"][:5]
        if not changes:
            return "There are no queue position changes in the current audit history."
        return "\n".join(
            f"- {d['result']} · {d['event']} · decision #{d['id']}" for d in changes
        )
    if words & {"next", "queue", "waiting", "patient", "consultation"}:
        _, rule, matches = service_preview(snapshot)
        message = f"**{rule.id}** · {rule.action}. Matched rules {', '.join(matches)}."
        if rule.id == "Q07":
            token = snapshot["queue"][0]
            message += f"\n\n**{token['token']}** is next with staff-assigned priority **{token['priority']}**."
        return message
    return ("Try “Who is next?”, “What changed in the queue?”, “Which doctors are available?”, "
            "“Check appointment conflicts”, “Find alternatives”, or “Explain the latest decision”.")

