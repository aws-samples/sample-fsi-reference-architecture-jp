"""Build AWS architecture diagrams as one coordinate-based SVG string.

- Icons come from the user's AWS Architecture Icons Asset Package (see icons.py)
  and are inlined as vector shapes, so PowerPoint "Convert to Shape" keeps them.
- No <image>, <mask> or <filter>: those are lost or flattened when converted to
  PowerPoint shapes. focus() therefore dims with one even-odd path.
- Colors, fonts and group styles come from a theme TOML (assets/themes/default.toml,
  overridable with use_theme()).

Usual pattern: draw one base diagram in a function ``base(k, sub)`` and derive
per-topic figures with focus() and role-line overrides. Drawing conventions are in
references/style-guide.md.
"""

from __future__ import annotations

import html as _html
import re
import tomllib
from pathlib import Path
from typing import NamedTuple

import icons as _icons

HERE = Path(__file__).resolve().parent
THEMES = HERE.parent / "assets" / "themes"

C: dict[str, str] = {}  # colors; filled from the theme, mutated in place
FONT: dict = {}
LINE: dict = {}
GROUPS: dict[str, dict] = {}
LAYOUT: dict = {}


# ------------------------------------------------------------------ theme
def _merge(a: dict, b: dict) -> dict:
    out = dict(a)
    for k, v in b.items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def _theme_file(name: str) -> Path:
    p = Path(name).expanduser()
    if p.suffix == ".toml":
        return p
    for d in (_icons.config_dir() / "themes", THEMES):
        if (d / f"{name}.toml").is_file():
            return d / f"{name}.toml"
    raise FileNotFoundError(
        f"theme '{name}' not found in {_icons.config_dir() / 'themes'} or {THEMES}"
    )


def use_theme(name: str = "default") -> None:
    """Load a theme over the bundled default. ``name`` = theme name or .toml path."""
    with (THEMES / "default.toml").open("rb") as f:
        th = tomllib.load(f)
    if name != "default":
        with _theme_file(name).open("rb") as f:
            th = _merge(th, tomllib.load(f))
    for target, key in ((C, "colors"), (FONT, "font"), (LINE, "line"), (GROUPS, "groups"),
                        (LAYOUT, "layout")):
        target.clear()
        target.update(th.get(key, {}))


def dash(on: bool = True) -> str:
    """Dashed-stroke attribute: dashed = only some servers / only under a condition."""
    return f' stroke-dasharray="{LINE["dash"]}"' if on else ""


use_theme(_icons.load_config().get("theme", "default"))


# ------------------------------------------------------------------ basics
def esc(s: str) -> str:
    """Escape text you did not write yourself (customer text, file content).

    Drawing functions embed strings as-is so that <tspan> etc. can be used.
    """
    return _html.escape(str(s), quote=True)


_NARROW = set("ijlrtfI.,:;'|!()[] -/")
_WIDE = set("mwMW@%")


def _char_em(ch: str) -> float:
    if ord(ch) >= 0x2E80:
        return 1.12  # East Asian full width
    if ch in _NARROW:
        return 0.34
    if ch in _WIDE:
        return 0.95
    if ch.isupper() or ch.isdigit():
        return 0.72
    return 0.59


def text_width(s: str, size: float, bold: bool = False) -> float:
    """Estimated rendered width by character class (within about +-10% of Cairo for Latin).

    render.py re-measures every text with Cairo and Pango before checking the layout; this
    estimate only sizes boxes at build time, so it errs slightly wide.
    """
    return size * sum(_char_em(ch) for ch in s) * (1.04 if bold else 1.0)


def _plain(s: str) -> str:
    return _html.unescape(re.sub(r"<[^>]+>", "", str(s)))


def _bx(x, y, w, h, role, name="") -> str:
    """Layout tag read back by layout.lint()."""
    nm = f' data-name="{esc(_plain(name))[:60]}"' if name else ""
    return f' data-role="{role}" data-box="{x:.1f} {y:.1f} {w:.1f} {h:.1f}"{nm}'


def _data(meta: dict[str, object] | None = None, **values: object) -> str:
    """Safe ``data-*`` attributes used by layout and semantic audit tools."""
    merged = dict(meta or {})
    merged.update({key: value for key, value in values.items() if value is not None})
    out = []
    for key, value in merged.items():
        key = key.replace("_", "-")
        if not re.fullmatch(r"[a-z][a-z0-9-]*", key):
            raise ValueError(f"invalid data attribute name: {key!r}")
        if key in {"role", "box", "pts", "diag", "name"}:
            raise ValueError(f"reserved data attribute name: {key!r}")
        out.append(f' data-{key}="{esc(str(value))}"')
    return "".join(out)


def icon(
    spec: str,
    x: float,
    y: float,
    s: float = 32,
    role: str = "icon",
    name: str = "",
    boundary: str | None = None,
    meta: dict[str, object] | None = None,
) -> str:
    """Official icon as vector shapes.

    ``boundary`` declares the exact group label whose line this resource is
    intentionally mounted on (for example, an Internet Gateway on ``VPC``).
    ``meta`` may declare ``key``, ``member_of``, ``align``, ``distribute``,
    ``centre_in`` and ``symmetry`` for machine-checkable layout constraints.
    """
    attrs = _data(meta, boundary=boundary)
    found = _icons.resolve(spec)
    attrs += f' data-icon="{esc(found.kind)}:{esc(found.name)}"'
    return (
        f"<g{_bx(x, y, s, s, role, name or spec)}{attrs}>"
        f"{_icons.vector(spec, x, y, s)}</g>"
    )


def t(x, y, s, size=None, color=None, bold=False, anchor=None, role=None) -> str:
    """Text. anchor = "middle" / "end". role tags it for layout.lint()."""
    size = size or FONT["role"]
    b = ' font-weight="bold"' if bold else ""
    a = f' text-anchor="{anchor}"' if anchor else ""
    tag = ""
    if role:
        w = text_width(_plain(s), size)
        x0 = x - w / 2 if anchor == "middle" else x - w if anchor == "end" else x
        tag = _bx(x0, y - size * 0.82, w, size * 1.05, role, s)
    return f'<text x="{x:g}" y="{y:g}" font-size="{size:g}" fill="{color or C["ink"]}"{b}{a}{tag}>{s}</text>'  # noqa: E501


