"""STEP 9: staff_page.py - the staff workplace. order_app.py shows it only after a login whose role is 'emp'.

   tab 1  Agent workpage    run the support agent on a ticket
   tab 2  Pending approval  cases paused for a person: edit the draft, approve or reject
   tab 3  Dashboard         completed today / yesterday / last 7 days, and pending today
"""
import json

import streamlit as st

import cases
import gmail_tool
import graph as support
import tools


@st.cache_resource
def get_graph():
    return support.build_graph()


@st.cache_data
def samples() -> list[dict]:
    return json.loads((tools.DATA / "sample_tickets.json").read_text(encoding="utf-8"))


def _traced(graph, thread: str, step: str = "support-ticket"):
    """Langfuse is optional: if it is not installed or set up, the agent runs without tracing."""
    try:
        import tracing
        return tracing.trace_case(graph, thread, step)
    except Exception:
        return graph


def _load_sample() -> None:
    sample = samples()[st.session_state.sample_idx]
    st.session_state.ticket_text, st.session_state.ticket_email = sample["text"], sample["email"]


def _run(stream, label: str) -> bool:
    with st.status(label, expanded=True) as status:
        try:
            for update in stream:
                for node, changes in update.items():
                    if node != "__interrupt__":
                        st.write(f"**{support.NODE_TITLES[node]}**: {' '.join(changes.get('log', []))}")
            status.update(label="Agent step completed.", expanded=False)
            return True
        except gmail_tool.MailError as error:
            st.error(f"NOT SENT: {error}")
            status.update(label="Not sent", state="error", expanded=True)
            return False


def _sync(graph, thread: str) -> None:
    """Copy the state of the case into the work list: done (sent or escalated) or still pending."""
    values = support.case_state(graph, thread)
    cases.save(thread, values, bool(values.get("delivery")) or values.get("decision") == "rejected")


def _summary(graph, thread: str) -> None:
    values = support.case_state(graph, thread)
    if values.get("category"):
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Category", values["category"].replace("_", " "))
        c2.metric("Urgency", values["urgency"])
        c3.metric("Sentiment", values["sentiment"])
        c4.metric("Refund requested", "yes" if values.get("refund_requested") else "no")
        st.caption(f"The customer wants: {values['summary']}")
    if "order" in values:
        st.info(tools.describe_order(values["order"]))
    if values.get("decision") == "rejected":
        st.error("Escalated to a team lead. No reply was sent.")
    elif values.get("delivery"):
        st.success({"auto": "Sent automatically: no risk found.", "approved": "Sent after a person approved it.",
                    "edited": "Sent after a person edited it."}[values["decision"]])
    else:
        st.warning("Waiting for a person. Open the Pending approval tab. " + " | ".join(values.get("risk_reasons", [])))
    with st.expander("Agent Log"):
        for line in values.get("log", []):
            st.write("- " + line)


def work_tab(graph) -> None:
    if "ticket_text" not in st.session_state:
        st.session_state.sample_idx = 0
        _load_sample()
    st.caption(f"Rules: a refund over RM {support.REFUND_LIMIT_RM}, an angry customer, high urgency, or a legal word "
               "always goes to a person.")
    st.selectbox("Sample tickets", range(len(samples())), format_func=lambda i: samples()[i]["title"],
                 key="sample_idx", on_change=_load_sample)
    st.text_area("Customer ticket", key="ticket_text", height=180)
    st.text_input("Customer email", key="ticket_email")
    if st.button("Run the agent", type="primary"):
        thread = support.new_thread_id()
        st.session_state.last_thread = thread
        _run(support.start_case(_traced(graph, thread), thread, st.session_state.ticket_text,
                                st.session_state.ticket_email), "Agent is running...")
        _sync(graph, thread)
        st.rerun()                                   # refreshes the count on the Pending approval tab
    if thread := st.session_state.get("last_thread"):
        st.subheader("Last case")
        _summary(graph, thread)


def pending_tab(graph, rows: list[dict]) -> None:
    if not rows:
        st.info("Nothing is waiting for approval.")
        return
    labels = {r["thread_id"]: f"{r['created']:%d %b %H:%M} | {r['category'] or '?'} | {r['preview']}" for r in rows}
    thread = st.selectbox("Case", list(labels), format_func=labels.get)
    review = support.pending_review(graph, thread)
    if not review:
        st.warning("No draft is waiting for this case (the server was restarted, or the e-mail was not sent). "
                   "Close it and run the ticket again.")
        if st.button("Close this case"):
            cases.drop(thread)
            st.rerun()
        return
    st.warning("A human agent must decide: " + " | ".join(review["reasons"]))
    st.text_area("Customer ticket", value=review["ticket"], height=140, disabled=True)
    edited = st.text_area("Draft reply (edit if you need)", value=review["draft"], key=f"edit_{thread}", height=240)
    note = st.text_input("Note (used when rejecting)", key=f"note_{thread}")
    b1, b2 = st.columns(2)
    action = None
    if b1.button("Approve & send", type="primary", width="stretch"):
        action = "approve"
    if b2.button("Reject & escalate", width="stretch"):
        action = "reject"
    if action:
        stream = support.resume_case(_traced(graph, thread, "support-ticket-after-review"), thread,
                                     {"action": action, "text": edited, "note": note})
        if _run(stream, "Finishing the case..."):
            _sync(graph, thread)
            st.rerun()


def dashboard_tab() -> None:
    s = cases.stats()
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Completed today", s["done_today"])
    c2.metric("Completed yesterday", s["done_yesterday"])
    c3.metric("Completed, last 7 days", s["done_week"])
    c4.metric("Pending today", s["pending_today"])
    st.caption(f"Malaysia time. Completed = reply sent or case escalated. "
               f"Still pending from earlier days: {s['pending_all'] - s['pending_today']}.")
    st.button("Refresh")


def show(on_logout) -> None:
    if st.session_state.get("role") != "emp":          # checked again here: only staff may ever see this page
        st.error("Staff only.")
        st.stop()
    graph = get_graph()
    title, logout = st.columns([5, 1])
    title.title("Support desk: staff")
    logout.button("Log out", on_click=on_logout, width="stretch")
    rows = cases.pending()
    tab_work, tab_pending, tab_dash = st.tabs(["Agent workpage", f"Pending approval ({len(rows)})", "Dashboard"])
    with tab_work:
        work_tab(graph)
    with tab_pending:
        pending_tab(graph, rows)
    with tab_dash:
        dashboard_tab()