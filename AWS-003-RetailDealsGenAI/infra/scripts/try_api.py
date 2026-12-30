"""Module 07: make test users, sign them in, and call the deployed API end to end.

Run from the workshop folder, after `npx cdk deploy`, with the same AWS profile:

    uv run --project solutions/deals-app python infra/scripts/try_api.py --region <region> users
    uv run --project solutions/deals-app python infra/scripts/try_api.py --region <region> call manager-s01 /rules
    uv run --project solutions/deals-app python infra/scripts/try_api.py --region <region> e2e
    uv run --project solutions/deals-app python infra/scripts/try_api.py --region <region> delete-users

Shared account: add `--stack RdgDealsStack-<participant>`.

Test users (synthetic): member-c0001 (group members, customer C0001) and manager-s01 (group
managers, store S01). Each sign-in sets a new random password and uses it once
(ADMIN_USER_PASSWORD_AUTH, which needs your AWS credentials). No password is printed or saved.
The ID token is sent to the API: it carries the groups and the custom:* attributes.
"""
import argparse
import json
import secrets
import sys
import urllib.error
import urllib.request

import boto3

USERS = {
    "member-c0001": {"group": "members", "attrs": {"custom:customer_id": "C0001"}},
    "manager-s01": {"group": "managers", "attrs": {"custom:store_id": "S01"}},
}
NOW = "2026-12-28T09:00"  # the synthetic data's "today", morning


class Api:
    def __init__(self, region, stack):
        out = boto3.client("cloudformation", region_name=region).describe_stacks(StackName=stack)["Stacks"][0]
        o = {x["OutputKey"]: x["OutputValue"] for x in out.get("Outputs", [])}
        self.url, self.pool, self.client_id = o["ApiUrl"].rstrip("/"), o["UserPoolId"], o["AppClientId"]
        self.idp = boto3.client("cognito-idp", region_name=region)
        self.tokens = {}

    def make_users(self):
        for name, u in USERS.items():
            try:
                self.idp.admin_create_user(
                    UserPoolId=self.pool, Username=name, MessageAction="SUPPRESS",
                    UserAttributes=[{"Name": k, "Value": v} for k, v in u["attrs"].items()])
                print("created", name)
            except self.idp.exceptions.UsernameExistsException:
                print("exists ", name)
            self.idp.admin_add_user_to_group(UserPoolId=self.pool, Username=name, GroupName=u["group"])

    def delete_users(self):
        for name in USERS:
            try:
                self.idp.admin_delete_user(UserPoolId=self.pool, Username=name)
                print("deleted", name)
            except self.idp.exceptions.UserNotFoundException:
                print("missing", name)

    def token(self, name):
        if name not in self.tokens:
            pw = secrets.token_urlsafe(18) + "aA1!"  # meets the pool's policy; never shown
            self.idp.admin_set_user_password(UserPoolId=self.pool, Username=name, Password=pw, Permanent=True)
            r = self.idp.admin_initiate_auth(UserPoolId=self.pool, ClientId=self.client_id,
                                             AuthFlow="ADMIN_USER_PASSWORD_AUTH",
                                             AuthParameters={"USERNAME": name, "PASSWORD": pw})
            self.tokens[name] = r["AuthenticationResult"]["IdToken"]
        return self.tokens[name]

    def call(self, who, path, body=None):
        """POST path as user `who` (None: no token). Returns (status, parsed body)."""
        req = urllib.request.Request(self.url + path, data=json.dumps(body or {}).encode(), method="POST",
                                     headers={"Content-Type": "application/json"})
        if who:
            req.add_header("Authorization", self.token(who))
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                status, raw = r.status, r.read()
        except urllib.error.HTTPError as e:
            status, raw = e.code, e.read()
        try:
            return status, json.loads(raw or b"null")
        except ValueError:
            return status, raw.decode(errors="replace")


