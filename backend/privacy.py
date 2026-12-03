"""STEP 4: privacy.py - the notice, the records, redaction, the access log, data export and deletion.

Case 1 has no account. The notice is shown at the first chat, before anything is typed, so the records start with a
random chat reference and get the e-mail fingerprint after the order is verified.
"""
import hashlib
import hmac
import os
import re

import db

CODE_MINUTES, IDLE_MINUTES = 10, 15
RESET_MINUTES = 30                       # a password-reset code works for 30 minutes
LANGUAGES = {"English": "en", "Bahasa Malaysia": "ms"}
NEEDED = ("COMPANY_NAME", "PRIVACY_CONTACT_ROLE", "PRIVACY_CONTACT_PHONE", "PRIVACY_CONTACT_EMAIL", "AI_RECIPIENT")

# The words next to the consent tick box. Changing them, or the notice, asks everyone again.
CONSENT = {
    "en": "I am 18 or older, and I agree that my questions and my order details may be sent to {ai_recipient}, "
          "outside Malaysia, so that an AI can answer me.",
    "ms": "Saya berumur 18 tahun ke atas, dan saya bersetuju soalan serta butiran pesanan saya dihantar kepada "
          "{ai_recipient}, di luar Malaysia, supaya AI dapat menjawab saya.",
}


def days(name: str, default: int) -> int:
    """How long records are kept. The Act sets no fixed number: your business decides and writes it in the notice."""
    return int(os.environ.get(name) or default)


def problems() -> list[str]:
    """Settings that are missing. The chat does not start until this list is empty."""
    missing = [name for name in NEEDED if not os.environ.get(name, "").strip()]
    if len(os.environ.get("PRIVACY_KEY", "")) < 32:
        missing.append("PRIVACY_KEY (run: python manage.py new-key)")
    return missing


def fingerprint(value: str) -> str:
    """A keyed one-way fingerprint. Without PRIVACY_KEY nobody can test which address a row belongs to."""
    key = os.environ.get("PRIVACY_KEY", "")
    if len(key) < 32:
        raise RuntimeError("PRIVACY_KEY is not set. Run: python manage.py new-key")
    return hmac.new(key.encode(), value.encode(), hashlib.sha256).hexdigest()


# ---- the notice
def _values() -> dict:
    if missing := problems():
        raise RuntimeError("Missing settings: " + ", ".join(missing))
    return {"company": os.environ["COMPANY_NAME"], "ai_recipient": os.environ["AI_RECIPIENT"],
            "contact_role": os.environ["PRIVACY_CONTACT_ROLE"], "contact_phone": os.environ["PRIVACY_CONTACT_PHONE"],
            "contact_email": os.environ["PRIVACY_CONTACT_EMAIL"], "code_minutes": CODE_MINUTES, "reset_minutes": RESET_MINUTES,
            "idle_minutes": IDLE_MINUTES, "log_days": days("LOG_DAYS", 90), "consent_days": days("CONSENT_DAYS", 730)}


def notice(language: str) -> str:
    text = (db.HERE / "privacy_notice.md").read_text(encoding="utf-8")
    english, malay = text.split("## Bahasa Malaysia")
    part = english.replace("## English", "") if language == "en" else malay
    return part.strip().format_map(_values())


def consent_wording(language: str) -> str:
    return CONSENT[language].format_map(_values())


def _current() -> tuple[str, str]:
    """(version, the full wording) of what is shown today."""
    body = "\n\n".join(notice(code) + "\n\nTick box: " + consent_wording(code) for code in ("en", "ms"))
    return hashlib.sha256(body.encode()).hexdigest()[:16], body


def _save_notice(conn) -> str:
    version, body = _current()
    conn.execute("INSERT INTO notices (version, body) VALUES (%s, %s) ON CONFLICT (version) DO NOTHING", (version, body))
    return version


# ---- the records
def record_choice(session_ref: str, language: str, ai: bool) -> None:
    """The first chat: the notice was shown and the person chose, with or without the AI."""
    with db.connect() as conn:
        version = _save_notice(conn)
        conn.execute("INSERT INTO acknowledgements (session_ref, notice_version, language) VALUES (%s, %s, %s)",
                     (session_ref, version, language))
        if ai:
            conn.execute("""INSERT INTO consents (session_ref, purpose, notice_version, language)
                            VALUES (%s, 'ai_chat', %s, %s)""", (session_ref, version, language))


def give_consent(session_ref: str, email: str, order_id: str, language: str) -> None:
    """Consent given later in the same chat, after the order was verified."""
    with db.connect() as conn:
        version = _save_notice(conn)
        conn.execute("""INSERT INTO consents (session_ref, email_hash, order_id, purpose, notice_version, language)
                        VALUES (%s, %s, %s, 'ai_chat', %s, %s)""",
                     (session_ref, fingerprint(email), order_id, version, language))
        record(conn, email, order_id, "consent_given")


