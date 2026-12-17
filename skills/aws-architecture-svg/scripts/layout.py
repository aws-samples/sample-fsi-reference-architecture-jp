"""Geometric lint for diagrams drawn with diagram.py.

diagram.py tags what it draws with ``data-role`` and ``data-box`` ("x y w h") or
``data-pts`` (arrows). This module reads those tags back (following translate()
moves) and reports layout faults that a structural check cannot see:

- out-of-view   something lies outside the viewBox
- frame-cross   two group frames overlap without one containing the other
- straddle      an icon, label or box sits across a group frame line
- overlap       two icons / labels / boxes overlap
- off-center    a lone resource is visibly off-centre inside a subnet
- opaque-span   a cross-AZ/service span uses an opaque fill and hides child scope
- span-label-overlap a span box covers a child group heading
- diagonal      an arrow segment is neither horizontal nor vertical
                (draw it with route()/connect(); pass diagonal=True only when needed)
- zero-segment  an arrow repeats a point and contains a zero-length segment
- arrow-overlap independent arrows share a collinear run and look like one branch
- arrow-cross   an arrow passes over an icon, a label or a box
- label-clearance a line runs along a resource label (within 3px for more than 10px)
- frame-clearance a step number (6px) or resource label (3px) touches a frame line
- view-margin   a legend or note touches the view edge
- unknown/outside-parent declared ``member_of`` containment is invalid
- duplicate-key stable element keys are not unique
- misaligned / uneven-gap declared rows or columns violate alignment/gap-CV constraints
- off-centre / asymmetric-position declared centring or mirror symmetry is violated
- focus-cut     a focus() outline crosses a frame line or cuts through an icon, label or box
- label-crowding names of two resources on one row are less than 10 px apart
- span-uneven   a span (ALB across AZs) reaches much further into one crossed frame than its twin
- span-edge     an arrow ends on a span's edge instead of at the span's icon
- label-far     a label meant for a line (pill/caption) sits far from every line
- aws-on-premises an AWS managed service icon sits inside an on-premises / data centre frame
                (agents and appliances such as Outposts, Storage Gateway, Snow are allowed)
- aws-outside-cloud an AWS service icon lies outside the AWS Cloud frame the figure draws
- managed-in-subnet a service that never runs in a subnet (S3, DynamoDB, API Gateway, SQS, ...)
                sits inside a subnet frame
- short-name    an AWS service is named without its Amazon/AWS prefix ("Lambda", "API GW")
- empty-frame   a subnet / AZ / VPC frame holds nothing (no icon, span, note or nested frame
                with content); usually the resource meant for it was drawn elsewhere
- dead-end      a pass-through service (load balancer, API Gateway, CloudFront, Transit Gateway,
                NAT gateway, ...) receives arrows but forwards none
- label-side-mixed resource names sit on three or more different sides of their icons
- caption-repeats-role a line label repeats the role line of a resource it joins
- vendor-icon   a third-party product (Redis Enterprise Cloud, Salesforce, Datadog ...) is drawn
                with an AWS service icon
- legend-in-frame the legend sits inside a group frame (it is not part of that scope)
- orphan-icon   two or more resources take part in no arrow at all (a box of supporting
                services that are all unconnected is fine)
- text-out-of-view untagged text (table cells, notes) runs past the figure edge
- cell-overflow text in a table cell is wider than the cell
- legend-far    a legend floats far from the drawing it explains
- legend-wide   a legend or note box is far wider than the text inside it
- unknown-exemption a ``*-ok`` declaration the checks do not know (it silences nothing)
- exemption-overuse more than MAX_EXEMPTIONS declared exemptions in one figure: the layout
                is being argued with instead of fixed
- step-duplicate the same step number is drawn on two lines
- global-in-region a global service icon (CloudFront, Route 53, IAM, ...) sits inside a Region,
                VPC, AZ or subnet frame
- step-sequence step numbers drawn are not 1..N (a number is skipped)
- focus-split   a figure has more than one focus outline (bracket the point with ONE polygon)
- detour        an arrow bends 3+ times or is far longer than the distance it covers
                (declare ``route-ok`` in ``meta`` when the long way is the point)

Text boxes: lint(svg, measure) re-measures every tagged text with ``measure`` (render.py
passes real font metrics from Cairo and Pango). Without it the estimate written by
diagram.text_width is used, which can be off by about 10% either way.
"""

from __future__ import annotations

import re
from html.parser import HTMLParser
from statistics import pstdev

EPS = 1.0  # shrink boxes by this much so touching edges do not count
ENDPOINT = 12.0  # an arrow may start/end this close to an icon it connects
CLEAR = 6.0  # step numbers / on-line labels keep this far from any frame line
LABEL_CLEAR = 3.0  # a line passing this close to a resource label reads as touching it
MAX_PADDING = 48.0  # default largest empty band inside a frame / around the drawing
NEAR_MISS = 6.0  # centres this close but not equal read as accidental misalignment
CROSS_CLEAR = 40.0  # room an arrow passing between two neighbours needs (20 px each side)
ONLINE_CLEAR = 2  # px kept between steps, pills and captions, and around resources
EVEN_TOL = 12  # px spread allowed between clear gaps of an unlinked row
END_CLEAR = 1  # px between an arrow end and any label text
LABEL_GAP = 10.0  # px between the names of two resources side by side on one row
MIN_RUN = 18  # px of visible line each arrowhead needs
HEADER = 26.0  # height of a frame heading band (icon + label)
TITLE_BAND = 22.0  # height of the one-line figure title at the top of the canvas
# English fixed words the drawing helpers used to write; wrong in a Japanese figure.
ENGLISH_FIXED = {"How it works", "Legend", "Dashed: only some servers", "Outage window boundary"}
_JA = re.compile(r"[\u3040-\u30ff\u3400-\u9fff]")
JOG = 15.0  # an S-shaped arrow stepping this little should have aligned ends
# Services that are not in any Region; drawing them inside a Region frame states a fact that
# is false. Matched against the official icon name written by diagram.icon() as data-icon.
GLOBAL_SERVICES = (
    "Amazon CloudFront", "Amazon Route 53", "AWS Identity and Access Management",
    "AWS IAM Identity Center", "AWS Organizations", "AWS Global Accelerator", "AWS Shield",
    "AWS Shield Advanced", "Amazon CloudFront Functions",
)
ON_PREMISES_FRAMES = ("on-premises", "on premises", "onprem", "data center", "datacenter",
                      "data centre", "corporate data center", "オンプレミス", "データセンター",
                      "社内")
# AWS things that legitimately run in a customer site.
ON_PREMISES_OK = ("AWS Outposts", "AWS Storage Gateway", "AWS Snowball", "AWS Snowball Edge",
                  "AWS Snowcone", "AWS Snow Family", "AWS DataSync", "AWS Direct Connect",
                  "AWS Site-to-Site VPN", "Amazon ECS Anywhere", "Amazon EKS Anywhere",
                  "AWS Systems Manager", "AWS IoT Greengrass", "AWS Elemental", "Customer gateway")
CLOUD_FRAMES = ("aws cloud", "aws クラウド", "aws account", "aws アカウント")
# Never deployed into a subnet (a VPC endpoint to them is a different icon).
NOT_IN_SUBNET = (
    "Amazon Simple Storage Service", "Amazon S3", "Amazon DynamoDB", "Amazon API Gateway",
    "Amazon Simple Queue Service", "Amazon Simple Notification Service", "Amazon EventBridge",
    "AWS Step Functions", "Amazon Cognito", "Amazon CloudWatch", "Amazon Bedrock",
    "Amazon Athena", "AWS CloudTrail", "Amazon CloudFront", "Amazon Route 53",
    "AWS Identity and Access Management", "AWS Key Management Service", "AWS Secrets Manager",
    "Amazon Kinesis Data Streams", "Amazon Data Firehose",
)
# Services whose job is to forward what they receive; one with inputs and no output means a
# flow was dropped.
PASS_THROUGH = ("Elastic Load Balancing", "Application Load Balancer", "Network Load Balancer",
                "Amazon API Gateway", "Amazon CloudFront", "AWS Transit Gateway", "NAT gateway",
                "AWS Global Accelerator", "Amazon VPC Lattice", "AWS PrivateLink",
                "Gateway Load Balancer", "Direct Connect gateway", "Internet gateway")
# Products of other companies: drawing one with an AWS service icon says AWS runs it.
THIRD_PARTY = ("redis enterprise", "redis cloud", "salesforce", "datadog", "snowflake",
               "mongodb atlas", "confluent", "neo4j", "splunk", "okta", "github", "gitlab",
               "new relic", "elastic cloud", "databricks", "servicenow", "slack", "zendesk",
               "twilio", "auth0", "pagerduty", "jira")
REGIONAL_FRAMES = ("region", "vpc", "availability zone", "az", "subnet", "リージョン", "サブネット",
                   "アベイラビリティーゾーン")
LABEL_REACH = 18.0  # px an on-line label may sit from the nearest arrow segment
SPAN_TOL = 20.0  # px difference allowed between how far a span reaches into twin frames
EXEMPTIONS = ("cross-ok", "jog-ok", "pad-ok", "gap-ok", "route-ok", "scope-ok", "span-ok",
              "step-ok", "empty-ok", "dead-end-ok", "sides-ok")
MAX_EXEMPTIONS = 3
# Exemptions from a fact check (what something is, where it lives, where traffic goes) must say
# why; "1" is not a reason. Layout exemptions (cross-ok, gap-ok ...) may stay "1".
REASONED = ("scope-ok", "dead-end-ok", "empty-ok")
MAX_BENDS = 2  # an arrow with more corners than this reads as a maze, not a flow
DETOUR_RATIO = 1.8  # path length allowed per unit of end-to-end (Manhattan) distance
DETOUR_SLACK = 60.0  # px added to that allowance so short hops may step around a label

Box = tuple[float, float, float, float]


