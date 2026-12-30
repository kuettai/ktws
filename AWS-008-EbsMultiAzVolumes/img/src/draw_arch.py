#!/usr/bin/env python3
"""Draw AWS-008 architecture and failover-round diagrams (Isometric Mono greens).

Writes ../arch-overview.svg and ../flow-1-failover-rounds.svg. No dependencies.
Run: python3 draw_arch.py
Numbers come from ../../RESULTS.md; the rig comes from ../../scripts/.
"""
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent
INK, PAPER, MINT, LEAF, MID, DEEP, DARK = (
    "#0f3d30", "#fbf8f1", "#c9f3d6", "#8de8a6", "#5cc58a", "#2f9e6c", "#0b4a3a")
MONO = "ui-monospace, Menlo, Consolas, monospace"


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def head(w, h, title, desc):
    return [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
        f'font-family="Helvetica, Arial, sans-serif" font-size="13" role="img" aria-labelledby="t d">',
        f'  <title id="t">{esc(title)}</title>',
        f'  <desc id="d">{esc(desc)}</desc>',
        f'  <defs><marker id="ah" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" '
        f'orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="{DEEP}"/></marker></defs>',
        f'  <rect width="{w}" height="{h}" rx="12" fill="#ffffff" stroke="{MINT}"/>',
    ]


def text(x, y, s, size=11.5, bold=False, fill=DARK, anchor="start", mono=False):
    a = f' text-anchor="{anchor}"' if anchor != "start" else ""
    b = ' font-weight="700"' if bold else ""
    f = f' font-family="{MONO}"' if mono else ""
    return f'<text x="{x}" y="{y}" font-size="{size}"{b}{a} fill="{fill}"{f}>{esc(s)}</text>'


def panel(x, y, w, h, fill=PAPER, dash=False):
    d = ' stroke-dasharray="5 4"' if dash else ""
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="12" fill="{fill}" stroke="{MINT}" stroke-width="1.2"{d}/>'


STYLES = {  # top, left, right, glyph colour, dash
    "light": (PAPER, LEAF, MID, INK, ""),
    "dark": (DEEP, DARK, INK, "#ffffff", ""),
    "idle": (PAPER, MINT, LEAF, INK, ' stroke-dasharray="3 2"'),
}


def cube(cx, ty, glyph, style="light", w=22, h=18):
    top, left, right, gc, dash = STYLES[style]
    p = lambda pts: " ".join(f"{a:g},{b:g}" for a, b in pts)
    s = f'stroke="{INK}" stroke-width="0.9" stroke-linejoin="round"{dash}'
    m = ty + w / 2
    return "\n".join([
        f'<ellipse cx="{cx + 4}" cy="{ty + w + h + 2}" rx="{w}" ry="{w * 0.32:.1f}" fill="{DEEP}" opacity="0.18"/>',
        f'<polygon points="{p([(cx - w, m), (cx, ty + w), (cx, ty + w + h), (cx - w, m + h)])}" fill="{left}" {s}/>',
        f'<polygon points="{p([(cx, ty + w), (cx + w, m), (cx + w, m + h), (cx, ty + w + h)])}" fill="{right}" {s}/>',
        f'<polygon points="{p([(cx, ty), (cx + w, m), (cx, ty + w), (cx - w, m)])}" fill="{top}" {s}/>',
        text(cx, m + 4, glyph, 9, True, gc, "middle", True),
    ])


def cyl(cx, ty, style="light", r=20, ry=10, h=22):
    top, left, right, _, dash = STYLES[style]
    s = f'stroke="{INK}" stroke-width="0.9"{dash}'
    x0, x1 = cx - r, cx + r
    return "\n".join([
        f'<ellipse cx="{cx + 4}" cy="{ty + h + ry + 2}" rx="{r}" ry="{r * 0.32:.1f}" fill="{DEEP}" opacity="0.18"/>',
        f'<path d="M{x0} {ty}V{ty + h}A{r} {ry} 0 0 0 {cx} {ty + h + ry}V{ty + ry}A{r} {ry} 0 0 1 {x0} {ty}z" fill="{left}" {s}/>',
        f'<path d="M{cx} {ty + ry}V{ty + h + ry}A{r} {ry} 0 0 0 {x1} {ty + h}V{ty}A{r} {ry} 0 0 1 {cx} {ty + ry}z" fill="{right}" {s}/>',
        f'<ellipse cx="{cx}" cy="{ty}" rx="{r}" ry="{ry}" fill="{top}" {s}/>',
    ])


