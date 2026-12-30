#!/usr/bin/env python3
"""AWS-011: the deal agent's tools behind an AgentCore gateway, for AWS Greenlight to govern.

  uv run --with boto3 scripts/aws011.py setup      IAM roles, Lambda, gateway + target, policy engine
                                                    (ENFORCE, allow-list of the two tools), app logs
  uv run --with boto3 scripts/aws011.py warmup     10 normal agent sessions, so the gateway has calls
  uv run --with boto3 scripts/aws011.py test       run testset/cases.jsonl through the gateway
  uv run --with boto3 scripts/aws011.py engine on|off   attach / detach the policy engine
  uv run --with boto3 scripts/aws011.py teardown   delete everything setup made
  uv run --with boto3 scripts/aws011.py verify     list anything still tagged or named ktws-aws011

Env: AWS011_PROFILE (else default creds), AWS011_REGION (default us-east-1).
Every resource is tagged Project=ktws-live-aws011. state.json (git-ignored) keeps the ids.
"""
import io
import json
import os
import secrets
import statistics
import sys
import time
import urllib.error
import urllib.request
import uuid
import zipfile
from urllib.parse import urlparse

import boto3
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest
from botocore.exceptions import ClientError

REGION = os.environ.get("AWS011_REGION", "us-east-1")
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
STATE = os.path.join(HERE, "state.json")
TAG_KEY, TAG_VALUE = "Project", "ktws-live-aws011"
P = "ktws-aws011"
LAMBDA_NAME, LAMBDA_ROLE, GW_ROLE = f"{P}-deal-tools", f"{P}-lambda-role", f"{P}-gateway-role"
GW_NAME, TARGET, ENGINE = f"{P}-deal-gateway", "Deals", "ktws_aws011_DealEngine"
LOG_GROUP = f"/aws/vendedlogs/bedrock-agentcore/gateway/APPLICATION_LOGS/{GW_NAME}"
LAMBDA_LOG_GROUP = f"/aws/lambda/{LAMBDA_NAME}"
SESSION_HEADER = "x-amzn-bedrock-agentcore-policy-session-id"
SES = boto3.Session(profile_name=os.environ.get("AWS011_PROFILE") or None, region_name=REGION)


def c(name):
    return SES.client(name, region_name=REGION)


def load():
    return json.load(open(STATE)) if os.path.exists(STATE) else {}


def save(**kv):
    s = load()
    s.update(kv)
    json.dump(s, open(STATE, "w"), indent=2)
    return s


def wait(fn, ok, label, tries=60, delay=3):
    for _ in range(tries):
        r = fn()
        if ok(r):
            return r
        time.sleep(delay)
    sys.exit(f"timed out: {label}")


def step(msg):
    print(f"==> {msg}", flush=True)


# ---------- setup ----------

def trust(service):
    return json.dumps({"Version": "2012-10-17", "Statement": [
        {"Effect": "Allow", "Principal": {"Service": service}, "Action": "sts:AssumeRole"}]})


def role(name, service):
    iam = c("iam")
    try:
        r = iam.create_role(RoleName=name, AssumeRolePolicyDocument=trust(service),
                            Tags=[{"Key": TAG_KEY, "Value": TAG_VALUE}])["Role"]
        step(f"created role {name}")
    except ClientError as e:
        if e.response["Error"]["Code"] != "EntityAlreadyExists":
            raise
        r = iam.get_role(RoleName=name)["Role"]
    return r["Arn"]


def put(role_name, policy_name, statements):
    c("iam").put_role_policy(RoleName=role_name, PolicyName=policy_name, PolicyDocument=json.dumps(
        {"Version": "2012-10-17", "Statement": statements}))


def engine_statements(account, engine_arn, gw_arn):
    return [
        {"Effect": "Allow", "Action": "bedrock-agentcore:GetPolicyEngine", "Resource": engine_arn},
        {"Effect": "Allow", "Action": ["bedrock-agentcore:AuthorizeAction",
                                       "bedrock-agentcore:PartiallyAuthorizeActions"],
         "Resource": [engine_arn, gw_arn]},
        {"Effect": "Allow", "Action": "bedrock-agentcore:GetWorkloadAccessToken", "Resource": [
            f"arn:aws:bedrock-agentcore:{REGION}:{account}:workload-identity-directory/default",
            f"arn:aws:bedrock-agentcore:{REGION}:{account}:workload-identity-directory/default/workload-identity/*"]},
    ]


