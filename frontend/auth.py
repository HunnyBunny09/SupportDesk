import re
import secrets
import threading

import bcrypt
import psycopg

import db
import gmail_tool
import privacy

EMAIL = re.compile(r"[^@\s,;<>\"]+@[^@\s,;<>\"]+\.[A-Za-z]{2,}")
MIN_PASSWORD, MAX_BYTES = 10, 72          # bcrypt cannot use more than 72 bytes
MAX_FAILS_MIN = 3                         # 3 wrong passwords inside 1 minute = wait one minute
MAX_FAILS, LOCK_MINUTES = 10, 15          # 10 wrong passwords inside 15 minutes = locked for 15 minutes
RESET_TRIES, RESET_PER_DAY = 5, 5         # 5 tries per code; at most 5 codes per e-mail in 24 hours
SIGNUP_TRIES, SIGNUP_PER_HOUR, SIGNUP_ALL_PER_HOUR = 5, 3, 100
DUMMY_HASH = bcrypt.hashpw(b"dummy", bcrypt.gensalt()).decode()   # see login()


class AuthError(Exception):
    """A message that is safe to show the person."""


class EmailExists(AuthError):
    """The e-mail already has an account. The screen adds the 'log in' hint and the reset link."""


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def check_email(email: str) -> str:
    email = (email or "").strip().lower()
    if len(email) > 254 or not EMAIL.fullmatch(email):
        raise AuthError("Enter a valid e-mail address.")
    return email


def check_password(password: str) -> None:
    if len(password or "") < MIN_PASSWORD:
        raise AuthError(f"The password needs at least {MIN_PASSWORD} characters.")
    if len(password.encode("utf-8")) > MAX_BYTES:
        raise AuthError("The password is too long. Use at most 72 characters.")


# ---- create account: 1) check the e-mail in the database, 2) e-mail a 6-digit code, 3) create the account after the code
def request_signup(email: str, password: str) -> None:
    """Step 1+2. Raises EmailExists BEFORE any code is sent when the account already exists."""
    email = check_email(email)
    check_password(password)
    key = privacy.fingerprint(email)
    code = f"{secrets.randbelow(1_000_000):06d}"
    exists = False
    with db.connect() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (key,))
        counts = conn.execute(
            """SELECT count(*) FILTER (WHERE email_hash = %s) AS mine, count(*) AS everyone
               FROM access_log WHERE event = 'signup_requested' AND created_at > now() - interval '1 hour'""",
            (key,)).fetchone()
        if counts["mine"] >= SIGNUP_PER_HOUR or counts["everyone"] >= SIGNUP_ALL_PER_HOUR:
            raise AuthError("Too many sign-up tries. Please try again in an hour.")
        privacy.record(conn, email, None, "signup_requested")
        if conn.execute("SELECT 1 FROM accounts WHERE email_hash = %s", (key,)).fetchone():
            exists = True                                    # raised after the with-block, so the log line is kept
        else:
            conn.execute("DELETE FROM pending_signups WHERE email_hash = %s", (key,))     # an older code stops working
            conn.execute("""INSERT INTO pending_signups (email, email_hash, password_hash, code_hash, expires_at)
                            VALUES (%s, %s, %s, %s, now() + make_interval(mins => %s))""",
                         (email, key, hash_password(password), privacy.fingerprint(f"signup:{email}:{code}"),
                          privacy.CODE_MINUTES))
    if exists:
        raise EmailExists("Email existed in the system. Please log in.")
    threading.Thread(target=_deliver, args=(email, code, privacy.CODE_MINUTES, "Your code to confirm your new account"),
                     daemon=True).start()


def confirm_signup(email: str, code: str) -> None:
    """Step 3. The account is created only here, after the right code."""
    email = check_email(email)
    key = privacy.fingerprint(email)
    with db.connect() as conn:       # count this try first, then compare (same idea as verify.confirm)
        row = conn.execute(
            """UPDATE pending_signups SET tries = tries + 1
               WHERE id = (SELECT id FROM pending_signups WHERE email_hash = %s AND expires_at > now() AND tries < %s
                           ORDER BY id DESC LIMIT 1)
               RETURNING id, email, password_hash, code_hash""", (key, SIGNUP_TRIES)).fetchone()
    right = bool(row) and secrets.compare_digest(
        row["code_hash"], privacy.fingerprint(f"signup:{email}:{(code or '').strip()}"))
    if not right:
        privacy.log(email, None, "signup_code_wrong")
        raise AuthError("That code did not work. Check it, or start again.")
    try:
        with db.connect() as conn:
            used = conn.execute("DELETE FROM pending_signups WHERE id = %s", (row["id"],)).rowcount   # one use only
            if used:
                conn.execute("INSERT INTO accounts (email, email_hash, password_hash) VALUES (%s, %s, %s)",
                             (row["email"], key, row["password_hash"]))        # role is 'cust' by default
                privacy.record(conn, email, None, "account_created")
    except psycopg.errors.UniqueViolation:
        raise EmailExists("Email existed in the system. Please log in.") from None
    if not used:
        raise AuthError("That code did not work. Check it, or start again.")