def line(pts, arrow="end", dash=False, width=1.6, color=DEEP):
    d = "M" + "L".join(f"{a:g} {b:g}" for a, b in pts)
    m = ""
    if arrow in ("end", "both"):
        m += ' marker-end="url(#ah)"'
    if arrow in ("start", "both"):
        m += ' marker-start="url(#ah)"'
    ds = ' stroke-dasharray="4 3"' if dash else ""
    return f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{width}"{ds}{m}/>'


def badge(x, y, n):
    return (f'<circle cx="{x}" cy="{y}" r="8.5" fill="{INK}"/>'
            + text(x, y + 4, str(n), 11, True, "#ffffff", "middle"))


# ---------------------------------------------------------------- overview
def overview():
    W, H = 720, 700
    o = head(W, H, "Architecture: the EBS multi-AZ test rig",
             "Your laptop drives everything with the AWS CLI. EC2 API calls create and attach the volumes, "
             "call FailoverVolumes and force-stop instances. SSM Run Command reaches the two instances "
             "through SSM interface endpoints; there is no internet gateway and no inbound port. "
             "In us-east-1, one VPC has one private subnet in use1-az1 and one in use1-az2, each with an "
             "m7i.2xlarge instance. The az1 instance has three test volumes: a plain gp3 and a multi-AZ gp3 "
             "(both 100 GiB, 16,000 IOPS, 1,000 MB/s) for fio, and a multi-AZ gp3 failover volume "
             "(3,000 IOPS, 125 MB/s, ext4) where seqwriter.py appends records and logs acks to the root volume. "
             "Both multi-AZ volumes keep a synchronous standby copy in az2. The failover volume is also "
             "attached to the az2 instance, which waits to mount it and checks the records with seqcheck.py.")
    o.append(text(20, 32, "The test rig: one multi-AZ volume ID, a copy in each zone, driven from a laptop",
                  15, True, INK))

    # control plane row
    o.append(cube(70, 60, ">_"))
    o.append(text(102, 76, "Your laptop", 13, True, INK))
    o.append(text(102, 91, "AWS CLI v2, failover-test.sh", 11))
    o.append(text(102, 104, "infra-up.sh, ssm-run.sh", 11))
    o.append(cube(360, 60, "{}", "dark"))
    o.append(text(392, 76, "EC2 API", 13, True, INK))
    o.append(text(392, 91, "create/attach-volume", 11, mono=True))
    o.append(text(392, 104, "FailoverVolumes", 11, True, DEEP, mono=True))
    o.append(text(392, 117, "stop-instances --force", 11, mono=True))
    o.append(cube(610, 60, "»"))
    o.append(text(610, 122, "SSM Run Command", 12, True, INK, "middle"))
    o.append(text(610, 136, "scripts in, output back", 10.5, anchor="middle"))
    o.append(line([(270, 78), (330, 78)]))
    o.append(line([(270, 90), (296, 90), (296, 140), (584, 140), (584, 96)], dash=False))

    # VPC
    o.append(f'<rect x="16" y="160" width="688" height="470" rx="14" fill="#ffffff" stroke="{DEEP}" '
             f'stroke-width="1.2" stroke-dasharray="6 4"/>')
    o.append(text(28, 180, "us-east-1  ·  VPC 10.80.0.0/16  ·  no internet gateway, no public IP", 12, True, DEEP))
    zones = [(28, "use1-az1 (active)", "subnet 10.80.1.0/24"), (370, "use1-az2 (standby)", "subnet 10.80.2.0/24")]
    for x, name, sub in zones:
        o.append(panel(x, 190, 322, 400))
        o.append(text(x + 14, 210, name, 13.5, True, INK))
        o.append(text(x + 14, 225, sub, 11, mono=True))

    # endpoints row (in both subnets)
    for zx in (28, 370):
        o.append(cube(zx + 282, 200, "»", w=14, h=11))
    o.append(text(296, 251, "SSM endpoints", 10.5, True, INK, "end"))
    o.append(text(638, 251, "SSM endpoints", 10.5, True, INK, "end"))
    o.append(line([(610, 150), (652, 196)]))
    o.append(line([(596, 150), (330, 196)]))

    # instances
    o.append(cube(80, 262, "EC2"))
    o.append(text(112, 280, "aws008-active", 13, True, INK))
    o.append(text(112, 295, "m7i.2xlarge, AL2023", 11))
    o.append(text(112, 309, "perf-bench.sh (fio)", 11, mono=True))
    o.append(text(112, 322, "seqwriter.py, fsync each", 11, mono=True))
    o.append(cube(422, 262, "EC2", "idle"))
    o.append(text(454, 280, "aws008-standby", 13, True, INK))
    o.append(text(454, 295, "m7i.2xlarge, AL2023", 11))
    o.append(text(454, 309, "fo-node.sh takeover", 11, mono=True))
    o.append(text(454, 322, "mount every 0.2 s, seqcheck.py", 11, mono=True))
    o.append(cube(300, 274, "/", w=12, h=10))
    o.append(text(300, 318, "root vol", 10.5, True, INK, "middle"))
    o.append(text(300, 331, "acks.log", 10.5, anchor="middle", mono=True))

    # volume rows
    rows = [
        (378, "plain gp3 (speed)", "16,000 IOPS, 1,000 MB/s", None),
        (452, "multi-AZ gp3 (speed)", "same settings, raw device", "standby copy"),
        (526, "multi-AZ gp3 (failover)", "3,000 IOPS, 125 MB/s, ext4", "standby copy"),
    ]
    for y, name, sub, standby in rows:
        maz = standby is not None
        o.append(cyl(170, y, "dark" if maz else "light"))
        o.append(text(200, y + 8, name, 12, True, INK))
        o.append(text(200, y + 22, sub, 10.5))
        if maz:
            o.append(cyl(512, y, "idle"))
            o.append(text(542, y + 8, standby, 12, True, INK))
            o.append(text(542, y + 22, "same volume ID", 10.5))
            o.append(line([(190, y + 36), (350, y + 36), (492, y + 36)], arrow="both", width=1.4))
            o.append(text(420, y + 50, "sync copy", 10.5, True, DEEP, "middle", True))
        else:
            o.append(text(542, y + 16, "no copy in az2", 11, fill=DEEP))
    # attachments
    o.append(line([(80, 304), (80, 562), (148, 562)], arrow="end", width=1.1))
    for y in (400, 474):
        o.append(line([(80, y), (148, y)], arrow="end", width=1.1))
    o.append(line([(422, 304), (422, 548), (490, 548)], arrow="end", width=1.1, dash=True))
    o.append(text(454, 342, "dashed: standby attachment,", 10.5, fill=DEEP))
    o.append(text(454, 355, "reads fail until failover", 10.5, fill=DEEP))

    # FailoverVolumes path from EC2 API to the zone border
    o.append(line([(360, 108), (360, 556)], dash=True, width=1.4))
    o.append(text(28, 613, "Dashed line down the middle: FailoverVolumes swaps the active and standby copy.", 11, fill=DEEP))

    o.append(text(20, 652, "Measured: 4 KiB write p50 1.06 ms (gp3) vs 1.42 ms (multi-AZ); reads the same.",
                  12, True, DEEP))
    o.append(text(20, 670, "Failover rounds: 0 of 41,121 acknowledged records lost, first new write 3.75-8.44 s after the call.",
                  12, True, DEEP))
    o.append(text(20, 688, "Dark: multi-AZ active copy. Dashed: standby side. An S3 gateway endpoint lets dnf install fio.",
                  11, fill=DARK))
    o.append("</svg>")
    (OUT / "arch-overview.svg").write_text("\n".join(o) + "\n")