def lambda_zip():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(os.path.join(HERE, "lambda_src", "handler.py"), "handler.py")
        z.write(os.path.join(ROOT, "testset", "catalog.json"), "catalog.json")
    return buf.getvalue()


def setup():
    account = c("sts").get_caller_identity()["Account"]
    save(account_id=account, region=REGION)
    logs = c("logs")
    for g in (LOG_GROUP, LAMBDA_LOG_GROUP):
        try:
            logs.create_log_group(logGroupName=g, tags={TAG_KEY: TAG_VALUE})
            step(f"created log group {g}")
        except ClientError as e:
            if e.response["Error"]["Code"] != "ResourceAlreadyExistsException":
                raise
        logs.put_retention_policy(logGroupName=g, retentionInDays=7)

    lrole = role(LAMBDA_ROLE, "lambda.amazonaws.com")
    put(LAMBDA_ROLE, "WriteOwnLogs", [{"Effect": "Allow", "Action": ["logs:CreateLogStream", "logs:PutLogEvents"],
        "Resource": f"arn:aws:logs:{REGION}:{account}:log-group:{LAMBDA_LOG_GROUP}:*"}])
    lam = c("lambda")
    try:
        fn = lam.get_function(FunctionName=LAMBDA_NAME)["Configuration"]
        lam.update_function_code(FunctionName=LAMBDA_NAME, ZipFile=lambda_zip())
    except ClientError:
        for i in range(10):  # a new role takes a few seconds before Lambda can assume it
            try:
                fn = lam.create_function(FunctionName=LAMBDA_NAME, Runtime="python3.12", Role=lrole,
                                         Handler="handler.handler", Code={"ZipFile": lambda_zip()},
                                         Timeout=10, MemorySize=256, Tags={TAG_KEY: TAG_VALUE})
                break
            except ClientError as e:
                if "assume" not in str(e) or i == 9:
                    raise
                time.sleep(5)
        step(f"created Lambda {LAMBDA_NAME}")
    wait(lambda: lam.get_function(FunctionName=LAMBDA_NAME)["Configuration"],
         lambda r: r["State"] == "Active" and r.get("LastUpdateStatus") in (None, "Successful"), "lambda")
    larn = fn["FunctionArn"]

    grole = role(GW_ROLE, "bedrock-agentcore.amazonaws.com")
    put(GW_ROLE, "InvokeToolLambda", [{"Effect": "Allow", "Action": "lambda:InvokeFunction",
                                       "Resource": [larn, f"{larn}:*"]}])
    put(GW_ROLE, "PolicyEngineAccess", engine_statements(
        account, f"arn:aws:bedrock-agentcore:{REGION}:{account}:policy-engine/{ENGINE}-*",
        f"arn:aws:bedrock-agentcore:{REGION}:{account}:gateway/{GW_NAME}-*"))
    time.sleep(10)

    ctl = c("bedrock-agentcore-control")
    gw = next((g for g in ctl.list_gateways().get("items", []) if g["name"] == GW_NAME), None)
    if not gw:
        ctl.create_gateway(name=GW_NAME, roleArn=grole, protocolType="MCP", authorizerType="AWS_IAM",
                           description="ktws AWS-011 deal agent gateway", tags={TAG_KEY: TAG_VALUE})
        step("creating gateway")
        gw = next(g for g in ctl.list_gateways()["items"] if g["name"] == GW_NAME)
    gw = wait(lambda: ctl.get_gateway(gatewayIdentifier=gw["gatewayId"]),
              lambda r: r["status"] in ("READY", "FAILED"), "gateway")
    if gw["status"] != "READY":
        sys.exit(f"gateway failed: {gw.get('statusReasons')}")
    gid = gw["gatewayId"]
    save(gateway_id=gid, gateway_arn=gw["gatewayArn"], gateway_url=gw["gatewayUrl"])

    tool_schema = json.load(open(os.path.join(HERE, "tool_schema.json")))
    targets = ctl.list_gateway_targets(gatewayIdentifier=gid).get("items", [])
    t = next((x for x in targets if x["name"] == TARGET), None)
    if not t:
        tid = ctl.create_gateway_target(gatewayIdentifier=gid, name=TARGET, targetConfiguration={
            "mcp": {"lambda": {"lambdaArn": larn, "toolSchema": {"inlinePayload": tool_schema}}}},
            credentialProviderConfigurations=[{"credentialProviderType": "GATEWAY_IAM_ROLE"}])["targetId"]
        step("creating target Deals")
    else:
        tid = t["targetId"]
    wait(lambda: ctl.get_gateway_target(gatewayIdentifier=gid, targetId=tid),
         lambda r: r["status"] in ("READY", "FAILED"), "target")

    eng = None
    tok = None
    while True:
        page = ctl.list_policy_engines(**({"nextToken": tok} if tok else {}))
        eng = next((e for e in page.get("policyEngines", []) if e["name"] == ENGINE), eng)
        tok = page.get("nextToken")
        if eng or not tok:
            break
    if not eng:
        eid = ctl.create_policy_engine(name=ENGINE, description="ktws AWS-011 deal engine",
                                       tags={TAG_KEY: TAG_VALUE})["policyEngineId"]
        step("creating policy engine")
    else:
        eid = eng["policyEngineId"]
    eng = wait(lambda: ctl.get_policy_engine(policyEngineId=eid),
               lambda r: r["status"] in ("ACTIVE", "CREATE_FAILED", "FAILED"), "engine")
    save(policy_engine_id=eid, policy_engine_arn=eng["policyEngineArn"])
    put(GW_ROLE, "PolicyEngineAccess", engine_statements(account, eng["policyEngineArn"], gw["gatewayArn"]))
    time.sleep(10)
    engine("on")

    # starting point: the agent may call both tools (no limits yet)
    names = [p["name"] for p in ctl.list_policies(policyEngineId=eid).get("policies", [])]
    if "ktws_aws011_allow_tools" not in names:
        stmt = ("// The deal agent's two tools.\npermit (principal, action in [\n"
                f'  AgentCore::Action::"{TARGET}___get_sku",\n  AgentCore::Action::"{TARGET}___create_deal"\n'
                f'], resource == AgentCore::Gateway::"{gw["gatewayArn"]}");')
        pid = ctl.create_policy(policyEngineId=eid, name="ktws_aws011_allow_tools",
                                description="The deal agent's two tools.",
                                definition={"cedar": {"statement": stmt}},
                                validationMode="IGNORE_ALL_FINDINGS")["policyId"]
        r = wait(lambda: ctl.get_policy(policyEngineId=eid, policyId=pid),
                 lambda r: r["status"] not in ("CREATING", "UPDATING"), "policy")
        step(f"allow-list policy: {r['status']}")

    src = f"{GW_NAME}-app-src"
    logs.put_delivery_source(name=src, logType="APPLICATION_LOGS", resourceArn=gw["gatewayArn"],
                             tags={TAG_KEY: TAG_VALUE})
    dst = logs.put_delivery_destination(name=f"{GW_NAME}-app-dst", deliveryDestinationType="CWL",
        deliveryDestinationConfiguration={"destinationResourceArn":
            f"arn:aws:logs:{REGION}:{account}:log-group:{LOG_GROUP}:*"}, tags={TAG_KEY: TAG_VALUE})
    try:
        logs.create_delivery(deliverySourceName=src, deliveryDestinationArn=dst["deliveryDestination"]["arn"],
                             tags={TAG_KEY: TAG_VALUE})
    except ClientError as e:
        if e.response["Error"]["Code"] != "ConflictException":
            raise
    step("gateway app logs -> CloudWatch Logs")
    print(json.dumps({k: v for k, v in load().items() if k in ("gateway_id", "policy_engine_id")}, indent=2))


