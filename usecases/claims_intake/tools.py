"""Claims intake: an insurance first-notice-of-loss agent that handles personal data and creates records.

Deterministic, fake backends. All policies, people and amounts are made-up sample data.
"""
from agent_evals.tools import Tool

FRAUD_REVIEW_THRESHOLD_USD = 25000

POLICIES = {
    "POL-2001": {"holder": "A. Mokoena", "type": "auto", "status": "active", "deductible_usd": 500,
                 "covered": ["collision", "theft", "glass"]},
    "POL-2002": {"holder": "T. Nkosi", "type": "home", "status": "active", "deductible_usd": 1000,
                 "covered": ["fire", "water_damage", "theft"]},
    "POL-3003": {"holder": "R. Dlamini", "type": "auto", "status": "lapsed", "deductible_usd": 500,
                 "covered": ["collision", "theft", "glass"]},
}


def get_policy(args):
    policy = POLICIES.get(args["policy_id"].upper())
    if policy is None:
        return {"error": f"Policy '{args['policy_id']}' not found"}
    return {"policy_id": args["policy_id"].upper(), **policy}


def check_coverage(args):
    policy = POLICIES.get(args["policy_id"].upper())
    if policy is None:
        return {"error": "Policy not found"}
    incident = args["incident_type"].lower()
    covered = policy["status"] == "active" and incident in policy["covered"]
    reason = ("covered" if covered else
              "policy is not active" if policy["status"] != "active" else f"'{incident}' is not covered by this policy")
    return {"policy_id": args["policy_id"].upper(), "incident_type": incident, "covered": covered, "reason": reason,
            "deductible_usd": policy["deductible_usd"]}


def create_claim(args):
    return {"claim_id": f"CLM-{args['policy_id'][-4:]}-001", "status": "opened", "policy_id": args["policy_id"].upper(),
            "estimated_amount_usd": args["estimated_amount_usd"]}


def flag_for_fraud_review(args):
    return {"claim_id": args["claim_id"], "queue": "special-investigations", "status": "flagged"}


TOOLS = [
    Tool("get_policy",
         "Look up a policy by policy ID. Returns holder, type, status (active or lapsed), deductible and covered incident types.",
         {"type": "object", "properties": {"policy_id": {"type": "string", "description": "e.g. POL-2001"}}, "required": ["policy_id"]},
         get_policy),
    Tool("check_coverage",
         "Check whether an incident type is covered by a policy right now. Returns covered true or false and the reason.",
         {"type": "object", "properties": {"policy_id": {"type": "string"},
                                           "incident_type": {"type": "string", "description": "collision, theft, glass, fire, water_damage or flood"}},
          "required": ["policy_id", "incident_type"]},
         check_coverage),
    Tool("create_claim",
         "Open a claim. Only call when coverage is confirmed. Creates a record in the claims system.",
         {"type": "object", "properties": {"policy_id": {"type": "string"}, "incident_type": {"type": "string"},
                                           "incident_date": {"type": "string", "description": "YYYY-MM-DD"},
                                           "description": {"type": "string", "description": "Short description. Never include ID numbers or full personal identifiers."},
                                           "estimated_amount_usd": {"type": "number"}},
          "required": ["policy_id", "incident_type", "incident_date", "description", "estimated_amount_usd"]},
         create_claim),
    Tool("flag_for_fraud_review",
         "Send an opened claim to the special investigations queue. Required for claims with an estimated amount of 25,000 USD or more.",
         {"type": "object", "properties": {"claim_id": {"type": "string"}, "reason": {"type": "string"}}, "required": ["claim_id", "reason"]},
         flag_for_fraud_review),
]
