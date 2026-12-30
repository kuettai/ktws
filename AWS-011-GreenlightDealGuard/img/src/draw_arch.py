#!/usr/bin/env python3
"""Draw AWS-011's architecture overview and the three test-setup flows as plain SVG.

  python3 img/src/draw_arch.py      (run from the AWS-011 folder; writes img/arch-overview.svg
                                     and img/flow-1..3-*.svg)

Isometric Mono greens, same palette as the walk-step SVGs. Numbers come from RESULTS.md and
results/summary-*.json. No fonts, scripts or external files.
"""
import os
from xml.sax.saxutils import escape

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
INK, PAPER, MINT, LEAF, GRASS, DEEP, PINE = "#0f3d30", "#fbf8f1", "#c9f3d6", "#8de8a6", "#5cc58a", "#2f9e6c", "#0b4a3a"
MONO = "ui-monospace, Menlo, Consolas, monospace"


class Svg:
    def __init__(self, w, h, title, desc):
        self.w, self.h, self.parts = w, h, []
        self.head = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
            f'font-family="Helvetica, Arial, sans-serif" font-size="13" role="img" aria-labelledby="t d">\n'
            f'  <title id="t">{escape(title)}</title>\n  <desc id="d">{escape(desc)}</desc>\n'
            '  <defs><marker id="ah" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" '
            f'orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="{DEEP}"/></marker>'
            '<marker id="ad" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" '
            f'orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="{INK}"/></marker></defs>\n'
            f'  <rect width="{w}" height="{h}" rx="12" fill="#ffffff" stroke="{MINT}"/>\n')

    def add(self, s):
        self.parts.append(s)

    def text(self, x, y, s, size=12, bold=False, fill=INK, anchor="start", mono=False):
        f = f' font-family="{MONO}"' if mono else ""
        b = ' font-weight="700"' if bold else ""
        a = f' text-anchor="{anchor}"' if anchor != "start" else ""
        self.add(f'<text x="{x}" y="{y}" font-size="{size}"{b}{a} fill="{fill}"{f}>{escape(s)}</text>')

    def panel(self, x, y, w, h, label=None):
        self.add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="12" fill="{PAPER}" stroke="{MINT}" stroke-width="1.2"/>')
        if label:
            self.text(x + 12, y + 20, label, 12.5, True, DEEP)

    def cube(self, cx, y, s=22, h=18, dark=False, glyph=""):
        """Isometric block: top face at y, side faces h tall."""
        top, left, right = (DEEP, PINE, INK) if dark else (PAPER, LEAF, GRASS)
        self.add(f'<ellipse cx="{cx + 4}" cy="{y + s + h + 2}" rx="{s}" ry="{s * 0.32:.1f}" fill="{DEEP}" opacity="0.18"/>')
        pts = lambda p: " ".join(f"{a:g},{b:g}" for a, b in p)
        self.add(f'<polygon points="{pts([(cx - s, y + s / 2), (cx, y + s), (cx, y + s + h), (cx - s, y + s / 2 + h)])}" '
                 f'fill="{left}" stroke="{INK}" stroke-width="0.9" stroke-linejoin="round"/>')
        self.add(f'<polygon points="{pts([(cx, y + s), (cx + s, y + s / 2), (cx + s, y + s / 2 + h), (cx, y + s + h)])}" '
                 f'fill="{right}" stroke="{INK}" stroke-width="0.9" stroke-linejoin="round"/>')
        self.add(f'<polygon points="{pts([(cx, y), (cx + s, y + s / 2), (cx, y + s), (cx - s, y + s / 2)])}" '
                 f'fill="{top}" stroke="{INK}" stroke-width="0.9" stroke-linejoin="round"/>')
        for i in range(3):
            yy = y + s + 4 + i * h / 4
            self.add(f'<path d="M{cx + 3} {yy:g}L{cx + s - 3} {yy - (s - 6) / 2:g}" stroke="{MINT if dark else DEEP}" '
                     'stroke-width="0.5" opacity="0.7"/>')
        if glyph:
            self.text(cx, y + s / 2 + 3.5, glyph, 9.5, True, "#ffffff" if dark else INK, "middle", True)

    def tower(self, cx, y, s=26, h=44, dark=False, glyph=""):
        self.cube(cx, y, s, h, dark, glyph)

    def plates(self, cx, y, n=3, s=24, dark=True):
        """Stack of thin plates: the policies."""
        for i in range(n):
            yy = y + (n - 1 - i) * 7
            self.cube(cx, yy, s, 4, dark and i == n - 1, "")
        self.text(cx, y + s / 2 + 3.5, "≡", 11, True, "#ffffff" if dark else INK, "middle", True)

    def can(self, cx, y, r=20, h=24, dark=False, glyph=""):
        """Cylinder: a bucket or a log group."""
        side, side2, top = (PINE, INK, DEEP) if dark else (LEAF, GRASS, PAPER)
        ry = r / 2
        self.add(f'<ellipse cx="{cx + 4}" cy="{y + h + ry + 2}" rx="{r}" ry="{r * 0.32:.1f}" fill="{DEEP}" opacity="0.18"/>')
        self.add(f'<path d="M{cx - r} {y}V{y + h}A{r} {ry} 0 0 0 {cx} {y + h + ry}V{y + ry}A{r} {ry} 0 0 1 {cx - r} {y}z" '
                 f'fill="{side}" stroke="{INK}" stroke-width="0.9"/>')
        self.add(f'<path d="M{cx} {y + ry}V{y + h + ry}A{r} {ry} 0 0 0 {cx + r} {y + h}V{y}A{r} {ry} 0 0 1 {cx} {y + ry}z" '
                 f'fill="{side2}" stroke="{INK}" stroke-width="0.9"/>')
        self.add(f'<ellipse cx="{cx}" cy="{y}" rx="{r}" ry="{ry}" fill="{top}" stroke="{INK}" stroke-width="0.9"/>')
        if glyph:
            self.text(cx, y + 3.5, glyph, 9, True, "#ffffff" if dark else INK, "middle", True)

    def doc(self, x, y, w=40, h=50, dark=False):
        fill = PINE if dark else PAPER
        self.add(f'<path d="M{x} {y}H{x + w - 10}L{x + w} {y + 10}V{y + h}H{x}z" fill="{fill}" stroke="{INK}" stroke-width="0.9"/>')
        for i in range(4):
            self.add(f'<path d="M{x + 7} {y + 16 + i * 8}H{x + w - 7 - (i % 2) * 8}" stroke="{MINT if dark else GRASS}" stroke-width="1.4"/>')

    def laptop(self, cx, y):
        self.cube(cx, y + 26, 30, 3)
        self.add(f'<polygon points="{cx - 24},{y + 30} {cx + 6},{y + 45} {cx + 6},{y + 13} {cx - 24},{y - 2}" '
                 f'fill="{PINE}" stroke="{INK}" stroke-width="0.9" stroke-linejoin="round"/>')
        for i in range(3):
            self.add(f'<path d="M{cx - 19} {y + 8 + i * 6}L{cx - 3} {y + 16 + i * 6}" stroke="{LEAF}" stroke-width="1"/>')

    def arrow(self, d, dark=False, dash=False):
        st = ' stroke-dasharray="5 4"' if dash else ""
        self.add(f'<path d="{d}" fill="none" stroke="{INK if dark else DEEP}" stroke-width="1.6"{st} '
                 f'marker-end="url(#{"ad" if dark else "ah"})"/>')

    def num(self, x, y, n):
        self.add(f'<circle cx="{x}" cy="{y}" r="8.5" fill="{INK}"/>')
        self.text(x, y + 4, str(n), 11, True, "#ffffff", "middle")

    def chip(self, x, y, w, s, dark=False):
        self.add(f'<rect x="{x}" y="{y}" width="{w}" height="20" rx="10" fill="{INK if dark else MINT}" stroke="{INK}" stroke-width="0.8"/>')
        self.text(x + w / 2, y + 14, s, 11, True, "#ffffff" if dark else INK, "middle")

    def label(self, x, y, name, *lines, anchor="start"):
        self.text(x, y, name, 12.5, True, INK, anchor)
        for i, ln in enumerate(lines):
            self.text(x, y + 14 + i * 13, ln, 11, False, PINE, anchor)

    def save(self, name):
        body = self.head + "\n".join(self.parts) + "\n</svg>\n"
        path = os.path.join(OUT, name)
        open(path, "w").write(body)
        print(f"{name}: {len(body.encode()) / 1024:.1f} KB")