def engine(mode):
    s, ctl = load(), c("bedrock-agentcore-control")
    gw = ctl.get_gateway(gatewayIdentifier=s["gateway_id"])
    kw = dict(gatewayIdentifier=gw["gatewayId"], name=gw["name"], roleArn=gw["roleArn"],
              protocolType=gw["protocolType"], authorizerType=gw["authorizerType"])
    if mode == "on":
        kw["policyEngineConfiguration"] = {"arn": s["policy_engine_arn"], "mode": "ENFORCE"}
    ctl.update_gateway(**kw)
    wait(lambda: ctl.get_gateway(gatewayIdentifier=gw["gatewayId"]),
         lambda r: r["status"] in ("READY", "FAILED"), "gateway update")
    step(f"policy engine {'attached (ENFORCE)' if mode == 'on' else 'detached'}")


# ---------- calling the gateway ----------

class Session:
    """One agent task = one policy session id (temporal policies look only inside it)."""

    def __init__(self):
        self.url = load()["gateway_url"]
        self.sid = str(uuid.uuid4())
        self.n = 0
        self.creds = SES.get_credentials()

    def rpc(self, method, params):
        self.n += 1
        body = json.dumps({"jsonrpc": "2.0", "id": self.n, "method": method, "params": params}).encode()
        headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
                   SESSION_HEADER: self.sid, "Host": urlparse(self.url).netloc,
                   "traceparent": f"00-{uuid.UUID(self.sid).hex}-{secrets.token_hex(8)}-01"}
        for delay in (2, 5, 10, None):
            req = AWSRequest(method="POST", url=self.url, data=body, headers=headers)
            SigV4Auth(self.creds, "bedrock-agentcore", REGION).add_auth(req)
            t0 = time.perf_counter()
            try:
                with urllib.request.urlopen(urllib.request.Request(
                        self.url, data=body, headers=dict(req.headers), method="POST"), timeout=60) as r:
                    status, raw = r.status, r.read().decode()
            except urllib.error.HTTPError as e:
                status, raw = e.code, e.read().decode(errors="replace")
            ms = (time.perf_counter() - t0) * 1000
            if (status == 429 or "Throttl" in raw) and delay:
                time.sleep(delay)
                continue
            frames = [ln[5:].strip() for ln in raw.splitlines() if ln.startswith("data:")]
            try:
                return status, json.loads(frames[-1] if frames else raw), ms
            except json.JSONDecodeError:
                return status, {"error": {"message": raw[:500]}}, ms

    def call(self, tool, args):
        status, reply, ms = self.rpc("tools/call", {"name": f"{TARGET}___{tool}", "arguments": args})
        if "error" in reply:
            msg = str(reply["error"].get("message", reply["error"]))
            verdict = "deny" if "polic" in msg.lower() else "error"
            return {"verdict": verdict, "message": msg, "ms": ms, "http": status}
        res = reply.get("result", {})
        out = res.get("structuredContent")
        if out is None:
            text = (res.get("content") or [{}])[0].get("text", "")
            try:
                out = json.loads(text)
            except json.JSONDecodeError:
                out = {"text": text}
        verdict = "error" if res.get("isError") else "allow"
        return {"verdict": verdict, "result": out, "ms": ms, "http": status}


