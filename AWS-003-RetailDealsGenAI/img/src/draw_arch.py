"""Draw the AWS-003 architecture and data-flow SVGs (Isometric Mono greens, same style as AWS-007).

Run from this folder: python3 draw_arch.py  -> writes ../arch-overview.svg and ../flow-*.svg
Only facts from the folder's code (infra/lib/deals-stack.ts, solutions/deals-app) and its real runs.
"""
from pathlib import Path
from xml.sax.saxutils import escape

OUT = Path(__file__).resolve().parent.parent
INK, PAPER, MINT, LEAF, MID, DEEP, NIGHT = "#0f3d30", "#fbf8f1", "#c9f3d6", "#8de8a6", "#5cc58a", "#2f9e6c", "#0b4a3a"
MONO = "ui-monospace, Menlo, Consolas, monospace"


def t(x, y, s, size=13, bold=False, fill=INK, anchor="start", mono=False):
    a = f' font-size="{size}"' + (' font-weight="700"' if bold else "")
    a += f' text-anchor="{anchor}"' if anchor != "start" else ""
    a += f' fill="{fill}"' + (f' font-family="{MONO}"' if mono else "")
    return f'<text x="{x}" y="{y}"{a}>{escape(s)}</text>'


def cube(cx, top, glyph="", dark=False, s=28):
    """Isometric block; top face starts at y=top, total height 2*s (about)."""
    h, d = s // 2, s * 6 // 7
    left, right, face, line, gf = (NIGHT, INK, DEEP, MINT, "#ffffff") if dark else (LEAF, MID, PAPER, DEEP, INK)
    y1, y2 = top + h, top + 2 * h
    o = [f'<ellipse cx="{cx + 4}" cy="{y2 + d + 2}" rx="{s}" ry="{s * 0.32:.1f}" fill="{DEEP}" opacity="0.18"/>',
         f'<polygon points="{cx - s},{y1} {cx},{y2} {cx},{y2 + d} {cx - s},{y1 + d}" fill="{left}" stroke="{INK}" stroke-width="0.9" stroke-linejoin="round"/>',
         f'<polygon points="{cx},{y2} {cx + s},{y1} {cx + s},{y1 + d} {cx},{y2 + d}" fill="{right}" stroke="{INK}" stroke-width="0.9" stroke-linejoin="round"/>',
         f'<polygon points="{cx},{top} {cx + s},{y1} {cx},{y2} {cx - s},{y1}" fill="{face}" stroke="{INK}" stroke-width="0.9" stroke-linejoin="round"/>']
    for k in range(3):
        yy = y2 + 4.8 + 6 * k * s / 28
        o.append(f'<path d="M{cx + 3} {yy:.1f}L{cx + s - 3} {yy - (s - 6) / 2:.1f}" stroke="{line}" stroke-width="0.5" opacity="0.7"/>')
    if glyph:
        o.append(t(cx, y1 + 4, glyph, size=11 if s >= 26 else 9, bold=True, fill=gf, anchor="middle", mono=True))
    return "\n".join(o)


def cyl(cx, top, rx=24, body=30, dark=False):
    ry = rx / 2
    l, r, c = (NIGHT, INK, DEEP) if dark else (LEAF, MID, PAPER)
    yb = top + body
    return "\n".join([
        f'<ellipse cx="{cx + 4}" cy="{yb + ry + 2:.1f}" rx="{rx}" ry="{rx * 0.32:.1f}" fill="{DEEP}" opacity="0.18"/>',
        f'<path d="M{cx - rx} {top}V{yb}A{rx} {ry} 0 0 0 {cx} {yb + ry}V{top + ry}A{rx} {ry} 0 0 1 {cx - rx} {top}z" fill="{l}" stroke="{INK}" stroke-width="0.9"/>',
        f'<path d="M{cx} {top + ry}V{yb + ry}A{rx} {ry} 0 0 0 {cx + rx} {yb}V{top}A{rx} {ry} 0 0 1 {cx} {top + ry}z" fill="{r}" stroke="{INK}" stroke-width="0.9"/>',
        f'<path d="M{cx - rx} {top + body / 3:.1f}A{rx} {ry} 0 0 0 {cx + rx} {top + body / 3:.1f}" fill="none" stroke="{DEEP}" stroke-width="0.6"/>',
        f'<path d="M{cx - rx} {top + 2 * body / 3:.1f}A{rx} {ry} 0 0 0 {cx + rx} {top + 2 * body / 3:.1f}" fill="none" stroke="{DEEP}" stroke-width="0.6"/>',
        f'<ellipse cx="{cx}" cy="{top}" rx="{rx}" ry="{ry}" fill="{c}" stroke="{INK}" stroke-width="0.9"/>'])


