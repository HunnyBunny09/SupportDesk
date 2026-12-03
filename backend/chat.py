"""STEP 7: chat.py - questions about the one verified order.

   START -> redact -> answer -> END

The model gets the order facts without name or e-mail address, the shop policy, and the question with identifiers
removed. It can only read. Nothing is sent to the model unless this chat session's consent is on record.
"""
import logging
import re
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

import db
import graph as agent
import privacy
import tools

log = logging.getLogger("chat")
MAX_QUESTION, PER_HOUR, HISTORY = 500, 20, 6
ANY_ORDER = re.compile(r"\b[A-Z]{2}-\d{3,10}\b", re.IGNORECASE)
SORRY = "Sorry, I cannot answer right now. Your order status is shown above."

RULES = (
    "You answer a customer's questions about ONE order at Riverside Gadgets, an online shop in Malaysia.\n"
    "Use ONLY the order facts and policy below. Never invent dates, tracking numbers or promises.\n"
    "You cannot change, cancel or refund anything: say that the support team handles that.\n"
    "Never ask for personal details such as a name, IC number, address, phone or card number.\n"
    "Answer in the language of the question (English or Bahasa Malaysia), in plain text, at most 80 words.")


class ChatError(Exception):
    """A message that is safe to show the person."""


class ChatState(TypedDict, total=False):
    order: dict
    question: str
    history: list[dict]
    answer: str


def redact(state: ChatState) -> dict:
    return {"question": privacy.redact(state["question"])}


def answer(state: ChatState) -> dict:
    order = state["order"]
    asked = {found.upper() for found in ANY_ORDER.findall(state["question"])}
    if asked - {order["order_id"]}:                       # no model needed, so nothing can leak or be made up
        return {"answer": f"This chat is only about order {order['order_id']}. To check another order, end the "
                          "session and verify that order."}
    policy = "\n\n".join(tools.search_policy(topic) for topic in ("shipping", "refund"))
    facts = tools.describe_order(order)                   # no name and no e-mail address in it
    messages = [("system", f"{RULES}\n\nORDER FACTS:\n{facts}\n\nPOLICY:\n{policy}")]
    messages += [("human" if m["role"] == "customer" else "ai", m["content"]) for m in state.get("history", [])]
    reply = agent.get_llm().invoke(messages + [("human", state["question"])]).content.strip()
    if {found.upper() for found in ANY_ORDER.findall(reply)} - {order["order_id"]}:
        reply = "Here is what our records show."
    return {"answer": f"{reply}\n\nFrom our records: order {order['order_id']} is {order['status']}."}


def build_chat_graph():
    builder = StateGraph(ChatState)
    builder.add_node("redact", redact)
    builder.add_node("answer", answer)
    builder.add_edge(START, "redact")
    builder.add_edge("redact", "answer")
    builder.add_edge("answer", END)
    return builder.compile()                              # no checkpointer: chat messages are not saved


CHAT = build_chat_graph()


def ask(order: dict, email: str, session_ref: str, question: str, history: list[dict]) -> tuple[str, str]:
    """Returns (the question as it was sent, the answer). The history holds only earlier redacted messages."""
    question = (question or "").replace("\x00", "").strip()
    if not 2 <= len(question) <= MAX_QUESTION:
        raise ChatError(f"Ask in 2 to {MAX_QUESTION} characters.")
    if not privacy.has_consent(session_ref):              # checked here too, not only on the screen
        raise ChatError("The AI chat needs your consent.")
    with db.connect() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (privacy.fingerprint(email),))
        asked = conn.execute("""SELECT count(*) AS n FROM access_log WHERE email_hash = %s AND event = 'chat'
                                AND created_at > now() - interval '1 hour'""",
                             (privacy.fingerprint(email),)).fetchone()["n"]
        if asked >= PER_HOUR:
            raise ChatError(f"You have asked {PER_HOUR} questions in the last hour. Please try again later.")
        privacy.record(conn, email, order["order_id"], "chat")
    try:
        done = CHAT.invoke({"order": order, "question": question, "history": history[-HISTORY:]})
    except Exception as error:
        log.error("chat answer failed: %s", type(error).__name__)       # the message itself is not written to logs
        return privacy.redact(question), SORRY
    return done["question"], done["answer"]