# Fixed words the helpers write themselves. A figure whose own text is Japanese gets the
# Japanese word, so an English "How it works" never appears in a Japanese document.
WORDS = {
    "steps": ("How it works", "処理の流れ"),
    "legend": ("Legend", "凡例"),
    "dashed": ("Dashed: only some servers", "破線：一部のサーバーのみ"),
    "boundary": ("Outage window boundary", "停止枠の境界"),
}
_CJK = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uff00-\uffef]")


def is_japanese(*texts) -> bool:
    """True when any of the texts (strings or nested sequences of strings) has Japanese."""
    for x in texts:
        if isinstance(x, str):
            if _CJK.search(x):
                return True
        elif isinstance(x, (list, tuple)) and is_japanese(*x):
            return True
    return False


def fixed_word(key: str, *context) -> str:
    """The fixed word `key` in the language of `context` (the figure's own labels)."""
    return WORDS[key][1 if is_japanese(*context) else 0]


def svg(title: str, body: str, width: float, height: float, label: str | None = None,
        max_padding: float | None = None, max_gap: float | None = None,
        show_title: bool = False) -> str:
    """Whole <svg>. title = the point of the figure; it becomes the accessible name.

    The title is NOT drawn by default: in a document the figure's caption goes below the figure
    (HTML <figcaption>, a paper's "Figure 1."), and an SVG without a built-in title is easier to
    reuse. show_title=True draws it as one line at the top, only when the user asks for it.
    max_padding / max_gap override the theme's [layout] values for this figure only.
    """
    limit = max_padding if max_padding is not None else LAYOUT.get("max_padding", 40)
    gap = max_gap if max_gap is not None else LAYOUT.get("max_gap", 2 * limit)
    return (
        f'<svg viewBox="0 0 {width:g} {height:g}" width="{width:g}" height="{height:g}" '
        f'xmlns="http://www.w3.org/2000/svg" role="img" font-family="{FONT["family"]}" '
        f'data-max-padding="{limit:g}" data-max-gap="{gap:g}" '
        + ('data-title-band="1" ' if show_title and title else "")
        + f'aria-label="{esc(label or title)}">'
        + (t(0, 16, title, FONT["title"], C["ink"], True) if show_title and title else "")
        + body
        + "</svg>"
    )


def translate(dx: float, dy: float, body: str) -> str:
    """Move a group of parts (layout adjustment)."""
    return f'<g data-role="move" transform="translate({dx:g},{dy:g})">{body}</g>'


# ------------------------------------------------------------------ resources
def node(
    cx,
    cy,
    icon_name,
    name,
    role="",
    sz=40,
    side="below",
    bg=None,
    role_color=None,
    name_size=None,
    role_size=None,
    line_h=12.5,
    boundary=None,
    meta=None,
) -> str:
    """One resource = one icon + its name. Not boxed (boxes are for group()).

    name: resource type; "\\n" wraps and every name line stays bold.
    role: last line, regular/grey; role_color makes it bold in that color (overlay point).
    side: "below" / "above" / "left" / "right" / "right_below" / "left_below"
          (the last two for icons sitting on a boundary line).
    bg:   fill under the icon to hide a line passing behind it (use the area's fill).
    boundary: exact group label whose line the icon intentionally straddles.
    """
    name_size, role_size = name_size or FONT["name"], role_size or FONT["role"]
    out = (
        f'<rect x="{cx - sz / 2:g}" y="{cy - sz / 2:g}" width="{sz:g}" height="{sz:g}" fill="{bg}"/>'  # noqa: E501
        if bg
        else ""
    )
    out += icon(
        icon_name,
        cx - sz / 2,
        cy - sz / 2,
        sz,
        name=name.replace("\n", " "),
        boundary=boundary,
        meta=meta,
    )
    lines = [(s, True) for s in name.split("\n")] + ([(role, False)] if role else [])
    n = len(lines)
    x, y0, anc = {
        "below": (cx, cy + sz / 2 + 13, "middle"),
        "above": (cx, cy - sz / 2 - 6 - line_h * (n - 1), "middle"),
        "left": (cx - sz / 2 - 6, cy + 4 - line_h * (n - 1) / 2, "end"),
        "right": (cx + sz / 2 + 6, cy + 4 - line_h * (n - 1) / 2, None),
        "right_below": (cx + sz / 2 + 6, cy + sz / 2 + 2, None),
        "left_below": (cx - sz / 2 - 6, cy + sz / 2 + 2, "end"),
    }[side]
    for i, (s, is_name) in enumerate(lines):
        if is_name:
            out += t(x, y0 + line_h * i, s, name_size, C["ink"], True, anc, "label")
        else:
            out += t(
                x,
                y0 + line_h * i,
                s,
                role_size,
                role_color or C["line"],
                role_color is not None,
                anc,
                "label",
            )
    return out


def card(
    x,
    y,
    w,
    h,
    icon_name,
    title,
    sub="",
    stroke=None,
    fill="#fff",
    dashed=False,
    sw=1.3,
    isz=22,
    subc=None,
    pad=4,
    title_size=9.6,
    sub_size=None,
    meta=None,
) -> str:
    """Box with an icon at top-left. Use only to contain other resources.

    pad: 3-4 for resource icons, 0 for service icons (flush to the corner).
    sub: second line(s); subc makes them bold in that color.
    """
    sub_size = sub_size or FONT["role"]
    out = (
        f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" fill="{fill}" '
        f'stroke="{stroke or C["ink"]}" stroke-width="{sw:g}"{dash(dashed)}'
        f'{_bx(x, y, w, h, "group", title)}{_data(meta)}/>'
        + icon(icon_name, x + pad, y + pad, isz, "gicon")
        + t(x + isz + pad + 6, y + pad + 12, title, title_size, C["ink"], True, role="group-label")
    )
    for i, line in enumerate(sub.split("\n") if sub else []):
        out += t(
            x + isz + pad + 6,
            y + pad + 25 + 12 * i,
            line,
            sub_size,
            subc or C["line"],
            subc is not None,
            role="group-label",
        )
    return out


