"""STEP 8: order_app.py - the one page for customers AND staff. Log in first; the role decides what happens next.

   customer: log in / sign up -> notice (choose: with AI / without AI) -> order number -> e-mail -> code -> order status and questions
   staff (role 'emp'): log in -> staff_page (agent workpage, pending approval, dashboard)

   streamlit run order_app.py --server.port 8614 --server.address 127.0.0.1
"""
import json
import re
import secrets
import time
import psycopg
import streamlit as st
import chat
import db
import privacy
import tools
import verify
import auth
import staff_page

# the words on the screen, in both languages (section 7(3): notice and choice in the national and English languages)
WORDS = {
    "en": {"title": "Check your order", "read": "Privacy notice", "choose": "First choose one of the buttons above",
           "agree": "Agree and chat with AI", "without": "Continue without AI", "end": "End chat",
           "ask_order": "What is your order number? For example RG-1003.",
           "bad_order": "I did not find an order number. Type it as written, for example RG-1003.",
           "ask_email": "What is the e-mail address on that order?",
           "bad_email": "That is not an e-mail address. Please type it again.",
           "ended": "Chat ended.",
           "no_consent":"You choose not to give consent for the AI chat.",
           "back": "Back to consent form",
           "need_login": "Log in or create an account to use the chat.",
           "login_tab": "Log in", "signup_tab": "Create account", "forgot_tab": "Forgot password",
           "email": "E-mail address", "password": "Password", "password2": "Repeat password",
           "do_login": "Log in", "do_signup": "Create account", "send_code": "Send reset code",
           "code": "6-digit code from your e-mail", "new_password": "New password", "do_reset": "Set new password",
           "account_made": "Account created. You can now log in.",
           "reset_sent": "If that e-mail has an account, a code is on its way.",
           "reset_done": "Password changed. Now open the Log in tab.",
           "mismatch": "The two passwords are not the same.", "other_email": "Use another e-mail",
           "logout": "Log out", "exists": "Email existed in the system. Please log in.",
           "reset_link": "Forgot password? Click here to reset password", "forgot_q": "Forgot password?",
           "signup_sent": "A 6-digit code was sent to your e-mail address. Type it below to create your account.",
           "do_confirm": "Confirm and create account",
           "sent": "If these details match an order, a 6-digit code is on its way to that e-mail address. Type the code. "
                   "Type NEW to start with other details.",
           "bad_code": "Type the 6-digit code, or NEW to start with other details.",
           "verified": "Verified. Here is your order:", "ask_ai": "You can now ask about this order.",
           "no_ai": "The AI chat is off, so here is your order from our records:",
           "turn_on": "Turn on the AI chat", "withdraw": "Withdraw my consent", "withdrawn": "Consent withdrawn. The AI chat is off.",
           "turned_on": "The AI chat is on. Ask about this order.", "download": "Download my data",
           "hint_order": "Order number", "hint_email": "E-mail address", "hint_code": "6-digit code",
           "hint_ask": "Ask about this order"},
    "ms": {"title": "Semak pesanan anda", "read": "Notis privasi", "choose": "Pilih satu butang di atas dahulu",
           "agree": "Setuju dan sembang AI", "without": "Teruskan tanpa AI", "end": "Tamatkan sembang",
           "ask_order": "Apakah nombor pesanan anda? Contohnya RG-1003.",
           "bad_order": "Nombor pesanan tidak dijumpai. Taip seperti yang tertulis, contohnya RG-1003.",
           "ask_email": "Apakah alamat e-mel pada pesanan itu?",
           "bad_email": "Itu bukan alamat e-mel. Sila taip semula.",
           "ended": "Sembang ditamatkan.",
           "no_consent":"Anda memilih untuk tidak memberi persetujuan untuk sembang AI.",
           "back": "Kembali ke borang persetujuan",
           "need_login": "Log masuk atau cipta akaun untuk menggunakan sembang.",
           "login_tab": "Log masuk", "signup_tab": "Cipta akaun", "forgot_tab": "Lupa kata laluan",
           "email": "Alamat e-mel", "password": "Kata laluan", "password2": "Ulang kata laluan",
           "do_login": "Log masuk", "do_signup": "Cipta akaun", "send_code": "Hantar kod set semula",
           "code": "Kod 6 digit daripada e-mel anda", "new_password": "Kata laluan baharu", "do_reset": "Tetapkan kata laluan baharu",
           "account_made": "Akaun dicipta. Anda boleh log masuk sekarang.",
           "reset_sent": "Jika e-mel itu mempunyai akaun, kod sedang dihantar.",
           "reset_done": "Kata laluan ditukar. Sila buka tab Log masuk.",
           "mismatch": "Kedua-dua kata laluan tidak sama.", "other_email": "Guna e-mel lain",
           "logout": "Log keluar", "exists": "E-mel sudah wujud dalam sistem. Sila log masuk.",
           "reset_link": "Lupa kata laluan? Klik di sini untuk set semula kata laluan", "forgot_q": "Lupa kata laluan?",
           "signup_sent": "Kod 6 digit telah dihantar ke alamat e-mel anda. Taip kod itu di bawah untuk mencipta akaun.",
           "do_confirm": "Sahkan dan cipta akaun",
           "sent": "Jika butiran ini sepadan dengan pesanan, kod 6 digit sedang dihantar ke alamat e-mel tersebut. "
                   "Taip kod itu. Taip BARU untuk mula dengan butiran lain.",
           "bad_code": "Taip kod 6 digit, atau BARU untuk mula dengan butiran lain.",
           "verified": "Disahkan. Ini pesanan anda:", "ask_ai": "Anda boleh bertanya tentang pesanan ini.",
           "no_ai": "Sembang AI dimatikan, jadi ini pesanan anda daripada rekod kami:",
           "turn_on": "Hidupkan sembang AI", "withdraw": "Tarik balik persetujuan",
           "withdrawn": "Persetujuan ditarik balik. Sembang AI dimatikan.",
           "turned_on": "Sembang AI dihidupkan. Tanya tentang pesanan ini.", "download": "Muat turun data saya",
           "hint_order": "Nombor pesanan", "hint_email": "Alamat e-mel", "hint_code": "Kod 6 digit",
           "hint_ask": "Tanya tentang pesanan ini"},
}

