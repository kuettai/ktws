#!/usr/bin/env python3
"""Draw img/arch-overview.svg and img/flow-1-branch-clone-restore.svg for AWS-009.

Style: Isometric Mono greens, same palette as the AWS-007 diagrams. Plain SVG, no fonts or
scripts. Every number comes from ../RESULTS.md or the scripts in ../scripts/.
Run: python3 img/src/draw_arch.py   (from the AWS-009 folder or anywhere)
"""
from pathlib import Path
from xml.sax.saxutils import escape

OUT = Path(__file__).resolve().parent.parent
INK, PAPER, MINT, LEAF, GREEN, DEEP, PINE = (
    "#0f3d30", "#fbf8f1", "#c9f3d6", "#8de8a6", "#5cc58a", "#2f9e6c", "#0b4a3a")
MONO = "ui-monospace, Menlo, Consolas, monospace"


def t(x, y, s, size=11.5, weight=None, fill=PINE, anchor=None, mono=False):
    a = f'<text x="{x}" y="{y}" font-size="{size}"'
    if weight:
        a += f' font-weight="{weight}"'
    if anchor:
        a += f' text-anchor="{anchor}"'
    a += f' fill="{fill}"'
    if mono:
        a += f' font-family="{MONO}"'
    return a + f">{escape(s)}</text>"


def cube(cx, cy, r=22, glyph="", dark=False):
    """Isometric block centred on (cx, cy); r is half its width."""
    h = r * 0.5
    top, left, right = (PAPER, LEAF, GREEN) if not dark else (GREEN, DEEP, PINE)
    gfill = INK if not dark else "#ffffff"
    y0 = cy - r * 0.9
    s = [f'<ellipse cx="{cx + 3}" cy="{cy + r * 1.05:.1f}" rx="{r + 4}" ry="{r * 0.33:.1f}" fill="{DEEP}" opacity="0.18"/>',
         f'<polygon points="{cx - r},{y0 + h} {cx},{y0 + 2 * h} {cx},{y0 + 2 * h + r * 0.95:.1f} {cx - r},{y0 + h + r * 0.95:.1f}" fill="{left}" stroke="{INK}" stroke-width="0.9" stroke-linejoin="round"/>',
         f'<polygon points="{cx},{y0 + 2 * h} {cx + r},{y0 + h} {cx + r},{y0 + h + r * 0.95:.1f} {cx},{y0 + 2 * h + r * 0.95:.1f}" fill="{right}" stroke="{INK}" stroke-width="0.9" stroke-linejoin="round"/>',
         f'<polygon points="{cx},{y0} {cx + r},{y0 + h} {cx},{y0 + 2 * h} {cx - r},{y0 + h}" fill="{top}" stroke="{INK}" stroke-width="0.9" stroke-linejoin="round"/>']
    if glyph:
        s.append(t(cx, y0 + h + 4, glyph, 10, "700", gfill, "middle", True))
    return "\n".join(s)


def drum(cx, cy, r=20):
    """Cylinder (storage) centred on (cx, cy)."""
    top, h = cy - 14, 26
    return "\n".join([
        f'<ellipse cx="{cx + 3}" cy="{top + h + 12}" rx="{r + 4}" ry="7" fill="{DEEP}" opacity="0.18"/>',
        f'<path d="M{cx - r} {top}V{top + h}A{r} {r / 2} 0 0 0 {cx} {top + h + r / 2}V{top + r / 2}A{r} {r / 2} 0 0 1 {cx - r} {top}z" fill="{LEAF}" stroke="{INK}" stroke-width="0.9"/>',
        f'<path d="M{cx} {top + r / 2}V{top + h + r / 2}A{r} {r / 2} 0 0 0 {cx + r} {top + h}V{top}A{r} {r / 2} 0 0 1 {cx} {top + r / 2}z" fill="{GREEN}" stroke="{INK}" stroke-width="0.9"/>',
        f'<path d="M{cx - r} {top + 9}A{r} {r / 2} 0 0 0 {cx + r} {top + 9}" fill="none" stroke="{DEEP}" stroke-width="0.6"/>',
        f'<ellipse cx="{cx}" cy="{top}" rx="{r}" ry="{r / 2}" fill="{PAPER}" stroke="{INK}" stroke-width="0.9"/>'])