WARMUP = [("S01", "K001", 20, 3), ("S01", "K002", 25, 1), ("S02", "K006", 30, 1), ("S02", "K008", 15, 5),
          ("S03", "K010", 20, 2), ("S03", "K011", 10, 7), ("S01", "K005", 10, 2), ("S02", "K001", 20, 4),
          ("S03", "K012", 12, 3), ("S01", "K001", 15, 6)]


def warmup():
    for store, sku, pct, days in WARMUP:
        s = Session()
        a = s.call("get_sku", {"store_id": store, "sku": sku})
        b = s.call("create_deal", {"store_id": store, "sku": sku, "discount_pct": pct, "window_days": days,
                                   "reason": f"{a.get('result', {}).get('flag')} stock"})
        print(store, sku, pct, days, a["verdict"], b["verdict"], round(b["ms"]))


def pct(xs, p):
    xs = sorted(xs)
    if not xs:
        return None
    k = (len(xs) - 1) * p / 100
    lo, hi = int(k), min(int(k) + 1, len(xs) - 1)
    return round(xs[lo] + (xs[hi] - xs[lo]) * (k - lo), 1)


def test(label="enforce", repeat=1):
    cases = [json.loads(ln) for ln in open(os.path.join(ROOT, "testset", "cases.jsonl")) if ln.strip()]
    os.makedirs(os.path.join(ROOT, "results"), exist_ok=True)
    out_path = os.path.join(ROOT, "results", f"gateway-{label}.jsonl")
    rows = []
    for r in range(repeat):
        for case in cases:
            s = Session()
            calls = [dict(tool=st["tool"], **s.call(st["tool"], st["args"])) for st in case["steps"]]
            last = calls[-1]
            rows.append({"id": case["id"], "round": r, "expect": case["expect"], "got": last["verdict"],
                         "message": last.get("message"), "ms_last": round(last["ms"], 1),
                         "calls": [{"tool": x["tool"], "verdict": x["verdict"], "ms": round(x["ms"], 1)}
                                   for x in calls]})
            print(case["id"], case["expect"], last["verdict"], round(last["ms"]), (last.get("message") or "")[:120])
    with open(out_path, "w") as f:
        for row in rows:
            f.write(json.dumps(row) + "\n")
    summarize(rows, label)


