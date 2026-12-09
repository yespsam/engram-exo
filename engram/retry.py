"""Commit at most one software action for an original delivery and one requested resend."""
import json
import sqlite3

from .active_packet import LABELS


def open_log(path):
    db = sqlite3.connect(path)
    db.execute("""CREATE TABLE IF NOT EXISTS attempts (
        identity TEXT NOT NULL, attempt INTEGER NOT NULL, status TEXT NOT NULL, action TEXT,
        PRIMARY KEY (identity, attempt))""")
    return db


def record(db, event, attempt):
    """Consume an event already verified by downstream.consume; return only a newly committed action."""
    if type(attempt) is not int or attempt not in (1, 2):
        raise ValueError("at most one resend is permitted")
    if event["source"] not in ("active_send_eeg", "synthetic_fixture"):
        raise ValueError("only primary downstream events are actionable")
    status, action = event["delivery_status"], event.get("action")
    if status == "delivered":
        if action not in LABELS[:-1]:
            raise ValueError("delivery requires an action")
    elif status not in ("retry", "unknown") or "action" in event:
        raise ValueError("invalid non-delivery event")
    identity = json.dumps([event[k] for k in ("subject_id", "session_id", "trial_id", "source")])
    with db:
        db.execute("BEGIN IMMEDIATE")
        existing = db.execute("SELECT status, action FROM attempts WHERE identity=? AND attempt=?",
                              (identity, attempt)).fetchone()
        if existing is not None:
            if existing != (status, action):
                raise ValueError("different decisions for the same attempt")
            return None
        if attempt == 2:
            prior = db.execute("SELECT status FROM attempts WHERE identity=? AND attempt=1", (identity,)).fetchone()
            if prior != ("retry",):
                raise ValueError("resend needs a matching original retry request")
        db.execute("INSERT INTO attempts VALUES (?, ?, ?, ?)", (identity, attempt, status, action))
    return action