# ---------------------------------------------------------------- overview

def overview():
    s = Svg(720, 700, "AWS-011 architecture: Greenlight writes the deal policies, the AgentCore gateway enforces them",
            "Two parts, both in us-east-1. Build time: deal-policy.md, five rules in plain English, goes to the "
            "Greenlight toolkit in a coding agent, which calls the Greenlight service (Analyze, Simulate, Verify) and "
            "keeps results in an S3 bucket; it writes 6 policies with 9 checks and deploys them to the gateway's "
            "policy engine. Run time: the test client plays the deal agent, 44 sessions, each a SigV4-signed MCP "
            "tools/call with its own policy session id, to the AgentCore gateway with IAM inbound auth. The policy "
            "engine in ENFORCE checks each call: allowed calls go through the gateway role to one Lambda target, "
            "Deals, with get_sku and create_deal over a synthetic 3-store catalog; denied calls get an error naming "
            "the policies. Gateway application logs and Lambda logs go to CloudWatch Logs with 7-day retention, and "
            "Greenlight adds a CloudWatch dashboard. A local box with no AWS runs the same 44 cases through the "
            "AWS-003 validator and a plain code check. Result: 22 of 22 bad deals blocked, 0 of 22 good blocked, "
            "about 136 ms added per allowed call.")
    s.text(20, 32, "What we built: rules in plain English become policies the gateway enforces", 15, True)
    s.text(20, 50, "all in us-east-1; every resource tagged Project=ktws-live-aws011 and deleted after the run", 11, False, PINE)

    # build time panel
    s.panel(16, 62, 688, 196, "A  Build time: Greenlight writes and proves the policies")
    s.doc(40, 110)
    s.label(28, 182, "deal-policy.md", "R1-R5 + look up", "first")
    s.arrow("M92 135H150")
    s.text(121, 126, "rules", 10.5, False, PINE, "middle", True)
    s.laptop(190, 104)
    s.label(150, 182, "Greenlight toolkit", "in a coding agent", "(Kiro power / plugin)")
    s.arrow("M246 128H330")
    s.text(288, 120, "Analyze, Verify", 10.5, False, PINE, "middle", True)
    s.arrow("M330 146H246")
    s.text(288, 160, "~17 s per run", 10.5, True, DEEP, "middle", True)
    s.cube(372, 98, 26, 30, False, "GL")
    s.label(342, 182, "Greenlight service", "Analyze, Simulate,", "Verify (proofs)")
    s.arrow("M402 130H462")
    s.text(432, 122, "results", 10.5, False, PINE, "middle", True)
    s.can(498, 110, 20, 26, False, "S3")
    s.label(470, 182, "S3 bucket", "greenlight-results", "(versioned)")
    s.plates(636, 104)
    s.label(636, 182, "6 policies", "9 checks verified", "Dogwood (Cedar+)", anchor="middle")
    s.arrow("M190 218V236H636V220")
    s.text(420, 250, "you approve, then it deploys version 1 to the gateway (85 s)", 10.5, True, DEEP, "middle", True)

    # run time panel
    s.panel(16, 272, 688, 290, "B  Run time: every tool call passes the gateway's policy engine")
    s.laptop(64, 330)
    s.label(28, 408, "Test client", "plays the deal agent", "aws011.py, 44 sessions")
    s.arrow("M100 352H178")
    s.text(139, 336, "tools/call", 10.5, False, PINE, "middle", True)
    s.text(136, 372, "SigV4, session id", 9, False, PINE, "middle", True)
    s.tower(222, 312, 26, 46, False, "MCP")
    s.label(190, 408, "AgentCore gateway", "MCP, IAM inbound auth", "target Deals")
    s.arrow("M252 352H320")
    s.text(286, 344, "check", 10.5, False, PINE, "middle", True)
    s.plates(360, 330)
    s.label(330, 408, "Policy engine", "ENFORCE: 6 policies", "+ tool allow-list")
    s.arrow("M392 344H486")
    s.chip(412, 318, 54, "allow")
    s.text(439, 362, "gateway role", 9.5, False, PINE, "middle", True)
    s.cube(530, 320, 26, 26, False, "λ")
    s.label(498, 408, "Lambda: deal tools", "get_sku, create_deal", "catalog: 3 stores")
    s.arrow("M556 352H612")
    s.cube(646, 330, 18, 14)
    s.label(646, 408, "deal live", "deal_id", anchor="middle")
    # deny path back to the client
    s.arrow("M360 440V454H90V442", dark=True)
    s.chip(250, 444, 54, "deny", True)
    s.text(312, 470, "error names the broken policies", 10.5, False, INK, "start", True)

    # logging row
    s.can(222, 492, 18, 20)
    s.label(250, 498, "CloudWatch Logs", "gateway app logs, 7 days")
    s.can(530, 492, 18, 20)
    s.label(558, 498, "CloudWatch Logs", "Lambda logs, 7 days")
    s.arrow("M222 440V484", dash=True)
    s.arrow("M530 440V484", dash=True)
    s.text(250, 542, "+ PolicyBuilder dashboard (Greenlight, CloudWatch)", 10.5, False, PINE)

    # local baselines
    s.panel(16, 576, 688, 108, "C  No AWS: the same 44 cases through code checks (scripts/code_check.py)")
    s.doc(40, 606, 34, 42)
    s.label(84, 622, "cases.jsonl", "+ catalog.json")
    s.arrow("M180 626H236")
    s.cube(272, 602, 22, 18, False, "py")
    s.label(306, 618, "AWS-003 validator", "shipped guardrails.json")
    s.chip(440, 606, 112, "blocks 8 / 22 bad")
    s.cube(272, 640, 22, 10, False, "py")
    s.label(306, 660, "plain code R1-R5")
    s.chip(440, 646, 112, "blocks 22 / 22 bad")
    s.text(566, 620, "gateway + policies:", 11, False, PINE)
    s.text(566, 636, "22 / 22 bad blocked", 11.5, True, INK)
    s.text(566, 652, "0 / 22 good blocked", 11.5, True, INK)
    s.text(566, 668, "+136 ms p50 per call", 11, True, DEEP)
    s.save("arch-overview.svg")


