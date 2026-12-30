"""Draw the AWS-002 architecture and data-flow SVGs (Isometric Mono greens).

Run from the workshop folder:  python3 img/src/draw_arch.py
Writes img/arch-overview.svg and img/flow-*.svg. Plain SVG, no fonts or scripts.
Every service and number comes from infra/lib/hcd-stack.ts, solutions/tiering/ and the guides.
"""
from html import escape
from pathlib import Path

OUT = Path(__file__).resolve().parents[1]
INK, PAPER, MINT, LEAF, GRASS, DEEP, PINE = "#0f3d30", "#fbf8f1", "#c9f3d6", "#8de8a6", "#5cc58a", "#2f9e6c", "#0b4a3a"
MONO = "ui-monospace, Menlo, Consolas, monospace"


class Svg:
    def __init__(self, w, h, title, desc):
        self.w, self.h, self.parts = w, h, []
        self.head = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
            f'font-family="Helvetica, Arial, sans-serif" font-size="13" role="img" aria-labelledby="t d">\n'
            f'  <title id="t">{escape(title)}</title>\n  <desc id="d">{escape(desc)}</desc>\n'
            f'  <defs><marker id="ah" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" '
            f'orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="{DEEP}"/></marker></defs>\n'
            f'  <rect width="{w}" height="{h}" rx="12" fill="#ffffff" stroke="{MINT}"/>')

    def add(self, s):
        self.parts.append(s)

    def text(self, x, y, s, size=11.5, fill=PINE, bold=False, mono=False, anchor=None):
        a = f' font-weight="700"' if bold else ""
        a += f' text-anchor="{anchor}"' if anchor else ""
        a += f' font-family="{MONO}"' if mono else ""
        self.add(f'<text x="{x}" y="{y}" font-size="{size}"{a} fill="{fill}">{escape(s)}</text>')

    def panel(self, x, y, w, h, label=None, dashed=False, fill=PAPER, color=PINE):
        d = ' stroke-dasharray="6 4"' if dashed else ""
        self.add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="14" fill="{fill}" stroke="{MINT if not dashed else DEEP}" stroke-width="1.2"{d}/>')
        if label:
            self.text(x + 16, y + 24, label, size=13, fill=color, bold=True)

    def cube(self, x, y, glyph, title, sub=(), dark=False, below=False):
        """Isometric block. (x, y) is the top corner of the top face."""
        lf, rf, tf, gf = (PINE, INK, DEEP, "#ffffff") if dark else (LEAF, GRASS, PAPER, INK)
        self.add(f'<ellipse cx="{x + 4}" cy="{y + 54}" rx="28" ry="9" fill="{DEEP}" opacity="0.18"/>')
        for pts, f in ((f"{x-28},{y+14} {x},{y+28} {x},{y+52} {x-28},{y+38}", lf),
                       (f"{x},{y+28} {x+28},{y+14} {x+28},{y+38} {x},{y+52}", rf),
                       (f"{x},{y} {x+28},{y+14} {x},{y+28} {x-28},{y+14}", tf)):
            self.add(f'<polygon points="{pts}" fill="{f}" stroke="{INK}" stroke-width="0.9" stroke-linejoin="round"/>')
        for k in range(3):
            self.add(f'<path d="M{x+3} {y+32.8+6*k}L{x+25} {y+21.8+6*k}" stroke="{LEAF if dark else DEEP}" stroke-width="0.5" opacity="0.7"/>')
        self.text(x, y + 18, glyph, size=11, fill=gf, bold=True, mono=True, anchor="middle")
        if below:
            self._label(x, y + 80, title, sub, "middle")
        else:
            self._label(x + 44, y + 30, title, sub)

    def cyl(self, x, y, title, sub=(), dark=False, below=False):
        """Storage cylinder. (x, y) is the centre of the top ellipse."""
        lf, rf, tf = (PINE, INK, DEEP) if dark else (LEAF, GRASS, PAPER)
        self.add(f'<ellipse cx="{x + 4}" cy="{y + 44}" rx="24" ry="7.7" fill="{DEEP}" opacity="0.18"/>')
        self.add(f'<path d="M{x-24} {y}V{y+30}A24 12 0 0 0 {x} {y+42}V{y+12}A24 12 0 0 1 {x-24} {y}z" fill="{lf}" stroke="{INK}" stroke-width="0.9"/>')
        self.add(f'<path d="M{x} {y+12}V{y+42}A24 12 0 0 0 {x+24} {y+30}V{y}A24 12 0 0 1 {x} {y+12}z" fill="{rf}" stroke="{INK}" stroke-width="0.9"/>')
        for k in (9.9, 19.8):
            self.add(f'<path d="M{x-24} {y+k}A24 12 0 0 0 {x+24} {y+k}" fill="none" stroke="{LEAF if dark else DEEP}" stroke-width="0.6"/>')
        self.add(f'<ellipse cx="{x}" cy="{y}" rx="24" ry="12" fill="{tf}" stroke="{INK}" stroke-width="0.9"/>')
        if below:
            self._label(x, y + 66, title, sub, "middle")
        else:
            self._label(x + 40, y + 18, title, sub)

    def _label(self, x, y, title, sub, anchor=None):
        self.text(x, y, title, size=13, fill=INK, bold=True, anchor=anchor)
        for i, s in enumerate(sub):
            self.text(x, y + 15 * (i + 1), s, size=11.5, anchor=anchor)

    def arrow(self, pts, dashed=False, both=False, head=True):
        d = "M" + "L".join(f"{a} {b}" for a, b in pts)
        st = ' stroke-dasharray="5 4"' if dashed else ""
        m = ' marker-end="url(#ah)"' if head else ""
        m += ' marker-start="url(#ah)"' if both else ""
        self.add(f'<path d="{d}" fill="none" stroke="{DEEP}" stroke-width="1.6"{st}{m}/>')

    def step(self, x, y, n, lines=(), strong=None, dx=14):
        """Numbered disc at (x, y), with mono labels to its right; `strong` is a bold green last line."""
        self.add(f'<circle cx="{x}" cy="{y}" r="8.5" fill="{INK}"/>')
        self.text(x, y + 4, str(n), size=11, fill="#ffffff", bold=True, anchor="middle")
        rows = list(lines) + ([strong] if strong else [])
        y0 = y + 4 - 6 * (len(rows) - 1)
        for i, s in enumerate(rows):
            last = strong is not None and i == len(rows) - 1
            self.text(x + dx, y0 + 12 * i, s, size=11, fill=DEEP if last else PINE, bold=last, mono=True)

    def tag(self, x, y, s, w=None):
        """Small pill, e.g. a VPC endpoint on the VPC edge."""
        w = w or 7 * len(s) + 16
        self.add(f'<rect x="{x}" y="{y}" width="{w}" height="20" rx="10" fill="{MINT}" stroke="{DEEP}" stroke-width="0.9"/>')
        self.text(x + w / 2, y + 14, s, size=10.5, fill=INK, bold=True, mono=True, anchor="middle")

    def save(self, name):
        body = self.head + "\n" + "\n".join(self.parts) + "\n</svg>\n"
        (OUT / name).write_text(body, encoding="utf-8")
        print(f"{name}: {len(body.encode()) / 1024:.1f} KB")


