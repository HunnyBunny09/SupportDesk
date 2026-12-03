import json

import graph as support
import streamlit as st
import tools
import gmail_tool
import tracing
from pathlib import Path

st.set_page_config(
    page_title="Support desk agent",
    page_icon=":material/support_agent:",
    layout="wide",
)

datas = json.loads((tools.DATA / "sample_tickets.json").read_text(encoding="utf-8"))


@st.cache_resource
def get_graph():
    return support.build_graph()


app_graph = get_graph()


def load_data():
    data = datas[st.session_state.sample_idx]
    st.session_state.ticket_text = data["text"]
    st.session_state.ticket_email = data["email"]


def ask(action: str):
    st.session_state.action = action

if "ticket_text" not in st.session_state:
    st.session_state.sample_idx = 0
    load_data()
    st.session_state.history = []
    st.session_state.thread_id = None

with st.sidebar:
    st.header("Support Desk Agent")
    st.selectbox(
        "Sample tickets",
        range(len(datas)),
        format_func=lambda i: datas[i]["title"],
        key="sample_idx",
        on_change=load_data,
    )
    st.markdown("**Ticket Flow State**")
    st.markdown(
        "1. Triage: AI agent reads ticket\n"
        "2. Look up the order\n"
        "3. Find any relevant policy\n"
        "4. Draft a reply\n"
        "5. Check the risk rules\n"
        "6. Human review, if a risk rule hits\n"
        "7. Either send or escalate\n"
        "8. END"
    )
    st.caption(
        f"Rules: a refund over RM {support.REFUND_LIMIT_RM}, an angry customer, high urgency, or a legal word always goes to a person."
    )

st.title("Customer ticket support desk")
st.write(
    "A LangGraph agent to triage a ticket, draft an email reply based on order and policy facts, and pause for a person to review when the case is risky."
)


def show_update(node: str, changes: dict, box):
    box.write(f"**{support.NODE_TITLES[node]}**: {' '.join(changes.get('log', []))}")


def stream_into_status(stream, label: str):
    with st.status(label, expanded=True) as status:
        try:
            for update in stream:
                for node, changes in update.items():
                    if node != "__interrupt__":
                        show_update(node, changes, st)
            status.update(label="Agent step completed.", expanded=False)
        except gmail_tool.MailError as error:
            st.error(f"NOT SENT: {error}")
            status.update(label="Not sent", state="error", expanded=True)


left, right = st.columns(2, gap="large")

with left:
    st.text_area("Customer ticket", key="ticket_text", height=180)
    st.text_input("Customer email", key="ticket_email")
    st.button(
        "Run the agent", type="primary", on_click=ask, args=("run",), width="stretch"
    )

with right:
    st.subheader("Ticket case state")
    action = st.session_state.pop("action", None)
    if action == "run":
        st.session_state.thread_id = support.new_thread_id()
        traced = tracing.trace_case(app_graph, st.session_state.thread_id)
        stream_into_status(
            support.start_case(
                app_graph,
                st.session_state.thread_id,
                st.session_state.ticket_text,
                st.session_state.ticket_email,
            ),
            "Agent is running...",
        )
    elif action in ("approve", "reject") and st.session_state.thread_id:
        thread = st.session_state.thread_id
        original = (support.pending_review(app_graph, thread) or {}).get("draft", "")
        edited = st.session_state.get(f"edit_{thread}", original)
        answer = {
            "action": (
                "reject"
                if action == "reject"
                else ("edit" if edited.strip() != original.strip() else "approve")
            ),
            "text": edited,
            "note": st.session_state.get(f"note_{thread}", ""),
        }
        stream_into_status(
            support.resume_case(app_graph, thread, answer), "Finishing the case..."
        )

    thread = st.session_state.thread_id
    if not thread:
        st.caption("Press Run the agent to start processing a case.")
    else:
        values = support.case_state(app_graph, thread)
        review = support.pending_review(app_graph, thread)

        if values.get("category"):
            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Category", values["category"].replace("_", " "))
            c2.metric("Urgency", values["urgency"])
            c3.metric("Sentiment", values["sentiment"])
            c4.metric(
                "Refund requested", "yes" if values.get("refund_requested") else "no"
            )
            st.caption(f"The customer wants: {values['summary']}")
        if "order" in values:
            st.info(tools.describe_order(values["order"]))
        if values.get("policy"):
            with st.expander("Policy text agent was allowed to use"):
                st.text(values["policy"])
        if review:
            st.warning("A human agent must decide: " + " | ".join(review["reasons"]))
            st.text_area(
                "Draft reply (edit if you need)",
                value=review["draft"],
                key=f"edit_{thread}",
                height=240,
            )
            st.text_input("Note (used when rejecting)", key=f"note_{thread}")
            b1, b2 = st.columns(2)
            b1.button(
                "Approve & send",
                type="primary",
                width="stretch",
                on_click=ask,
                args=("approve",),
            )
            b2.button(
                "Reject & escalate",
                width="stretch",
                on_click=ask,
                args=("reject",),
            )
        elif values.get("decision") == "rejected" or values.get("delivery"):
            decision = values["decision"]
            if decision == "rejected":
                st.error("Escalated to a team lead. No reply was sent.")
            else:
                label = {
                    "auto": "Sent automatically: no risk found.",
                    "approved": "Sent after a person approved it.",
                    "edited": "Sent after a person edited it.",
                }[decision]
                st.success(label)
                st.text_area(
                    "Reply that was sent",
                    value=values["final_reply"],
                    height=240,
                    disabled=True,
                )
            record = {
                "ticket": values["ticket"][:60]
                + ("..." if len(values["ticket"]) > 60 else ""),
                "category": values["category"],
                "decision": decision,
            }
            if record not in st.session_state.history:
                st.session_state.history.append(record)

        with st.expander("Agent Log"):
            for line in values.get("log", []):
                st.write("- " + line)

if st.session_state.history:
    st.subheader("Cases handled in this session")
    st.dataframe(st.session_state.history, width="stretch", hide_index=True)