class _Collect(HTMLParser):
    def __init__(self):
        super().__init__()
        self.off = [(0.0, 0.0)]
        self.items: list[dict] = []
        self.view: Box | None = None
        self.family = "sans-serif"
        self.cur: dict | None = None
        self.marker_id: str | None = None
        self.marker_fill: dict[str, str] = {}
        self.max_padding: float | None = None
        self.max_gap: float | None = None
        self.title_band = False  # svg(show_title=True) drew a title line at the top
        self.all_text: list[str] = []  # every <text>, tagged or not
        self.free: list[dict] = []  # untagged <text>: position only, for view/cell checks
        self._in_text = False

    def _item(self, tag, attrs):
        a = dict(attrs)
        if tag == "svg" and self.view is None and a.get("viewbox"):
            v = [float(n) for n in a["viewbox"].split()]
            self.view = (v[0], v[1], v[2], v[3])
            self.family = a.get("font-family", self.family)
            if a.get("data-max-padding"):
                self.max_padding = float(a["data-max-padding"])
            if a.get("data-max-gap"):
                self.max_gap = float(a["data-max-gap"])
            self.title_band = bool(a.get("data-title-band"))
        if tag == "marker":
            self.marker_id = a.get("id")
        elif self.marker_id and a.get("fill") and self.marker_id not in self.marker_fill:
            self.marker_fill[self.marker_id] = a["fill"].lower()
        role = a.get("data-role")
        dx, dy = self.off[-1]
        if tag == "text" and not role and a.get("x") and a.get("y"):
            try:
                self.free.append({"x": float(a["x"]) + dx, "y": float(a["y"]) + dy,
                                  "size": float(a.get("font-size", 10)),
                                  "bold": a.get("font-weight") == "bold",
                                  "anchor": a.get("text-anchor", "start"), "s": ""})
                self.cur_free = self.free[-1]
            except ValueError:
                pass
        if role and role != "move":
            meta = {key[5:]: value for key, value in a.items() if key.startswith("data-")}
            it = {
                "role": role,
                "tag": tag,
                "label": a.get("data-name", ""),
                "fill": a.get("fill", ""),
                "fill_opacity": a.get("fill-opacity", "1"),
                "boundary": a.get("data-boundary", ""),
                "line_style": (a.get("stroke", "").lower(), bool(a.get("stroke-dasharray"))),
                "meta": meta,
            }
            if a.get("data-outline"):
                pts = [tuple(float(n) for n in p.split(",")) for p in a["data-outline"].split()]
                it["outline"] = [(px + dx, py + dy) for px, py in pts]
            if a.get("data-box"):
                x, y, w, h = (float(n) for n in a["data-box"].split())
                it["box"] = (x + dx, y + dy, w, h)
            if a.get("data-pts"):
                pts = [tuple(float(n) for n in p.split(",")) for p in a["data-pts"].split()]
                it["pts"] = [(px + dx, py + dy) for px, py in pts]
                it["diag"] = a.get("data-diag") == "1"
                it["stroke"] = a.get("stroke", "").lower()
                it["markers"] = [
                    re.sub(r"^url\(#(.*)\)$", r"\1", a[k])
                    for k in ("marker-start", "marker-end") if a.get(k)
                ]
            if tag == "text":
                it["text"] = {
                    "x": float(a.get("x", 0)) + dx,
                    "size": float(a.get("font-size", 10)),
                    "bold": a.get("font-weight") == "bold",
                    "anchor": a.get("text-anchor", "start"),
                    "s": "",
                }
                self.cur = it["text"]
            self.items.append(it)
        return a, dx, dy

    def handle_data(self, data):
        if getattr(self, "cur_free", None) is not None and self._in_text:
            self.cur_free["s"] += data
        if self.cur is not None:
            self.cur["s"] += data
        if self._in_text:
            self.all_text[-1] += data

    def handle_starttag(self, tag, attrs):
        if tag == "text":
            self._in_text = True
            self.all_text.append("")
        a, dx, dy = self._item(tag, attrs)
        if tag == "g":
            if a.get("data-role") == "move":
                m = re.match(r"translate\(([-\d.e]+)[ ,]+([-\d.e]+)\)", a.get("transform", ""))
                if m:
                    dx, dy = dx + float(m.group(1)), dy + float(m.group(2))
            self.off.append((dx, dy))

    def handle_startendtag(self, tag, attrs):
        self._item(tag, attrs)

    def handle_endtag(self, tag):
        if tag == "marker":
            self.marker_id = None
        if tag == "text":
            self.cur = None
            self.cur_free = None
            self._in_text = False
        if tag == "g" and len(self.off) > 1:
            self.off.pop()


def _shrink(b: Box, e: float = EPS) -> Box:
    x, y, w, h = b
    return (x + e, y + e, max(w - 2 * e, 0), max(h - 2 * e, 0))


def _inter(a: Box, b: Box) -> bool:
    a, b = _shrink(a), _shrink(b)
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


def _inside(a: Box, b: Box, tol: float = 0.5) -> bool:
    """a inside b."""
    return (
        a[0] >= b[0] - tol
        and a[1] >= b[1] - tol
        and a[0] + a[2] <= b[0] + b[2] + tol
        and a[1] + a[3] <= b[1] + b[3] + tol
    )


def _seg_hits(p, q, b: Box) -> bool:
    """Segment p-q passes through the interior of box b (Liang-Barsky)."""
    x, y, w, h = _shrink(b, 2.0)
    if w <= 0 or h <= 0:
        return False
    dx, dy = q[0] - p[0], q[1] - p[1]
    t0, t1 = 0.0, 1.0
    for pp, qq in ((-dx, p[0] - x), (dx, x + w - p[0]), (-dy, p[1] - y), (dy, y + h - p[1])):
        if pp == 0:
            if qq < 0:
                return False
        else:
            r = qq / pp
            if pp < 0:
                t0 = max(t0, r)
            else:
                t1 = min(t1, r)
            if t0 > t1:
                return False
    return True


def _run_inside(p, q, b: Box) -> float:
    """Length of segment p-q that lies inside box b."""
    x, y, w, h = b
    dx, dy = q[0] - p[0], q[1] - p[1]
    t0, t1 = 0.0, 1.0
    for pp, qq in ((-dx, p[0] - x), (dx, x + w - p[0]), (-dy, p[1] - y), (dy, y + h - p[1])):
        if pp == 0:
            if qq < 0:
                return 0.0
        else:
            r = qq / pp
            if pp < 0:
                t0 = max(t0, r)
            else:
                t1 = min(t1, r)
            if t0 > t1:
                return 0.0
    return (t1 - t0) * (dx * dx + dy * dy) ** 0.5


def _near(pt, b: Box, d: float = ENDPOINT) -> bool:
    x, y, w, h = b
    return x - d <= pt[0] <= x + w + d and y - d <= pt[1] <= y + h + d


def _desc(it) -> str:
    x, y, w, h = it["box"]
    name = f" '{it['label']}'" if it.get("label") else ""
    return f"{it['role']}{name} at ({x:.0f},{y:.0f} {w:.0f}x{h:.0f})"


def texts(svg: str) -> tuple[str, list[tuple[str, float, bool]]]:
    """(font-family, [(text, size, bold)]) of the tagged texts, for a measure function."""
    c = _Collect()
    c.feed(svg)
    return c.family, [
        (i["text"]["s"], i["text"]["size"], i["text"]["bold"]) for i in c.items if "text" in i
    ]


def _free_boxes(c: _Collect, measure=None) -> list[tuple[str, Box]]:
    """Boxes of untagged text (estimated, or measured when ``measure`` is given)."""
    free = [f for f in c.free if f["s"].strip()]
    if measure and free:
        widths = measure(c.family, [(f["s"], f["size"], f["bold"]) for f in free])
    else:
        widths = [f["size"] * sum(0.56 if ord(ch) < 0x2E80 else 1.0 for ch in f["s"])
                  for f in free]
    out = []
    for f, w in zip(free, widths):
        x0 = f["x"] - (w / 2 if f["anchor"] == "middle" else w if f["anchor"] == "end" else 0)
        out.append((f["s"].strip(), (x0, f["y"] - f["size"] * 0.8, w, f["size"])))
    return out


def _remeasure(c: _Collect, measure) -> None:
    tx = [i for i in c.items if "text" in i and "box" in i]
    widths = measure(c.family, [(i["text"]["s"], i["text"]["size"], i["text"]["bold"]) for i in tx])
    for i, w in zip(tx, widths):
        t = i["text"]
        x0 = t["x"] - (w / 2 if t["anchor"] == "middle" else w if t["anchor"] == "end" else 0)
        i["box"] = (x0, i["box"][1], w, i["box"][3])


