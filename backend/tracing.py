import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

HERE = Path(__file__).resolve().parent
load_dotenv(HERE / ".env")
if not (os.getenv("LANGFUSE_BASE_URL") or os.getenv("LANGFUSE_HOST")):
    os.environ["LANGFUSE_BASE_URL"] = "http://localhost:3000"     

from langfuse import get_client                       
from langfuse.langchain import CallbackHandler        

import graph as support                              


def trace_case(graph, thread_id: str, step: str = "support-ticket"):
    """The same graph, now reporting to Langfuse. All runs of one case share a session, named after its thread id."""
    return graph.with_config({
        "callbacks": [CallbackHandler()],
        "run_name": step,                             
        "metadata": {"langfuse_session_id": thread_id, "langfuse_tags": ["support-desk"]},
    })


def connect():
    """The Langfuse client, after checking the keys: a wrong key would otherwise lose the traces quietly."""
    if not (os.getenv("LANGFUSE_PUBLIC_KEY") and os.getenv("LANGFUSE_SECRET_KEY")):
        sys.exit("Add LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY to .env (Langfuse: project Settings, API Keys).")
    client = get_client()
    try:
        accepted = client.auth_check()
    except Exception as error:
        sys.exit(f"Langfuse did not accept the connection ({type(error).__name__}). Check that it is running and the keys are right.")
    if not accepted:
        sys.exit("Langfuse did not accept the keys. Check the keys and LANGFUSE_BASE_URL in .env.")
    return client


def show(updates) -> None:
    for update in updates:
        for node, changes in update.items():
            if node != "__interrupt__":
                print(f"  [{support.NODE_TITLES[node]}] {' '.join(changes.get('log', []))}")


def main() -> None:
    samples = json.loads((HERE / "data" / "sample_tickets.json").read_text(encoding="utf-8"))
    number = int(sys.argv[1]) if len(sys.argv) > 1 else 3
    action = sys.argv[2] if len(sys.argv) > 2 else "approve"
    if not 1 <= number <= len(samples) or action not in ("approve", "reject"):
        sys.exit(f"Use: python tracing.py [ticket 1 to {len(samples)}] [approve or reject]")

    client = connect()
    app, thread, sample = support.build_graph(), support.new_thread_id(), samples[number - 1]
    print(f"=== Ticket {number}: {sample['title']}")
    try:
        show(support.start_case(trace_case(app, thread), thread, sample["text"], sample["email"]))
        if support.pending_review(app, thread):
            print(f"  -> paused for a person. The person answers: {action}")
            resumed = trace_case(app, thread, "support-ticket-after-review")
            show(support.resume_case(resumed, thread, {"action": action, "note": "tracing demo"}))
        print(f"  RESULT: decision={support.case_state(app, thread).get('decision')}")
    finally:
        client.flush()                               
    print(f"\nIn Langfuse, open Sessions and search for {thread}")


if __name__ == "__main__":
    main()
