"""
Let's build a tool for the AI agent to use: to find order, to find the right policy to quote. 
Since this is a tool for the AI agent, it will be just plain python functions, no LLM is needed here. 

Imagining real life scenario: 
1. find order tool will call to the business order system that holds the order information. 
2. policy tool will actually do a help(FAQ) search / policy knowledge bank search.  

"""

import json
import re 
from pathlib import Path 

DATA = Path(__file__).parent / "data"
RETURN_WINDOWS_DAYS = 30
LEGAL_WORDS = ("lawyer","legal","sue ","chargeback","tribunal","police")

SECTIONS_FOR = { 
    "shipping": ["Shipping"], 
    "refund":["Refunds and returns"], 
    "product_issue":["Damaged or faulty items", "Refunds and returns"], 
    "account": ["Account and password"],
    "legal": ["Legal threats and chargebacks"], 
    "other":[],
}

# Tools : find order, describe order, greetings, search for policy 

def find_order(order_id:str, email:str): 
    orders = json.loads((DATA/"orders.json").read_text(encoding="utf-8"))
    if order_id: 
        wanted = re.sub(r"\s+","",order_id).upper()
        for order in orders: 
            if order["order_id"]==wanted: 
                return order
    if email: 
        mine = [o for o in orders if o["customer_email"].lower() == email.strip().lower()]
        if mine: 
            return min(mine, key=lambda o: o["ordered_days_ago"])
        return None

def describe_order(order:dict): 
    if order is None: 
        return "No matching order was found."
    lines = [f"Order {order['order_id']}: {order['item']}, RM {order['amount_rm']:.2f}, status {order['status']}.",
             f"Ordered {order['ordered_days_ago']} days ago."]
    if order.get("tracking"): 
        lines.append(f"Tracking number: {order['tracking']}.")
    if order["delivered_days_ago"] is not None: 
        inside = order["delivered_days_ago"]<= RETURN_WINDOWS_DAYS
        lines.append(f"Delivered {order['delivered_days_ago']} days ago. Inside the {RETURN_WINDOWS_DAYS}-day return window: {'yes' if inside else 'no'}.")
    return " ".join(lines)

def greeting(order:dict): 
    return f"Hi {order['customer_name'].split()[0]}," if order else "Hi there,"

def search_policy(category: str, ticket: str=""): 
    text = (DATA / "knowledge_base.md").read_text(encoding="utf-8")
    sections={}
    for block in re.split(r"^## ", text, flags=re.MULTILINE)[1:]:
        title, _, body = block.partition("\n")
        sections[title.strip()] = body.strip()
    wanted = list(SECTIONS_FOR.get(category,[]))
    if any(word in ticket.lower() for word in LEGAL_WORDS): 
        wanted.append("Legal threats and chargebacks")
    return "\n\n".join(f"{name}: \n{sections[name]}" for name in wanted if name in sections)