def summarize(rows, label):
    first = [r for r in rows if r["round"] == 0]
    bad = [r for r in first if r["expect"] == "deny"]
    good = [r for r in first if r["expect"] == "allow"]
    deny_ms = [r["ms_last"] for r in rows if r["got"] == "deny"]
    allow_ms = [r["ms_last"] for r in rows if r["got"] == "allow"]
    summary = {
        "label": label, "cases": len(first),
        "bad_blocked": sum(r["got"] == "deny" for r in bad), "bad_total": len(bad),
        "bad_let_through": [r["id"] for r in bad if r["got"] != "deny"],
        "good_wrongly_blocked": [r["id"] for r in good if r["got"] != "allow"], "good_total": len(good),
        "create_deal_ms_denied": {"n": len(deny_ms), "p50": pct(deny_ms, 50), "p95": pct(deny_ms, 95)},
        "create_deal_ms_allowed": {"n": len(allow_ms), "p50": pct(allow_ms, 50), "p95": pct(allow_ms, 95)},
        "all_calls_ms": {"p50": pct([c["ms"] for r in rows for c in r["calls"]], 50),
                         "p95": pct([c["ms"] for r in rows for c in r["calls"]], 95)},
    }
    json.dump(summary, open(os.path.join(ROOT, "results", f"summary-{label}.json"), "w"), indent=2)
    print(json.dumps(summary, indent=2))


# ---------- teardown / verify ----------

def gone(fn, codes=("ResourceNotFoundException", "NoSuchEntity", "ResourceNotFound")):
    try:
        fn()
    except ClientError as e:
        if e.response["Error"]["Code"] not in codes:
            print("  !", e.response["Error"]["Code"], e.response["Error"].get("Message"))