st.set_page_config(page_title="Riverside Gadgets: check your order", page_icon=":speech_balloon:")
language = privacy.LANGUAGES[st.radio("Language / Bahasa", list(privacy.LANGUAGES), horizontal=True, key="language")]
T = WORDS[language]
if st.session_state.get("role") != "emp":
    st.title(T["title"])


@st.cache_resource(ttl=3600)
def housekeeping() -> None:
    privacy.purge()                                    # at most once an hour while the page is used


# nothing is asked of the visitor until the database and the privacy settings are ready
if privacy.problems():
    st.error("This page is not set up yet. Run: python manage.py check-db")
    st.stop()
try:
    with db.connect() as conn:
        conn.execute("SELECT 1 FROM accounts, password_resets, pending_signups, cases, challenges, notices, acknowledgements, consents, access_log LIMIT 1")
    housekeeping()
except (psycopg.Error, RuntimeError):
    st.error("The database is not ready. Run: python manage.py check-db")
    st.stop()

state = st.session_state
SESSION_KEYS = ("step", "ref", "messages", "history", "order_id", "email", "challenge", "seen", "tick", "tick_later",
                "account", "role", "reset_email", "signup_email", "auth_view", "next_view", "flash",
                "su_email", "su_pw", "su_pw2", "rp_pw", "rp_pw2", "fp_email",          # typed values: gone at log out
                "ticket_text", "ticket_email", "sample_idx", "last_thread")             # staff page


def end_chat() -> None:
    for name in SESSION_KEYS:
        state.pop(name, None)


if "step" in state and time.time() - state.get("seen", 0) > privacy.IDLE_MINUTES * 60:
    end_chat()
if "step" not in state:
    state.step, state.ref, state.messages, state.history = "notice", secrets.token_urlsafe(24), [], []
state.seen = time.time()


def go_to(view: str) -> None:
    state.auth_view = view


def reset_link(key: str) -> None:
    """The blue link: opens the Forgot password view."""
    st.button(":blue[" + T["reset_link"] + "]", type="tertiary", on_click=go_to, args=("forgot",), key=key)


