"""STEP 9: cases.py - the staff work list: which tickets are done and which wait for a person.

Only a short redacted preview and the e-mail fingerprint are stored. The full ticket and the draft stay in the
LangGraph checkpoint (memory), exactly as before.
"""
import db
import privacy

TZ = "Asia/Kuala_Lumpur"          # "today" and "yesterday" are Malaysian days


def save(thread_id: str, values: dict, done: bool) -> None:
    """Call after every agent step. done = the reply was sent or the case was escalated."""
    ticket = privacy.redact(values.get("ticket", ""))
    row = {"thread": thread_id,
           "email": privacy.fingerprint((values.get("customer_email") or "").strip().lower()),
           "category": values.get("category"),
           "preview": ticket[:60] + ("..." if len(ticket) > 60 else ""),
           "reasons": " | ".join(values.get("risk_reasons", [])),
           "status": "completed" if done else "pending",
           "decision": (values.get("decision") or None) if done else None,
           "done": done}
    with db.connect() as conn:
        conn.execute("""INSERT INTO cases (thread_id, email_hash, category, preview, reasons, status, decision, completed_at)
                        VALUES (%(thread)s, %(email)s, %(category)s, %(preview)s, %(reasons)s, %(status)s, %(decision)s,
                                CASE WHEN %(done)s THEN now() END)
                        ON CONFLICT (thread_id) DO UPDATE
                        SET status = EXCLUDED.status, decision = EXCLUDED.decision, completed_at = EXCLUDED.completed_at
                        WHERE cases.status = 'pending'""", row)


def pending() -> list[dict]:
    with db.connect() as conn:
        return conn.execute("""SELECT thread_id, category, preview, reasons, (created_at AT TIME ZONE %s) AS created
                               FROM cases WHERE status = 'pending' ORDER BY created_at""", (TZ,)).fetchall()


def drop(thread_id: str) -> None:
    """Close a pending case whose draft no longer exists (for example after a server restart)."""
    with db.connect() as conn:
        conn.execute("UPDATE cases SET status = 'dropped' WHERE thread_id = %s AND status = 'pending'", (thread_id,))


def stats() -> dict:
    with db.connect() as conn:
        return conn.execute(
            """WITH t AS (SELECT (now() AT TIME ZONE %(tz)s)::date AS today)
               SELECT count(*) FILTER (WHERE c.status = 'completed'
                                       AND (c.completed_at AT TIME ZONE %(tz)s)::date = t.today) AS done_today,
                      count(*) FILTER (WHERE c.status = 'completed'
                                       AND (c.completed_at AT TIME ZONE %(tz)s)::date = t.today - 1) AS done_yesterday,
                      count(*) FILTER (WHERE c.status = 'completed'
                                       AND (c.completed_at AT TIME ZONE %(tz)s)::date >= t.today - 6) AS done_week,
                      count(*) FILTER (WHERE c.status = 'pending'
                                       AND (c.created_at AT TIME ZONE %(tz)s)::date = t.today) AS pending_today,
                      count(*) FILTER (WHERE c.status = 'pending') AS pending_all
               FROM t LEFT JOIN cases c ON true""", {"tz": TZ}).fetchone()