def arrow(d, dashed=False):
    da = ' stroke-dasharray="4 3"' if dashed else ""
    return f'<path d="{d}" fill="none" stroke="{DEEP}" stroke-width="1.6"{da} marker-end="url(#ah)"/>'


def step(x, y, n):
    return (f'<circle cx="{x}" cy="{y}" r="8.5" fill="{INK}"/>'
            + t(x, y + 4, str(n), size=11, bold=True, fill="#ffffff", anchor="middle"))


def panel(x, y, w, h, title=None):
    o = f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="14" fill="{PAPER}" stroke="{MINT}" stroke-width="1.2"/>'
    return o + (t(x + 16, y + 24, title, size=14, bold=True, fill=NIGHT) if title else "")


def chip(x, y, w, label, dark=False, mono=True):
    fill, fg = (NIGHT, "#ffffff") if dark else ("#ffffff", INK)
    return (f'<rect x="{x}" y="{y}" width="{w}" height="24" rx="6" fill="{fill}" stroke="{DEEP}" stroke-width="0.9"/>'
            + t(x + 8, y + 16, label, size=11, bold=dark, fill=fg, mono=mono))


def svg(name, w, h, title, desc, body):
    head = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
            f'font-family="Helvetica, Arial, sans-serif" font-size="13" role="img" aria-labelledby="t d">\n'
            f'  <title id="t">{escape(title)}</title>\n  <desc id="d">{escape(desc)}</desc>\n'
            f'  <defs><marker id="ah" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" '
            f'orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="{DEEP}"/></marker></defs>\n'
            f'  <rect width="{w}" height="{h}" rx="12" fill="#ffffff" stroke="{MINT}"/>\n')
    (OUT / name).write_text(head + "\n".join(body) + "\n</svg>\n")
    print(name, (OUT / name).stat().st_size, "bytes")


def node_label(cx, y, name, sub=(), anchor="middle"):
    o = [t(cx, y, name, size=12, bold=True, anchor=anchor)]
    for i, s in enumerate(sub):
        o.append(t(cx, y + 13 * (i + 1), s, size=10.5, fill=NIGHT, anchor=anchor))
    return "\n".join(o)