def overview():
    s = Svg(1040, 640, "AWS-002 architecture: hot tier in Aurora PostgreSQL, cold tier in S3 Tables",
            "What HcdStack builds in one region. Outside the VPC: EventBridge Scheduler (two schedules, "
            "created disabled) starts the Step Functions puller every 15 minutes and the Glue tier move nightly "
            "at 02:00. Step Functions calls the mock provider Lambda to submit, poll and fetch a job; the provider "
            "writes gzip CSV result pages to the S3 data bucket. Inside a VPC with private subnets only (no NAT, "
            "no internet gateway): the puller Lambda reads the pages and loads them into the Aurora PostgreSQL "
            "Serverless v2 writer with COPY and MERGE (hot.* tables, one partition per day, last 7 days). The Glue "
            "Spark job reads day partitions older than T-7 from the writer, merges them into the S3 Tables lake "
            "(namespace history, Iceberg) and drops them after a row-by-row check. The reader Lambda runs read-only "
            "SQL on the Aurora reader, whose rpt.* views join the hot days with the lake through Iceberg lake "
            "queries over the s3tables interface endpoint. About 3,000 rows a day in 2 tables; idle cost about "
            "$0.20 an hour.")
    s.text(20, 30, "Hot and cold data: what the CDK stack (HcdStack) builds", size=16, fill=INK, bold=True)
    s.panel(262, 44, 518, 560, dashed=True, fill="#f6fbf7")
    s.text(278, 592, "VPC: private subnets only, no NAT, no internet gateway", size=13, fill=PINE, bold=True)
    # outside the VPC, left: a vertical chain
    s.cube(70, 70, "@", "EventBridge", ("Scheduler", "2 schedules, off"))
    s.cube(70, 226, "{}", "Step Functions", ("puller, Map per", "table, 2 at a time"))
    s.cube(70, 382, "λ", "Provider λ", ("mock ERP API", "not in the VPC"))
    s.cyl(70, 540, "S3 bucket", ("result pages",))
    s.arrow([(70, 126), (70, 220)])
    s.text(82, 176, "every 15 min", size=11, mono=True)
    s.arrow([(70, 282), (70, 376)])
    s.step(86, 330, 1, ("submit,", "poll, fetch"), dx=12)
    s.arrow([(70, 438), (70, 522)])
    s.step(86, 480, 2, ("gzip CSV", "pages"), dx=12)
    # inside the VPC
    s.cube(560, 84, "*", "Glue Spark job", ("tier move, 2 x G.1X", "one run at a time"))
    s.cube(380, 226, "λ", "Puller λ", ("IAM DB auth",), below=True)
    s.cyl(560, 262, "Aurora writer", ("hot.* 7 days,", "1 partition per day"))
    s.cyl(560, 432, "Aurora reader", ("rpt.* views =", "hot UNION ALL lake"))
    s.cube(380, 420, "λ", "Reader λ", ("read only SQL",), below=True)
    s.add(f'<path d="M560 308V416" stroke="{DEEP}" stroke-width="1.2" stroke-dasharray="3 3"/>')
    s.text(572, 366, "same storage (Serverless v2)", size=10.5, mono=True)
    # outside, right: the cold tier
    s.cyl(890, 300, "S3 Tables", ("hcd-lake / history", "Iceberg, cold days"), dark=True)
    # arrows
    s.arrow([(232, 98), (524, 98)])
    s.text(246, 90, "nightly 02:00", size=11, mono=True)
    s.arrow([(236, 252), (344, 252)])
    s.step(252, 236, 3, ("begin, load",), dx=12)
    s.arrow([(200, 555), (300, 555), (300, 268), (346, 268)])
    s.text(200, 576, "read pages (S3 gateway)", size=11, mono=True)
    s.arrow([(412, 268), (532, 274)])
    s.step(432, 252, 4, (), strong="COPY+MERGE", dx=12)
    s.arrow([(560, 140), (560, 244)])
    s.step(576, 190, 5, ("read old days,", "drop after verify"), dx=12)
    s.arrow([(560, 82), (560, 62), (890, 62), (890, 284)])
    s.step(890, 180, 6, (), strong="Iceberg MERGE", dx=-100)
    s.arrow([(412, 448), (532, 448)])
    s.text(424, 440, "rpt_reader", size=11, mono=True)
    s.arrow([(560, 478), (560, 520), (700, 520)], head=False)
    s.tag(700, 510, "s3tables endpoint", w=140)
    s.arrow([(840, 520), (890, 520), (890, 348)])
    s.step(620, 520, 7)
    s.text(620, 542, "lake queries", size=11, fill=DEEP, bold=True, mono=True, anchor="middle")
    s.text(20, 626, "2 tables, about 3,000 rows a day  ·  Aurora keeps today-6 .. today  ·  "
           "idle about $0.20 an hour  ·  both schedules created disabled", size=11.5)
    s.save("arch-overview.svg")