def instance_box(
    x,
    y,
    role,
    vol_role,
    w=180,
    h=114,
    dashed=False,
    role_color=None,
    stroke=None,
    title="EC2 instance",
    vol_title="EBS volume",
    fill="#fff",
    icon_name="r_instance",
    vol_icon="r_volume",
) -> str:
    """A container resource (e.g. an EC2 instance) with one attached resource centred inside."""
    stroke = stroke or C["compute"]
    inner_top = y + 33
    content_h = 28 + 13 + 12.5 + 4
    cy = inner_top + (y + h - inner_top - content_h) / 2 + 14
    return (
        f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" fill="{fill}" stroke="{stroke}" '
        f'stroke-width="1.5"{dash(dashed)}{_bx(x, y, w, h, "group", title)}/>'
        + icon(icon_name, x + 4, y + 4, 22, "gicon")
        + t(x + 32, y + 16, title, FONT["name"], C["ink"], True, role="group-label")
        + t(
            x + 32,
            y + 29,
            role,
            FONT["role"],
            role_color or C["line"],
            role_color is not None,
            role="group-label",
        )
        + node(x + w / 2, cy, vol_icon, vol_title, vol_role, 28)
    )


def span_box(
    x,
    y,
    w,
    h,
    icon_name,
    title,
    sub="",
    stroke=None,
    fill="none",
    isz=40,
    meta=None,
) -> str:
    """Managed service spanning child groups (for example, one ALB across AZ subnets).

    Unlike group(), this box may intentionally cross child frame boundaries. It must still fit
    inside the parent frame and defaults to transparent so child scope remains visible. Keep it
    below every child-frame heading. The service icon is centred; title may contain ``\\n``.
    """
    stroke = stroke or C["network"]
    cx = x + w / 2
    out = (
        f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" fill="{fill}" '
        f'stroke="{stroke}" stroke-width="1.5"'
        f'{_bx(x, y, w, h, "span", title)}{_data(meta)}/>'
        + icon(icon_name, cx - isz / 2, y + 10, isz, "span-icon", title.replace("\n", " "))
    )
    lines = title.split("\n")
    for i, line in enumerate(lines):
        out += t(
            cx,
            y + 10 + isz + 15 + 12 * i,
            line,
            FONT["name"],
            C["ink"],
            True,
            "middle",
            "span-label",
        )
    if sub:
        out += t(
            cx,
            y + 10 + isz + 15 + 12 * len(lines),
            sub,
            FONT["role"],
            C["line"],
            anchor="middle",
            role="span-label",
        )
    return out


def frame_stack(kind, x, y, w, h, titles, dx=16, dy=22, meta=None) -> str:
    """Several scopes of one kind stacked behind each other ("User / Product / Tenant admin
    functions"). titles[-1] is the front frame at (x, y, w, h) and holds the content; the frames
    behind it step up and right by (dx, dy) and show only their title, at their top-right so an
    arrow entering the front frame from the top-left stays clear of it.
    """
    g = GROUPS[kind]
    col = g["stroke"]
    style = f' stroke-dasharray="{g["dash"]}"' if g.get("dash") else ""
    out = ""
    for i, title in enumerate(titles[:-1]):
        k = len(titles) - 1 - i
        bx, by = x + k * dx, y - k * dy
        out += (
            f'<rect x="{bx:g}" y="{by:g}" width="{w:g}" height="{h:g}" fill="#fff" '
            f'stroke="{col}" stroke-width="1.1"{style} data-role="stack-copy" '
            f'data-box="{bx:g} {by:g} {w:g} {h:g}" data-front="{x:g} {y:g} {w:g} {h:g}"/>'
            + t(bx + w - 8, by + 15, title, FONT["group"], col, False, "end", role="stack-label")
        )
    # The front frame hides the ones behind it, so it is filled even when its kind is not.
    out += f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" fill="#fff" stroke="none"/>'
    return out + group(kind, x, y, w, h, titles[-1], meta=meta)


def stack(cx, cy, icon_name, name, role="", n=3, step_px=6, sz=40, side="below", meta=None) -> str:
    """N parallel copies of one resource (batch jobs, workers) as a cascade of icons.

    The front icon (bottom-right) is the node; arrows aim at its centre (cx, cy). The copies
    behind it are decoration, so they are not checked as overlapping resources.
    """
    out = ""
    for i in range(n - 1, 0, -1):
        x = cx - sz / 2 - i * step_px
        y = cy - sz / 2 - i * step_px
        out += (f'<g opacity="{0.35 + 0.5 * (n - 1 - i) / max(n - 1, 1):.2f}">'
                + icon(icon_name, x, y, sz, "stack-copy") + "</g>")
    return out + node(cx, cy, icon_name, name, role, sz=sz, side=side, meta=meta)


def terminal(cx, cy, text, w=None, h=24, color=None, meta=None) -> str:
    """Flowchart start / end (a capsule). Arrows attach to its edges like a state."""
    col = color or C["ink"]
    w = w or text_width(text, FONT["name"], True) + 28
    x, y = cx - w / 2, cy - h / 2
    return (
        f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" rx="{h / 2:g}" fill="#fff" '
        f'stroke="{col}" stroke-width="1.2"{_bx(x, y, w, h, "overlay", text)}{_data(meta)}/>'
        + t(cx, cy + 4, text, FONT["name"], C["ink"], True, "middle", role="label")
    )


def decision(cx, cy, text, w=None, h=44, color=None, meta=None) -> str:
    """Flowchart decision (a diamond) with its question inside; label the branches with
    caption() beside each outgoing line."""
    col = color or C["ink"]
    w = w or max(text_width(text, FONT["role"], True) * 1.25 + 24, 2 * h)
    pts = f"{cx:g},{cy - h / 2:g} {cx + w / 2:g},{cy:g} {cx:g},{cy + h / 2:g} {cx - w / 2:g},{cy:g}"
    return (
        f'<polygon points="{pts}" fill="#fff" stroke="{col}" stroke-width="1.2"'
        f'{_bx(cx - w / 2, cy - h / 2, w, h, "overlay", text)}{_data(meta)}/>'
        + t(cx, cy + 3.5, text, FONT["role"], C["ink"], True, "middle", role="label")
    )