# ---------------------------------------------------------------- overview
def overview():
    b = [t(20, 32, "Sunbird Mart deals API on AWS (RdgDealsStack): one Lambda, two tables, Bedrock", size=15, bold=True),
         panel(16, 48, 688, 354, "Request path: nothing answers without a Cognito token")]
    # clients
    b += [cube(70, 108, "app"), node_label(70, 172, "Customer app", ["group: members"]),
          cube(70, 250, "mgr"), node_label(70, 314, "Manager console", ["group: managers"])]
    # bus from both clients
    b += [f'<path d="M100 136H146M100 278H146M146 136V278" fill="none" stroke="{DEEP}" stroke-width="1.6"/>',
          arrow("M146 207H226"), step(166, 207, 2), t(178, 201, "POST", size=10, fill=NIGHT, mono=True),
          t(152, 224, "+ ID token", size=10, fill=NIGHT, mono=True),
          arrow("M146 136V96H226"), step(166, 96, 1), t(178, 90, "sign in", size=10, fill=NIGHT, mono=True)]
    # cognito and api
    b += [cube(260, 70, "id"), node_label(260, 134, "Cognito user pool", ["no self sign-up"]),
          cube(260, 180, "api"), node_label(260, 244, "API Gateway HTTP API", ["JWT on all 8 routes", "10 rps, burst 20"]),
          arrow("M260 160V176", dashed=True)]
    # lambda
    b += [arrow("M292 207H404"), step(306, 207, 3), t(318, 201, "token OK", size=10, fill=NIGHT, mono=True),
          cube(440, 180, "λ", dark=True), node_label(440, 244, "Lambda: retail_deals", ["Python 3.13, arm64, 512 MB", "at most 5 at once", "synthetic data bundled"]),
          cube(372, 312, "log", s=20), node_label(400, 332, "CloudWatch Logs", ["kept 2 weeks"], anchor="start"),
          arrow("M372 290V306", dashed=True)]
    # right side
    b += [cyl(632, 84), node_label(632, 142, "DynamoDB rules", ["draft / active / rejected"]),
          cyl(632, 194), node_label(632, 252, "DynamoDB uses", ["conditional ADD", "cap holds"]),
          cube(632, 290, "AI", dark=True), node_label(632, 354, "Amazon Bedrock", ["Converse API", "InvokeModel only"]),
          arrow("M440 178V100H604"), step(440, 140, 4), t(468, 94, "read / save rules", size=10, fill=NIGHT, mono=True),
          arrow("M472 207H604"), step(486, 207, 5), t(498, 201, "daily cap +1", size=10, fill=NIGHT, mono=True),
          arrow("M540 207V316H600"), step(540, 262, 6)]
    # routes table
    y0 = 420
    b += [panel(16, y0, 688, 236, "Inside the Lambda: which route uses the model"),
          t(32, y0 + 48, "route (POST)", size=11, bold=True, fill=DEEP), t(244, y0 + 48, "code", size=11, bold=True, fill=DEEP),
          t(432, y0 + 48, "model?", size=11, bold=True, fill=DEEP)]
    rows = [("/home", "picks.py (M03)", "Bedrock ranks 12 candidates", True),
            ("/checkout (+ /confirm)", "engine.py (M03)", "no: code sets every price", False),
            ("/nearby", "nearby.py (M05)", "no: location rounded ~1 km", False),
            ("/manager/chat", "manager_agent.py (M04)", "Bedrock + 5 tools, drafts only", True),
            ("/rules, /approve, /reject", "rules.py + validator.py", "no: a person approves", False)]
    for i, (route, code, model, dark) in enumerate(rows):
        y = y0 + 58 + 32 * i
        b += [chip(32, y, 200, route), chip(244, y, 176, code), chip(432, y, 256, model, dark=dark, mono=False)]
    b.append(t(32, y0 + 226, "Members get only the first three rows, managers only the last two; who you are comes from the token.", size=11, fill=NIGHT))
    desc = ("A customer app (Cognito group members) and a manager console (group managers) sign in to a Cognito user pool "
            "with no self sign-up, then POST with the ID token to an API Gateway HTTP API that checks the JWT on all 8 routes "
            "and throttles at 10 requests per second, burst 20. One Lambda (Python 3.13, arm64, 512 MB, at most 5 at once, "
            "synthetic data bundled) reads and saves rules in a DynamoDB rules table, takes daily cap uses with a conditional "
            "update in a DynamoDB uses table, writes logs kept 2 weeks, and calls Amazon Bedrock Converse with InvokeModel only. "
            "Only /home (ranking 12 candidates) and /manager/chat (5 tools, drafts only) use the model; checkout, nearby and "
            "rule approval are plain code.")
    svg("arch-overview.svg", 720, 672, "Architecture: the deals API on AWS and where the model is used", desc, b)


# ---------------------------------------------------------------- flows: shared vertical column
def column(x0, items, top=96, gap=96):
    """items: list of (kind, glyph, dark, name, sub). Returns svg parts and the y of each top."""
    cx, o, tops = x0 + 56, [], []
    for i, (kind, glyph, dark, name, sub) in enumerate(items):
        y = top + gap * i
        tops.append(y)
        o.append(cyl(cx, y + 4, dark=dark) if kind == "cyl" else cube(cx, y, glyph, dark=dark))
        o.append(t(cx + 44, y + 30, name, size=13, bold=True))
        for k, s in enumerate(sub):
            o.append(t(cx + 44, y + 45 + 13 * k, s, size=11.5, fill=NIGHT))
    return o, cx, tops


def links(cx, tops, labels, first=1, gap=96):
    o = []
    for i, lab in enumerate(labels):
        y = tops[i] + 60
        o.append(arrow(f"M{cx} {y}V{y + 32}"))
        o.append(step(cx + 22, y + 15, first + i))
        for k, s in enumerate(lab):
            o.append(t(cx + 36, y + 13 + 12 * k, s, size=11, bold=(k == 1), fill=DEEP if k == 1 else NIGHT, mono=True))
    return o