def lint(svg: str, measure=None) -> list[str]:
    """Return layout faults of one diagram SVG ([] = clean).

    measure(family, [(text, size, bold)]) -> [width]: real text widths (optional).
    """
    c = _Collect()
    c.feed(svg)
    if measure:
        _remeasure(c, measure)
    out: list[str] = []
    out += _free_text_rules(c, measure)
    boxed = [i for i in c.items if "box" in i]
    groups = [i for i in boxed if i["role"] == "group"]
    spans = [i for i in boxed if i["role"] == "span"]
    group_labels = [i for i in boxed if i["role"] == "group-label"]
    solid = [
        i
        for i in boxed
        if i["role"]
        in ("icon", "label", "overlay", "group-label", "span-icon", "span-label")
        # Any other tagged text (callouts, tier labels, custom roles) must not collide either.
        or (i["tag"] == "text" and i["role"] not in ("onarrow",))
    ]
    arrows = [i for i in c.items if "pts" in i]

    if c.view:
        vx, vy, vw, vh = c.view
        for i in boxed:
            if not _inside(i["box"], c.view):
                out.append(f"out-of-view: {_desc(i)}")
            elif i["role"] == "group":
                x, y, bw, bh = i["box"]
                whole = bw >= vw - 1 and bh >= vh - 1  # a frame that is the whole canvas
                if not whole and (x + bw > vx + vw - 2 or y + bh > vy + vh - 2
                                  or x < vx + 2 or y < vy + 2):
                    out.append(f"view-margin: {_desc(i)} touches the edge of the figure; "
                               "leave a margin around every frame")
            elif i["role"] == "overlay":
                x, y, bw, bh = i["box"]
                if x + bw > vx + vw - CLEAR or y + bh > vy + vh - CLEAR:
                    out.append(f"view-margin: {_desc(i)} is within {CLEAR:g}px of the view edge")
        for a in arrows:
            for p in a["pts"]:
                if not _inside((p[0], p[1], 0, 0), c.view):
                    out.append(f"out-of-view: arrow point ({p[0]:.0f},{p[1]:.0f})")
                    break

    for n, g in enumerate(groups):
        for h in groups[n + 1 :]:
            if (
                _inter(g["box"], h["box"])
                and not _inside(g["box"], h["box"])
                and not _inside(h["box"], g["box"])
            ):
                out.append(f"frame-cross: {_desc(g)} / {_desc(h)}")

    for span in spans:
        fill = span.get("fill", "").strip().lower()
        try:
            opacity = float(span.get("fill_opacity", "1"))
        except ValueError:
            opacity = 1.0
        if fill not in ("", "none", "transparent") and opacity > 0:
            out.append(
                f"opaque-span: {_desc(span)} hides child scope; use fill='none'"
            )
        for label in group_labels:
            # A frame the span wholly contains (a pod inside a namespace) keeps its heading in
            # view; only a span that cuts through a frame hides that frame's heading.
            owner = [g for g in groups if _inside(label["box"], g["box"])
                     and label["box"][1] - g["box"][1] < 30 and label["box"][0] - g["box"][0] < 40]
            if owner and all(_inside(g["box"], span["box"]) for g in owner):
                continue
            if _inter(span["box"], label["box"]):
                out.append(
                    f"span-label-overlap: {_desc(span)} covers {_desc(label)}"
                )

    # Declarative constraints attach to any boxed element through ``meta=``.
    keyed: dict[str, dict] = {}
    for item in boxed:
        key = item["meta"].get("key", "")
        if not key:
            continue
        if key in keyed:
            out.append(f"duplicate-key: data-key '{key}' is not unique")
        else:
            keyed[key] = item

    for item in boxed:
        parent_key = item["meta"].get("member-of", "")
        if not parent_key:
            continue
        parent = keyed.get(parent_key)
        if parent is None:
            out.append(f"unknown-parent: {_desc(item)} names data-member-of='{parent_key}'")
        elif not _inside(item["box"], parent["box"]):
            out.append(f"outside-parent: {_desc(item)} is not inside {_desc(parent)}")

    def centre(item):
        x, y, w, h = item["box"]
        return x + w / 2, y + h / 2

    def constraint_sets(name):
        sets: dict[tuple[str, str], list[dict]] = {}
        for item in boxed:
            value = item["meta"].get(name, "")
            if not value:
                continue
            try:
                axis, set_name = value.split(":", 1)
            except ValueError:
                out.append(f"bad-{name}: {_desc(item)} uses '{value}', expected x:name or y:name")
                continue
            if axis not in ("x", "y") or not set_name:
                out.append(f"bad-{name}: {_desc(item)} uses '{value}', expected x:name or y:name")
                continue
            sets.setdefault((axis, set_name), []).append(item)
        return sets

    for (axis, set_name), items in constraint_sets("align").items():
        index = 0 if axis == "x" else 1
        values = [centre(item)[index] for item in items]
        if values and max(values) - min(values) > 1.0:
            out.append(
                f"misaligned: data-align='{axis}:{set_name}' centre spread "
                f"is {max(values) - min(values):.1f}px"
            )

    for (axis, set_name), items in constraint_sets("distribute").items():
        index = 0 if axis == "x" else 1
        values = sorted(centre(item)[index] for item in items)
        gaps = [b - a for a, b in zip(values, values[1:])]
        if len(gaps) < 2:
            continue
        average = sum(gaps) / len(gaps)
        cv = pstdev(gaps) / average if average else float("inf")
        if cv > 0.05:
            out.append(
                f"uneven-gap: data-distribute='{axis}:{set_name}' gap CV is {cv:.3f}"
            )

    for item in boxed:
        parent_key = item["meta"].get("centre-in", "")
        if not parent_key:
            continue
        parent = keyed.get(parent_key)
        if parent is None:
            out.append(f"unknown-centre: {_desc(item)} names data-centre-in='{parent_key}'")
            continue
        dx = centre(item)[0] - centre(parent)[0]
        dy = centre(item)[1] - centre(parent)[1]
        tolerance = float(item["meta"].get("centre-tolerance", "1"))
        if abs(dx) > tolerance or abs(dy) > tolerance:
            out.append(
                f"off-centre: {_desc(item)} differs from {_desc(parent)} "
                f"by ({dx:+.1f},{dy:+.1f})px"
            )

    for (axis, set_name), items in constraint_sets("symmetry").items():
        if len(items) != 2:
            out.append(
                f"bad-symmetry: data-symmetry='{axis}:{set_name}' needs 2 items, "
                f"found {len(items)}"
            )
            continue
        left, right = sorted(items, key=lambda item: centre(item)[0 if axis == "x" else 1])
        parents = {item["meta"].get("member-of", "") for item in items}
        if len(parents) != 1 or not next(iter(parents)):
            out.append(f"bad-symmetry: '{axis}:{set_name}' needs one shared data-member-of")
            continue
        parent = keyed.get(next(iter(parents)))
        if parent is None:
            continue
        li, ri, pi = centre(left), centre(right), centre(parent)
        cross = 1 if axis == "x" else 0
        along = 0 if axis == "x" else 1
        if left["box"][2:] != right["box"][2:]:
            out.append(f"asymmetric-size: data-symmetry='{axis}:{set_name}'")
        if abs(li[cross] - ri[cross]) > 1.0 or abs((li[along] + ri[along]) / 2 - pi[along]) > 1.0:
            out.append(f"asymmetric-position: data-symmetry='{axis}:{set_name}'")

    for i in solid + [x for x in boxed if x["role"] == "onarrow"]:
        for g in groups:
            if i["role"] == "group-label" and _inside(i["box"], g["box"]):
                continue
            if i.get("boundary") == g.get("label"):
                continue
            if (
                _inter(i["box"], g["box"])
                and not _inside(i["box"], g["box"])
                and not _inside(g["box"], i["box"])
            ):
                out.append(f"straddle: {_desc(i)} crosses frame {_desc(g)}")

    # Step numbers and on-line labels must keep clear of frame lines, not merely stay inside.
    for i in [x for x in boxed if x["role"] in ("onarrow", "label")]:
        clear = CLEAR if i["role"] == "onarrow" else LABEL_CLEAR
        x, y, bw, bh = i["box"]
        grown = (x - clear, y - clear, bw + 2 * clear, bh + 2 * clear)
        for g in groups:
            if _inside(g["box"], grown) or i.get("boundary") == g.get("label"):
                continue
            if _inter(grown, g["box"]) and not _inside(grown, g["box"]) and (
                i["role"] == "onarrow" or _inside(i["box"], g["box"])
                or not _inter(i["box"], g["box"])
            ):
                out.append(f"frame-clearance: {_desc(i)} is within {clear:g}px of {_desc(g)}")

    for n, a in enumerate(solid):
        for b in solid[n + 1 :]:
            contained = (a["role"] == "overlay" and _inside(b["box"], a["box"])) or (
                b["role"] == "overlay" and _inside(a["box"], b["box"])
            )
            if _inter(a["box"], b["box"]) and not contained:
                out.append(f"overlap: {_desc(a)} / {_desc(b)}")

    # Names of neighbouring resources on one row that nearly touch read as one long name
    # ("AWS Lambda Amazon DynamoDB"); they need a visible word gap.
    labels = [i for i in boxed if i["role"] == "label"]
    for n, a in enumerate(labels):
        for b in labels[n + 1 :]:
            (ax, ay, aw, ah), (bx, by, bw, bh) = a["box"], b["box"]
            if min(ay + ah, by + bh) - max(ay, by) < 0.5 * min(ah, bh):
                continue  # not on one line
            gap = max(bx - (ax + aw), ax - (bx + bw))
            if gap < LABEL_GAP:
                out.append(f"label-crowding: {_desc(a)} and {_desc(b)} are only {gap:.0f}px "
                           f"apart on one line (min {LABEL_GAP:g}); move the icons apart")

    # A frame heading is part of its own frame: no other frame line may run through or touch it
    # (a nested frame drawn inside the parent's 26 px heading band crosses the title).
    for lab in group_labels:
        lx, ly, lw, lh = lab["box"]
        grown = (lx - 3, ly - 3, lw + 6, lh + 6)
        for g in groups:
            gx, gy, gw, gh = g["box"]
            if _inside(lab["box"], g["box"]) and ly - gy < 30 and lx - gx < 40:
                continue  # its own frame: the heading sits in that frame's corner by design
            inner = (gx + 0.5, gy + 0.5, gw - 1, gh - 1)
            if _inter(grown, g["box"]) and not _inside(grown, inner):
                out.append(f"heading-clearance: {_desc(lab)} touches the line of {_desc(g)}")

    # A frame holds something. One that contains only its own heading is a leaf drawn as a frame
    # (card() used for a single item): its title floats at the top-left over empty space.
    for g in groups:
        own = {id(i) for i in boxed if i["role"] in ("group-label", "gicon")
               and _inside(i["box"], g["box"]) and i["box"][1] - g["box"][1] < 30
               and i["box"][0] - g["box"][0] < 40}
        content = [i for i in boxed if i is not g and id(i) not in own
                   and i["role"] not in ("legend",)
                   and (_inside(i["box"], g["box"])
                        or (_inter(i["box"], g["box"]) and not _inside(g["box"], i["box"])))]
        content += [a for a in arrows if any(_inside((p[0], p[1], 0, 0), g["box"])
                                             for p in a["pts"])]
        if not content and g["box"][3] < 80:
            out.append(f"empty-frame: {_desc(g)} contains nothing but its heading; draw a "
                       "single item with node() or state(), not a frame")

    # The visible edges of frames stacked behind a frame_stack() are lines too: nothing placed
    # outside the front frame may sit on them.
    for cp in [i for i in boxed if i["role"] == "stack-copy" and "front" in i["meta"]]:
        front = tuple(float(v) for v in cp["meta"].get("front", "0 0 0 0").split())
        cx, cy, cw, ch = cp["box"]
        inner = (cx + 2, cy + 2, cw - 4, ch - 4)
        for i in [x for x in boxed if x["role"] in ("onarrow", "label", "icon")]:
            b = i["box"]
            if _inside(b, front, 0) or not _inter(b, cp["box"]) or _inside(b, inner, 0):
                continue
            out.append(f"stack-clearance: {_desc(i)} sits on the edge of a stacked frame")

    # Things placed on a line (steps, pills, captions) must not touch each other or a resource:
    # a caption printed over a step circle reads as one smudge.
    on_line = [x for x in boxed if x["role"] == "onarrow"]
    for n, a in enumerate(on_line):
        for b in on_line[n + 1 :] + solid:
            if b["role"] == "overlay" and _inside(a["box"], b["box"]):
                continue
            ax, ay, aw, ah = a["box"]
            pad = ONLINE_CLEAR + 1  # _inter shrinks both boxes by 1 px
            if _inter((ax - pad, ay - pad, aw + 2 * pad, ah + 2 * pad), b["box"]):
                out.append(f"onarrow-overlap: {_desc(a)} touches {_desc(b)}")

    # A subnet with one direct resource should centre it horizontally. This catches
    # visually unbalanced hand-written coordinates while leaving multi-column layouts alone.
    icons = [i for i in boxed if i["role"] == "icon"]
    for g in groups:
        if "subnet" not in g.get("label", "").lower() and "サブネット" not in g.get("label", ""):
            continue
        direct = []
        for i in icons:
            if not _inside(i["box"], g["box"]):
                continue
            nested = any(
                h is not g and _inside(h["box"], g["box"]) and _inside(i["box"], h["box"])
                for h in groups
            )
            if not nested:
                direct.append(i)
        has_child_group = any(h is not g and _inside(h["box"], g["box"]) for h in groups)
        if len(direct) == 1 and not has_child_group:
            i = direct[0]
            gx = g["box"][0] + g["box"][2] / 2
            ix = i["box"][0] + i["box"][2] / 2
            limit = max(8.0, g["box"][2] * 0.08)
            if abs(ix - gx) > limit:
                out.append(
                    f"off-center: {_desc(i)} is {ix - gx:+.0f}px from subnet centre "
                    f"({_desc(g)})"
                )

    # An arrow that leaves (or enters) a node below its label must start clear of the label
    # text: a line beginning inside the last label line reads as struck through.
    texts = [i for i in boxed if i["role"] in ("label", "span-label")]
    for arrow_index, a in enumerate(arrows, 1):
        for e in (a["pts"][0], a["pts"][-1]):
            for i in texts:
                x, y, w, h = i["box"]
                if (x - END_CLEAR <= e[0] <= x + w + END_CLEAR
                        and y - END_CLEAR <= e[1] <= y + h + END_CLEAR):
                    out.append(f"end-clearance: arrow {arrow_index} ends at "
                               f"({e[0]:.0f},{e[1]:.0f}) on {_desc(i)}; start/end it "
                               f"{END_CLEAR:g} px clear (edge(below=))")
                    break

    # A line needs room for its heads: two heads on a short line collide into a smudge.
    for arrow_index, a in enumerate(arrows, 1):
        heads = len(a.get("markers", []))
        length = sum(abs(p[0] - q[0]) + abs(p[1] - q[1]) for p, q in zip(a["pts"], a["pts"][1:]))
        if heads == 2 and length < 2 * MIN_RUN:
            out.append(f"short-arrow: arrow {arrow_index} is {length:.0f}px with heads at both "
                       f"ends (needs {2 * MIN_RUN:g}); lengthen it or use one head")

    axis_segments = []
    for arrow_index, a in enumerate(arrows, 1):
        pts = a["pts"]
        ends = (pts[0], pts[-1])
        for p, q in zip(pts, pts[1:]):
            if abs(p[0] - q[0]) <= 0.5 and abs(p[1] - q[1]) <= 0.5:
                out.append(
                    f"zero-segment: arrow {arrow_index} repeats point "
                    f"({p[0]:.0f},{p[1]:.0f})"
                )
            elif abs(p[0] - q[0]) <= 0.5:
                axis_segments.append(
                    (arrow_index, "v", p[0], *sorted((p[1], q[1])))
                )
            elif abs(p[1] - q[1]) <= 0.5:
                axis_segments.append(
                    (arrow_index, "h", p[1], *sorted((p[0], q[0])))
                )
            elif not a["diag"]:
                out.append(
                    f"diagonal: arrow segment ({p[0]:.0f},{p[1]:.0f})-({q[0]:.0f},{q[1]:.0f})"
                )
            for i in solid:
                if i["role"] == "icon" and any(_near(e, i["box"]) for e in ends):
                    continue
                if _seg_hits(p, q, i["box"]):
                    out.append(
                        f"arrow-cross: segment ({p[0]:.0f},{p[1]:.0f})-({q[0]:.0f},{q[1]:.0f})"
                        f" over {_desc(i)}"
                    )
                elif i["role"] in ("label", "span-label") and _run_inside(
                    p, q, _shrink(i["box"], -LABEL_CLEAR)
                ) > 10.0:
                    out.append(
                        f"label-clearance: segment ({p[0]:.0f},{p[1]:.0f})-"
                        f"({q[0]:.0f},{q[1]:.0f}) grazes {_desc(i)}"
                    )

    # Shared collinear runs make independent arrows look like an accidental branch.
    for n, a in enumerate(axis_segments):
        for b in axis_segments[n + 1 :]:
            if (
                a[0] != b[0]
                and a[1:3] == b[1:3]
                and min(a[4], b[4]) - max(a[3], b[3]) > 1.0
            ):
                out.append(
                    f"arrow-overlap: arrows {a[0]}/{b[0]} share a {a[1]} segment"
                )
    out += _style_rules(c, boxed, groups, arrows, axis_segments)
    return list(dict.fromkeys(out))