def auth_screen() -> None:
    with st.expander(T["read"]):                         # the notice is visible before any e-mail or password is typed
        st.markdown(privacy.notice(language))
    if "next_view" in state:                             # a view change asked for during this run (a widget key cannot be set after it is drawn)
        state.auth_view = state.pop("next_view")
    state.setdefault("auth_view", "login")
    if message := state.pop("flash", None):
        st.success(message)
    names = {"login": T["login_tab"], "signup": T["signup_tab"], "forgot": T["forgot_tab"]}
    st.radio("menu", list(names), format_func=names.get, horizontal=True, key="auth_view", label_visibility="collapsed")
    view = state.auth_view

    if view == "login":
        with st.form("login_form"):
            email = st.text_input(T["email"])
            password = st.text_input(T["password"], type="password")
            go = st.form_submit_button(T["do_login"], type="primary")
        if go:
            try:
                state.account, state.role = auth.login(email, password)     # role: 'cust' or 'emp'
                st.rerun()
            except auth.AuthError as error:
                st.error(str(error))
        reset_link("login_reset_link")

    elif view == "signup":
        if "signup_email" not in state:                  # part 1: e-mail + password -> database check -> code is e-mailed
            with st.form("signup_form"):
                email = st.text_input(T["email"], key="su_email")
                password = st.text_input(T["password"], type="password", key="su_pw")
                again = st.text_input(T["password2"], type="password", key="su_pw2")
                go = st.form_submit_button(T["do_signup"], type="primary")
            if go:
                if password != again:
                    st.error(T["mismatch"])
                else:
                    try:
                        auth.request_signup(email, password)
                        state.signup_email = email.strip().lower()
                        st.rerun()
                    except auth.EmailExists:
                        st.error(T["exists"])
                        reset_link("signup_reset_link")
                    except auth.AuthError as error:
                        st.error(str(error))
        else:                                            # part 2: type the 6-digit code -> the account is created
            st.info(T["signup_sent"])
            with st.form("confirm_form", clear_on_submit=True):
                code = st.text_input(T["code"])
                go = st.form_submit_button(T["do_confirm"], type="primary")
            if go:
                try:
                    auth.confirm_signup(state.signup_email, code)
                    state.pop("signup_email")
                    state.flash, state.next_view = T["account_made"], "login"
                    st.rerun()
                except auth.EmailExists:
                    state.pop("signup_email")
                    state.next_view = "login"
                    state.flash = T["exists"]
                    st.rerun()
                except auth.AuthError as error:
                    st.error(str(error))
            st.button(T["other_email"], on_click=lambda: state.pop("signup_email", None))

    else:                                                # forgot password
        if "reset_email" not in state:                   # part 1: ask for the code
            with st.form("forgot_form"):
                email = st.text_input(T["email"], key="fp_email")
                go = st.form_submit_button(T["send_code"])
            if go:
                try:
                    auth.request_reset(email)
                    state.reset_email = email.strip().lower()
                    st.rerun()
                except auth.AuthError as error:
                    st.error(str(error))
        else:                                            # part 2: code + new password
            st.info(T["reset_sent"])
            with st.form("reset_form", clear_on_submit=True):
                code = st.text_input(T["code"])
                password = st.text_input(T["new_password"], type="password", key="rp_pw")
                again = st.text_input(T["password2"], type="password", key="rp_pw2")
                go = st.form_submit_button(T["do_reset"], type="primary")
            if go:
                if password != again:
                    st.error(T["mismatch"])
                else:
                    try:
                        auth.reset_password(state.reset_email, code, password)
                        state.pop("reset_email")
                        state.flash, state.next_view = T["reset_done"], "login"
                        st.rerun()
                    except auth.AuthError as error:
                        st.error(str(error))
            st.button(T["other_email"], on_click=lambda: state.pop("reset_email", None))


if "account" not in state:                               # nothing below this line is reachable without a login
    st.info(T["need_login"])
    auth_screen()
    st.stop()

if state.get("role") == "emp":                           # staff go straight to the agent workpage, never to the customer chat
    staff_page.show(on_logout=end_chat)
    st.stop()


def say(text: str, who: str = "assistant") -> None:
    state.messages.append((who, text))


def mask(email: str) -> str:
    name, _, domain = email.partition("@")
    return f"{name[:1]}***@{domain}"


def choose(ai: bool) -> None:
    if ai and not state.get("tick"):
        return
    privacy.record_choice(state.ref, language, ai)
    state.step = "order"                  # with or without AI, the next question is the order number
    say(WORDS[language]["ask_order"])

def back_to_consent() -> None:
    state.step = "notice"
    state.ref = secrets.token_urlsafe(24)
    state.messages = []
    state.history = []

    state.pop("order_id", None)
    state.pop("email", None)
    state.pop("challenge", None)
    state.pop("tick", None)
    state.pop("tick_later", None)
    

def current_order() -> dict | None:
    return verify.find_order(state.order_id, state.email)


