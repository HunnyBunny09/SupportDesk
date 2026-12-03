"""STEP 6: verify.py - prove that an order is yours before it is shown.

Two things are asked for: the order number and the e-mail address on that order. They are not secrets, so a 6-digit
code is sent to that address. The page answers the same way whether or not the details match an order, so it cannot
be used to find out who ordered from the shop.
"""
import json
import logging
import re
import secrets
import threading

import db
import gmail_tool
import privacy
import tools

log = logging.getLogger("verify")
ORDER_ID = re.compile(r"[A-Z]{2}-\d{3,10}")
EMAIL = re.compile(r"[^@\s,;<>\"]+@[^@\s,;<>\"]+\.[a-z]{2,}")
TRIES, WAIT_SECONDS, PER_EMAIL_HOUR, ALL_PER_HOUR = 5, 60, 3, 100
SEND_IN_BACKGROUND = True      # the answer takes the same time whether or not an e-mail goes out
WRONG = "That code did not work. Check it, or ask for a new one."


class VerifyError(Exception):
    """A message that is safe to show the person."""


def clean(order_id: str, email: str) -> tuple[str, str]:
    order_id = re.sub(r"\s+", "", order_id or "").upper()
    email = (email or "").strip().lower()
    if not ORDER_ID.fullmatch(order_id):
        raise VerifyError("Enter the order number as it is written, for example RG-1003.")
    if len(email) > 254 or not EMAIL.fullmatch(email):
        raise VerifyError("Enter a valid e-mail address.")
    return order_id, email


def find_order(order_id: str, email: str) -> dict | None:
    """BOTH must match. (tools.find_order also returns an order by number alone, which is not safe for customers.)"""
    orders = json.loads((tools.DATA / "orders.json").read_text(encoding="utf-8"))
    return next((o for o in orders if o["order_id"] == order_id and o["customer_email"].lower() == email), None)


def _deliver(email: str, order_id: str, code: str) -> None:
    try:
        gmail_tool.send_email(email, "Your code to check your order",
                              f"Your code is {code}. It works for {privacy.CODE_MINUTES} minutes.\n"
                              "If you did not ask for it, ignore this e-mail. Do not share the code.")
    except gmail_tool.MailError as error:
        log.error("code not sent: %s", error)
        privacy.log(email, order_id, "code_not_sent")


def request_code(order_id: str, email: str) -> str:
    """Returns the id of a new challenge. A code is e-mailed only when the details match."""
    order_id, email = clean(order_id, email)
    order = find_order(order_id, email)
    key = privacy.fingerprint(email)
    challenge, code = secrets.token_urlsafe(24), f"{secrets.randbelow(1_000_000):06d}"
    with db.connect() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(hashtext('cr3-codes'))")          # one request at a time
        counts = conn.execute(
            """SELECT count(*) FILTER (WHERE email_hash = %(key)s) AS mine,
                      count(*) FILTER (WHERE email_hash = %(key)s
                                       AND created_at > now() - make_interval(secs => %(wait)s)) AS just_now,
                      count(*) AS everyone
               FROM challenges WHERE created_at > now() - interval '1 hour'""",
            {"key": key, "wait": WAIT_SECONDS}).fetchone()
        if counts["just_now"]:
            raise VerifyError("Please wait one minute before asking for another code.")
        if counts["mine"] >= PER_EMAIL_HOUR or counts["everyone"] >= ALL_PER_HOUR:
            raise VerifyError("Too many codes were asked for. Please try again in an hour, or contact us.")
        conn.execute(
            """INSERT INTO challenges (id, email_hash, order_id, code_hash, expires_at)
               VALUES (%s, %s, %s, %s, now() + make_interval(mins => %s))""",
            (challenge, key, order_id if order else None, privacy.fingerprint(f"{challenge}:{code}"),
             privacy.CODE_MINUTES))
        privacy.record(conn, email, order_id if order else None, "code_requested")
    if order:
        if SEND_IN_BACKGROUND:
            threading.Thread(target=_deliver, args=(email, order_id, code), daemon=True).start()
        else:
            _deliver(email, order_id, code)
    return challenge


def confirm(challenge: str, code: str, email: str) -> str:
    """Returns the order number the code unlocks, or raises. Each code works once, with a limited number of tries."""
    email = (email or "").strip().lower()
    with db.connect() as conn:
        row = conn.execute(
            """UPDATE challenges SET tries = tries + 1
               WHERE id = %s AND email_hash = %s AND NOT used AND expires_at > now() AND tries < %s
               RETURNING order_id, code_hash""", (challenge, privacy.fingerprint(email), TRIES)).fetchone()
    right = bool(row) and secrets.compare_digest(row["code_hash"],
                                                 privacy.fingerprint(f"{challenge}:{(code or '').strip()}"))
    if not right or not row["order_id"]:
        privacy.log(email, None, "code_wrong")
        raise VerifyError(WRONG)
    with db.connect() as conn:
        used = conn.execute("UPDATE challenges SET used = true WHERE id = %s AND NOT used", (challenge,)).rowcount
        if used:
            privacy.record(conn, email, row["order_id"], "verified")
    if not used:
        raise VerifyError(WRONG)
    return row["order_id"]