def _centre(b: Box) -> tuple[float, float]:
    return b[0] + b[2] / 2, b[1] + b[3] / 2


def _opaque(i) -> bool:
    fill = (i.get("fill") or "").lower()
    try:
        alpha = float(i.get("fill_opacity") or 1)
    except ValueError:
        alpha = 1.0
    return fill not in ("", "none", "transparent") and alpha >= 0.99


def _edge_dist(pt, b: Box) -> float:
    """Distance from a point to the border of a box (0 on the border)."""
    x, y, w, h = b
    px, py = pt
    if x <= px <= x + w and y <= py <= y + h:
        return min(px - x, x + w - px, py - y, y + h - py)
    dx = max(x - px, 0, px - x - w)
    dy = max(y - py, 0, py - y - h)
    return (dx * dx + dy * dy) ** 0.5


def _arrow_end_rules(c, boxed, groups, arrows) -> list[str]:
    """Where arrows end: visible, meaningful, and without accidental steps."""
    out: list[str] = []
    order = {id(i): n for n, i in enumerate(c.items)}
    legend = [i["box"] for i in boxed if i["role"] == "legend"]
    targets = [i for i in boxed if i["role"] not in ("group", "group-label", "legend")]
    for n, a in enumerate(arrows, 1):
        pts = a["pts"]
        if len(pts) < 2 or any(_inside((p[0], p[1], 0, 0), lb) for p in pts for lb in legend):
            continue
        heads = []
        if a.get("markers"):
            heads.append(pts[-1])
        if len(a.get("markers", [])) == 2:
            heads.append(pts[0])
        for end in heads:
            # A head under an opaque shape drawn later is invisible.
            for i in boxed:
                if order[id(i)] > order[id(a)] and _opaque(i) and _inside(
                    (end[0], end[1], 0, 0), _shrink(i["box"], 1.0)
                ):
                    out.append(f"hidden-arrow: arrow {n} ends under {_desc(i)}, drawn on top "
                               "of it; draw the shape first or end the arrow at its edge")
                    break
            # A head must point at something: a resource, a label/overlay, or a frame edge.
            if not any(_near(end, i["box"]) for i in targets) and not any(
                _edge_dist(end, g["box"]) <= ENDPOINT for g in groups
            ):
                out.append(f"dangling-arrow: arrow {n} ends at ({end[0]:.0f},{end[1]:.0f}) "
                           "with nothing there")
        # h-v-h / v-h-v with a tiny middle step is a forgotten alignment, not a route.
        if len(pts) == 4:
            (x0, y0), (x1, y1), (x2, y2), (x3, y3) = pts
            hvh = abs(y0 - y1) < 0.5 and abs(x1 - x2) < 0.5 and abs(y2 - y3) < 0.5
            vhv = abs(x0 - x1) < 0.5 and abs(y1 - y2) < 0.5 and abs(x2 - x3) < 0.5
            step = abs(y1 - y2) if hvh else abs(x1 - x2) if vhv else 0
            # Between two icons the step only has to clear one icon: anything smaller than the
            # icons it joins means the two icons could simply be put on one row or column.
            ends = [i for i in boxed if i["role"] in ("icon", "span-icon")
                    and (_near(pts[0], i["box"]) or _near(pts[-1], i["box"]))]
            limit = JOG
            if len(ends) >= 2:
                limit = max(JOG, min(min(i["box"][2], i["box"][3]) for i in ends))
            if 0.5 < step < limit and not a["meta"].get("jog-ok"):
                out.append(f"jog: arrow {n} steps only {step:.0f}px; align its ends instead")

    # An arrow running along a frame edge merges with it and cannot be read as a flow.
    for n, a in enumerate(arrows, 1):
        for p, q in zip(a["pts"], a["pts"][1:]):
            for g in groups:
                gx, gy, gw, gh = g["box"]
                if abs(p[1] - q[1]) < 0.5:  # horizontal run vs top/bottom edges
                    lo, hi = sorted((p[0], q[0]))
                    run = min(hi, gx + gw) - max(lo, gx)
                    if run > 20 and min(abs(p[1] - gy), abs(p[1] - gy - gh)) <= 5:
                        out.append(f"on-frame: arrow {n} runs {run:.0f}px along {_desc(g)}")
                elif abs(p[0] - q[0]) < 0.5:
                    lo, hi = sorted((p[1], q[1]))
                    run = min(hi, gy + gh) - max(lo, gy)
                    if run > 20 and min(abs(p[0] - gx), abs(p[0] - gx - gw)) <= 5:
                        out.append(f"on-frame: arrow {n} runs {run:.0f}px along {_desc(g)}")

    # Every line style used by an arrow must be explained by a legend sample.
    samples = {i["line_style"] for i in c.items if i["role"] == "legend-sample"}
    if samples:
        missing = {}
        curves = [i for i in c.items if i["role"] == "curve"]  # arc(): drawn, not routed
        for n, a in enumerate(arrows, 1):
            if a["line_style"][0] and a["line_style"] not in samples:
                missing.setdefault(a["line_style"], []).append(n)
        for a in curves:
            if a["line_style"][0] and a["line_style"] not in samples:
                missing.setdefault(a["line_style"], []).append("arc")
        for (col, dashed), ns in missing.items():
            kind = "dashed" if dashed else "solid"
            out.append(f"legend-missing: {kind} {col} arrows {ns} have no legend entry")
        # ...and every legend sample must describe a line that is actually drawn.
        used = {a["line_style"] for a in arrows + curves}
        for col, dashed in sorted(s for s in samples - used if s[0]):
            kind = "dashed" if dashed else "solid"
            out.append(f"legend-unused: legend shows a {kind} {col} line no arrow uses; "
                       "drop the row")

    # An outline drawn around one frame should sit at the same distance on every side.
    for o in boxed:
        if o["tag"] != "rect" or o["role"] in ("group", "span", "legend") or _opaque(o):
            continue
        ox, oy, ow, oh = o["box"]
        for g in groups:
            gx, gy, gw, gh = g["box"]
            gaps = (gx - ox, gy - oy, ox + ow - gx - gw, oy + oh - gy - gh)
            if all(0 <= d <= 20 for d in gaps) and max(gaps) - min(gaps) > 1:
                out.append(f"off-concentric: {_desc(o)} around {_desc(g)} has unequal "
                           f"margins {'/'.join(f'{d:g}' for d in gaps)}")
    return out