# ---------------------------------------------------------------- failover rounds
ROUNDS = [
    ("1  Live", "az1 → az2, writer running", "live", [
        ("writer keeps running", "on az1, ~138 rec/s"),
        ("FailoverVolumes", "--volume-id, 2.61 s"),
        ("az1 write fails", "EIO at 2.48 s"),
        ("az2 mounts at 8.36 s", "journal retry once"),
        ("first new write", "8.44 s"),
    ], "last ack 4,710 · on disk 4,710"),
    ("2  Zone loss drill", "az2 → az1, instance killed", "crash", [
        ("writer running", "on az2"),
        ("stop-instances --force", "34.4 s to stopped"),
        ("FailoverVolumes", "--volume-id, 2.76 s"),
        ("az1 mounts", "at 4.24 s"),
        ("first new write", "4.34 s"),
    ], "last ack 19,348 · on disk 19,349"),
    ("3  Planned", "az1 → az2, clean stop", "planned", [
        ("stop writer", "umount on az1"),
        ("FailoverVolumes", "--instance-id, 2.07 s"),
        ("az2 mounts", "at 3.64 s"),
        ("first new write", "3.75 s"),
    ], "last ack 32,590 · on disk 32,590"),
]


def rounds():
    W, H = 720, 560
    o = head(W, H, "The three failover rounds and how their setups differ",
             "Three rounds in a row on one multi-AZ gp3 volume; the receiving side is armed first and tries "
             "to mount every 0.2 s. 1 Live, az1 to az2: the writer keeps running on az1, FailoverVolumes by "
             "volume ID returns in 2.61 s, the az1 write fails with EIO at 2.48 s, az2 mounts at 8.36 s after one "
             "journal retry and writes at 8.44 s. 2 Zone loss drill, az2 to az1: the az2 instance is force-stopped "
             "(34.4 s to stopped), then FailoverVolumes by volume ID returns in 2.76 s, az1 mounts at 4.24 s and "
             "writes at 4.34 s. 3 Planned, az1 to az2: the writer stops and az1 unmounts, FailoverVolumes by "
             "instance ID returns in 2.07 s, az2 mounts at 3.64 s and writes at 3.75 s. No round lost an "
             "acknowledged record.")
    o.append(text(20, 32, "Three failover rounds, one volume: what changes between them", 16, True, INK))
    pw = 222
    for i, (title, sub, mode, steps, tally) in enumerate(ROUNDS):
        px = 16 + i * (pw + 11)
        o.append(panel(px, 46, pw, 456))
        o.append(text(px + 14, 70, title, 14, True, INK))
        o.append(text(px + 14, 86, sub, 11))
        # mini scene: source on left, target on right
        src, dst = px + 52, px + 170
        src_style = {"live": "light", "crash": "idle", "planned": "idle"}[mode]
        o.append(cube(src, 102, "EC2", src_style))
        o.append(cube(dst, 102, "EC2"))
        o.append(text(src, 160, "az2" if mode == "crash" else "az1", 11, True, INK, "middle"))
        o.append(text(dst, 160, "az1" if mode == "crash" else "az2", 11, True, INK, "middle"))
        o.append(text(src, 174, {"live": "still writing", "crash": "force-stopped",
                                 "planned": "unmounted"}[mode], 10.5, fill=DEEP, anchor="middle"))
        o.append(text(dst, 174, "armed, mounts", 10.5, fill=DEEP, anchor="middle"))
        if mode == "crash":
            o.append(line([(src - 13, 108), (src + 13, 134)], arrow="none", width=2.2, color=INK))
            o.append(line([(src + 13, 108), (src - 13, 134)], arrow="none", width=2.2, color=INK))
        o.append(cyl((src + dst) // 2, 118, "dark", r=16, ry=8, h=16))
        o.append(line([(src + 26, 150), (dst - 26, 150)], width=1.4))
        o.append(text((src + dst) // 2, 98, "by instance" if mode == "planned" else "by volume",
                      10, True, DEEP, "middle", True))
        # steps
        y = 204
        for n, (a, b) in enumerate(steps, 1):
            o.append(badge(px + 24, y, n))
            hl = a.startswith("FailoverVolumes") or a.startswith("first new")
            o.append(text(px + 40, y - 1, a, 11, True, DEEP if hl else INK, mono=True))
            o.append(text(px + 40, y + 12, b, 11, mono=True))
            if n < len(steps):
                o.append(line([(px + 24, y + 11), (px + 24, y + 42)], width=1.2))
            y += 52
        o.append(text(px + 14, 470, "acked lost: 0", 13, True, DEEP))
        o.append(text(px + 14, 487, tally, 10.5))
    o.append(text(20, 526, "Times are seconds after the FailoverVolumes call, except the 34.4 s stop. "
                  "Same file after all three:", 11.5))
    o.append(text(20, 543, "41,121 records, 0 gaps, 0 duplicates, 0 bad CRCs.", 11.5, True, DEEP))
    o.append("</svg>")
    (OUT / "flow-1-failover-rounds.svg").write_text("\n".join(o) + "\n")


if __name__ == "__main__":
    overview()
    rounds()