def flow_provider():
    s = Svg(720, 470, "M01 data flow: the puller asks the mock provider for changes",
            "Step Functions runs one branch per table. 1: the puller Lambda takes the table's run lock and reads "
            "the watermark; from_version is watermark minus a margin. 2: Step Functions calls the provider Lambda "
            "to submit a job. 3: it waits and polls the job status until FINISHED. 4: fetch; the provider writes "
            "gzip CSV pages to the S3 data bucket and returns their keys. 5: Step Functions calls the puller to load "
            "the job. 6: the puller reads the pages through the S3 gateway endpoint. 7: it loads them into Aurora in "
            "one transaction. A job returns the latest version of each key with version >= from_version, deletes "
            "included as deleted = true.")
    s.text(20, 32, "M01. Submit, poll, fetch: how a pull gets its rows", size=16, fill=INK, bold=True)
    s.cube(360, 56, "{}", "Step Functions", ("one branch per table",))
    s.panel(16, 150, 300, 270, "Outside the VPC")
    s.panel(404, 150, 300, 270, dashed=True, fill="#f6fbf7")
    s.text(436, 412, "VPC, private subnets", size=13, fill=PINE, bold=True)
    s.cube(80, 196, "λ", "Provider λ", ("mock ERP data API",))
    s.cyl(80, 320, "S3 bucket", ("mock/results/", "expire after 3 days"))
    s.cube(470, 196, "λ", "Puller λ", ("IAM DB auth", "as etl_puller"))
    s.cyl(470, 320, "Aurora writer", ("etl.watermark", "+ run lock"))
    s.arrow([(340, 100), (120, 200)])
    s.step(196, 140, 2, ("submit(table,", "from_version)"), dx=-104)
    s.step(250, 172, 3, ("wait + poll", "until FINISHED"), dx=12)
    s.arrow([(382, 100), (452, 200)])
    s.step(440, 126, 1, ("begin: lock,", "watermark - margin"), dx=12)
    s.step(458, 160, 5, ("then: load(job)",), dx=12)
    s.arrow([(80, 254), (80, 304)])
    s.step(96, 280, 4, ("fetch: gzip CSV pages",), dx=12)
    s.arrow([(80, 364), (80, 400), (420, 400), (420, 236), (438, 236)])
    s.step(240, 386, 6, ("read pages (S3 gateway)",), dx=12)
    s.arrow([(470, 254), (470, 304)])
    s.step(486, 280, 7, (), strong="load: 1 transaction", dx=12)
    s.text(20, 446, "A job returns the latest version of each key with version >= from_version. "
           "A delete is a new version with deleted = true.", size=11.5)
    s.save("flow-1-provider.svg")