_SAFE_RANGES = ((0x20, 0x24F), (0x2000, 0x206F), (0x2190, 0x21FF), (0x2260, 0x2265),
                (0x2460, 0x24FF), (0x3000, 0x30FF), (0x4E00, 0x9FFF), (0xFF00, 0xFFEF))


def _safe_glyph(ch: str) -> bool:
    """Latin, general punctuation, arrows, circled digits and CJK: present in the theme fonts."""
    o = ord(ch)
    return ch in "\n\t" or any(lo <= o <= hi for lo, hi in _SAFE_RANGES)


def _style_rules(c, boxed, groups, arrows, axis_segments) -> list[str]:
    """Rules about visual consistency rather than collisions."""
    out: list[str] = []
    icons = [i for i in boxed if i["role"] in ("icon", "span-icon")]

    # A bare digit floating in the figure reads as noise; steps belong in step() circles.
    for i in boxed:
        t = i.get("text", {}).get("s", "").strip()
        # Values such as port numbers are small body text; callout-like numerals are large.
        if t.isdigit() and i["role"] != "onarrow" and i["text"]["size"] >= 11:
            out.append(f"bare-number: '{t}' at ({i['box'][0]:.0f},{i['box'][1]:.0f}) — "
                       "use step() circles for numbered steps")

    # "1 Capacity 2 Approval ..." in running text: bare numbers with no circle to match.
    for t in c.all_text:
        if re.search(r"(?:^|\s)1\s+\S.*\s2\s+[A-Za-z]", t):
            out.append(f"bare-number: numbered list in text '{t[:40]}' — use step() circles "
                       "keyed to the figure")

    # Every circled step on the figure has a line in the key, and every key line a circle on the
    # figure: the key's circles sit inside its own frame, the figure's outside it.
    # A key is a text-only frame (no resource icon) that holds step-key lines.
    keys = [g["box"] for g in groups
            if any(i["role"] == "step-key" and _inside(i["box"], g["box"]) for i in boxed)
            and not any(i["role"] == "icon" and _inside(i["box"], g["box"]) for i in boxed)]
    if keys:
        on_key, on_fig = set(), set()
        for i in c.items:
            n = i.get("meta", {}).get("step")
            if n and "box" in i:
                (on_key if any(_inside(i["box"], k) for k in keys) else on_fig).add(n)
        for n in sorted(on_key ^ on_fig, key=lambda v: (len(v), v)):
            where = "the figure" if n in on_key else "the key"
            out.append(f"step-mismatch: step {n} is missing from {where}")

    # A Japanese figure must not carry the helpers' English fixed words ("How it works",
    # "Legend"): pass title=None so step_key()/legend()/timeline() pick the Japanese word.
    if any(_JA.search(t) for t in c.all_text):
        for t in c.all_text:
            if t.strip() in ENGLISH_FIXED:
                out.append(f"english-fixed-word: '{t.strip()}' in a Japanese figure — leave "
                           "title=None or pass the Japanese word")

    # Characters outside the ranges every supported font covers render as an empty box (tofu)
    # in some viewer; draw the shape instead or use a common character ("…", "→", "—").
    for t in c.all_text:
        odd = sorted({ch for ch in t if not _safe_glyph(ch)})
        if odd:
            out.append(f"unsupported-glyph: {' '.join(odd)} in '{t[:40]}' may render as a box; "
                       "use a common character or draw it")

    # Arrowheads take the line's colour; a black head on a coloured line looks like a mistake.
    for n, a in enumerate(arrows, 1):
        for mid in a.get("markers", []):
            fill = c.marker_fill.get(mid)
            if fill and a.get("stroke") and fill != a["stroke"]:
                out.append(f"marker-color: arrow {n} is {a['stroke']} but its head is {fill}")

    # Independent arrows should not cross when a layout change can avoid it.
    by_arrow = {}
    for seg in axis_segments:
        by_arrow.setdefault(seg[0], []).append(seg)
    ok = {n for n, a in enumerate(arrows, 1) if a["meta"].get("cross-ok")}
    seen = set()
    for h in [s for s in axis_segments if s[1] == "h"]:
        for v in [s for s in axis_segments if s[1] == "v"]:
            if h[0] == v[0] or h[0] in ok or v[0] in ok:
                continue
            if h[3] + 1 < v[2] < h[4] - 1 and v[3] + 1 < h[2] < v[4] - 1:
                pair = tuple(sorted((h[0], v[0])))
                if pair not in seen:
                    seen.add(pair)
                    out.append(
                        f"arrow-crossing: arrows {pair[0]}/{pair[1]} cross at "
                        f"({v[2]:.0f},{h[2]:.0f})"
                    )

    # Icons meant to share a row/column must share it exactly.
    for n, a in enumerate(icons):
        ax, ay = _centre(a["box"])
        for b in icons[n + 1:]:
            bx, by = _centre(b["box"])
            if 0.5 < abs(ax - bx) <= NEAR_MISS:
                out.append(f"near-misaligned: {_desc(a)} / {_desc(b)} differ by "
                           f"{abs(ax - bx):.1f}px in x")
            if 0.5 < abs(ay - by) <= NEAR_MISS:
                out.append(f"near-misaligned: {_desc(a)} / {_desc(b)} differ by "
                           f"{abs(ay - by):.1f}px in y")

    # An arrow entering an icon slightly off its axis looks crooked.
    for n, a in enumerate(arrows, 1):
        pts = a["pts"]
        for end, prev in ((pts[-1], pts[-2]), (pts[0], pts[1])):
            for i in icons:
                if not _near(end, i["box"]):
                    continue
                cx, cy = _centre(i["box"])
                horizontal = abs(end[1] - prev[1]) <= 0.5
                off = abs(end[1] - cy) if horizontal else abs(end[0] - cx)
                if 0.5 < off <= NEAR_MISS:
                    out.append(f"off-axis: arrow {n} meets {_desc(i)} {off:.1f}px off its axis")

    out += _arrow_end_rules(c, boxed, groups, arrows)
    out += _focus_rule(c, boxed, groups)
    out += _detour_rule(c, boxed, arrows)
    out += _scope_rules(c, boxed, groups)
    out += _exemption_rules(c)
    out += _span_rules(c, boxed, groups, arrows)

    # Empty bands larger than the padding parameter (figures from diagram.svg() declare it).
    limit = c.max_padding
    if limit is None:
        return out
    for g in groups:
        gx, gy, gw, gh = g["box"]
        inner = [
            i["box"] for i in boxed
            if i is not g and i["role"] != "gicon" and _inside(i["box"], g["box"])
        ]
        # A span crossing this frame occupies the overlapping part of it.
        for sp in boxed:
            if sp["role"] == "span" and _inter(sp["box"], g["box"]):
                sx, sy, sw, sh = sp["box"]
                x0c, y0c = max(sx, gx), max(sy, gy)
                inner.append((x0c, y0c, min(sx + sw, gx + gw) - x0c, min(sy + sh, gy + gh) - y0c))
        inner += [(p[0], p[1], 0, 0) for a in arrows for p in a["pts"]
                  if _inside((p[0], p[1], 0, 0), g["box"])]
        if not inner:
            continue
        x0 = min(b[0] for b in inner)
        y0 = min(b[1] for b in inner)
        x1 = max(b[0] + b[2] for b in inner)
        y1 = max(b[1] + b[3] for b in inner)
        gaps = {"left": x0 - gx, "right": gx + gw - x1, "top": y0 - gy,
                "bottom": gy + gh - y1}
        # The frame's own heading is not content: measure the top gap below it.
        own = [i["box"] for i in boxed if i["role"] in ("group-label", "gicon")
               and _inside(i["box"], g["box"]) and i["box"][1] - gy < 30]
        body = [b for b in inner if b not in own]
        if own and body:
            # A heading band of HEADER px is expected; anything beyond the limit is waste.
            gaps["top"] = min(b[1] for b in body) - gy - HEADER
        text_only_skip = any(i["role"] in ("icon", "span", "span-icon", "group", "overlay")
                             and i is not g and _inter(i["box"], g["box"]) for i in boxed)
        for side, gap in gaps.items():
            # Width is wasted only when both sides are loose (a centred column under a long
            # heading legitimately leaves one side wider).
            # A text-only box (a step key, notes) whose right side alone is loose is wasted
            # width unless its heading needs it. Frames holding resources are exempt: their
            # widths are often shared with sibling frames on purpose (AZ / subnet symmetry).
            heading_r = max((o[0] + o[2] for o in own), default=gx)
            right_alone = (side == "right" and gaps["left"] <= limit and not text_only_skip
                           and heading_r < gx + gw - limit)
            if (side in ("left", "right") and min(gaps["left"], gaps["right"]) <= limit
                    and not right_alone):
                continue
            # meta pad-ok="top,bottom": the gap mirrors a row in a sibling frame on purpose.
            if side in g["meta"].get("pad-ok", "").split(","):
                continue
            if gap > limit:
                out.append(f"excess-padding: {_desc(g)} has {gap:.0f}px empty {side} "
                           f"(limit {limit:g})")
    if c.view:
        everything = [i["box"] for i in boxed] + [(p[0], p[1], 0, 0) for a in arrows
                                                 for p in a["pts"]]
        if everything:
            vx, vy, vw, vh = c.view
            right = vx + vw - max(b[0] + b[2] for b in everything)
            bottom = vy + vh - max(b[1] + b[3] for b in everything)
            # A drawn one-line title occupies the top TITLE_BAND px; measure below it.
            top = min(b[1] for b in everything) - (vy + (TITLE_BAND if c.title_band else 0))
            left = min(b[0] for b in everything) - vx
            for side, gap in (("right", right), ("bottom", bottom), ("top", top),
                              ("left", left)):
                if gap > limit:
                    out.append(f"excess-margin: {gap:.0f}px empty canvas at the {side} "
                               f"(limit {limit:g})")
    out += _gap_rule(c, boxed, groups)
    out += _even_row_rule(c, boxed, groups)
    return out