# ---- log in
def login(email: str, password: str) -> tuple[str, str]:
    """Returns (e-mail, role) of the account, role is 'cust' or 'emp', or raises AuthError."""
    email = (email or "").strip().lower()
    password = password or ""
    key = privacy.fingerprint(email)
    with db.connect() as conn:
        fails = conn.execute(
            """SELECT count(*) FILTER (WHERE created_at > now() - interval '1 minute') AS last_minute,
                      count(*) AS last_period
               FROM access_log WHERE email_hash = %s AND event = 'login_failed'
               AND created_at > now() - make_interval(mins => %s)""", (key, LOCK_MINUTES)).fetchone()
        if fails["last_minute"] >= MAX_FAILS_MIN:
            raise AuthError("Too many wrong tries. Please wait one minute and try again.")
        if fails["last_period"] >= MAX_FAILS:
            raise AuthError(f"Too many wrong tries. Please try again in {LOCK_MINUTES} minutes.")
        row = conn.execute("SELECT id, password_hash, role FROM accounts WHERE email_hash = %s", (key,)).fetchone()

    # Always run bcrypt, even if the account does not exist, so the answer takes the same time.
    stored = row["password_hash"] if row else DUMMY_HASH
    raw = password.encode("utf-8")
    ok = len(raw) <= MAX_BYTES and bcrypt.checkpw(raw, stored.encode("utf-8")) and bool(row)

    if not ok:
        privacy.log(email, None, "login_failed")
        raise AuthError("Wrong e-mail or password.")      # same words for both cases, on purpose
    with db.connect() as conn:
        conn.execute("UPDATE accounts SET last_login = now() WHERE id = %s", (row["id"],))
        privacy.record(conn, email, None, "login_ok")
    return email, row["role"]


# ---- forgot password: a code that works for privacy.RESET_MINUTES (30), at most RESET_PER_DAY codes in 24 hours
def _deliver(email: str, code: str, minutes: int, subject: str = "Your code to reset your password") -> None:
    try:
        gmail_tool.send_email(email, subject,
                              f"Your code is {code}. It works for {minutes} minutes.\n"
                              "If you did not ask for it, ignore this e-mail. Do not share the code.")
    except gmail_tool.MailError:
        privacy.log(email, None, "reset_not_sent")


def request_reset(email: str) -> None:
    """Always looks the same from outside, so nobody can find out who has an account."""
    email = check_email(email)
    key = privacy.fingerprint(email)
    code = f"{secrets.randbelow(1_000_000):06d}"
    send = False
    with db.connect() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (key,))
        recent = conn.execute(
            """SELECT count(*) AS n FROM access_log WHERE email_hash = %s AND event = 'reset_requested'
               AND created_at > now() - interval '24 hours'""", (key,)).fetchone()["n"]
        if recent >= RESET_PER_DAY:
            raise AuthError("Too many reset codes were asked for today. Please try again in 24 hours.")
        privacy.record(conn, email, None, "reset_requested")   # logged even if no account: the limit still works
        account = conn.execute("SELECT id FROM accounts WHERE email_hash = %s", (key,)).fetchone()
        if account:
            conn.execute("UPDATE password_resets SET used = true WHERE account_id = %s AND NOT used",
                         (account["id"],))                       # an older code stops working
            conn.execute("""INSERT INTO password_resets (account_id, code_hash, expires_at)
                            VALUES (%s, %s, now() + make_interval(mins => %s))""",
                         (account["id"], privacy.fingerprint(f"{account['id']}:{code}"), privacy.RESET_MINUTES))
            send = True
    if send:
        threading.Thread(target=_deliver, args=(email, code, privacy.RESET_MINUTES), daemon=True).start()


def reset_password(email: str, code: str, new_password: str) -> None:
    email = check_email(email)
    check_password(new_password)
    key = privacy.fingerprint(email)
    with db.connect() as conn:       # count this try first, then compare (same idea as verify.confirm)
        row = conn.execute(
            """UPDATE password_resets SET tries = tries + 1
               WHERE id = (SELECT r.id FROM password_resets r JOIN accounts a ON a.id = r.account_id
                           WHERE a.email_hash = %s AND NOT r.used AND r.expires_at > now() AND r.tries < %s
                           ORDER BY r.id DESC LIMIT 1)
               RETURNING id, account_id, code_hash""", (key, RESET_TRIES)).fetchone()
    right = bool(row) and secrets.compare_digest(
        row["code_hash"], privacy.fingerprint(f"{row['account_id']}:{(code or '').strip()}"))
    if not right:
        privacy.log(email, None, "reset_wrong")
        raise AuthError("That code did not work. Check it, or ask for a new one.")
    with db.connect() as conn:
        used = conn.execute("UPDATE password_resets SET used = true WHERE id = %s AND NOT used",
                            (row["id"],)).rowcount
        if used:
            conn.execute("UPDATE accounts SET password_hash = %s WHERE id = %s",
                         (hash_password(new_password), row["account_id"]))
            conn.execute("DELETE FROM access_log WHERE email_hash = %s AND event = 'login_failed'", (key,))
            privacy.record(conn, email, None, "password_reset")
    if not used:
        raise AuthError("That code did not work. Check it, or ask for a new one.")