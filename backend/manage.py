"""STEP 5: manage.py - one-time setup and housekeeping, run by the shop owner in a terminal.

   python manage.py new-key          print a new PRIVACY_KEY to paste into .env
   python manage.py setup-db         create the database user, the database and the tables
   python manage.py check-db         check the connection, the tables and the privacy settings
   python manage.py purge            delete records that are past their keeping time
   python manage.py use-my-address   give the sample customers addresses that reach your own Gmail
   python manage.py make-staff       create (or upgrade) the staff login, role 'emp'
"""
import getpass
import os
import re
import secrets
import sys

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

import auth
import db
import privacy

TABLES = {"accounts", "password_resets", "challenges", "notices", "acknowledgements", "consents", "access_log",
          "pending_signups", "cases"}


def new_key() -> None:
    print("Add this line to .env, once. Keep it secret; if it changes, old consent records cannot be matched.\n")
    print(f"PRIVACY_KEY={secrets.token_hex(32)}")


def setup_db() -> None:
    wanted = conninfo_to_dict(db.conninfo())
    try:
        db.create_tables()
        print(f"Tables are ready in database '{wanted['dbname']}'.")
        return
    except psycopg.OperationalError:
        print("The database user or database does not exist yet. PostgreSQL's admin sign-in is needed once.")
    admin = input("PostgreSQL admin user [postgres]: ").strip() or "postgres"
    password = getpass.getpass("Password of that admin user (not shown, not saved): ")
    server = make_conninfo(host=wanted["host"], port=wanted["port"], dbname="postgres", user=admin, password=password,
                           connect_timeout=5)
    with psycopg.connect(server, autocommit=True) as conn:
        if not conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (wanted["user"],)).fetchone():
            conn.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                sql.Identifier(wanted["user"]), sql.Literal(wanted["password"])))
            print(f"Created database user '{wanted['user']}'.")
        else:
            print(f"Database user '{wanted['user']}' exists. Its password was not changed.")
        if not conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (wanted["dbname"],)).fetchone():
            conn.execute(sql.SQL("CREATE DATABASE {} OWNER {}").format(
                sql.Identifier(wanted["dbname"]), sql.Identifier(wanted["user"])))
            print(f"Created database '{wanted['dbname']}'.")
        # only this app's user (and the admin) may open the database
        conn.execute(sql.SQL("REVOKE CONNECT ON DATABASE {} FROM PUBLIC").format(sql.Identifier(wanted["dbname"])))
    db.create_tables()
    print("Tables are ready.")


def check_db() -> None:
    """Can the app reach your PostgreSQL server, and is everything set? Changes nothing."""
    wanted = conninfo_to_dict(db.conninfo())
    print(f"Server {wanted['host']}:{wanted['port']}, database '{wanted['dbname']}', user '{wanted['user']}'")
    try:
        with db.connect() as conn:
            version = conn.execute("SHOW server_version").fetchone()["server_version"]
            found = {row["table_name"] for row in conn.execute(
                "SELECT table_name FROM information_schema.tables WHERE table_schema = current_schema()")}
    except psycopg.OperationalError as error:
        sys.exit(f"No connection: {str(error).strip()}")
    print(f"Connected: PostgreSQL {version}")
    if missing := TABLES - found:
        sys.exit(f"Missing tables: {', '.join(sorted(missing))}. Run: python manage.py setup-db")
    if unset := privacy.problems():
        sys.exit(f"Missing settings in .env: {', '.join(unset)}")
    print("Tables and privacy settings are there. Ready.")


def purge() -> None:
    for what, count in privacy.purge().items():
        print(f"Deleted {count} {what}.")


def use_my_address() -> None:
    """mei@example.test becomes yourname+mei@gmail.com, which arrives in your own inbox."""
    name, _, domain = os.environ.get("GMAIL_ADDRESS", "").strip().lower().partition("@")
    if domain != "gmail.com" or not name or "+" in name:
        sys.exit("Set GMAIL_ADDRESS in .env to a plain @gmail.com address first.")
    for file in ("orders.json", "sample_tickets.json"):
        path = db.HERE / "data" / file
        text, count = re.subn(r"([a-z]+)@example\.test", lambda m: f"{name}+{m.group(1)}@gmail.com",
                              path.read_text(encoding="utf-8"))
        path.write_text(text, encoding="utf-8")
        print(f"data/{file}: {count} addresses changed")


def make_staff() -> None:
    """The one staff account. Customers can never get role 'emp' by signing up: only this command sets it."""
    email = auth.check_email(input("Staff e-mail address: "))
    password = getpass.getpass("Staff password (not shown, not saved): ")
    auth.check_password(password)
    with db.connect() as conn:
        conn.execute("""INSERT INTO accounts (email, email_hash, password_hash, role) VALUES (%s, %s, %s, 'emp')
                        ON CONFLICT (email) DO UPDATE SET role = 'emp', password_hash = EXCLUDED.password_hash""",
                     (email, privacy.fingerprint(email), auth.hash_password(password)))
    print(f"Staff account ready: {email}")


if __name__ == "__main__":
    commands = {"new-key": new_key, "setup-db": setup_db, "check-db": check_db, "purge": purge,
                "use-my-address": use_my_address, "make-staff": make_staff}
    if len(sys.argv) != 2 or sys.argv[1] not in commands:
        sys.exit(__doc__)
    try:
        commands[sys.argv[1]]()
    except (RuntimeError, psycopg.Error, auth.AuthError) as error:
        sys.exit(f"Failed: {str(error).strip()}")