def tier(x, y, w, h, icon_name, title, frame=False, stroke=None, meta=None) -> str:
    """One layer of an application stack ("Web application", "API Gateway", "Application
    services"): a rounded box whose icon and title are centred together.

    frame=False: a leaf layer, title centred vertically; arrows attach to its edges.
    frame=True: the layer holds tiles; the title sits centred in a 30 px heading band.
    """
    col = stroke or C["ink"]
    tw = text_width(title, FONT["name"] + 1, True)
    total = (24 + 8 if icon_name else 0) + tw
    cy = y + 18 if frame else y + h / 2
    x0 = x + w / 2 - total / 2
    out = (
        f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" rx="6" '
        f'fill="{"none" if frame else "#fff"}" stroke="{col}" stroke-width="1.3"'
        f'{_bx(x, y, w, h, "group" if frame else "overlay", title)}{_data(meta)}/>'
    )
    if icon_name:
        out += icon(icon_name, x0, cy - 12, 24, "gicon", title)
        x0 += 32
    return out + t(x0, cy + 4, title, FONT["name"] + 1, C["ink"], True, role="group-label")


def span_frame(x, y, w, h, label, stroke=None, dashed=True, icon_name=None, meta=None) -> str:
    """A labelled scope that cuts across child frames (a Kubernetes namespace or an Auto Scaling
    group spanning AZ subnets): transparent, title at the top-left like a frame.

    Checked as a span: it may cross AZ / subnet lines but must stay below their headings.
    """
    col = stroke or C["line"]
    out = (
        f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" rx="4" fill="none" '
        f'stroke="{col}" stroke-width="1.2"{dash(dashed)}'
        f'{_bx(x, y, w, h, "span", label)}{_data(meta)}/>'
    )
    lx = x + 8
    if icon_name:
        out += icon(icon_name, x + 4, y + 4, 18, "span-icon", label)
        lx = x + 28
    return out + t(lx, y + 15, label, FONT["group"], col, False, role="span-label")


# ------------------------------------------------------------------ groups
def group(
    kind,
    x,
    y,
    w,
    h,
    label,
    dashed=None,
    label_size=None,
    bold=False,
    icon_name=None,
    meta=None,
) -> str:
    """Group frame (cloud / account / region / az / vpc / private / public / ... in the theme).

    The group icon sits flush in the top-left corner. dashed=None keeps the theme's line style.
    """
    g = GROUPS[kind]
    col, fill = g["stroke"], g.get("fill", "none")
    style = (
        dash(dashed)
        if dashed is not None
        else (f' stroke-dasharray="{g["dash"]}"' if g.get("dash") else "")
    )
    ic = g.get("icon", "") if icon_name is None else icon_name
    isz = 24 if kind == "cloud" else 22 if kind in ("region", "vpc", "account") else 20
    label_x = x + (isz + 6 if ic else 8)
    return (
        f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" fill="{fill}" '
        f'stroke="{col}" stroke-width="{1.3 if g.get("border", True) else 0:g}"{style}'
        f'{_bx(x, y, w, h, "group", label)}{_data(meta)}/>'
        + (icon(ic, x, y, isz, "gicon") if ic else "")
        + t(label_x, y + 14, label, label_size or FONT["group"], col, bold, role="group-label")
    )


# ------------------------------------------------------------------ arrows and labels
_BOX_RE = re.compile(r'data-box="([-\d.]+) ([-\d.]+) ([-\d.]+) ([-\d.]+)"')
_PTS_RE = re.compile(r'data-pts="([^"]+)"')


def content_box(body: str) -> tuple[float, float, float, float]:
    """Bounding box of every tagged part in ``body`` (ignores translate() offsets)."""
    xs, ys, xe, ye = [], [], [], []
    for m in _BOX_RE.finditer(body):
        x, y, w, h = (float(v) for v in m.groups())
        xs.append(x)
        ys.append(y)
        xe.append(x + w)
        ye.append(y + h)
    for m in _PTS_RE.finditer(body):
        for p in m.group(1).split():
            px, py = (float(v) for v in p.split(","))
            xs.append(px)
            ys.append(py)
            xe.append(px)
            ye.append(py)
    if not xs:
        raise ValueError("content_box(): no tagged parts")
    return min(xs), min(ys), max(xe) - min(xs), max(ye) - min(ys)


def fit_group(kind, label, body, pad=None, header=26, min_w=0, min_h=0, **kw):
    """group() sized to its children plus the theme padding; returns (svg, box).

    Draw the children first, then wrap them: the frame can never be too wide or too
    tight, and nesting works by fitting the innermost frame first. ``pad`` defaults to
    the theme's [layout] padding.
    """
    pad = LAYOUT.get("padding", 20) if pad is None else pad
    x, y, w, h = content_box(body)
    gx, gy = x - pad, y - pad - header
    gw, gh = max(w + 2 * pad, min_w), max(h + 2 * pad + header, min_h)
    return group(kind, gx, gy, gw, gh, label, **kw) + body, (gx, gy, gw, gh)


def marker(k: str, name: str, color: str) -> tuple[str, str]:
    """One arrowhead definition and its url(). k = per-figure id prefix."""
    mid = f"{k}{name}"
    return (
        f'<marker id="{mid}" markerWidth="8" markerHeight="8" refX="6.4" refY="2.8" orient="auto-start-reverse">'  # noqa: E501
        f'<path d="M0,0 L6.4,2.8 L0,5.6 z" fill="{color}"/></marker>',
        f"url(#{mid})",
    )


