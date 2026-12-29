"""Generate permanent account IDs inside the caller's SQLite transaction."""
import re

SEQUENCE_SCHEMA = """
CREATE TABLE IF NOT EXISTS identity_sequences (
    prefix TEXT PRIMARY KEY,
    last_number INTEGER NOT NULL CHECK(last_number > 0)
)
"""


def is_assigned_id(value):
    return re.fullmatch(r"[PDNA][0-9]{4,}", value, flags=re.IGNORECASE) is not None


def next_sequence(db, prefix):
    return db.execute("""
        INSERT INTO identity_sequences(prefix, last_number) VALUES (?, 1)
        ON CONFLICT(prefix) DO UPDATE SET last_number=last_number+1
        RETURNING last_number
    """, (prefix,)).fetchone()[0]


def next_identity(db, prefix, reserved=()):
    blocked = {value.upper() for value in reserved if value}
    while True:
        identifier = f"{prefix}{next_sequence(db, prefix):04}"
        if identifier not in blocked:
            return identifier