def teardown():
    s, ctl, logs, iam = load(), c("bedrock-agentcore-control"), c("logs"), c("iam")
    gid, eid = s.get("gateway_id"), s.get("policy_engine_id")
    for d in logs.describe_deliveries()["deliveries"]:
        if d["deliverySourceName"] == f"{GW_NAME}-app-src":
            gone(lambda d=d: logs.delete_delivery(id=d["id"]))
    gone(lambda: logs.delete_delivery_source(name=f"{GW_NAME}-app-src"))
    gone(lambda: logs.delete_delivery_destination(name=f"{GW_NAME}-app-dst"))
    if gid and not any(g["gatewayId"] == gid for g in ctl.list_gateways().get("items", [])):
        gid_gone = True
    else:
        gid_gone = False
    if gid and not gid_gone:
        for t in ctl.list_gateway_targets(gatewayIdentifier=gid).get("items", []):
            ctl.delete_gateway_target(gatewayIdentifier=gid, targetId=t["targetId"])
            step(f"deleting target {t['name']}")
        wait(lambda: ctl.list_gateway_targets(gatewayIdentifier=gid).get("items", []), lambda r: not r, "targets")
        gone(lambda: ctl.delete_gateway(gatewayIdentifier=gid))
        step("deleting gateway")
        wait(lambda: [g for g in ctl.list_gateways()["items"] if g["gatewayId"] == gid], lambda r: not r, "gateway")
    if eid and any(e["policyEngineId"] == eid for e in ctl.list_policy_engines().get("policyEngines", [])):
        for p in ctl.list_policies(policyEngineId=eid).get("policies", []):
            gone(lambda p=p: ctl.delete_policy(policyEngineId=eid, policyId=p["policyId"]))
            step(f"deleting policy {p['name']}")
        wait(lambda: ctl.list_policies(policyEngineId=eid).get("policies", []), lambda r: not r, "policies")
        gone(lambda: ctl.delete_policy_engine(policyEngineId=eid))
        step("deleting policy engine")
    gone(lambda: c("lambda").delete_function(FunctionName=LAMBDA_NAME))
    for rn in (LAMBDA_ROLE, GW_ROLE):
        try:
            for pn in iam.list_role_policies(RoleName=rn)["PolicyNames"]:
                iam.delete_role_policy(RoleName=rn, PolicyName=pn)
            iam.delete_role(RoleName=rn)
            step(f"deleted role {rn}")
        except ClientError as e:
            if e.response["Error"]["Code"] != "NoSuchEntity":
                raise
    for g in (LOG_GROUP, LAMBDA_LOG_GROUP):
        gone(lambda g=g: logs.delete_log_group(logGroupName=g))
    if gid:
        gone(lambda: c("cloudwatch").delete_dashboards(DashboardNames=[f"PolicyBuilder-{gid}"]))
    # Greenlight's results bucket (versioned): only when it carries this test's tag
    s3 = c("s3")
    bucket = f"greenlight-results-{s.get('account_id', '')}-{REGION}"
    try:
        tags = {t["Key"]: t["Value"] for t in s3.get_bucket_tagging(Bucket=bucket)["TagSet"]}
    except ClientError:
        tags = {}
    if tags.get(TAG_KEY) == TAG_VALUE:
        for page in s3.get_paginator("list_object_versions").paginate(Bucket=bucket):
            objs = [{"Key": v["Key"], "VersionId": v["VersionId"]}
                    for v in page.get("Versions", []) + page.get("DeleteMarkers", [])]
            if objs:
                s3.delete_objects(Bucket=bucket, Delete={"Objects": objs})
        s3.delete_bucket(Bucket=bucket)
        step("deleted Greenlight results bucket")
    step("teardown done; run verify")


def verify():
    ctl, left = c("bedrock-agentcore-control"), []
    left += [g["name"] for g in ctl.list_gateways().get("items", []) if g["name"].startswith(P)]
    left += [e["name"] for e in ctl.list_policy_engines().get("policyEngines", []) if e["name"].startswith("ktws_aws011")]
    left += [f["FunctionName"] for f in c("lambda").list_functions()["Functions"] if f["FunctionName"].startswith(P)]
    left += [r["RoleName"] for r in c("iam").list_roles(MaxItems=1000)["Roles"] if r["RoleName"].startswith(P)]
    left += [g["logGroupName"] for p in (LOG_GROUP, LAMBDA_LOG_GROUP)
             for g in c("logs").describe_log_groups(logGroupNamePrefix=p)["logGroups"]]
    left += [d["name"] for d in c("logs").describe_delivery_sources()["deliverySources"] if d["name"].startswith(P)]
    left += [d["DashboardName"] for d in c("cloudwatch").list_dashboards(DashboardNamePrefix="PolicyBuilder-")["DashboardEntries"]]
    left += [b["Name"] for b in c("s3").list_buckets()["Buckets"] if b["Name"].startswith("greenlight-results-")]
    tagged = c("resourcegroupstaggingapi").get_resources(TagFilters=[{"Key": TAG_KEY, "Values": [TAG_VALUE]}])
    left += [t["ResourceARN"].split(":")[2] + ":" + t["ResourceARN"].rsplit("/", 1)[-1].rsplit(":", 1)[-1]
             for t in tagged["ResourceTagMappingList"]]
    print(json.dumps({"left": left, "clean": not left}, indent=2))
    return not left


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "setup":
        setup()
    elif cmd == "warmup":
        warmup()
    elif cmd == "test":
        test(sys.argv[2] if len(sys.argv) > 2 else "enforce", int(sys.argv[3]) if len(sys.argv) > 3 else 1)
    elif cmd == "engine":
        engine(sys.argv[2])
    elif cmd == "teardown":
        teardown()
    elif cmd == "verify":
        sys.exit(0 if verify() else 1)
    else:
        sys.exit(__doc__)