def e2e(api):
    """The whole story through the API. Prints one line per step; exit 1 if a check fails."""
    fails = []

    def step(label, who, path, body, want, check=None):
        status, out = api.call(who, path, body)
        ok = status == want and (check is None or check(out))
        print(f"{'PASS' if ok else 'FAIL'} {label}: {status} {json.dumps(out, default=str)[:240]}")
        if not ok:
            fails.append(label)
        return out

    def deal(out, sku):
        return [d for d in (out or {}).get("deals", []) if d.get("sku") == sku]

    cart = {"store_id": "S01", "now": NOW, "cart": {"K001": 2, "K037": 1}}
    step("no token is refused", None, "/rules", {}, 401)
    step("member cannot list rules", "member-c0001", "/rules", {}, 403)
    step("manager cannot open the home page", "manager-s01", "/home", {"store_id": "S01"}, 403)
    step("member home page (Bedrock ranks)", "member-c0001", "/home", {"store_id": "S01", "now": "2026-12-28T08:30"},
         200, lambda o: o.get("source") in ("model", "fallback") and len(o.get("picks", [])) == 5)
    step("seed rules are in DynamoDB", "manager-s01", "/rules", {"store_id": "S09"}, 200,
         lambda o: {r["store_id"] for r in o["rules"]} == {"S01"} and any(r["rule_id"] == "r-S01-001" for r in o["rules"]))
    chat = step("manager AI drafts a rule (Bedrock + tools)", "manager-s01", "/manager/chat",
                {"now": NOW, "message": "My storeroom is full of snacks and the next delivery is soon. What should I do?"},
                200, lambda o: len(o.get("drafts", [])) >= 1)
    rid = (chat or {}).get("drafts", [None])[-1] if isinstance(chat, dict) and chat.get("drafts") else None
    if not rid:
        print("FAIL no draft to approve; stopping")
        return 1
    step("draft gives no deal yet", "member-c0001", "/checkout", cart, 200, lambda o: not deal(o, "K037"))
    step("member cannot approve", "member-c0001", "/rules/approve", {"rule_id": rid}, 403)
    step("manager approves (approver from token)", "manager-s01", "/rules/approve",
         {"rule_id": rid, "approver": "ai"}, 200,
         lambda o: o["rule"]["status"] == "active" and o["rule"]["approved_by"] == "manager-s01")
    step("rule is active in DynamoDB", "manager-s01", "/rules", {}, 200,
         lambda o: any(r["rule_id"] == rid and r["status"] == "active" for r in o["rules"]))
    step("deal now applies at checkout", "member-c0001", "/checkout", cart, 200,
         lambda o: deal(o, "K037") and deal(o, "K037")[0]["status"] == "applied")
    step("confirm takes one daily use (conditional update)", "member-c0001", "/checkout/confirm", cart, 200,
         lambda o: any(d["rule_id"] == rid for d in o["deals"]))
    step("nearby deals include the new rule", "member-c0001", "/nearby",
         {"now": NOW, "lat": 10.13, "lon": 100.07, "radius_km": 8}, 200,
         lambda o: any(d["rule_id"] == rid for s in o["stores"] for d in s.get("deals", [])))
    step("approving twice is refused", "manager-s01", "/rules/approve", {"rule_id": rid}, 409)
    step("another store's rule is hidden", "manager-s01", "/rules/approve", {"rule_id": "r-S03-001"}, 404)
    print("e2e:", "PASS" if not fails else f"FAIL ({len(fails)}: {', '.join(fails)})")
    return 1 if fails else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--region", required=True)
    ap.add_argument("--stack", default="RdgDealsStack")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("users")
    sub.add_parser("delete-users")
    sub.add_parser("e2e")
    p = sub.add_parser("call")
    p.add_argument("user", choices=sorted(USERS))
    p.add_argument("path")
    p.add_argument("body", nargs="?", default="{}")
    a = ap.parse_args(argv)
    api = Api(a.region, a.stack)
    if a.cmd == "users":
        api.make_users()
    elif a.cmd == "delete-users":
        api.delete_users()
    elif a.cmd == "call":
        status, out = api.call(a.user, a.path, json.loads(a.body))
        print(status, json.dumps(out, indent=2, default=str))
    elif a.cmd == "e2e":
        api.make_users()
        return e2e(api)
    return 0


if __name__ == "__main__":
    sys.exit(main())