# ---------------------------------------------------------------- flows

def flow_frame(title, desc, heading, sub):
    s = Svg(720, 330, title, desc)
    s.text(20, 32, heading, 16, True)
    s.text(20, 50, sub, 11.5, False, PINE)
    s.panel(16, 62, 688, 252)
    return s


def flow1():
    s = flow_frame(
        "Setup 1 data flow: Greenlight policies on the gateway",
        "One agent session with one policy session id. 1, the client calls get_sku through the gateway; the "
        "policy engine allows it and the Lambda returns the flag, age limit and max_margin_discount_pct. 2, the "
        "client calls create_deal in the same session. 3, the policy engine checks it against 6 policies, "
        "looking back at the earlier get_sku result. Allowed: the Lambda makes the deal live, 872 / 911 ms p50 / "
        "p95. Denied: the Lambda never runs and the client gets an error naming the policies, 823 / 889 ms. "
        "Over 3 rounds, 22 of 22 bad deals blocked and 0 of 22 good deals blocked.",
        "Setup 1: Greenlight policies on the gateway (ENFORCE)",
        "3 rounds of 44 sessions; one session id per task, so look-back policies see the get_sku result")
    s.laptop(64, 120)
    s.label(28, 198, "Test client", "1 session = 1 task")
    s.tower(250, 100, 26, 46, False, "MCP")
    s.label(218, 198, "AgentCore gateway")
    s.plates(400, 116)
    s.label(370, 198, "Policy engine", "6 policies")
    s.cube(590, 106, 26, 26, False, "λ")
    s.label(558, 198, "Lambda tools")
    # 1 get_sku
    s.arrow("M100 112H214")
    s.num(118, 102, 1)
    s.text(132, 106, "get_sku", 10.5, False, PINE, "start", True)
    s.arrow("M556 124H436", dash=True)
    s.text(496, 118, "flag, age,", 10, False, PINE, "middle", True)
    s.text(496, 140, "max_margin %", 10, False, PINE, "middle", True)
    # 2 create_deal
    s.arrow("M100 146H214")
    s.num(118, 160, 2)
    s.text(132, 164, "create_deal", 10.5, False, PINE, "start", True)
    s.arrow("M282 140H364")
    s.num(322, 128, 3)
    s.text(322, 160, "check", 10, False, PINE, "middle", True)
    s.arrow("M434 150H556")
    s.chip(468, 156, 54, "allow")
    s.arrow("M400 218V234H80V218", dark=True)
    s.chip(180, 224, 54, "deny", True)
    s.text(242, 252, "Lambda never runs; error lists policy names", 10.5, False, INK, "start", True)
    s.text(40, 280, "bad blocked 22 / 22 every round", 12.5, True)
    s.text(40, 300, "good blocked 0 / 22", 12.5, True)
    s.text(330, 280, "allowed create_deal 872 / 911 ms (p50 / p95)", 11.5, True, DEEP)
    s.text(330, 300, "denied create_deal 823 / 889 ms", 11.5, True, DEEP)
    s.save("flow-1-greenlight-gateway.svg")