def markers(k: str, colors: dict[str, str] | None = None) -> tuple[str, dict]:
    """Arrowheads for a figure: (defs, {name: url}).

    ``k`` also resets icon-internal id prefixes, making output deterministic while
    keeping inline SVG figures isolated from each other.
    Default names: mig / mgmt / line / net. Pass colors={name: color} for your own set.
    """
    _icons.set_id_namespace(k)
    colors = colors or {
        "mig": C["migration"],
        "mgmt": C["mgmt"],
        "line": C["line"],
        "net": C["network"],
    }
    defs, urls = "", {}
    for name, col in colors.items():
        d, u = marker(k, name, col)
        defs += d
        urls[name] = u
    return f"<defs>{defs}</defs>", urls


def arrow(
    points: str,
    color: str,
    marker_url: str | None,
    dashed=False,
    width=None,
    start=False,
    diagonal=False,
    flow=None,
    source=None,
    target=None,
    relation=None,
    meta=None,
) -> str:
    """Polyline arrow, points = "x1,y1 x2,y2 ...".

    Keep segments horizontal/vertical (use route()/connect()); layout.lint() flags a
    slanted segment unless diagonal=True. marker_url=None: no head.
    start=True: double-headed (interconnection). ``flow``, ``source``, ``target``
    and ``relation`` preserve machine-checkable semantics in the output SVG.
    """
    me = f' marker-end="{marker_url}"' if marker_url else ""
    ms = f' marker-start="{marker_url}"' if (start and marker_url) else ""
    tag = f' data-role="arrow" data-pts="{points}"' + (' data-diag="1"' if diagonal else "")
    tag += _data(meta, flow=flow, source=source, target=target, relation=relation)
    return (
        f'<polyline points="{points}" fill="none" stroke="{color}" stroke-width="{width or LINE["width"]:g}"'  # noqa: E501
        f"{dash(dashed)}{ms}{me}{tag}/>"
    )


class EdgePoint(NamedTuple):
    """Point on a node edge; ``side`` is retained for route-direction validation."""

    x: float
    y: float
    side: str


def edge(cx, cy, sz=40, side="right", gap=4, below=0) -> EdgePoint:
    """Point just outside an icon side ("left"/"right"/"top"/"bottom").

    The returned point retains ``side``. connect() rejects a first/last segment whose
    direction disagrees with that side. ``below`` clears name lines under a bottom exit.
    """
    r = sz / 2 + gap
    x, y = {
        "left": (cx - r, cy),
        "right": (cx + r, cy),
        "top": (cx, cy - r),
        "bottom": (cx, cy + r + below),
    }[side]
    return EdgePoint(x, y, side)


def _xy(p) -> tuple[float, float]:
    return (p.x, p.y) if isinstance(p, EdgePoint) else p


def _route_points(p0, p1, path="auto", mid=None) -> list[tuple[float, float]]:
    (x0, y0), (x1, y1) = _xy(p0), _xy(p1)
    if path == "auto":
        if isinstance(p0, EdgePoint) and isinstance(p1, EdgePoint):
            a0 = "h" if p0.side in ("left", "right") else "v"
            a1 = "h" if p1.side in ("left", "right") else "v"
            if abs(y0 - y1) < 0.5 and a0 == a1 == "h":
                path = "h"
            elif abs(x0 - x1) < 0.5 and a0 == a1 == "v":
                path = "v"
            else:
                path = {("h", "v"): "hv", ("v", "h"): "vh",
                        ("h", "h"): "hvh", ("v", "v"): "vhv"}[a0, a1]
        else:
            path = "h" if abs(y0 - y1) < 0.5 else "v" if abs(x0 - x1) < 0.5 else "hvh"
    if path == "h":
        return [(x0, y0), (x1, y0)]
    if path == "v":
        return [(x0, y0), (x0, y1)]
    if path == "hv":
        return [(x0, y0), (x1, y0), (x1, y1)]
    if path == "vh":
        return [(x0, y0), (x0, y1), (x1, y1)]
    if path == "hvh":
        m = (x0 + x1) / 2 if mid is None else mid
        return [(x0, y0), (m, y0), (m, y1), (x1, y1)]
    if path == "vhv":
        m = (y0 + y1) / 2 if mid is None else mid
        return [(x0, y0), (x0, m), (x1, m), (x1, y1)]
    raise ValueError(f"unknown path '{path}'")


def route(p0, p1, path="auto", mid=None) -> str:
    """Right-angle points from p0 to p1. ``auto`` honours EdgePoint side axes."""
    return " ".join(f"{x:g},{y:g}" for x, y in _route_points(p0, p1, path, mid))


def _edge_vector(points, first=True):
    pairs = zip(points, points[1:]) if first else zip(reversed(points), reversed(points[:-1]))
    for p, q in pairs:
        dx, dy = q[0] - p[0], q[1] - p[1]
        if abs(dx) > 0.5 or abs(dy) > 0.5:
            return (dx, dy) if first else (-dx, -dy)
    return 0.0, 0.0


def _check_edge_direction(point, vector, source=True) -> None:
    if not isinstance(point, EdgePoint):
        return
    outward = {"left": (-1, 0), "right": (1, 0), "top": (0, -1), "bottom": (0, 1)}
    ex, ey = outward[point.side]
    if not source:
        ex, ey = -ex, -ey
    dx, dy = vector
    ok = (ex and dy == 0 and dx * ex > 0) or (ey and dx == 0 and dy * ey > 0)
    if not ok:
        where = "source exit" if source else "destination entry"
        raise ValueError(
            f"{where} disagrees with edge side '{point.side}': segment vector ({dx:g},{dy:g}); "
            "choose a matching path or move the nodes"
        )


def connect(p0, p1, color, marker_url, path="auto", mid=None, **kw) -> str:
    """arrow() along a route, rejecting edge/segment direction mismatches."""
    points = _route_points(p0, p1, path, mid)
    _check_edge_direction(p0, _edge_vector(points), source=True)
    _check_edge_direction(p1, _edge_vector(points, first=False), source=False)
    text = " ".join(f"{x:g},{y:g}" for x, y in points)
    return arrow(text, color, marker_url, **kw)