def flow_hot():
    s = Svg(720, 490, "M02 data flow: one load into the Aurora hot tier",
            "Inside one Aurora transaction, as etl_puller: check the run lock is still ours; COPY the gzip CSV "
            "pages into a staging table; keep the latest version of each key; split rows by the boundary hot_from. "
            "Rows on or after hot_from go to hot.<table>, one partition per day, made ahead by etl.ensure_partitions; "
            "rows older than hot_from go to etl.<table>_late for the nightly job. Both use MERGE where a key changes "
            "only when the new version is higher, and deletes stay as soft deletes. Then move the watermark, free "
            "the lock and write etl.run_log. A replay inserts 0 and updates 0.")
    s.text(20, 32, "M02. One load, one transaction, inside Aurora", size=16, fill=INK, bold=True)
    s.cube(72, 56, "λ", "Puller λ", ("result pages from S3",))
    s.panel(16, 150, 688, 300)
    s.text(110, 174, "Aurora writer: one transaction (all or nothing)", size=13, fill=PINE, bold=True)
    s.cyl(90, 212, "stg", ("COPY gzip CSV",), below=True)
    s.cyl(290, 212, "src", ("latest version", "per key"), below=True)
    s.cyl(520, 212, "hot.<table>", ("1 partition per day,", "date >= hot_from"))
    s.cyl(520, 340, "etl.<table>_late", ("date < hot_from,", "for the nightly job"), dark=True)
    s.cyl(90, 345, "etl.watermark", ("last_version, lock,", "hot_from"), below=True)
    s.arrow([(72, 112), (72, 194)])
    s.step(88, 134, 1, ("lock still ours? then COPY",), dx=12)
    s.arrow([(116, 227), (262, 227)])
    s.step(150, 208, 2, ("latest per key",), dx=12)
    s.arrow([(316, 227), (492, 227)])
    s.step(360, 210, 3, (), strong="MERGE", dx=12)
    s.arrow([(314, 245), (494, 350)])
    s.step(410, 272, 4, (), strong="MERGE", dx=12)
    s.arrow([(266, 246), (116, 352)])
    s.step(205, 330, 5, ("move watermark,", "free lock, run_log"), dx=12)
    s.text(20, 474, "A key changes only when the new version is higher. Deletes are soft. "
           "A replay: inserted 0, updated 0.", size=11.5)
    s.save("flow-2-hot-tier.svg")