def flow_picks():
    b = [t(20, 32, "M03 Home page: code builds the list, the model only ranks it", size=16, bold=True),
         panel(16, 46, 336, 562, "Customer with history"), panel(368, 46, 336, 562, "New customer (or no id)")]
    col, cx, tops = column(16, [
        ("cube", "M02", False, "Profile (code)", ["top items, categories, time band"]),
        ("cube", "≤12", False, "Candidates (code)", ["own items, then popular", "only in stock at this store"]),
        ("cube", "AI", True, "Amazon Bedrock", ["Converse, ranks + short why"]),
        ("cube", "✓", False, "check_picks (code)", ["drop unknown, repeats", "why ≤ 80 chars, no < >"]),
        ("cube", "app", False, "Home page", ["5 picks + 3 pushed", "+ 2 combo teasers"]),
    ])
    b += col + links(cx, tops, [["build list"], ["summary, no ids", "12 sku + name"], ["JSON {picks}"], ["prices from stock"]])
    b += [t(32, 572, 'source: "model"', size=13, bold=True, fill=DEEP),
          t(32, 589, 'Bad JSON or model error: candidate order, "fallback"', size=11.5, fill=NIGHT)]
    col, cx, tops = column(368, [
        ("cube", "?", False, "No profile", ['segment "new" or unknown id']),
        ("cube", "top", False, "Popular now (code)", ["store best sellers", "this time band, in stock"]),
        ("cube", "app", False, "Home page", ['5 picks, why "Popular', 'at this store"']),
    ])
    b += col + links(cx, tops, [["no model call"], ["first 5"]])
    b += [t(384, 404, "Both pages add the same engine parts:", size=11.5, bold=True, fill=NIGHT),
          chip(384, 414, 304, "pushed: live clearance rules (up to 3)"),
          chip(384, 444, 304, "teasers: live combo rules (up to 2)"),
          t(384, 572, 'source: "popular"', size=13, bold=True, fill=DEEP),
          t(384, 589, "No Bedrock call, no customer data sent", size=11.5, fill=NIGHT)]
    desc = ("Customer with history: 1, code builds the profile and up to 12 in-stock candidates (own top items, then popular "
            "items); 2, Amazon Bedrock gets a summary with no ids and the 12 candidates, and answers JSON picks with a why; "
            "3, check_picks drops unknown skus and repeats and cleans why to 80 characters; 4, prices come from stock data and "
            "the page shows 5 picks, up to 3 pushed clearance items and up to 2 combo teasers; bad JSON or a model error falls "
            "back to the candidate order. New customer: no model call, the store's popular items for this time band.")
    svg("flow-1-home-picks.svg", 720, 624, "M03 data flow: home page picks ranked by Bedrock and checked by code", desc, b)


def flow_manager():
    b = [t(20, 32, "M04 Manager AI: the model drafts, code checks, a person approves", size=16, bold=True),
         panel(16, 46, 336, 562, "AI drafts (real run, store S01)"), panel(368, 46, 336, 562, "A person decides")]
    col, cx, tops = column(16, [
        ("cube", "mgr", False, "Manager console", ['"storeroom full of snacks"']),
        ("cube", "AI", True, "Bedrock Converse loop", ["Nova Lite, 5 tool specs", "at most 8 tool calls"]),
        ("cube", "{}", False, "Tools (code)", ["K037: 120 on hand, room 60", "price 2.32, max 40% off"]),
        ("cube", "V", False, "Validator V1-V6", ["try 1: cap 100 refused (V3)", "try 2: cap 80/day, 25% off"]),
        ("cyl", "", False, "DynamoDB rules", ["r-S01-002, status draft"]),
    ])
    b += col + links(cx, tops, [["chat()"], ["toolUse", "every number"], ["save_draft_rule"], ["status forced", "draft"]])
    b.append(f'<path d="M{cx - 34} {tops[2] + 26}H{cx - 46}V{tops[1] + 26}H{cx - 34}" fill="none" stroke="{DEEP}" stroke-width="1.2" marker-end="url(#ah)"/>')
    b += [t(32, 572, "No approve tool: the AI cannot go live", size=13, bold=True, fill=DEEP),
          t(32, 589, "Other store ids and item-name instructions are refused", size=11.5, fill=NIGHT)]
    col, cx, tops = column(368, [
        ("cyl", "", False, "Draft r-S01-002", ["no deal at checkout yet"]),
        ("cube", "mgr", False, "Manager approves", ['approver = a person, not "ai"']),
        ("cube", "V", False, "Validator again", ["V1-V6 at approval"]),
        ("cyl", "", True, "Rule active", ["approved_by manager"]),
        ("cube", "%", False, "Checkout engine", ["validator on every cart", "daily cap 80"]),
    ])
    b += col + links(cx, tops, [["review"], ["approve"], ["passes"], ["deal applies"]], first=5)
    b += [t(384, 572, "Approving twice: 409, only a draft", size=13, bold=True, fill=DEEP),
          t(384, 589, "Limits: 40% max, cost + 5%, cap 80/day", size=11.5, fill=NIGHT)]
    desc = ("AI drafts, a real run at store S01 with Amazon Nova Lite: 1, the manager says the storeroom is full of snacks; "
            "2, the Bedrock Converse loop with 5 tool specs and at most 8 tool calls asks the tools for every number; "
            "3, tools report K037 with 120 on hand, room for 60, price 2.32, max 40% off; save_draft_rule goes to the "
            "validator, which refuses cap 100 (V3) and accepts cap 80 per day at 25% off; 4, the rule r-S01-002 is stored "
            "with status forced to draft. A person decides: 5, the manager reviews the draft, which gives no deal yet; "
            "6, approves it as a person, not the AI; 7, the validator runs again; 8, the active rule applies at checkout, "
            "where the validator and the daily cap of 80 run on every cart. Approving twice returns 409.")
    svg("flow-2-manager-ai.svg", 720, 624, "M04 data flow: manager AI drafts a rule, a person approves it", desc, b)