def arc(x0, y0, x1, y1, bulge, color, marker_url, dashed=False, width=2.0, vertical=True):
    """Cubic curve for an operation that skips intermediate states. Returns (path, mid_x, mid_y)."""
    if vertical:
        c1, c2 = (x0 + bulge, y0 + (y1 - y0) * 0.25), (x1 + bulge, y1 - (y1 - y0) * 0.25)
    else:
        c1, c2 = (x0 + (x1 - x0) * 0.25, y0 + bulge), (x1 - (x1 - x0) * 0.25, y1 + bulge)
    path = (
        f'<path d="M{x0:g},{y0:g} C{c1[0]:g},{c1[1]:g} {c2[0]:g},{c2[1]:g} {x1:g},{y1:g}" fill="none" '  # noqa: E501
        f'stroke="{color}" stroke-width="{width:g}"{dash(dashed)} marker-end="{marker_url}" '
        'data-role="curve"/>'
    )
    return path, (x0 + 3 * c1[0] + 3 * c2[0] + x1) / 8, (y0 + 3 * c1[1] + 3 * c2[1] + y1) / 8


def step(x, y, n, color=None) -> str:
    """Step number in a circle, placed on the line."""
    color = color or C["ink"]
    return (
        f'<circle cx="{x:g}" cy="{y:g}" r="8.4" fill="#fff" stroke="{color}" stroke-width="1.3" data-step="{n}"{_bx(x - 8.4, y - 8.4, 16.8, 16.8, "onarrow")}/>'  # noqa: E501
        f'<text x="{x:g}" y="{y + 3.2:g}" font-size="9" font-weight="bold" fill="{color}" text-anchor="middle">{n}</text>'  # noqa: E501
    )


def cell(x, y, w, h, fill="#fff", stroke=None, width=1.0, name="") -> str:
    """Table cell (matrix, comparison table) that the layout checks see as content."""
    stroke = stroke or C["panel_line"]
    return (f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" fill="{fill}" '
            f'stroke="{stroke}" stroke-width="{width:g}"{_bx(x, y, w, h, "cell", name)}/>')


def dot(cx, cy, color=None, r=5, name="") -> str:
    """Filled point (a state in a matrix or a timeline) that arrows may end at."""
    color = color or C["ink"]
    return (f'<circle cx="{cx:g}" cy="{cy:g}" r="{r:g}" fill="{color}"'
            f'{_bx(cx - r, cy - r, 2 * r, 2 * r, "dot", name)}/>')


def pill(cx, cy, text, color, size=None) -> str:
    """Rounded label on a line ("① about 2 h"). White fill hides the line."""
    size = size or FONT["role"]
    w = 10 + text_width(text, size)
    return (
        f'<rect x="{cx - w / 2:g}" y="{cy - 9:g}" width="{w:g}" height="18" rx="9" fill="#fff" '
        f'stroke="{color}" stroke-width="1.3"{_bx(cx - w / 2, cy - 9, w, 18, "onarrow", text)}/>'
        + t(cx, cy + 4, text, size, color, True, "middle")
    )


def caption(x, y, text, color=None, anchor="middle", size=None) -> str:
    """Short verb beside an arrow segment ("poll", "trigger"), italic, no box.

    Place it 4-6 px off the line; it is checked like a pill (role onarrow), so it must not touch
    icons, labels or other lines.
    """
    size = size or FONT["role"]
    w = text_width(text, size)
    x0 = x - w / 2 if anchor == "middle" else x - w if anchor == "end" else x
    return (
        f'<text x="{x:g}" y="{y:g}" font-size="{size:g}" font-style="italic" '
        f'fill="{color or C["line"]}" text-anchor="{anchor}"'
        f'{_bx(x0, y - size * 0.8, w, size, "onarrow", text)}>{esc(text)}</text>'
    )


def state(x, y, w, icon_name, name, h=34, color=None, meta=None) -> str:
    """One state of a workflow (Step Functions) drawn as a small box: icon + state name.

    Use inside group("workflow", ...). Arrows attach to the box edges like a resource.
    """
    col = color or GROUPS.get("workflow", {}).get("stroke", C["ink"])
    return (
        f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" rx="3" fill="#fff" '
        f'stroke="{col}" stroke-width="1.2"{_bx(x, y, w, h, "overlay", name)}{_data(meta)}/>'
        + icon(icon_name, x + 6, y + (h - 24) / 2, 24, "icon")
        + t(x + 38, y + h / 2 + 4, name, FONT["name"], C["ink"], True, role="label")
    )


def label_box(x, y, w, s, color, fill, size=None) -> str:
    """One-line overlay label."""
    return (
        f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="17" rx="3" fill="{fill}" stroke="{color}" stroke-width="1.1"{_bx(x, y, w, 17, "overlay", s)}/>'  # noqa: E501
        + t(x + 6, y + 12, s, size or FONT["role"], C["ink"], True)
    )


def note_box(x, y, w, lines, color, fill, size=8.2, line_h=12) -> str:
    """Multi-line overlay note. lines = list of strings (bold)."""
    h = 8 + line_h * len(lines)
    out = f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" fill="{fill}" stroke="{color}" stroke-width="1.1"{_bx(x, y, w, h, "overlay", lines[0])}/>'  # noqa: E501
    for i, s in enumerate(lines):
        out += t(x + 6, y + 11 + line_h * i, s, size, C["ink"], True, role="legend-text")
    return out