def _free_text_rules(c, measure) -> list[str]:
    """Untagged text (table cells, notes, titles) must stay in view and inside its cell."""
    out: list[str] = []
    boxes = _free_boxes(c, measure)
    cells = [i for i in c.items if i["role"] == "cell" and "box" in i]
    if c.view:
        vx, vy, vw, vh = c.view
        for text, (x, y, w, h) in boxes:
            if x < vx - 1 or x + w > vx + vw + 1:
                out.append(f"text-out-of-view: '{text[:30]}' runs past the "
                           f"{'left' if x < vx - 1 else 'right'} edge of the figure")
    # Text of a pill or note that happens to lie over a table belongs to that pill or note.
    holders = [i["box"] for i in c.items if i["role"] in ("onarrow", "overlay") and "box" in i]
    for text, (x, y, w, h) in boxes:
        cy = y + h / 2
        if any(_inside((x + w / 2, cy, 0, 0), b) for b in holders):
            continue
        home = [cl for cl in cells if cl["box"][0] - 1 <= x <= cl["box"][0] + cl["box"][2]
                and cl["box"][1] <= cy <= cl["box"][1] + cl["box"][3]]
        if home:
            cx, _, cw, _ = home[0]["box"]
            if x + w > cx + cw + 1:
                out.append(f"cell-overflow: '{text[:30]}' is {x + w - cx - cw:.0f}px wider "
                           "than its cell; wrap it, shorten it or widen the column")
    return out


def _cross(p, q, r, s) -> bool:
    """Segments p-q and r-s cross at a point strictly inside both (touching is not crossing)."""
    def orient(a, b, c):
        v = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
        return 0 if abs(v) < 0.5 else (1 if v > 0 else -1)
    return (orient(p, q, r) * orient(p, q, s) < 0) and (orient(r, s, p) * orient(r, s, q) < 0)


