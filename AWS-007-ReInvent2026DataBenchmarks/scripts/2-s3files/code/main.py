"""New path: AgentCore Runtime agent (networkMode PUBLIC, no VPC) with the S3 Files access point
mounted at /mnt/data through S3 Files Endpoints. HTTP contract: GET /ping, POST /invocations."""
import json, time
from http.server import BaseHTTPRequestHandler, HTTPServer
import fsbench

INIT_AT = time.time()


class H(BaseHTTPRequestHandler):
    def _send(self, obj):
        d = json.dumps(obj).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(d))); self.end_headers(); self.wfile.write(d)

    def do_GET(self):
        self._send({"status": "Healthy"})

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        try:
            ev = json.loads(self.rfile.read(n) or b"{}")
            out = fsbench.run(ev.get("action", "stat"), "/mnt/data", **ev.get("args", {}))
            out["since_init_s"] = round(time.time() - INIT_AT, 2)
        except Exception as e:
            out = {"error": repr(e)}
        self._send(out)

    def log_message(self, *a):
        pass


HTTPServer(("0.0.0.0", 8080), H).serve_forever()
