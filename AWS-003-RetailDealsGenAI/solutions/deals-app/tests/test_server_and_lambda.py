"""Local server routes (no socket) and the Lambda's identity checks (no AWS)."""
import json
import threading
import urllib.request

import pytest

from retail_deals import aws_lambda
from retail_deals.llm import FakeModel
from retail_deals.server import App, make_server

from helpers import overstock_draft


@pytest.fixture
def app(world, store):
    return App(world, store, FakeModel())


def call(app, path, body=None, method="POST"):
    status, _, data = app.handle(method, path, body or {})
    return status, json.loads(data) if data[:1] in (b"{", b"[") else data


def test_refuses_non_local_address(app):
    for host in ("0.0.0.0", "192.168.1.10", "::"):
        with pytest.raises(ValueError):
            make_server(app, host, 0)


def test_real_socket_on_127_0_0_1(app):
    srv = make_server(app, "127.0.0.1", 0)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        port = srv.server_address[1]
        page = urllib.request.urlopen(f"http://127.0.0.1:{port}/").read().decode()
        assert "Sunbird Mart demo" in page
        req = urllib.request.Request(f"http://127.0.0.1:{port}/api/home", method="POST",
                                     data=json.dumps({"store_id": "S01"}).encode(),
                                     headers={"Content-Type": "application/json"})
        assert json.loads(urllib.request.urlopen(req).read())["source"] == "popular"
    finally:
        srv.shutdown()


def test_routes(app, today):
    assert call(app, "/api/home", {"store_id": "S01", "customer_id": "C0001"})[0] == 200
    s, out = call(app, "/api/checkout", {"store_id": "S01", "cart": {"K001": 2, "K007": 1}, "now": f"{today}T09:00"})
    assert s == 200 and out["deals"][0]["rule_id"] == "r-S01-001"
    s, out = call(app, "/api/checkout/confirm", {"store_id": "S01", "cart": {"K001": 2, "K007": 1}, "now": f"{today}T09:00"})
    assert s == 200 and len(out["deals"]) == 1
    assert call(app, "/api/nearby", {"lat": 10.1, "lon": 100.1})[0] == 200
    assert call(app, "/results", method="GET")[0] == 200


@pytest.mark.parametrize("path, body", [
    ("/api/home", {"store_id": "NOPE"}),
    ("/api/checkout", {"store_id": "S01", "cart": {"K001": "lots"}}),
    ("/api/home", {"store_id": "S01", "now": "tomorrow"}),
    ("/api/nearby", {"lat": 999, "lon": 0}),
])
def test_bad_input_is_400(app, path, body):
    assert call(app, path, body)[0] == 400


def test_approve_route_refuses_ai(app, world, scenarios):
    rid, _ = app.store.save_draft(overstock_draft(scenarios["overstock"]["sku"]), world.store_stock("S01"), world.guardrails)
    assert call(app, "/api/rules/approve", {"rule_id": rid, "approver": "ai"})[0] == 409
    s, out = call(app, "/api/rules/approve", {"rule_id": rid, "approver": "manager-S01"})
    assert s == 200 and out["rule"]["status"] == "active"


# ---------- Lambda identity: from the token, never from the body
def event(path, groups, **claims):
    return {"rawPath": path, "requestContext": {"authorizer": {"jwt": {"claims": {
        "cognito:groups": f"[{' '.join(groups)}]", **claims}}}}}


def test_lambda_member_cannot_use_manager_routes():
    with pytest.raises(PermissionError):
        aws_lambda.authorize(event("/rules/approve", ["members"]), "/rules/approve", {})


def test_lambda_manager_store_and_approver_from_token():
    ev = event("/rules/approve", ["managers"], **{"custom:store_id": "S01", "cognito:username": "manager-S01"})
    body = aws_lambda.authorize(ev, "/rules/approve", {"store_id": "S09", "approver": "someone-else", "rule_id": "r"})
    assert body["store_id"] == "S01" and body["approver"] == "manager-S01"


def test_lambda_member_customer_id_from_token():
    ev = event("/home", ["members"], **{"custom:customer_id": "C0001"})
    assert aws_lambda.authorize(ev, "/home", {"customer_id": "C0999", "store_id": "S01"})["customer_id"] == "C0001"


def test_lambda_no_groups_is_403():
    assert aws_lambda.handler({"rawPath": "/home", "body": "{}"}, None)["statusCode"] == 403