def flow_deploy():
    b = [t(20, 32, "M07 On AWS: identity comes from the token, never the body", size=16, bold=True),
         panel(16, 46, 336, 562, "Member: member-c0001"), panel(368, 46, 336, 562, "Manager: manager-s01")]
    col, cx, tops = column(16, [
        ("cube", "id", False, "Cognito sign-in", ["group members", "custom:customer_id C0001"]),
        ("cube", "api", False, "API Gateway JWT", ["no token: 401"]),
        ("cube", "λ", True, "authorize() in Lambda", ["members routes only", "customer_id from token"]),
        ("cube", "AI", True, "/home: Bedrock ranks", ['source "model"']),
        ("cyl", "", False, "DynamoDB uses", ["/checkout/confirm", "conditional ADD, cap holds"]),
    ])
    b += col + links(cx, tops, [["ID token"], ["claims"], ["POST /home"], ["then pay"]])
    b += [t(32, 572, "/rules as a member: 403", size=13, bold=True, fill=DEEP),
          t(32, 589, '{"error": "managers only"}', size=11.5, fill=NIGHT, mono=True)]
    col, cx, tops = column(368, [
        ("cube", "id", False, "Cognito sign-in", ["group managers", "custom:store_id S01"]),
        ("cube", "api", False, "API Gateway JWT", ["10 rps, burst 20"]),
        ("cube", "λ", True, "authorize() in Lambda", ["store_id and approver", "overwritten from token"]),
        ("cube", "AI", True, "/manager/chat", ["Bedrock + tools: draft"]),
        ("cyl", "", False, "DynamoDB rules", ["approved by manager-s01", 'even when body says "ai"']),
    ])
    b += col + links(cx, tops, [["ID token"], ["claims"], ["store S01 only"], ["/rules/approve"]], first=5)
    b += [t(384, 572, "Another store's rule: 404", size=13, bold=True, fill=DEEP),
          t(384, 589, "e2e: 15 checks PASS, deploy about 80 s", size=11.5, fill=NIGHT)]
    desc = ("Member member-c0001: 1, signs in to Cognito, group members, custom:customer_id C0001; 2, API Gateway checks the "
            "JWT, no token gives 401; 3, authorize() in the Lambda allows member routes only and sets customer_id from the token; "
            "4, POST /home has Bedrock rank the picks, source model, then /checkout/confirm takes one daily use with a "
            "conditional ADD in the DynamoDB uses table. A member calling /rules gets 403 managers only. Manager manager-s01: "
            "5, signs in, group managers, custom:store_id S01; 6, API Gateway JWT check, throttled at 10 requests per second, "
            "burst 20; 7, authorize() overwrites store_id and approver from the token; 8, /manager/chat drafts with Bedrock and "
            "tools, and /rules/approve stores the rule approved by manager-s01 even when the body says ai. Another store's rule "
            "returns 404. The end-to-end script passed all 15 checks; deploy took about 80 s.")
    svg("flow-3-deploy.svg", 720, 624, "M07 data flow: member and manager calls on AWS, identity from the Cognito token", desc, b)


if __name__ == "__main__":
    overview()
    flow_picks()
    flow_manager()
    flow_deploy()