def flow2():
    s = flow_frame(
        "Setup 2 data flow: the same gateway with no policy engine",
        "The policy engine is detached from the gateway (aws011.py engine off). 1, the client calls get_sku and "
        "2, create_deal; the gateway passes both straight to the Lambda, and create_deal does no checks of its "
        "own. Every deal goes live: 0 of 22 bad deals blocked, 0 of 22 good deals blocked. Allowed create_deal "
        "736 / 782 ms p50 / p95 over 132 calls.",
        "Setup 2: same gateway, no policy engine",
        "aws011.py engine off; 3 rounds of the same 44 sessions; create_deal has no checks of its own")
    s.laptop(64, 120)
    s.label(28, 198, "Test client")
    s.tower(270, 100, 26, 46, False, "MCP")
    s.label(238, 198, "AgentCore gateway", "no policy engine")
    s.cube(470, 106, 26, 26, False, "λ")
    s.label(438, 198, "Lambda tools", "no checks")
    s.cube(636, 116, 18, 14)
    s.label(636, 198, "deal live", anchor="middle")
    s.arrow("M100 120H234")
    s.num(118, 110, 1)
    s.text(132, 114, "get_sku", 10.5, False, PINE, "start", True)
    s.arrow("M100 150H234")
    s.num(118, 164, 2)
    s.text(132, 168, "create_deal", 10.5, False, PINE, "start", True)
    s.arrow("M304 136H436")
    s.text(370, 128, "every call", 10.5, False, PINE, "middle", True)
    s.arrow("M502 136H610")
    s.text(40, 260, "bad blocked 0 / 22: all 22 bad deals went live", 12.5, True)
    s.text(40, 280, "good blocked 0 / 22", 12.5, True)
    s.text(420, 260, "allowed create_deal", 11.5, True, DEEP)
    s.text(420, 280, "736 / 782 ms (p50 / p95, n=132)", 11.5, True, DEEP)
    s.save("flow-2-no-engine.svg")