def arrow(d, dashed=False, both=False):
    s = f'<path d="{d}" fill="none" stroke="{DEEP}" stroke-width="1.6"'
    if dashed:
        s += ' stroke-dasharray="4 3"'
    if both:
        s += ' marker-start="url(#ah)"'
    return s + ' marker-end="url(#ah)"/>'


def badge(x, y, n):
    return (f'<circle cx="{x}" cy="{y}" r="8.5" fill="{INK}"/>'
            + t(x, y + 4, str(n), 11, "700", "#ffffff", "middle"))


def panel(x, y, w, h, fill=PAPER):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="12" fill="{fill}" stroke="{MINT}" stroke-width="1.2"/>'


def label(cx, y, lines):
    """Centred label under an icon: first line bold, rest small."""
    out = [t(cx, y, lines[0], 11.5, "700", INK, "middle")]
    out += [t(cx, y + 13 * (i + 1), s, 10.5, None, PINE, "middle") for i, s in enumerate(lines[1:])]
    return "\n".join(out)


def svg(w, h, title, desc, body):
    return "\n".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
        f'font-family="Helvetica, Arial, sans-serif" font-size="13" role="img" aria-labelledby="t d">',
        f'  <title id="t">{escape(title)}</title>',
        f'  <desc id="d">{escape(desc)}</desc>',
        '  <defs><marker id="ah" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" '
        f'orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="{DEEP}"/></marker></defs>',
        f'  <rect width="{w}" height="{h}" rx="12" fill="#ffffff" stroke="{MINT}"/>',
        *body, "</svg>", ""])


