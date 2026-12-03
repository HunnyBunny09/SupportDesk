-- STEP 2: the tables. Safe to run again.
-- An account holds only an e-mail address and a bcrypt password hash. No IC number, no name, no chat messages.
-- In the other tables, e-mail addresses are kept only as a keyed fingerprint (HMAC). A chat is known by a random
-- reference until the customer verifies an order.
-- one-time codes that prove the person can read the e-mail address on the order
CREATE TABLE IF NOT EXISTS challenges (
    id              text PRIMARY KEY,
    email_hash      text NOT NULL,
    order_id        text,                                -- empty when the details did not match an order
    code_hash       text NOT NULL,
    tries           int NOT NULL DEFAULT 0,
    used            boolean NOT NULL DEFAULT false,
    created_at      timestamptz NOT NULL DEFAULT now(),
    expires_at      timestamptz NOT NULL
);

CREATE INDEX IF NOT EXISTS challenges_by_email ON challenges (email_hash, created_at);

-- the exact wording a person saw, saved once per version
CREATE TABLE IF NOT EXISTS notices (
    version         text PRIMARY KEY,
    body            text NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now()
);

-- proof that the notice was shown at the first chat and a choice was made
CREATE TABLE IF NOT EXISTS acknowledgements (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    session_ref     text NOT NULL,                       -- random, one per chat
    email_hash      text,                                -- filled in after the order is verified
    order_id        text,
    notice_version  text NOT NULL REFERENCES notices(version),
    language        text NOT NULL CHECK (language IN ('en', 'ms')),
    recorded_at     timestamptz NOT NULL DEFAULT now()
);

-- consent records (Regulations 2013, reg 3: recorded, maintained, and the business must be able to prove it)
CREATE TABLE IF NOT EXISTS consents (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    session_ref     text NOT NULL,
    email_hash      text,
    order_id        text,
    purpose         text NOT NULL CHECK (purpose = 'ai_chat'),
    notice_version  text NOT NULL REFERENCES notices(version),
    language        text NOT NULL CHECK (language IN ('en', 'ms')),
    given_at        timestamptz NOT NULL DEFAULT now(),
    withdrawn_at    timestamptz
);

CREATE INDEX IF NOT EXISTS consents_by_session ON consents (session_ref, id);
CREATE INDEX IF NOT EXISTS consents_by_email ON consents (email_hash);

-- who did what, and when: for security checks and for investigating a data breach
CREATE TABLE IF NOT EXISTS access_log (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    email_hash      text NOT NULL,
    order_id        text,
    event           text NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS accounts (
    id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    email          text NOT NULL UNIQUE,
    email_hash      text NOT NULL UNIQUE,
    password_hash   text NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now(),
    last_login      timestamptz
);

CREATE TABLE IF NOT EXISTS password_resets (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    account_id      bigint NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    code_hash       text NOT NULL,
    expires_at      timestamptz NOT NULL,
    used            boolean NOT NULL DEFAULT false,
    created_at      timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS log_by_email ON access_log (email_hash, created_at);
CREATE INDEX IF NOT EXISTS password_resets_account ON password_resets(account_id, created_at);

ALTER TABLE password_resets ADD COLUMN IF NOT EXISTS tries int NOT NULL DEFAULT 0;

-- PHASE 3: who is a customer and who is staff. 'cust' = customer (default), 'emp' = staff.
ALTER TABLE accounts ADD COLUMN IF NOT EXISTS role text NOT NULL DEFAULT 'cust' CHECK (role IN ('cust', 'emp'));

-- PHASE 2: a new account is only created after the 6-digit code from the e-mail is typed.
-- Until then the e-mail address and the password hash wait here; the row is deleted when the account is made.
CREATE TABLE IF NOT EXISTS pending_signups (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    email           text NOT NULL,
    email_hash      text NOT NULL,
    password_hash   text NOT NULL,
    code_hash       text NOT NULL,
    tries           int NOT NULL DEFAULT 0,
    created_at      timestamptz NOT NULL DEFAULT now(),
    expires_at      timestamptz NOT NULL
);
CREATE INDEX IF NOT EXISTS pending_signups_by_email ON pending_signups (email_hash, created_at);

-- PHASE 3: the staff work list. No ticket text beyond a short redacted preview; no e-mail address, only its fingerprint.
CREATE TABLE IF NOT EXISTS cases (
    thread_id       text PRIMARY KEY,
    email_hash      text NOT NULL,
    category        text,
    preview         text,
    reasons         text,
    status          text NOT NULL CHECK (status IN ('pending', 'completed', 'dropped')),
    decision        text,                                -- auto / approved / edited / rejected
    created_at      timestamptz NOT NULL DEFAULT now(),
    completed_at    timestamptz
);
CREATE INDEX IF NOT EXISTS cases_by_status ON cases (status, created_at);