def _box_edges(b: Box):
    x, y, w, h = b
    corners = [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
    return list(zip(corners, corners[1:] + corners[:1]))


def _focus_rule(c, boxed, groups) -> list[str]:
    """A focus outline must enclose whole frames and components, never slice through them."""
    out: list[str] = []
    outlines = [i for i in c.items
                if i["role"] == "focus-outline" and len(i.get("outline", [])) > 1]
    solid = [i for i in boxed if i["role"] in ("icon", "label", "group-label", "overlay",
                                               "span-icon", "span-label", "note")]
    if len(outlines) > 1:
        out.append(f"focus-split: {len(outlines)} separate focus outlines; bracket the point "
                   "with one polygon (or make a second focus figure)")
    for n, f in enumerate(outlines, 1):
        pts = f["outline"]
        segs = list(zip(pts, pts[1:] + pts[:1]))
        for g in groups:
            if any(_cross(p, q, r, s) for p, q in segs for r, s in _box_edges(g["box"])):
                out.append(f"focus-cut: focus outline {n} crosses the line of {_desc(g)}; "
                           "enclose the whole frame or stay inside it")
        for i in solid:
            if any(_seg_hits(p, q, _shrink(i["box"], 1.0)) for p, q in segs):
                out.append(f"focus-cut: focus outline {n} cuts through {_desc(i)}")
    return out


def _key_circle(i, boxed) -> bool:
    """A step circle that belongs to a "How it works" key (the circle left of a key line)."""
    x, y, w, h = i["box"]
    cy = y + h / 2
    return any(k["role"] == "step-key" and abs(k["box"][1] + k["box"][3] / 2 - cy) <= 8
               and 0 <= k["box"][0] - (x + w) <= 30 for k in boxed)


def _seg_box_dist(p, q, b: Box) -> float:
    """Distance from an axis-aligned segment to a box (0 when they touch)."""
    x, y, w, h = b
    lo_x, hi_x = sorted((p[0], q[0]))
    lo_y, hi_y = sorted((p[1], q[1]))
    dx = max(x - hi_x, 0, lo_x - (x + w))
    dy = max(y - hi_y, 0, lo_y - (y + h))
    return (dx * dx + dy * dy) ** 0.5


def _span_rules(c, boxed, groups, arrows) -> list[str]:
    """Spans across twin frames, arrows into spans, and labels that drifted off their line."""
    out: list[str] = []
    for sp in [i for i in boxed if i["role"] == "span"]:
        sx, sy, sw, sh = sp["box"]
        reach: dict[str, list[tuple[float, dict]]] = {}
        for g in groups:
            gx, gy, gw, gh = g["box"]
            if not _inter(sp["box"], g["box"]) or _inside(sp["box"], g["box"]) or _inside(
                    g["box"], sp["box"]):
                continue
            depth = min(sx + sw, gx + gw) - max(sx, gx)
            reach.setdefault(g.get("label", ""), []).append((depth, g))
        for label, hits in reach.items():
            if len(hits) < 2:
                continue
            depths = [d for d, _ in hits]
            if max(depths) - min(depths) > SPAN_TOL and not sp["meta"].get("span-ok"):
                out.append(f"span-uneven: {_desc(sp)} reaches {max(depths):.0f}px into one "
                           f"'{label}' but only {min(depths):.0f}px into the other; centre the "
                           "span on the boundary between them")
        icons = [i for i in boxed if i["role"] == "span-icon" and _inside(i["box"], sp["box"])]
        # A line INTO the span names the service, so its head points at the icon (on the icon's
        # axis). Lines OUT of the span to targets in each AZ may leave from its edge.
        for n, a in enumerate(arrows, 1):
            if not a.get("markers"):
                continue
            end = a["pts"][-1]
            if _edge_dist(end, sp["box"]) > 2.0 or not icons:
                continue
            aimed = any(i["box"][0] <= end[0] <= i["box"][0] + i["box"][2]
                        or i["box"][1] <= end[1] <= i["box"][1] + i["box"][3] for i in icons)
            if not aimed:
                out.append(f"span-edge: arrow {n} points at the edge of {_desc(sp)} away from "
                           "its icon; aim it at the span's icon")
    segs = [(p, q) for a in arrows for p, q in zip(a["pts"], a["pts"][1:])]
    curves = [i for i in c.items if i["role"] == "curve"]
    for i in boxed:
        if i["role"] != "onarrow" or curves or _key_circle(i, boxed):
            continue
        reach = 0.0 if i["meta"].get("step") else LABEL_REACH  # a step circle sits ON its line
        near = min((_seg_box_dist(p, q, i["box"]) for p, q in segs), default=None)
        if near is not None and near > reach:
            what = "step circle" if reach == 0 else "label"
            out.append(f"label-far: {what} {_desc(i)} is {near:.0f}px from the nearest line "
                       f"(max {reach:g}); put it on/beside the line it names")
    return out


def exemptions(c) -> list[tuple[str, str]]:
    """(declaration, element description) for every ``*-ok`` the figure declares."""
    found = []
    for i in c.items:
        for key in i["meta"]:
            if key.endswith("-ok"):
                found.append((key, _desc(i) if "box" in i else i["role"]))
    return found


def _exemption_rules(c) -> list[str]:
    out = []
    found = exemptions(c)
    for key, where in found:
        if key not in EXEMPTIONS:
            out.append(f"unknown-exemption: '{key}' on {where} is not a declaration the checks "
                       f"read ({', '.join(EXEMPTIONS)}); fix the layout instead")
    for i in c.items:
        for key in REASONED:
            why = i["meta"].get(key)
            if why is not None and (len(why.strip()) < 8 or why.strip().lower() in ("1", "true")):
                where = _desc(i) if "box" in i else i["role"]
                out.append(f"exemption-no-reason: '{key}' on {where} needs a reason "
                           f"(meta={{'{key}': 'why this is right'}}), not '{why}'")
    known = [f for f in found if f[0] in EXEMPTIONS]
    if len(known) > MAX_EXEMPTIONS:
        out.append(f"exemption-overuse: {len(known)} declared exemptions (max {MAX_EXEMPTIONS}): "
                   + ", ".join(sorted({k for k, _ in known}))
                   + "; each one hides a fault the checks found -- move the elements instead")
    return out


def _regional(group) -> bool:
    """A frame that stands for a Region or something inside one, judged by its icon or name."""
    kind = group["meta"].get("frame", "").lower()
    if kind in ("region", "vpc", "az", "subnet", "public_subnet", "private_subnet"):
        return True
    name = group.get("label", "").lower()
    words = re.split(r"[\s（）()・/,]+", name)
    return any(w in REGIONAL_FRAMES for w in words) or any(
        n in name for n in REGIONAL_FRAMES if not n.isascii()) or bool(
        re.search(r"\b(?:[a-z]{2}-[a-z]+-\d|az\s*[a-z0-9])\b", name))


def _scope_rules(c, boxed, groups) -> list[str]:
    """Facts a frame states about what is inside it, and step numbering."""
    out: list[str] = []
    for i in boxed:
        official = i["meta"].get("icon", "").split(":", 1)[-1]
        if i["role"] not in ("icon", "span-icon") or official not in GLOBAL_SERVICES:
            continue
        for g in groups:
            if _inside(i["box"], g["box"]) and _regional(g) and not i["meta"].get("scope-ok"):
                out.append(f"global-in-region: {_desc(i)} ({official}) is a global service but "
                           f"sits inside {_desc(g)}; place it in the AWS Cloud frame outside "
                           "every Region")
                break
    for i in boxed:
        kind, _, official = i["meta"].get("icon", "").partition(":")
        if i["role"] not in ("icon", "span-icon") or kind not in ("service", "resource"):
            continue
        if not official.startswith(("Amazon ", "AWS ")) or official.startswith(ON_PREMISES_OK):
            continue
        for g in groups:
            name = g.get("label", "").lower()
            if (_inside(i["box"], g["box"]) and any(w in name for w in ON_PREMISES_FRAMES)
                    and not i["meta"].get("scope-ok")):
                out.append(f"aws-on-premises: {_desc(i)} ({official}) is an AWS managed service "
                           f"but sits inside {_desc(g)}; draw the on-premises source (database, "
                           "file server) there and the AWS service in the AWS Cloud")
                break
    clouds = [g for g in groups if any(w in g.get("label", "").lower() for w in CLOUD_FRAMES)]
    subnets = [g for g in groups if re.search(r"subnet|サブネット", g.get("label", ""), re.I)
               or g["meta"].get("frame", "").endswith("subnet")]
    for i in boxed:
        kind, _, official = i["meta"].get("icon", "").partition(":")
        if i["role"] not in ("icon", "span-icon") or kind not in ("service", "resource"):
            continue
        if i["meta"].get("scope-ok") or not official.startswith(("Amazon ", "AWS ")):
            continue
        if clouds and not any(_inside(i["box"], g["box"]) for g in clouds) and not any(
                _inter(i["box"], g["box"]) for g in clouds) and not official.startswith(
                ON_PREMISES_OK):
            out.append(f"aws-outside-cloud: {_desc(i)} ({official}) is an AWS service drawn "
                       "outside the AWS Cloud frame; move it inside")
        name = i.get("label", "")
        if any(v in name.lower() for v in THIRD_PARTY) and not any(
                v in official.lower() for v in THIRD_PARTY):
            out.append(f"vendor-icon: {_desc(i)} names a third-party product but is drawn with "
                       f"the AWS icon '{official}'; use a generic icon (server, SaaS) and its name")
        if (kind == "service" and name.isascii() and name.strip() and name != official
                and not name.startswith(("Amazon", "AWS", "Elastic", "Application", "Network"))):
            out.append(f"short-name: {_desc(i)} is named '{name}'; use the official name "
                       f"('{official}' or its common form, e.g. 'Amazon S3') in the figure")
        if official.startswith(NOT_IN_SUBNET):
            for g in subnets:
                if _inside(i["box"], g["box"]):
                    out.append(f"managed-in-subnet: {_desc(i)} ({official}) does not run in a "
                               f"subnet but sits inside {_desc(g)}; place it in the Region, "
                               "outside the VPC (draw a VPC endpoint if the path is private)")
                    break
    keys = [g["box"] for g in groups if any(i["role"] == "step-key" and _inside(i["box"], g["box"])
                                           for i in boxed)]
    drawn: dict[str, int] = {}
    for i in boxed:
        n = i["meta"].get("step", "")
        if (n and not any(_inside(i["box"], k) for k in keys) and not _key_circle(i, boxed)
                and not i["meta"].get("step-ok")):
            drawn[n] = drawn.get(n, 0) + 1
    for n, count in sorted(drawn.items()):
        if count > 1:
            out.append(f"step-duplicate: step {n} is drawn {count} times; give each line its own "
                       "number (declare meta={'step-ok': '1'} only for one step on parallel lines)")
    content = [i for i in boxed if i["role"] in ("icon", "span-icon", "overlay", "cell", "state",
                                                  "label", "span-label")]
    spans = [i for i in boxed if i["role"] == "span"]
    for g in groups:
        name = g.get("label", "")
        if not re.search(r"subnet|サブネット|\baz\b|availability zone|vpc", name, re.I):
            continue
        if g["meta"].get("empty-ok"):
            continue
        # Content inside, a span across it, or a resource mounted on its line (IGW on a VPC).
        has = any(_inside(i["box"], g["box"]) for i in content) or any(
            _inter(sp["box"], g["box"]) for sp in spans) or any(
            i["role"] == "icon" and _inter(i["box"], g["box"]) for i in boxed)
        if not has:
            out.append(f"empty-frame: {_desc(g)} holds nothing; put the resource that lives "
                       "there inside it, or drop the frame")
    ins: dict[int, int] = {}
    outs: dict[int, int] = {}
    nodes = [i for i in boxed if i["role"] in ("icon", "span-icon", "span")]
    def reach(i):
        # An arrow may leave below the name lines (edge(below=...)): the icon plus its labels.
        x, y, w, h = i["box"]
        below = [lb["box"] for lb in boxed if lb["role"] in ("label", "span-label")
                 and lb["box"][1] >= y + h - 1 and lb["box"][1] - (y + h) <= 30
                 and abs(lb["box"][0] + lb["box"][2] / 2 - (x + w / 2)) <= 4]
        bottom = max([y + h] + [b[1] + b[3] for b in below])
        # Nothing else may sit in the band an arrow leaves through, so allow the edge() gap.
        return (x, y, w, bottom - y + (20 if below else 0))

    reaches = {id(i): reach(i) for i in nodes}
    for a in [x for x in c.items if "pts" in x and x["role"] == "arrow"]:
        head, tail = a["pts"][-1], a["pts"][0]
        both = len(a.get("markers", [])) == 2
        for i in nodes:
            r = reaches[id(i)]
            if _near(head, r) or (i["role"] == "span" and _edge_dist(head, r) <= 8):
                ins[id(i)] = ins.get(id(i), 0) + 1
                if both:
                    outs[id(i)] = outs.get(id(i), 0) + 1
            if _near(tail, r) or (i["role"] == "span" and _edge_dist(tail, r) <= 8):
                outs[id(i)] = outs.get(id(i), 0) + 1
    touched = {k for k, v in ins.items() if v} | {k for k, v in outs.items() if v}
    real = [i for i in nodes if i["role"] == "icon"]
    if any(ins.values()) or any(outs.values()):
        lonely = [i for i in real if id(i) not in touched]
        def support_box(i):
            # A frame whose resources (two or more) are all unconnected: "Security and monitoring".
            for g in groups:
                inside = [j for j in real if _inside(j["box"], g["box"])]
                if (_inside(i["box"], g["box"]) and len(inside) >= 2
                        and all(id(j) not in touched for j in inside)):
                    return True
            return False
        counted = [i for i in lonely if not support_box(i) and not i["meta"].get("scope-ok")]
        if len(counted) >= 2:
            out.append("orphan-icon: " + ", ".join(f"'{i.get('label', '')}'" for i in counted[:6])
                       + f" ({len(counted)}) take part in no arrow; connect them, or group "
                       "supporting services in one frame")
    seen = set()
    for i in nodes:
        official = i["meta"].get("icon", "").split(":", 1)[-1] or i.get("label", "")
        if not any(k in official for k in PASS_THROUGH) or i["meta"].get("dead-end-ok"):
            continue
        def same(a, b):
            return " ".join(a.get("label", "").split()) == " ".join(b.get("label", "").split())
        group_ids = [id(x) for x in nodes if same(x, i)
                     and (_inside(x["box"], i["box"]) or _inside(i["box"], x["box"]))]
        n_in = sum(ins.get(g, 0) for g in group_ids)
        n_out = sum(outs.get(g, 0) for g in group_ids)
        key = tuple(sorted(group_ids))
        if n_in and not n_out and key not in seen:
            seen.add(key)
            out.append(f"dead-end: {_desc(i)} receives {n_in} arrow(s) but forwards none; "
                       "draw where it sends the traffic")
    # Where each resource's first name line sits relative to its icon.
    icons = [i for i in boxed if i["role"] == "icon"]
    names = [i for i in boxed if i["role"] == "label"]
    sides = {}
    for ic in icons:
        x, y, w, h = ic["box"]
        cx = x + w / 2
        best = None
        full = ic.get("label", "")
        for lb in names:
            if not lb.get("label") or not full.startswith(lb["label"]):
                continue
            lx, ly, lw, lh = lb["box"]
            d = max(lx - (x + w), x - (lx + lw), 0) + max(ly - (y + h), y - (ly + lh), 0)
            if d <= 30 and (best is None or d < best[0]):
                best = (d, lb)
        if best is None:
            continue
        lx, ly, lw, lh = best[1]["box"]
        lcx = lx + lw / 2
        if ly >= y + h - 2:
            side = "below"
        elif ly + lh <= y + 2:
            side = "above"
        else:
            side = "right" if lcx > cx else "left"
        sides.setdefault(side, []).append(ic.get("label", ""))
    total = sum(len(v) for v in sides.values())
    minority = total - max((len(v) for v in sides.values()), default=0)
    # Four sides is always a mess; three is fine when the odd ones out are a few exceptions.
    mixed = len(sides) >= 4 or (len(sides) == 3 and total and minority / total > 0.4)
    if mixed and not any(g["meta"].get("sides-ok") for g in groups):
        summary = "; ".join(f"{k}: {', '.join(v[:3])}" for k, v in sorted(sides.items()))
        out.append(f"label-side-mixed: resource names sit {len(sides)} different ways ({summary}); "
                   "put names on one side (below) and use a second side only where a line needs "
                   "the room")
    roles = {" ".join(i.get("text", {}).get("s", "").split()) for i in names}
    for i in boxed:
        if i["role"] != "onarrow" or i["meta"].get("step"):
            continue
        txt = " ".join(i.get("label", "").split())
        if txt and txt in roles:
            out.append(f"caption-repeats-role: the line label '{txt}' repeats a resource's role "
                       "line; drop one of them or say what flows on the line")
    limit = c.max_padding or MAX_PADDING
    for ov in [i for i in boxed if i["role"] == "overlay"]:
        ox, oy, ow, oh = ov["box"]
        inner = [t for t in boxed if t["role"] == "legend-text" and _inside(t["box"], ov["box"])]
        if not inner:
            continue
        rest = [i["box"] for i in boxed if i["role"] in ("group", "icon", "span")
                and not _inter(i["box"], ov["box"])]
        if ov.get("label") in ("Legend", "凡例"):
            holder = [g for g in groups if _inside(ov["box"], g["box"])]
            if holder:
                out.append(f"legend-in-frame: {_desc(ov)} sits inside {_desc(holder[-1])}; "
                           "place the legend outside every frame")
        if ov.get("label") in ("Legend", "凡例") and rest:
            # Distance to the drawing as a whole (its bounding box), so a legend tucked under
            # the left column of a wide figure is not judged against one far-off frame.
            bx0 = min(b[0] for b in rest)
            by0 = min(b[1] for b in rest)
            bx1 = max(b[0] + b[2] for b in rest)
            by1 = max(b[1] + b[3] for b in rest)
            dx = max(bx0 - (ox + ow), ox - bx1, 0)
            dy = max(by0 - (oy + oh), oy - by1, 0)
            nearest = (dx * dx + dy * dy) ** 0.5
            if nearest > 2 * limit:
                out.append(f"legend-far: {_desc(ov)} is {nearest:.0f}px from the drawing "
                           f"(max {2 * limit:g}); put it next to what it explains")
        right = max(t["box"][0] + t["box"][2] for t in inner)
        # Note boxes laid out as a grid share one width on purpose (three or more alike).
        twins = sum(1 for o in boxed if o["role"] == "overlay" and abs(o["box"][2] - ow) < 0.5)
        grid = ov.get("label") not in ("Legend", "凡例") and twins >= 3
        if ox + ow - right > limit and not ov["meta"].get("pad-ok") and not grid:
            out.append(f"legend-wide: {_desc(ov)} leaves {ox + ow - right:.0f}px empty at the "
                       f"right of its text (limit {limit:g}); size the box to its text")
    nums = sorted({int(n) for n in (i["meta"].get("step", "") for i in c.items) if n.isdigit()})
    missing = [n for n in range(1, max(nums, default=0) + 1) if n not in nums]
    if missing:
        out.append(f"step-sequence: step number(s) {missing} are missing from 1..{max(nums)}; "
                   "number the steps you draw without gaps")
    return out


def _detour_rule(c, boxed, arrows) -> list[str]:
    """Arrows should take the short way: few corners, length close to the distance covered."""
    out: list[str] = []
    legend = [i["box"] for i in boxed if i["role"] == "legend"]
    for n, a in enumerate(arrows, 1):
        pts = a["pts"]
        if len(pts) < 3 or a["meta"].get("route-ok") or a.get("diag"):
            continue
        if any(_inside((p[0], p[1], 0, 0), lb) for p in pts for lb in legend):
            continue
        bends = 0
        for (x0, y0), (x1, y1), (x2, y2) in zip(pts, pts[1:], pts[2:]):
            if abs((x1 - x0) * (y2 - y1) - (y1 - y0) * (x2 - x1)) > 0.5:
                bends += 1
        length = sum(abs(q[0] - p[0]) + abs(q[1] - p[1]) for p, q in zip(pts, pts[1:]))
        direct = abs(pts[-1][0] - pts[0][0]) + abs(pts[-1][1] - pts[0][1])
        if bends > MAX_BENDS:
            out.append(f"detour: arrow {n} bends {bends} times (max {MAX_BENDS}); move the "
                       "ends onto a shared row or column instead of routing around")
        elif length > DETOUR_RATIO * direct + DETOUR_SLACK:
            out.append(f"detour: arrow {n} is {length:.0f}px long to cover {direct:.0f}px; "
                       "place its ends closer or declare meta={'route-ok': '1'}")
    return out


def _node_boxes(boxed) -> list[tuple[dict, Box]]:
    """Each icon with the name/role lines drawn next to it, as one box."""
    labels = [i["box"] for i in boxed if i["role"] == "label"]
    out = []
    for i in boxed:
        if i["role"] != "icon":
            continue
        x, y, w, h = i["box"]
        x0, y0, x1, y1 = x, y, x + w, y + h
        cx = x + w / 2
        for lx, ly, lw, lh in labels:
            below_or_above = abs(lx + lw / 2 - cx) < 2 and -60 < ly - (y + h) < 40
            beside = ly < y + h and ly + lh > y and (abs(lx - x - w) < 12 or abs(lx + lw - x) < 12)
            if below_or_above or beside:
                x0, y0 = min(x0, lx), min(y0, ly)
                x1, y1 = max(x1, lx + lw), max(y1, ly + lh)
        out.append((i, (x0, y0, x1 - x0, y1 - y0)))
    return out


def _even_row_rule(c, boxed, groups) -> list[str]:
    """A row of 3+ resources in one frame that no arrow links (a catalogue row such as
    "Security and operations") must be evenly spaced: its clear gaps may differ by EVEN_TOL px.
    """
    out: list[str] = []
    nodes = _node_boxes(boxed)
    ends = [p for a in c.items for p in ((a.get("pts") or [None])[0], (a.get("pts") or [None])[-1])
            if p is not None]

    def linked(box):
        return any(_near(e, box) for e in ends)

    def innermost(pt):
        hit = [g for g in groups if _inside((pt[0], pt[1], 0, 0), g["box"], 0)]
        return min(hit, key=lambda g: g["box"][2] * g["box"][3]) if hit else None

    rows: dict[tuple, list] = {}
    for n, nb in nodes:
        cx, cy = _centre(n["box"])
        frame = innermost((cx, cy))
        if frame is None or frame["meta"].get("gap-ok") or linked(nb):
            continue
        rows.setdefault((id(frame), round(cy)), []).append((cx, nb))
    for (_, cy), members in rows.items():
        if len(members) < 3:
            continue
        members.sort(key=lambda m: m[0])
        boxes = [m[1] for m in members]
        gaps = [b[0] - (a[0] + a[2]) for a, b in zip(boxes, boxes[1:])]
        pitch = [b[0] - a[0] for a, b in zip(members, members[1:])]
        # Even icon pitch (centres) or even clear gaps both read as an even row.
        if max(gaps) - min(gaps) > EVEN_TOL and max(pitch) - min(pitch) > EVEN_TOL:
            out.append(f"uneven-row: {len(boxes)} unlinked resources at y={cy} have clear gaps "
                       f"{', '.join(f'{g:.0f}' for g in gaps)}px (spread > {EVEN_TOL:g}); "
                       "space them evenly")
    return out


def _gap_rule(c, boxed, groups) -> list[str]:
    """Neighbouring resources must not sit further apart than the frame padding warrants.

    Padding and spacing are one decision: a tight frame around widely spaced icons looks
    unbalanced. The clear space between neighbours in one row/column (icon + label boxes) may
    exceed max_gap only by the width of what sits between them (a pill, a step, a label).
    """
    limit = c.max_gap
    if limit is None:
        return []
    out: list[str] = []
    nodes = _node_boxes(boxed)
    between_roles = ("onarrow", "label", "overlay", "span-label")

    def innermost(pt):
        hit = [g for g in groups if _inside((pt[0], pt[1], 0, 0), g["box"], 0)]
        return min(hit, key=lambda g: g["box"][2] * g["box"][3]) if hit else None

    for a, ab in nodes:
        acx, acy = _centre(a["box"])
        frame = innermost((acx, acy))
        if frame is not None and frame["meta"].get("gap-ok"):
            continue
        for axis in ("h", "v"):
            same = [(b, bb) for b, bb in nodes if b is not a and (
                abs(_centre(b["box"])[1] - acy) < 0.5 if axis == "h"
                else abs(_centre(b["box"])[0] - acx) < 0.5)]
            ahead = [(b, bb) for b, bb in same if (
                _centre(b["box"])[0] > acx if axis == "h" else _centre(b["box"])[1] > acy)]
            if not ahead:
                continue
            b, bb = min(ahead, key=lambda n: _centre(n[0]["box"])[0 if axis == "h" else 1])
            if innermost(_centre(b["box"])) is not frame:
                continue
            if axis == "h":
                g0, g1 = ab[0] + ab[2], bb[0]
                lo, hi = max(ab[1], bb[1]), min(ab[1] + ab[3], bb[1] + bb[3])
                band = (g0, min(ab[1], bb[1]), g1 - g0, max(ab[3], bb[3]))
            else:
                g0, g1 = ab[1] + ab[3], bb[1]
                lo, hi = max(ab[0], bb[0]), min(ab[0] + ab[2], bb[0] + bb[2])
                band = (min(ab[0], bb[0]), g0, max(ab[2], bb[2]), g1 - g0)
            gap = g1 - g0
            if gap <= limit or hi <= lo:
                continue
            # A sub-frame (or a span such as a namespace band) between them is structure.
            spans = [i for i in boxed if i["role"] == "span"]
            if any(_inter(g["box"], band) and g is not frame and not _inside(band, g["box"])
                   for g in groups + spans):
                continue
            # So is a row squeezed between frames above and below it (columns are occupied).
            def span_overlap(g):
                gx, gy, gw, gh = g["box"]
                lo2, hi2 = (gx, gx + gw) if axis == "h" else (gy, gy + gh)
                return min(hi2, g1) - max(lo2, g0)
            cover = [g["box"] for g in groups
                     if g is not frame and (frame is None or _inside(g["box"], frame["box"]))
                     and span_overlap(g) >= 0.5 * gap]
            # Nodes of another column standing above and below the row occupy it as well.
            cover += [nb for n2, nb in nodes if n2 is not a and n2 is not b
                      and innermost(_centre(n2["box"])) is frame
                      and span_overlap({"box": nb}) >= min(0.5 * gap, nb[2] if axis == "h"
                                                            else nb[3]) * 0.9]
            if axis == "h":
                before = any(b[1] + b[3] <= band[1] for b in cover)
                after = any(b[1] >= band[1] + band[3] for b in cover)
            else:
                before = any(b[0] + b[2] <= band[0] for b in cover)
                after = any(b[0] >= band[0] + band[2] for b in cover)
            if before and after:
                continue
            used = sum(i["box"][2] if axis == "h" else i["box"][3] for i in boxed
                       if i["role"] in between_roles and _inside(i["box"], band, 1))
            # An arrow crossing between them needs clearance on both sides of its line.
            for arr in c.items:
                pts = arr.get("pts") or []
                for p, q in zip(pts, pts[1:]):
                    across = (abs(p[0] - q[0]) < 0.5 and g0 < p[0] < g1) if axis == "h" else (
                        abs(p[1] - q[1]) < 0.5 and g0 < p[1] < g1)
                    lo3, hi3 = sorted((p[1], q[1]) if axis == "h" else (p[0], q[0]))
                    blo, bhi = (band[1], band[1] + band[3]) if axis == "h" else (
                        band[0], band[0] + band[2])
                    if across and lo3 <= blo and hi3 >= bhi:
                        used += CROSS_CLEAR
                        break
            if gap - used > limit:
                out.append(f"excess-gap: {_desc(a)} and {_desc(b)} are {gap:.0f}px apart "
                           f"({'row' if axis == 'h' else 'column'}; limit {limit:g}, "
                           "in proportion to the padding)")
    return out
