"""Module 04: where rules live, and the human approval step.

The AI can only call save_draft(). A draft never gives a discount: the engine serves only
"active" rules, and only approve() makes a rule active. approve() needs a person's id, runs
the validator again, and records who approved.

RuleStore keeps rules in memory, optionally saved to a JSON file (local runs, tests).
On AWS the same calls would go to DynamoDB (see infra/); that store is not part of this repo yet.
"""
import copy
import json
import threading
from pathlib import Path

from .validator import validate_rule

AI_AUTHOR = "ai"


class ApprovalError(ValueError):
    pass


class RuleStore:
    def __init__(self, rules=None, path=None):
        self.path = Path(path) if path else None
        self._lock = threading.Lock()
        self._uses = {}  # (rule_id, day) -> uses
        if self.path and self.path.exists():
            rules = json.loads(self.path.read_text(encoding="utf-8"))
        self._rules = {r["rule_id"]: copy.deepcopy(r) for r in (rules or [])}

    # ---- read
    def all(self, store_id=None, status=None):
        return [copy.deepcopy(r) for _, r in sorted(self._rules.items())
                if (store_id is None or r["store_id"] == store_id) and (status is None or r["status"] == status)]

    def get(self, rule_id):
        r = self._rules.get(rule_id)
        return copy.deepcopy(r) if r else None

    # ---- write
    def _persist(self):
        if self.path:
            self.path.write_text(json.dumps(list(self._rules.values()), indent=2) + "\n", encoding="utf-8")

    def next_id(self, store_id):
        n = sum(1 for r in self._rules if r.startswith(f"r-{store_id}-")) + 1
        while f"r-{store_id}-{n:03d}" in self._rules:
            n += 1
        return f"r-{store_id}-{n:03d}"

    def save_draft(self, rule, stock, guardrails, author=AI_AUTHOR):
        """Save a rule as a draft. Whatever status the caller sent, it is stored as "draft",
        with no approver. Returns (rule_id, errors); nothing is saved when errors is not empty."""
        with self._lock:
            r = copy.deepcopy(rule)
            r["rule_id"] = self.next_id(r.get("store_id", "X"))
            r["status"] = "draft"
            r["created_by"] = author
            r.pop("approved_by", None)
            errs = validate_rule(r, stock, guardrails)
            if errs:
                return None, errs
            self._rules[r["rule_id"]] = r
            self._persist()
            return r["rule_id"], []

    def approve(self, rule_id, approver, stock, guardrails):
        """A person makes a draft live. Refuses: no approver, the AI as approver, a rule that is
        not a draft, and a rule that fails the validator now (prices may have changed)."""
        if not approver or str(approver).strip().lower() == AI_AUTHOR:
            raise ApprovalError("a person must approve; the AI cannot approve rules")
        with self._lock:
            r = self._rules.get(rule_id)
            if r is None:
                raise ApprovalError(f"no rule {rule_id}")
            if r["status"] != "draft":
                raise ApprovalError(f"{rule_id} is {r['status']}, only a draft can be approved")
            live = {**r, "status": "active", "approved_by": str(approver)}
            errs = validate_rule(live, stock, guardrails)
            if errs:
                raise ApprovalError("; ".join(errs))
            self._rules[rule_id] = live
            self._persist()
            return copy.deepcopy(live)

    def reject(self, rule_id, approver, note=""):
        if not approver or str(approver).strip().lower() == AI_AUTHOR:
            raise ApprovalError("a person must reject")
        with self._lock:
            r = self._rules.get(rule_id)
            if r is None or r["status"] != "draft":
                raise ApprovalError(f"{rule_id} is not a draft")
            r.update(status="rejected", rejected_by=str(approver), reject_note=note[:200])
            self._persist()
            return copy.deepcopy(r)

    # ---- daily caps
    def uses_today(self, day):
        return {rid: n for (rid, d), n in self._uses.items() if d == day}

    def reserve_use(self, rule_id, day):
        """Take one use of a rule's daily cap. False when the cap is reached. Safe under many
        carts at once (one lock here; on DynamoDB, a conditional update)."""
        with self._lock:
            r = self._rules.get(rule_id)
            if not r:
                return False
            n = self._uses.get((rule_id, day), 0)
            if n >= r["cap"]["per_day"]:
                return False
            self._uses[(rule_id, day)] = n + 1
            return True