def received() -> None:
    """One message from the customer. Before verification, plain code reads it: nothing goes to the AI.
    The transcript never keeps the raw text, only the part that was used, masked or redacted."""
    text = (state.typed or "").strip()
    state.seen = time.time()
    if state.step in ("email", "code") and text.upper() in ("NEW", "BARU"):
        state.step = "order"
        say(text.upper(), "user")
        say(T["ask_order"])
    elif state.step == "order":
        found = re.search(r"\b[A-Za-z]{2}-\d{3,10}\b", text)
        say(found.group().upper() if found else "...", "user")
        if not found:
            say(T["bad_order"])
            return
        state.order_id, state.step = found.group().upper(), "email"
        say(T["ask_email"])
    elif state.step == "email":
        found = re.search(r"[^@\s,;<>\"]+@[^@\s,;<>\"]+\.[A-Za-z]{2,}", text)
        email = found.group().lower().rstrip(".") if found else ""
        say(mask(email) if email else "...", "user")
        if not email:
            say(T["bad_email"])
            return
        try:
            state.challenge = verify.request_code(state.order_id, email)
            state.email, state.step = email, "code"
            say(T["sent"])
        except verify.VerifyError as error:
            say(str(error))
    elif state.step == "code":
        found = re.search(r"(?<!\d)\d{6}(?!\d)", text)
        say("••••••" if found else "...", "user")
        if not found:
            say(T["bad_code"])
            return
        try:
            state.order_id = verify.confirm(state.challenge, found.group(), state.email)
        except verify.VerifyError as error:
            say(f"{error} {T['bad_code']}")
            return
        privacy.link(state.ref, state.email, state.order_id)
        state.step = "ready"
        say(f"{T['verified']}\n{tools.describe_order(current_order())}")
        if privacy.has_consent(state.ref):
            say(T["ask_ai"])
    elif state.step == "ready":
        order = current_order()
        if not order:
            end_chat()
        elif not privacy.has_consent(state.ref):          # straight from the records: no AI, nothing sent abroad
            say(privacy.redact(text), "user")
            say(f"{T['no_ai']}\n{tools.describe_order(order)}")
        else:
            try:
                with st.spinner("..."):
                    sent, reply = chat.ask(order, state.email, state.ref, text, state.history)
                say(sent, "user")
                say(reply)
                state.history += [{"role": "customer", "content": sent}, {"role": "agent", "content": reply}]
            except chat.ChatError as error:
                say(str(error))


def turn_on() -> None:
    if state.get("tick_later"):
        privacy.give_consent(state.ref, state.email, state.order_id, language)
        say(WORDS[language]["turned_on"])


def take_back() -> None:
    privacy.withdraw(state.ref, state.email, state.order_id)
    state.history = []
    state.pop("tick", None)
    state.pop("tick_later", None)
    say(WORDS[language]["withdrawn"])


st.button(T["logout"], on_click=end_chat)             # clears the session: a browser Back button finds the login page again

window = st.container(height=460)
with window:
    with st.chat_message("assistant"):                 # the first message of every chat is the notice
        if state.step == "notice":
            st.markdown(privacy.notice(language))
        else:
            with st.expander(T["read"]):
                st.markdown(privacy.notice(language))
    for who, text in state.messages:
        with st.chat_message(who):
            st.text(text) 
            
if state.step == "ended":
    st.title(T["ended"])
    st.error(T["no_consent"])
    st.button(
        T["back"],
        type="primary",
        on_click=back_to_consent,
        width="stretch"
    )
    st.stop()                             # st.text: shown as it is, never as a page

if state.step == "notice":
    st.checkbox(privacy.consent_wording(language), key="tick")             # never ticked in advance
    agree, without = st.columns(2)
    agree.button(T["agree"], type="primary", on_click=choose, args=(True,), disabled=not state.get("tick"), width="stretch")
    without.button(T["without"], on_click=choose, args=(False,), width="stretch")
    st.chat_input(T["choose"], disabled=True)          # nothing can be typed before the notice and a choice
    st.stop()

if state.step == "ready":
    order = current_order()
    if not order:
        end_chat()
        st.rerun()
    if privacy.has_consent(state.ref):
        st.button(T["withdraw"], on_click=take_back)
    else:
        st.checkbox(privacy.consent_wording(language), key="tick_later")
        st.button(T["turn_on"], on_click=turn_on, disabled=not state.get("tick_later"))
    st.download_button(T["download"], json.dumps(privacy.export(state.email, order), indent=2, ensure_ascii=False),
                       "my_data.json", "application/json", on_click=privacy.log,
                       args=(state.email, state.order_id, "data_downloaded"))

st.chat_input(T[{"order": "hint_order", "email": "hint_email", "code": "hint_code", "ready": "hint_ask"}[state.step]],
              key="typed", on_submit=received, max_chars=chat.MAX_QUESTION)