def step_key(x, y, steps, cols=4, title=None, note="", size=9, gap=24,
             meta=None, role="step-key", bold=False) -> tuple[str, float, float]:
    """Keyed list for the circled step numbers, sized to its text: returns (svg, w, h).

    Every column is as wide as its longest entry, so the frame never carries an empty band.
    note: one source/caveat line under the list.
    title: None = "How it works", or "処理の流れ" when the steps are Japanese.
    """
    title = title or fixed_word("steps", steps, note)
    pad, row_h = 20, 24
    rows = -(-len(steps) // cols)
    widths = [max(text_width(steps[i], size) for i in range(c, len(steps), cols)) + 14
              for c in range(min(cols, len(steps)))]
    w = 2 * pad + sum(widths) + gap * (len(widths) - 1)
    w = max(w, 2 * pad + text_width(title, FONT["group"]) + 20)
    lines: list[str] = []
    for word in note.split():  # the note wraps to the list width instead of widening the box
        if lines and text_width(lines[-1] + " " + word, 8.5) <= w - 2 * pad:
            lines[-1] += " " + word
        else:
            lines.append(word)
    h = 26 + 14 + rows * row_h + 14 * len(lines) + (4 if lines else 0)
    out = group("generic", x, y, w, h, title, bold=bold, meta=meta)
    for n, text in enumerate(steps, 1):
        c, r = (n - 1) % cols, (n - 1) // cols
        cx = x + pad + 8 + sum(widths[:c]) + gap * c
        cy = y + 26 + 14 + r * row_h
        out += step(cx, cy, n)
        out += t(cx + 14, cy + 3.5, text, size, C["ink"], role=role)
    for i, line in enumerate(lines):
        out += t(x + pad, y + 26 + 14 + rows * row_h + 14 * i, line, 8.5, C["line"],
                 role="source-note")
    return out, w, h


def legend_size(rows, title=None, size=None) -> tuple[float, float]:
    """(w, h) legend() needs, so the caller can reserve space below the diagram."""
    title = title or fixed_word("legend", [r[2] for r in rows])
    size = size or FONT["role"]
    w = max([text_width(title, size) + 20] + [52 + text_width(lab, size) for _, _, lab in rows])
    return w, 26 + 18 * len(rows)


def legend(x, y, w, rows, title=None, size=None) -> str:
    """Legend box. rows = [(kind, color, label)], kind = "arrow" / "dash" / "box".

    Place it outside every group frame (usually below the cloud); w=None fits the text.
    title: None = "Legend", or "凡例" when the row labels are Japanese.
    """
    title = title or fixed_word("legend", [r[2] for r in rows])
    w = w or legend_size(rows, title, size)[0]
    size = size or FONT["role"]
    h = 26 + 18 * len(rows)
    out = (
        f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" fill="{C["panel"]}" stroke="{C["panel_line"]}"{_bx(x, y, w, h, "overlay", title)}/>'  # noqa: E501
        + t(x + 10, y + 18, title, size, bold=True)
    )
    for i, (kind, col, lab) in enumerate(rows):
        ry = y + 34 + 18 * i
        if kind == "box":
            out += f'<rect x="{x + 10:g}" y="{ry - 6:g}" width="22" height="12" fill="none" stroke="{col}" stroke-width="1.4"/>'  # noqa: E501
        else:
            out += (
                f'<line x1="{x + 10:g}" y1="{ry:g}" x2="{x + 30:g}" y2="{ry:g}" stroke="{col}" '
                f'stroke-width="{LINE["width"]:g}"{dash(kind in ("dash", "dash-line"))} '
                f'data-role="legend-sample"/>'
            )
            if kind in ("arrow", "dash"):
                out += (
                    f'<path d="M{x + 30:g},{ry - 3.5:g} L{x + 36:g},{ry:g} '
                    f'L{x + 30:g},{ry + 3.5:g} z" fill="{col}"/>'
                )
        out += t(x + 42, ry + 3.5, lab, size, role="legend-text")
    return out


def grid_positions(
    x: float,
    y: float,
    count: int,
    columns: int,
    cell_w: float,
    cell_h: float,
    gap_x: float = 20,
    gap_y: float = 20,
) -> list[tuple[float, float]]:
    """Top-left positions for a deterministic row-major repeated-component grid."""
    if count < 0 or columns < 1:
        raise ValueError("count must be non-negative and columns must be positive")
    return [
        (
            x + (index % columns) * (cell_w + gap_x),
            y + (index // columns) * (cell_h + gap_y),
        )
        for index in range(count)
    ]


def repeat(builder, positions) -> str:
    """Join repeated components built as ``builder(index, x, y)``."""
    return "".join(builder(index, x, y) for index, (x, y) in enumerate(positions))


# ------------------------------------------------------------------ emphasis
def _shape_d(r) -> str:
    if isinstance(r, str):
        return r
    x, y, w, h = r
    q = min(8, w / 2, h / 2)
    return (
        f"M{x + q:g},{y:g} H{x + w - q:g} A{q:g},{q:g} 0 0 1 {x + w:g},{y + q:g} V{y + h - q:g} "
        f"A{q:g},{q:g} 0 0 1 {x + w - q:g},{y + h:g} H{x + q:g} A{q:g},{q:g} 0 0 1 {x:g},{y + h - q:g} "  # noqa: E501
        f"V{y + q:g} A{q:g},{q:g} 0 0 1 {x + q:g},{y:g} Z"
    )


def focus(
    k: str,
    shapes,
    width: float,
    height: float,
    top: float = 28,
    opacity: float = 0.6,
    color: str | None = None,
) -> str:
    """Dim everything outside ``shapes`` and outline them with one emphasis line.

    shapes: list of (x, y, w, h) or path d strings; usually ONE polygon.
    Drawn as a single even-odd path (a sheet with holes) instead of <mask>, which
    PowerPoint "Convert to Shape" turns into a solid white sheet.
    ``k`` is kept for signature compatibility; no ids are created.
    """
    del k
    color = color or C["focus"]
    ds = [_shape_d(r) for r in shapes]
    sheet = f"M0,{top:g} H{width:g} V{top + height:g} H0 Z " + " ".join(ds)
    return (
        f'<path d="{sheet}" fill="#FFFFFF" fill-opacity="{opacity:g}" fill-rule="evenodd"/>'
        + "".join(
            f'<path d="{d}" fill="none" stroke="{color}" stroke-width="2.6" stroke-linejoin="round"'  # noqa: E501
            f' data-role="focus-outline" data-outline="{_outline(r)}"/>'
            for d, r in zip(ds, shapes)
        )
    )


def _outline(r) -> str:
    """Corner points of a focus shape for layout.lint (arcs are taken as their end points)."""
    if not isinstance(r, str):
        x, y, w, h = r
        pts = [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
    else:
        pts, cur = [], (0.0, 0.0)
        for cmd, args in re.findall(r"([MLHVAZmlhvaz])([^MLHVAZmlhvaz]*)", r):
            n = [float(v) for v in re.findall(r"-?\d*\.?\d+(?:e-?\d+)?", args)]
            if cmd in "ML" and len(n) >= 2:
                cur = (n[-2], n[-1])
            elif cmd == "H" and n:
                cur = (n[-1], cur[1])
            elif cmd == "V" and n:
                cur = (cur[0], n[-1])
            elif cmd == "A" and len(n) >= 7:
                cur = (n[-2], n[-1])
            else:
                continue
            pts.append(cur)
    return " ".join(f"{x:g},{y:g}" for x, y in pts)


# ------------------------------------------------------------------ timeline
def _lines(cx, y, text, size, color, bold, anchor, line_h=14):
    rows = text.split("\n")
    y0 = y - (len(rows) - 1) * line_h / 2
    return "".join(t(cx, y0 + line_h * i, r, size, color, bold, anchor) for i, r in enumerate(rows))


def timeline(
    title,
    columns,
    panels,
    rows,
    width=1060,
    row_h=52,
    font=12,
    boundaries=(),
    legend_items=(),
    notes=(),
    fills=None,
    legend_title=None,
    dash_label=None,
    boundary_label=None,
    boundary_color="#B3261E",
    show_title=False,
):
    """Time (columns) x kind of work (rows), one panel per approach. Returns a whole <svg>.

    columns:      [(x1, x2, label, fill, text color)]
    panels:       [(panel title, [(row, x1, x2, text, color, dashed)])]
    rows:         row headings shared by all panels ("\\n" wraps)
    boundaries:   x positions of red dashed boundaries (outage window etc.)
    legend_items: [(color, label)]; the dash and boundary entries are appended
    notes:        [(x, panel index, row, text)] text placed where there is no box
    fills:        {color: box fill}; unknown colors are white
    legend_title / dash_label / boundary_label: None = English, or Japanese when the figure's
                  own labels are Japanese.
    show_title:   draw the title above the timeline (off by default; it is the accessible name).
    """
    fills = fills or {}
    ctx = ([c[2] for c in columns], [p[0] for p in panels], list(rows),
           [b[3] for p in panels for b in p[1]], [i[1] for i in legend_items])
    legend_title = legend_title or fixed_word("legend", *ctx)
    dash_label = dash_label or fixed_word("dashed", *ctx)
    boundary_label = boundary_label or fixed_word("boundary", *ctx)
    y0 = 32 if show_title else 0  # top of the column headings
    top = y0 + 64
    panel_h = row_h * len(rows)
    tops = [top + i * (panel_h + 60) for i in range(len(panels))]
    end = tops[-1] + panel_h
    out = t(0, 18, title, 14, bold=True) if show_title else ""
    for x1, x2, lab, f, c in columns:
        out += (
            f'<rect x="{x1}" y="{y0}" width="{x2 - x1}" height="28" fill="{f}" stroke="{c}" stroke-width="1.2"/>'  # noqa: E501
            + t((x1 + x2) / 2, y0 + 19, lab, font, c, True, "middle")
        )
    for (ptitle, boxes), y in zip(panels, tops):
        out += t(0, y - 12, ptitle, 13, bold=True)
        for i, lab in enumerate(rows):
            ry = y + row_h * i
            out += (
                f'<rect x="0" y="{ry}" width="{width}" height="{row_h}" fill="{"#fff" if i % 2 else C["panel"]}" stroke="#e3e6ea"/>'  # noqa: E501
                + _lines(8, ry + row_h / 2 + 4.5, lab, 11.5, C["ink"], True, None)
            )
        for row, x1, x2, text, color, dashed in boxes:
            by = y + row_h * row
            out += (
                f'<rect x="{x1}" y="{by + 4}" width="{x2 - x1}" height="{row_h - 8}" fill="{fills.get(color, "#fff")}" '  # noqa: E501
                f'stroke="{color}" stroke-width="1.4"{dash(dashed)}/>'
                + _lines((x1 + x2) / 2, by + row_h / 2 + 4.5, text, font, C["ink"], True, "middle")
            )
    for x, pi, row, text in notes:
        out += t(
            x, tops[pi] + row_h * row + row_h / 2 + 4.5, text, font, C["line"], anchor="middle"
        )
    for x in boundaries:
        out += (
            f'<line x1="{x}" y1="{y0}" x2="{x}" y2="{end + 2}" stroke="{boundary_color}" stroke-width="1.6" '  # noqa: E501
            'stroke-dasharray="7 4"/>'
        )
    # The dash sample takes the dashed boxes' colour when they all share one.
    dashed_cols = {b[4] for _, boxes in panels for b in boxes if b[5]}
    dash_col = dashed_cols.pop() if len(dashed_cols) == 1 else C["line"]
    if legend_items:
        ly = end + 18
        out += (
            f'<rect x="0" y="{ly}" width="{width}" height="44" fill="{C["panel"]}" stroke="{C["panel_line"]}"/>'  # noqa: E501
            + t(10, ly + 27, legend_title, 11.5, bold=True)
        )
        x = 20 + text_width(legend_title, 11.5) + 16
        for c, lab in legend_items:
            out += (
                f'<rect x="{x:g}" y="{ly + 13}" width="22" height="18" fill="{fills.get(c, "#fff")}" stroke="{c}" stroke-width="1.4"/>'  # noqa: E501
                + t(x + 30, ly + 27, lab, 11.5)
            )
            x += 30 + text_width(lab, 11.5) + 24
        out += (
            f'<rect x="{x:g}" y="{ly + 13}" width="22" height="18" fill="none" stroke="{dash_col}" stroke-width="1.3"{dash()}/>'  # noqa: E501
            + t(x + 30, ly + 27, dash_label, 11.5)
        )
        if boundaries:
            x += 30 + text_width(dash_label, 11.5) + 24
            out += (
                f'<line x1="{x:g}" y1="{ly + 22}" x2="{x + 30:g}" y2="{ly + 22}" stroke="{boundary_color}" '  # noqa: E501
                'stroke-width="1.6" stroke-dasharray="7 4"/>'
                + t(x + 38, ly + 27, boundary_label, 11.5)
            )
        end = ly + 44
    return svg("", out, width, end + 6, label=title)