def link(session_ref: str, email: str, order_id: str) -> None:
    """After verification, attach the chat's records to the person, so they can be found for an access request."""
    key = fingerprint(email)
    with db.connect() as conn:
        for table in ("acknowledgements", "consents"):
            conn.execute(f"UPDATE {table} SET email_hash = %s, order_id = %s WHERE session_ref = %s AND email_hash IS NULL",
                         (key, order_id, session_ref))


def has_consent(session_ref: str) -> bool:
    """True only for the newest record of this chat: same wording as today and not withdrawn."""
    with db.connect() as conn:
        row = conn.execute("""SELECT notice_version, withdrawn_at FROM consents
                              WHERE session_ref = %s AND purpose = 'ai_chat' ORDER BY id DESC LIMIT 1""",
                           (session_ref,)).fetchone()
    return bool(row) and row["withdrawn_at"] is None and row["notice_version"] == _current()[0]


def withdraw(session_ref: str, email: str, order_id: str | None = None) -> None:
    """Section 38: stop the processing as soon as the person withdraws, in this chat and in any other of theirs."""
    with db.connect() as conn:
        conn.execute("""UPDATE consents SET withdrawn_at = now()
                        WHERE (session_ref = %s OR email_hash = %s) AND withdrawn_at IS NULL""",
                     (session_ref, fingerprint(email)))
        record(conn, email, order_id, "consent_withdrawn")


# ---- the access log
def record(conn, email: str, order_id: str | None, event: str) -> None:
    conn.execute("INSERT INTO access_log (email_hash, order_id, event) VALUES (%s, %s, %s)",
                 (fingerprint(email), order_id, event))


def log(email: str, order_id: str | None, event: str) -> None:
    with db.connect() as conn:
        record(conn, email, order_id, event)


# ---- redaction: take identifiers out of typed text before it leaves this computer
PATTERNS = (
    ("[e-mail]", re.compile(r"[^@\s,;<>()\"]+@[^@\s,;<>()\"]+\.[A-Za-z]{2,}")),
    ("[IC number]", re.compile(r"(?<!\d)\d{6}[-\s]?\d{2}[-\s]?\d{4}(?!\d)")),
    ("[card number]", re.compile(r"(?<!\d)(?:\d[-\s]?){12,18}\d(?!\d)")),
    ("[phone number]", re.compile(r"(?<![\w-])(?:\+?60|0)[-\s]?\d(?:[-\s]?\d){6,9}(?!\d)")),
    ("[passport number]", re.compile(r"\b[A-Z]\d{7,8}\b")),
    ("[long number]", re.compile(r"(?<!\d)\d{9,}(?!\d)")),
)


def redact(text: str) -> str:
    """Patterns only: names and addresses written in words are not found, so the notice asks people not to type them."""
    for label, pattern in PATTERNS:
        text = pattern.sub(label, text or "")
    return text


# ---- access and deletion
def export(email: str, order: dict) -> dict:
    """Everything this chat service holds about the person, for an access request."""
    key = fingerprint(email)
    queries = {
        "notice_records": "SELECT order_id, notice_version, language, recorded_at FROM acknowledgements",
        "consent_records": "SELECT order_id, purpose, notice_version, language, given_at, withdrawn_at FROM consents",
        "security_log": "SELECT order_id, event, created_at FROM access_log",
    }
    found = {"order_record": order}
    with db.connect() as conn:
        for name, query in queries.items():
            rows = conn.execute(f"{query} WHERE email_hash = %s ORDER BY id", (key,)).fetchall()
            found[name] = [{k: v if v is None or isinstance(v, str) else v.isoformat() for k, v in row.items()}
                           for row in rows]
    return found


def purge() -> dict[str, int]:
    """Retention principle (section 10): delete what is no longer needed. Safe to run at any time."""
    keep = days("CONSENT_DAYS", 730)
    with db.connect() as conn:
        done = {"codes": conn.execute("DELETE FROM challenges WHERE created_at < now() - interval '1 day'").rowcount,
                "log lines": conn.execute("DELETE FROM access_log WHERE created_at < now() - make_interval(days => %s)",
                                          (days("LOG_DAYS", 90),)).rowcount,
                "reset_codes":conn.execute("DELETE FROM password_resets WHERE created_at < now() - interval '1 day'").rowcount,
                "sign-up codes": conn.execute("DELETE FROM pending_signups WHERE created_at < now() - interval '1 day'").rowcount,
                "cases": conn.execute("DELETE FROM cases WHERE created_at < now() - make_interval(days => %s)",
                                      (days("LOG_DAYS", 90),)).rowcount}
        # records of chats that never reached an order are kept one day only
        for what, table, when in (("notice records", "acknowledgements", "recorded_at"),
                                  ("consent records", "consents", "given_at")):
            done[what] = conn.execute(
                f"""DELETE FROM {table} WHERE {when} < now() - make_interval(days => %s)
                    OR (email_hash IS NULL AND {when} < now() - interval '1 day')""", (keep,)).rowcount
        conn.execute("""DELETE FROM notices n
                        WHERE NOT EXISTS (SELECT 1 FROM consents c WHERE c.notice_version = n.version)
                          AND NOT EXISTS (SELECT 1 FROM acknowledgements a WHERE a.notice_version = n.version)""")
    return done