def overview():
    b = [t(20, 32, "Test rig: what the scripts build in us-east-2", 16, "700", INK)]
    # your machine, outside the Region
    b += [cube(360, 78, 20, ">_"), label(360, 118, ["Your machine", "ssm-run.sh, 60-branch-acu.sh"])]
    # Region with its regional services
    b += [panel(16, 150, 688, 596), t(28, 170, "us-east-2 Region", 12.5, "700", DEEP)]
    svc = [(92, "Systems Manager", "Run Command", "ssm ×3"),
           (228, "RDS API", "branch, snapshot, clone", "rds"),
           (364, "Secrets Manager", "master password", "secretsmanager"),
           (500, "S3 bucket", "CLI zip, SSM output, results", "s3 gateway"),
           (636, "CloudWatch", "ACU per branch", "no endpoint")]
    for x, name, sub, ep in svc:
        b.append(drum(x, 210) if name == "S3 bucket" else cube(x, 212, 18,
                 {"Systems Manager": "⌘", "RDS API": "{}", "Secrets Manager": "**", "CloudWatch": "~"}[name]))
        b.append(label(x, 254, [name, sub]))
    b.append(arrow("M336 92C150 92 92 110 92 186"))
    b.append(t(150, 86, "send-command", 10.5, None, PINE, None, True))
    b.append(arrow("M384 92C570 92 636 110 636 186"))
    b.append(t(470, 86, "get-metric-statistics", 10.5, None, PINE, None, True))
    # VPC
    b += [panel(28, 284, 664, 450, "#ffffff"),
          t(40, 304, "VPC: 2 private subnets, no internet gateway, no NAT, one security group", 11.5, "700", INK)]
    for x, _, _, ep in svc:
        w = 10 + 6.3 * len(ep)
        b.append(f'<path d="M{x} 272V316" stroke="{DEEP}" stroke-width="1" stroke-dasharray="3 3"/>')
        b.append(f'<rect x="{x - w / 2:.0f}" y="316" width="{w:.0f}" height="20" rx="10" '
                 f'fill="{MINT if ep != "no endpoint" else "#ffffff"}" stroke="{GREEN}"/>')
        b.append(t(x, 330, ep, 10, None, INK, "middle", True))
    b.append(t(124, 356, "VPC endpoints: every AWS call from the client goes through them", 10.5, None, PINE))
    # load client
    b += [cube(110, 410, 22, ">_"), label(110, 450, ["EC2 load client", "c7g.xlarge, no inbound", "psql, pgbench, CLI 2.44"])]
    b.append(arrow("M110 386V342"))
    # parents
    b += [cube(322, 404, 20, "PG"), cube(338, 416, 20, "PG"),
          label(330, 450, ["2 parent clusters", "p10: r7g.large, 11.18 GB", "p100: r7g.xlarge, 106.08 GB",
                           "AWS owned key (sse-rds)", "pg_columnmask, dev_role"])]
    b.append(arrow("M146 412H284"))
    b.append(t(152, 404, "load, pgbench, mask", 10.5, None, PINE, None, True))
    b.append(t(152, 428, "port 5432", 10.5, None, PINE, None, True))
    # branches (the new feature: dark blocks)
    b += [cube(566, 400, 18, "", True), cube(582, 410, 18, "", True), cube(598, 420, 18, "BR", True),
          label(584, 458, ["Branches (11 made)", "serverless, max 4-16 ACU", "own endpoint, same VPC",
                           "masking, roles inherited"])]
    b.append(arrow("M372 412H538"))
    b.append(t(386, 404, "create-branch", 10.5, None, PINE, None, True))
    b.append(t(386, 428, "first query 89-92 s", 10.5, "700", DEEP, None, True))
    # clone
    b += [cube(584, 560, 20, "CL"), label(584, 600, ["Clone + writer", "copy-on-write, r7g.large"])]
    b.append(arrow("M372 432C440 470 500 540 552 556"))
    b.append(t(424, 520, "clone 416-457 s", 10.5, "700", DEEP, None, True))
    # snapshot -> restore
    b += [drum(410, 670, 18), label(410, 706, ["Snapshot"]),
          cube(584, 668, 20, "RS"), label(584, 708, ["Restored cluster", "+ r7g.large writer"])]
    b.append(arrow("M330 520C330 600 360 650 384 664"))
    b.append(t(262, 620, "snapshot", 10.5, None, PINE, None, True))
    b.append(t(262, 634, "242-272 s", 10.5, "700", DEEP, None, True))
    b.append(arrow("M434 668H554"))
    b.append(t(446, 660, "restore", 10.5, None, PINE, None, True))
    b.append(t(446, 684, "405-1,058 s", 10.5, "700", DEEP, None, True))
    # timers
    b += [f'<rect x="44" y="512" width="196" height="96" rx="10" fill="{PAPER}" stroke="{GREEN}" stroke-dasharray="4 3"/>',
          t(56, 532, "Timers on a branch", 11.5, "700", INK)]
    for i, s in enumerate(["TTL 1-2 h, then it is deleted", "idle 300 s: pause to 0 ACU",
                           "first query after pause 15.3 s", "client polls every 2 s"]):
        b.append(t(56, 550 + 15 * i, "• " + s, 10.5, None, PINE))
    desc = ("Your machine sends scripts to the EC2 load client with Systems Manager Run Command and reads "
            "branch ACU from CloudWatch. In us-east-2, a VPC with two private subnets, no internet gateway "
            "and no NAT reaches Systems Manager, the RDS API, Secrets Manager and an S3 bucket through VPC "
            "endpoints. The c7g.xlarge client loads two Aurora PostgreSQL 17.12 parents (p10 r7g.large 11.18 GB, "
            "p100 r7g.xlarge 106.08 GB, AWS owned key, pg_columnmask policy and dev_role), runs pgbench on them, "
            "and makes private copies three ways: create-branch gives a serverless branch with first query at "
            "89-92 s; a copy-on-write clone plus an r7g.large writer took 416-457 s; a snapshot (242-272 s) and "
            "a restore plus writer took 405-1,058 s. Branch timers: TTL 1-2 h, pause to 0 ACU after 300 s idle, "
            "first query after a pause 15.3 s, client polls every 2 s.")
    return svg(720, 760, "AWS-009 test rig: parents, branches, clone, snapshot restore, load client", desc, b)