def flow_move():
    s = Svg(780, 520, "M03 data flow: the Glue job moves old days to S3 Tables",
            "EventBridge Scheduler (nightly 02:00, created disabled) or hcd.aws tier-move starts the Glue Spark job "
            "hcd-tier-move, 2 x G.1X workers, one run at a time, in the private subnet through a Glue NETWORK "
            "connection. Per table under the run lock: 1, read a day partition older than T-7 from the Aurora writer "
            "over JDBC with IAM auth as tier_mover. 2, Iceberg MERGE into the S3 Tables table through the s3tables "
            "Iceberg REST endpoint; a higher version wins. 3, verify every row is in the lake with an equal or higher "
            "version. 4, only then in one Aurora transaction: detach and drop the partition, move hot_from to the "
            "next day, recreate rpt.<table>, write etl.run_log. Then the late rows. Tested run: about 2-3 minutes; "
            "a re-run moves nothing.")
    s.text(20, 32, "M03. Merge, verify, then drop: the nightly tier move", size=16, fill=INK, bold=True)
    s.cube(360, 50, "@", "Scheduler 02:00", ("or hcd.aws tier-move",))
    s.panel(16, 140, 484, 320, dashed=True, fill="#f6fbf7")
    s.text(32, 450, "VPC, private subnet (Glue NETWORK connection)", size=13, fill=PINE, bold=True)
    s.cyl(110, 200, "Aurora writer", ("hot.<t>_pYYYYMMDD", "older than T-7"), below=True)
    s.cube(360, 320, "*", "Glue Spark job", ("hcd-tier-move", "2 x G.1X, one run"), below=True)
    s.cyl(620, 200, "S3 Tables", ("history.<table>", "Iceberg, by day"), dark=True)
    s.arrow([(360, 106), (360, 314)])
    s.text(372, 160, "start run", size=11, mono=True)
    s.arrow([(136, 212), (328, 330)])
    s.step(230, 250, 1, ("read 1 day, JDBC",), dx=12)
    s.arrow([(330, 348), (152, 244)])
    s.step(100, 340, 4, ("only then: drop day,", "hot_from + 1, new view"), dx=12)
    s.arrow([(390, 346), (430, 346)], head=False)
    s.tag(430, 336, "s3tables endpoint", w=150)
    s.arrow([(580, 346), (620, 346), (620, 250)])
    s.step(440, 380, 2, (), strong="Iceberg MERGE", dx=12)
    s.arrow([(596, 230), (394, 328)], dashed=True)
    s.step(500, 254, 3, ("verify every row",), dx=-124)
    s.text(20, 486, "Tested on AWS: about 2-3 minutes per run, mostly Spark start-up; a re-run moves nothing.",
           size=11.5)
    s.text(20, 504, "If the job dies after the MERGE, the day is in both places and the view still reads Aurora.",
           size=11.5)
    s.save("flow-3-tier-move.svg")


def flow_reader():
    s = Svg(880, 480, "M04 data flow: one reader view over both tiers",
            "hcd.aws reader invokes the reader Lambda, which runs read-only SQL on the Aurora reader endpoint as "
            "rpt_reader with IAM database auth. The view rpt.<table> is hot.<table> where the business date is on "
            "or after a literal boundary date, UNION ALL lake.<table> where it is before, with deleted rows hidden. "
            "lake.<table> is a foreign table on aurora_analytics_server: the reader reads the S3 Tables Iceberg table "
            "itself through the s3tables interface endpoint, with the AuroraAnalytics IAM role. The writer and the "
            "reader share storage. EXPLAIN for an old day shows only the lake.")
    s.text(20, 32, "M04. One view: users query one name", size=16, fill=INK, bold=True)
    s.cube(72, 56, ">_", "hcd.aws reader", ("your SQL from the laptop",))
    s.panel(16, 140, 604, 300, dashed=True, fill="#f6fbf7")
    s.text(32, 430, "VPC, private subnets: all on the Aurora reader instance", size=13, fill=PINE, bold=True)
    s.cube(72, 200, "λ", "Reader λ", ("read only,", "as rpt_reader"), below=True)
    s.cyl(250, 250, "rpt.<table>", ("one view,", "no boundary seen"), below=True)
    s.cyl(440, 190, "hot.<table>", ("date >= hot_from",))
    s.cyl(440, 320, "lake.<t>", ("foreign table",), dark=True)
    s.cyl(720, 300, "S3 Tables", ("history.<table>", "Iceberg"), dark=True)
    s.arrow([(72, 112), (72, 194)])
    s.text(84, 160, "invoke", size=11, mono=True)
    s.arrow([(102, 240), (222, 262)])
    s.step(150, 226, 1, ("SQL",), dx=12)
    s.arrow([(274, 248), (414, 206)])
    s.step(300, 214, 2, ("hot days",), dx=12)
    s.arrow([(274, 272), (414, 330)])
    s.step(330, 262, 3, ("UNION ALL",), dx=12)
    s.arrow([(440, 368), (440, 392), (560, 392)], head=False)
    s.tag(560, 382, "s3tables endpoint", w=140)
    s.arrow([(700, 392), (720, 392), (720, 348)])
    s.step(480, 392, 4)
    s.text(480, 414, "lake query", size=11, fill=DEEP, bold=True, mono=True, anchor="middle")
    s.text(20, 466, "The boundary is a literal date, so the planner skips one side: "
           "EXPLAIN for an old day shows only the lake.", size=11.5)
    s.save("flow-4-reader-view.svg")


if __name__ == "__main__":
    overview()
    flow_provider()
    flow_hot()
    flow_move()
    flow_reader()
