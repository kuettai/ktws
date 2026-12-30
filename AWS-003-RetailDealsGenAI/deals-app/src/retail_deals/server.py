"""A local web server for the demo: app home page, checkout, nearby deals, manager console,
results. Standard library only.

It listens on 127.0.0.1 only and refuses any other address: it has no sign-in, so it must
never be reachable from another machine. On AWS, sign-in is Amazon Cognito (infra/).

    retail-deals serve                 # http://127.0.0.1:8770/  (uses Amazon Bedrock)
    retail-deals serve --fake-model    # no AWS at all
"""
import json
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import engine, manager_agent, nearby, picks, results
from .rules import ApprovalError

LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
MAX_BODY = 64 * 1024
WEB = Path(__file__).resolve().parent / "web"


class App:
    """Everything the routes need, so tests can call handle() without a socket."""

    def __init__(self, world, store, model):
        self.world, self.store, self.model = world, store, model
        self.sessions = {}  # store_id -> manager chat history (local demo only)

    def default_now(self):
        return f"{self.world.manifest['today']}T10:00"

    def _now(self, body):
        now = body.get("now") or self.default_now()
        datetime.strptime(now, "%Y-%m-%dT%H:%M")  # ValueError -> 400
        return now

    def _store_id(self, body):
        sid = body.get("store_id")
        if sid not in self.world.stores:
            raise ValueError("unknown store_id")
        return sid

    def handle(self, method, path, body):
        """Return (status, content_type, bytes)."""
        try:
            if method == "GET" and path == "/":
                return 200, "text/html; charset=utf-8", (WEB / "index.html").read_bytes()
            if method == "GET" and path == "/app.js":
                return 200, "text/javascript; charset=utf-8", (WEB / "app.js").read_bytes()
            if method == "GET" and path == "/results":
                return 200, "text/html; charset=utf-8", results.render_html(results.did(self.world)).encode()
            if method == "GET" and path == "/api/meta":
                return self._json({"stores": sorted(self.world.stores),
                                   "customers": sorted(self.world.customers)[:50], "now": self.default_now()})
            if method == "POST" and path == "/api/home":
                sid, now = self._store_id(body), self._now(body)
                return self._json(picks.home_page(self.world, self.store.all(sid), sid, now, self.model,
                                                  body.get("customer_id"), self.store.uses_today(now[:10])))
            if method == "POST" and path == "/api/checkout":
                sid, now = self._store_id(body), self._now(body)
                cart = {str(k): int(v) for k, v in (body.get("cart") or {}).items() if int(v) > 0}
                stock = self.world.store_stock(sid)
                return self._json({"deals": engine.evaluate(sid, cart, now, self.store.all(sid), stock,
                                                            self.world.guardrails, self.store.uses_today(now[:10]))})
            if method == "POST" and path == "/api/checkout/confirm":
                # At payment: check again, then take one use of each applied deal's daily cap.
                sid, now = self._store_id(body), self._now(body)
                cart = {str(k): int(v) for k, v in (body.get("cart") or {}).items() if int(v) > 0}
                deals = engine.evaluate(sid, cart, now, self.store.all(sid), self.world.store_stock(sid),
                                        self.world.guardrails, self.store.uses_today(now[:10]))
                kept = [d for d in deals if d["status"] == "applied" and self.store.reserve_use(d["rule_id"], now[:10])]
                return self._json({"deals": kept})
            if method == "POST" and path == "/api/nearby":
                now = self._now(body)
                return self._json({"stores": nearby.nearby_deals(
                    self.world, self.store.all(), body.get("lat"), body.get("lon"), now,
                    body.get("radius_km", nearby.DEFAULT_RADIUS_KM), usage=self.store.uses_today(now[:10]))})
            if method == "POST" and path == "/api/rules":
                sid = self._store_id(body)
                return self._json({"rules": self.store.all(sid)})
            if method == "POST" and path == "/api/manager/chat":
                sid, now = self._store_id(body), self._now(body)
                msg = str(body.get("message", ""))[:2000]
                out = manager_agent.chat(msg, self.model, self.world, self.store, sid, now, self.sessions.get(sid))
                self.sessions[sid] = out["history"][-20:]
                return self._json({"reply": out["reply"], "drafts": out["drafts"],
                                   "tool_calls": [c["name"] for c in out["tool_calls"]]})
            if method == "POST" and path in ("/api/rules/approve", "/api/rules/reject"):
                rule = self.store.get(str(body.get("rule_id")))
                if not rule:
                    raise ValueError("unknown rule_id")
                # Local demo: the approver types a name. On AWS it comes from the Cognito token.
                who = str(body.get("approver", "")).strip()[:40]
                if path.endswith("approve"):
                    r = self.store.approve(rule["rule_id"], who, self.world.store_stock(rule["store_id"]),
                                           self.world.guardrails)
                else:
                    r = self.store.reject(rule["rule_id"], who, str(body.get("note", "")))
                return self._json({"rule": r})
            return 404, "application/json", b'{"error": "not found"}'
        except ApprovalError as e:
            return 409, "application/json", json.dumps({"error": str(e)}).encode()
        except (ValueError, TypeError, KeyError) as e:
            return 400, "application/json", json.dumps({"error": str(e)}).encode()

    @staticmethod
    def _json(obj):
        return 200, "application/json", json.dumps(obj, default=str).encode()


def make_handler(app):
    class Handler(BaseHTTPRequestHandler):
        def _send(self, status, ctype, data):
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            self._send(*app.handle("GET", self.path.split("?")[0], {}))

        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            if n > MAX_BODY:
                return self._send(413, "application/json", b'{"error": "body too large"}')
            try:
                body = json.loads(self.rfile.read(n) or b"{}")
                if not isinstance(body, dict):
                    raise ValueError
            except ValueError:
                return self._send(400, "application/json", b'{"error": "send a JSON object"}')
            self._send(*app.handle("POST", self.path.split("?")[0], body))

        def log_message(self, fmt, *args):  # method and path only: no bodies, no locations
            print(f"{self.command} {self.path.split('?')[0]} -> {args[1] if len(args) > 1 else ''}")

    return Handler


def make_server(app, host="127.0.0.1", port=8770):
    if host not in LOCAL_HOSTS:
        raise ValueError(f"refusing to listen on {host!r}: this demo server has no sign-in, use 127.0.0.1")
    return ThreadingHTTPServer((host, port), make_handler(app))