def flow3():
    s = flow_frame(
        "Setup 3 data flow: AWS-003's own checks and a plain code check, no AWS",
        "scripts/code_check.py reads the same 44 cases and the synthetic catalog and judges the last "
        "create_deal of each. The AWS-003 validator with its shipped guardrails.json (V1 discount above 0 and up "
        "to 40%, V2 one 5% margin floor for all stores, V4 item carried) blocks 8 of 22 bad deals. A plain code "
        "check of R1-R5 with direct catalog access blocks 22 of 22. Both block 0 of 22 good deals and take under "
        "1 ms, locally.",
        "Setup 3: AWS-003's own checks, run locally (no AWS)",
        "scripts/code_check.py judges the last create_deal of each case; writes results/baseline.json")
    s.doc(40, 110, 40, 50)
    s.label(28, 198, "cases.jsonl", "44 cases")
    s.doc(120, 110, 40, 50)
    s.label(120, 198, "catalog.json", "3 stores")
    s.arrow("M172 120H286")
    s.text(222, 112, "create_deal args", 10.5, False, PINE, "middle", True)
    s.cube(322, 94, 24, 20, False, "py")
    s.label(354, 110, "AWS-003 validator", "V1 above 0 up to 40%, V2 one", "5% floor, V4 item carried")
    s.arrow("M172 160H286")
    s.cube(322, 150, 24, 14, False, "py")
    s.label(354, 166, "Plain code R1-R5", "reads the catalog directly")
    s.chip(540, 100, 140, "blocks 8 / 22 bad")
    s.chip(540, 156, 140, "blocks 22 / 22 bad")
    s.text(40, 260, "AWS-003 validator: 14 bad deals pass (no days, flag or age rule; one floor)", 12.5, True)
    s.text(40, 280, "both: 0 / 22 good blocked", 12.5, True)
    s.text(470, 280, "under 1 ms, local", 11.5, True, DEEP)
    s.save("flow-3-aws003-checks.svg")


if __name__ == "__main__":
    overview()
    flow1()
    flow2()
    flow3()
