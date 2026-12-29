"""Validation shared by patient registration and profile editing."""
from datetime import date
import re

PATIENT_GENDERS = ("Male", "Female", "Non-binary", "Prefer not to say")


def validate_profile(name, date_of_birth, gender, contact_number):
    name = name.strip()
    contact = re.sub(r"[ ()-]", "", contact_number.strip())
    errors = {}
    if not name:
        errors["name"] = "Enter your full name."
    elif len(name) > 100:
        errors["name"] = "Use 100 characters or fewer for your full name."
    if date_of_birth is None:
        errors["date_of_birth"] = "Enter your date of birth."
    elif type(date_of_birth) is not date:
        errors["date_of_birth"] = "Enter a valid date of birth."
    elif date_of_birth > date.today():
        errors["date_of_birth"] = "Date of birth cannot be in the future."
    if gender is not None and gender not in PATIENT_GENDERS:
        errors["gender"] = "Choose a listed option or leave this field blank."
    if not contact_number.strip():
        errors["contact_number"] = "Enter your contact number."
    elif not re.fullmatch(r"\+?[0-9]{7,15}", contact):
        errors["contact_number"] = "Enter 7–15 digits, with an optional leading + for the country code."
    return name, contact, errors

