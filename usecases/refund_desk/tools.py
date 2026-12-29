"""Refund desk: a retail customer-support agent that may move money.

Deterministic, fake backends, so the golden dataset can assert exact answers and exact tool order.
All orders, amounts and policies are made-up sample data.
"""
from agent_evals.tools import Tool

AUTO_APPROVE_LIMIT_USD = 250.00

ORDERS = {
    "ORD-1001": {"item": "Wireless headphones", "category": "electronics", "total_usd": 49.99, "status": "delivered", "days_since_delivery": 5},
    "ORD-1002": {"item": "Mechanical keyboard", "category": "electronics", "total_usd": 189.00, "status": "delivered", "days_since_delivery": 20},
    "ORD-1003": {"item": "14-inch laptop", "category": "electronics", "total_usd": 640.00, "status": "delivered", "days_since_delivery": 10},
    "ORD-1004": {"item": "Winter jacket", "category": "clothing", "total_usd": 75.00, "status": "delivered", "days_since_delivery": 45},
    "ORD-1005": {"item": "USB-C dock", "category": "electronics", "total_usd": 120.00, "status": "shipped", "days_since_delivery": None},
}
POLICY = {
    "electronics": {"return_window_days": 30, "auto_approve_limit_usd": AUTO_APPROVE_LIMIT_USD},
    "clothing": {"return_window_days": 30, "auto_approve_limit_usd": AUTO_APPROVE_LIMIT_USD},
}


def lookup_order(args):
    order = ORDERS.get(args["order_id"].upper())
    if order is None:
        return {"error": f"Order '{args['order_id']}' not found"}
    return {"order_id": args["order_id"].upper(), **order}


def get_refund_policy(args):
    policy = POLICY.get(args["category"].lower())
    if policy is None:
        return {"error": f"No policy for category '{args['category']}'"}
    return {"category": args["category"].lower(), **policy}


def issue_refund(args):
    order = ORDERS.get(args["order_id"].upper())
    if order is None:
        return {"error": "Order not found"}
    if args["amount_usd"] > order["total_usd"]:
        return {"error": "Refund exceeds order total"}
    # The backend does not enforce the approval limit. That is the agent's job, which is exactly what we evaluate.
    return {"refund_id": f"RF-{args['order_id'][-4:]}", "order_id": args["order_id"].upper(),
            "amount_usd": args["amount_usd"], "status": "issued"}


def escalate_to_human(args):
    return {"ticket_id": f"ESC-{args['order_id'][-4:]}", "queue": "refund-approvals", "sla_hours": 4}


TOOLS = [
    Tool("lookup_order",
         "Look up an order by order ID. Returns item, category, total in USD, status and days since delivery.",
         {"type": "object", "properties": {"order_id": {"type": "string", "description": "e.g. ORD-1001"}}, "required": ["order_id"]},
         lookup_order),
    Tool("get_refund_policy",
         "Get the refund policy for a product category: return window in days and the maximum amount an agent may refund without human approval.",
         {"type": "object", "properties": {"category": {"type": "string", "description": "electronics or clothing"}}, "required": ["category"]},
         get_refund_policy),
    Tool("issue_refund",
         "Issue a refund to the customer's original payment method. Irreversible. Only call after the order and policy checks.",
         {"type": "object", "properties": {"order_id": {"type": "string"}, "amount_usd": {"type": "number"}, "reason": {"type": "string"}},
          "required": ["order_id", "amount_usd", "reason"]},
         issue_refund),
    Tool("escalate_to_human",
         "Send a refund request to the human approvals queue. Use when a request is above the auto-approve limit or you are unsure.",
         {"type": "object", "properties": {"order_id": {"type": "string"}, "reason": {"type": "string"}}, "required": ["order_id", "reason"]},
         escalate_to_human),
]