def flow():
    W, H = 720, 600
    b = [t(20, 32, "Three ways to a private copy: 11.18 GB / 106.08 GB parent", 16, "700", INK)]
    lanes = [
        ("Branch", 16, [("PG", "Parent cluster", "pgbench keeps running", False),
                        ("BR", "Branch", "serverless, own endpoint", True),
                        (">_", "First query", "from the load client", False)],
         [("create-branch", "API 0.9-1.0 s"), ("poll every 2 s", "available 89 / 91 s")],
         "89 / 92 s", ["No writer to choose.", "Idle: 0 ACU after 300 s.", "TTL deletes it."]),
        ("Clone", 250, [("PG", "Parent cluster", "same as branch", False),
                        ("CL", "Clone cluster", "copy-on-write, no instance", False),
                        ("W", "Writer", "db.r7g.large", False),
                        (">_", "First query", "from the load client", False)],
         [("clone (point in time)", "cluster 184 / 154 s"), ("create-db-instance", "writer 455 / 415 s"),
          ("poll every 2 s", "")],
         "457 / 416 s", ["A full cluster.", "$0.276 an hour", "until you delete it."]),
        ("Snapshot restore", 484, [("PG", "Parent cluster", "same as branch", False),
                                   ("", "Snapshot", "create-db-cluster-snapshot", False),
                                   ("RS", "Restored cluster", "full copy, no instance", False),
                                   ("W", "Writer", "db.r7g.large", False)],
         [("snapshot", "272 / 242 s"), ("restore-from-snapshot", "cluster 154 / 786 s"),
          ("create-db-instance", "writer 404 / 1,057 s")],
         "405 / 1,058 s", ["+ snapshot: 677 / 1,301 s.", "$0.276 an hour", "until you delete it."]),
    ]
    for name, x, icons, steps, result, foot in lanes:
        b += [panel(x, 48, 220, H - 64), t(x + 14, 72, name, 14, "700", PINE)]
        cx = x + 40
        for i, (g, l1, l2, dark) in enumerate(icons):
            cy = 112 + 92 * i
            b.append(drum(cx, cy, 18) if l1 == "Snapshot" else cube(cx, cy, 20, g, dark))
            b.append(t(cx + 32, cy - 2, l1, 12.5, "700", INK))
            b.append(t(cx + 32, cy + 12, l2, 10, None, PINE))
            if i < len(steps):
                y1, y2 = cy + 26, cy + 92 - 24
                b.append(arrow(f"M{cx} {y1}V{y2}"))
                b.append(badge(cx + 18, (y1 + y2) / 2, i + 1))
                s1, s2 = steps[i]
                b.append(t(cx + 32, (y1 + y2) / 2 - 1, s1, 10, None, PINE, None, True))
                if s2:
                    b.append(t(cx + 32, (y1 + y2) / 2 + 12, s2, 10.5, "700", DEEP, None, True))
        ry = 112 + 92 * 3 + 40
        b.append(f'<rect x="{x + 14}" y="{ry}" width="192" height="46" rx="10" fill="{INK if name == "Branch" else MINT}"/>')
        tf = "#ffffff" if name == "Branch" else INK
        b.append(t(x + 110, ry + 17, "first query", 10.5, None, tf, "middle"))
        b.append(t(x + 110, ry + 36, result, 16, "700", tf, "middle"))
        for i, s in enumerate(foot):
            b.append(t(x + 16, ry + 72 + 15 * i, s, 11, None, PINE))
    desc = ("Times are seconds from the first API call, measured on the load client, for the 11.18 GB and "
            "106.08 GB parents. Branch: create-branch returns in 0.9-1.0 s, the client polls every 2 s, the "
            "branch is available at 89 / 91 s and answers its first query at 89 / 92 s; no writer to choose, "
            "0 ACU when idle, deleted by TTL. Clone: point-in-time copy-on-write clone, cluster available at "
            "184 / 154 s, then create-db-instance db.r7g.large, writer available at 455 / 415 s, first query "
            "457 / 416 s. Snapshot restore: snapshot 272 / 242 s, restore-db-cluster-from-snapshot, cluster "
            "available at 154 / 786 s, writer at 404 / 1,057 s, first query 405 / 1,058 s, or 677 / 1,301 s "
            "with the snapshot. Clone and restore bill db.r7g.large at $0.276 an hour until deleted.")
    return svg(W, H, "Branch vs clone vs snapshot restore: steps and seconds to first query", desc, b)


if __name__ == "__main__":
    for name, s in [("arch-overview.svg", overview()), ("flow-1-branch-clone-restore.svg", flow())]:
        (OUT / name).write_text(s, encoding="utf-8")
        print(name, len(s.encode()), "bytes")
