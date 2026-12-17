"""Check SVG figures and render them to PNG for visual review.

Works on standalone .svg files and on every <svg> inside an .html file::

    uv run --project scripts --extra png scripts/render.py fig.svg [more.svg ...]
    uv run --project scripts --extra png scripts/render.py page.html --index 0 2
    uv run --project scripts --extra png scripts/render.py fig.svg --out ./check --tag v2

PNGs go to $XDG_CACHE_HOME/fsi-ra/aws-architecture-svg/render unless --out is given.

Checks: element nesting, duplicate ids, viewBox, and elements that PowerPoint
"Convert to Shape" drops or flattens (<image>, <mask>, <filter>, <foreignObject>).

PNG (``png`` extra): every figure is drawn by two independent SVG implementations, cairosvg
and librsvg (through pyvips), and the two images are compared so that a fault of one engine
shows up as an ``engine-diff`` warning. Text widths for the layout check are measured with
Cairo and with Pango, and the wider of the two is used. Everything runs in this process; no
external program is started. Without the extra, only the checks run, with estimated widths.
Open the PNGs and review them against references/style-guide.md.

HTML pages also get a text-to-figure check (``doc_rules``): every colour a paragraph names for
"図N" / "Figure N" must be a line or box colour actually drawn in that figure (``doc-colour``,
NG), and position words such as 左下 / "lower left", or 「quoted」 names that no text in the
figure carries, are listed as ``WARN doc-...`` for a re-read after the figure changes.
"""

from __future__ import annotations

import argparse
import collections
import ctypes.util
import html
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from types import ModuleType

import layout
from icons import cache_dir

PPTX_UNSAFE = {
    "image": "embedded image: icons/pictures disappear after PowerPoint 'Convert to Shape'",
    "mask": "mask: PowerPoint 'Convert to Shape' turns it into a solid sheet",
    "filter": "filter: dropped by PowerPoint 'Convert to Shape'",
    "foreignobject": "foreignObject: not rendered outside browsers",
}

# macOS: ctypes cannot see Homebrew/MacPorts libraries (and DYLD_* variables only take effect
# when a process starts), so cairocffi is told where libcairo is while it is imported.
MAC_LIB_DIRS = ("/opt/homebrew/lib", "/usr/local/lib", "/opt/local/lib")

# engine-diff: blur both PNGs by BLUR px (so glyph hinting and anti-aliasing differences fade),
# then compare them in TILE x TILE pixel cells. A cell is flagged when more than TILE_FLAG of its
# pixels differ by more than DIFF_LEVEL in any colour channel. Tuned on the examples: the same
# label drawn by both engines flags no cell, a label missing from one image flags a dozen.
BLUR = 1.5
TILE = 12
DIFF_LEVEL = 64
TILE_FLAG = 0.5


def _cairo_path() -> str | None:
    for d in MAC_LIB_DIRS:
        p = Path(d) / "libcairo.2.dylib"
        if p.is_file():
            return str(p)
    return None


_LIBS: dict[str, ModuleType | None] = {}


def _cairosvg() -> ModuleType | None:
    """cairosvg (with cairocffi), or None when it or the native Cairo library is missing."""
    if "cairosvg" not in _LIBS:
        original = ctypes.util.find_library
        lib = _cairo_path() if sys.platform == "darwin" else None
        if lib:
            ctypes.util.find_library = lambda name: (
                lib if name in ("cairo", "cairo-2") else original(name)
            )
        try:
            import cairosvg  # noqa: PLC0415  optional dependency

            _LIBS["cairosvg"] = cairosvg
        except (ImportError, OSError):  # not installed / native Cairo library not found
            _LIBS["cairosvg"] = None
        finally:
            ctypes.util.find_library = original
    return _LIBS["cairosvg"]


def _pyvips() -> ModuleType | None:
    """pyvips with its bundled libvips/librsvg (pyvips-binary), or None."""
    if "pyvips" not in _LIBS:
        try:
            import pyvips  # noqa: PLC0415  optional dependency

            _LIBS["pyvips"] = pyvips if pyvips.type_find("VipsOperation", "svgload") else None
        except (ImportError, OSError):
            _LIBS["pyvips"] = None
    return _LIBS["pyvips"]


class _Nesting(HTMLParser):
    """Element open/close check with the stdlib parser (no external entities)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack: list[str] = []
        self.errors: list[str] = []
        self.tags: collections.Counter = collections.Counter()

    def handle_starttag(self, tag, attrs):
        self.tags[tag] += 1
        self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.tags[tag] += 1

    def handle_endtag(self, tag):
        if self.stack and self.stack[-1] == tag:
            self.stack.pop()
        else:
            self.errors.append(f"</{tag}> has no matching start tag (line {self.getpos()[0]})")


def check(s: str) -> tuple[list[str], list[str]]:
    """Return (problems, warnings) for one <svg> string."""
    p = _Nesting()
    p.feed(s)
    p.close()
    problems = p.errors[:1]
    if p.stack:
        problems.append(f"unclosed elements: {p.stack[-5:]}")
    ids = collections.Counter(re.findall(r'\sid="([^"]+)"', s))
    dup = [k for k, v in ids.items() if v > 1]
    if dup:
        problems.append(f"duplicate ids: {dup[:10]}")
    if not re.search(r'viewBox="[\d.\s-]+"', s):
        problems.append("no viewBox")
    if not problems:
        problems += layout.lint(s, measure_texts if MEASURE["ok"] else None)
    warnings = [f"{msg} (x{p.tags[tag]})" for tag, msg in PPTX_UNSAFE.items() if p.tags[tag]]
    # Every declared exemption is shown, so a reviewer sees what the author chose to silence.
    collected = layout._Collect()
    collected.feed(s)
    warnings += [f"exemption {key} on {where}" for key, where in layout.exemptions(collected)]
    return problems, warnings


# Colour words a document uses for lines and boxes, by hue family.
COLOUR_WORDS = {
    "purple": ("紫", "パープル", "purple", "violet"),
    "pink": ("ピンク", "マゼンタ", "pink", "magenta"),
    "green": ("緑", "グリーン", "green", "teal"),
    "blue": ("青", "ブルー", "水色", "blue"),
    "red": ("赤", "レッド", "red"),
    "orange": ("橙", "オレンジ", "orange"),
    "yellow": ("黄", "イエロー", "yellow"),
    "grey": ("灰", "グレー", "グレイ", "gray", "grey"),
}
# Position word -> the part of the figure it names, as (x0, y0, x1, y1) fractions of the view.
POSITION_WORDS = {
    "左上": (0, 0, .5, .5), "右上": (.5, 0, 1, .5), "左下": (0, .5, .5, 1),
    "右下": (.5, .5, 1, 1), "上段": (0, 0, 1, .4), "中段": (0, .3, 1, .7),
    "下段": (0, .6, 1, 1), "左端": (0, 0, .25, 1), "右端": (.75, 0, 1, 1),
    "左側": (0, 0, .5, 1), "右側": (.5, 0, 1, 1), "上部": (0, 0, 1, .5), "下部": (0, .5, 1, 1),
    "upper left": (0, 0, .5, .5), "upper right": (.5, 0, 1, .5),
    "lower left": (0, .5, .5, 1), "lower right": (.5, .5, 1, 1),
    "top row": (0, 0, 1, .4), "bottom row": (0, .6, 1, 1),
    "left side": (0, 0, .5, 1), "right side": (.5, 0, 1, 1),
}
DRAWN_ROLES = {"arrow", "curve", "legend-sample", "overlay", "span"}  # not plain frames
LEGEND_NAMES = ("Legend", "凡例")  # the legend's own border is not a colour the text means


def hue_family(colour: str) -> str | None:
    """'#E7157B' -> 'pink'; None for white, black and unparseable values."""
    m = re.fullmatch(r"#([0-9a-fA-F]{6})", colour.strip())
    if not m:
        return None
    r, g, b = (int(m.group(1)[i:i + 2], 16) / 255 for i in (0, 2, 4))
    hi, lo = max(r, g, b), min(r, g, b)
    light, chroma = (hi + lo) / 2, hi - lo
    if light > 0.93 or light < 0.08:
        return None
    if chroma < 0.12:
        return "grey"
    if hi == r:
        h = 60 * (((g - b) / chroma) % 6)
    elif hi == g:
        h = 60 * ((b - r) / chroma + 2)
    else:
        h = 60 * ((r - g) / chroma + 4)
    for limit, name in ((15, "red"), (45, "orange"), (70, "yellow"), (175, "green"),
                        (250, "blue"), (290, "purple"), (345, "pink"), (360, "red")):
        if h < limit:
            return name
    return "red"


def _is_legend(attrs: str) -> bool:
    name = re.search(r'data-name="([^"]+)"', attrs)
    return bool(name) and name.group(1) in LEGEND_NAMES


def placed_colours(svg: str) -> list[tuple[str, float, float]]:
    """(hue family, x, y as view fractions) of tagged lines and boxes; [] for untagged SVG."""
    view = re.search(r'viewBox="[\d.\-]+ [\d.\-]+ ([\d.]+) ([\d.]+)"', svg)
    if not view:
        return []
    vw, vh = float(view.group(1)), float(view.group(2))
    out = []
    for m in re.finditer(r"<[a-z]+\b([^>]*)>", svg):
        attrs = m.group(1)
        role = re.search(r'data-role="([^"]+)"', attrs)
        stroke = re.search(r'\sstroke="([^"]+)"', attrs)
        family = hue_family(stroke.group(1)) if stroke else None
        if (not role or role.group(1) not in DRAWN_ROLES - {"legend-sample"} or not family
                or _is_legend(attrs)):
            continue
        box = re.search(r'data-box="([^"]+)"', attrs)
        pts = re.search(r'data-pts="([^"]+)"', attrs)
        if box:
            x, y, w, h = (float(n) for n in box.group(1).split())
            out.append((family, (x + w / 2) / vw, (y + h / 2) / vh))
        elif pts:
            ps = [tuple(float(n) for n in q.split(",")) for q in pts.group(1).split()]
            out += [(family, (a[0] + b[0]) / 2 / vw, (a[1] + b[1]) / 2 / vh)
                    for a, b in zip(ps, ps[1:])]
    return out


def drawn_colours(svg: str) -> set[str]:
    """Hue families of the strokes of lines, legend samples, notes and frames in one figure."""
    found = set()
    tagged = "data-role=" in svg  # hand-written SVG: every stroke counts
    for m in re.finditer(r"<[a-z]+\b([^>]*)>", svg):
        attrs = m.group(1)
        role = re.search(r'data-role="([^"]+)"', attrs)
        if tagged and (not role or role.group(1) not in DRAWN_ROLES or _is_legend(attrs)):
            continue
        for key in ("stroke", "fill"):
            v = re.search(rf'\s{key}="([^"]+)"', attrs)
            family = hue_family(v.group(1)) if v else None
            if family and (key == "stroke" or (role and role.group(1) == "legend-sample")):
                found.add(family)
    return found


class _Blocks(HTMLParser):
    """Leaf text blocks of a page with the figure numbers each refers to.

    A block refers to the figures it names; a block inside a figure refers to that figure; a
    block inside a box whose heading names figures refers to those (a list under 「図1と各ご質問の
    対応」).
    """

    LEAF = {"p", "li", "td", "th", "dd", "figcaption", "h2", "h3", "h4", "h5", "h6"}
    REF = re.compile(r"(?:図\s*|Figure\s+|Fig\.\s*)(\d+)")

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack: list[dict] = []  # open containers: tag, figs (inherited)
        self.leaf: dict | None = None
        self.in_svg = 0
        self.svgs: list[str] = []
        self.figure_of: list[str | None] = []  # figure number of each <svg>, in page order
        self.blocks: list[tuple[str, set[str]]] = []

    def _figs(self) -> set[str]:
        for c in reversed(self.stack):
            if c["figs"]:
                return c["figs"]
        return set()

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "svg":
            self.in_svg += 1
            if self.in_svg == 1:
                self.figure_of.append(next((c["fig"] for c in reversed(self.stack)
                                            if c.get("fig")), None))
            return
        if self.in_svg:
            return
        if tag in self.LEAF:
            self.leaf = {"tag": tag, "text": "", "figs": set(self._figs())}
            return
        fig = None
        if tag == "figure":
            fig = a.get("data-fig") or ((re.search(r"(\d+)", a.get("id") or "") or [None])[0]
                                        if a.get("id") else None)
        self.stack.append({"tag": tag, "figs": {fig} if fig else set(), "fig": fig})

    def handle_endtag(self, tag):
        if tag == "svg":
            self.in_svg = max(0, self.in_svg - 1)
            return
        if self.in_svg:
            return
        if self.leaf and tag == self.leaf["tag"]:
            text = " ".join(self.leaf["text"].split())
            figs = self.leaf["figs"] | set(self.REF.findall(text))
            if tag == "figcaption" and self.stack and self.stack[-1].get("fig"):
                figs = {self.stack[-1]["fig"]}
            self.blocks.append((text, figs))
            if tag.startswith("h") and self.stack:
                self.stack[-1]["figs"] |= set(self.REF.findall(text))
            self.leaf = None
            return
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i]["tag"] == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        if self.leaf is not None and not self.in_svg:
            self.leaf["text"] += data


def doc_rules(page: str) -> tuple[int, list[str], list[str]]:
    """(figures checked, problems, warnings) for the text that talks about the figures."""
    parser = _Blocks()
    parser.feed(page)
    svgs = re.findall(r"<svg\b.*?</svg>", page, flags=re.S)
    figs = {n: s for n, s in zip(parser.figure_of, svgs) if n}
    colours = {n: drawn_colours(s) for n, s in figs.items()}
    placed = {n: placed_colours(s) for n, s in figs.items()}
    words = {n: " ".join(html.unescape(w) for w in re.findall(r"<text\b[^>]*>([^<]*)</text>", s))
             for n, s in figs.items()}
    problems: list[str] = []
    warnings: list[str] = []
    for text, refs in parser.blocks:
        refs = {r for r in refs if r in figs}
        if not refs:
            continue
        where = f"text about {'/'.join('図' + r for r in sorted(refs))}: '{text[:40]}...'"
        low = text.lower()
        for family, names in COLOUR_WORDS.items():
            said = [w for w in names if (w in low if w.isascii() else w in text)]
            if said and not any(family in colours[r] for r in refs):
                drawn = sorted(set().union(*(colours[r] for r in refs)))
                problems.append(f"doc-colour: {where} says {said[0]!r}, but no line or box of "
                                f"that colour is drawn (drawn: {', '.join(drawn) or 'none'})")
        named = [f for f, names in COLOUR_WORDS.items()
                 if any((w in low if w.isascii() else w in text) for w in names)]
        for w, (x0, y0, x1, y1) in POSITION_WORDS.items():
            if not (w in low if w.isascii() else w in text):
                continue
            placed = [p for r in refs for p in placed[r]]
            if named and placed:
                hit = [f for f in named for fam, x, y in placed
                       if fam == f and x0 <= x <= x1 and y0 <= y <= y1]
                if not hit:
                    problems.append(f"doc-position: {where} puts {'/'.join(named)} at {w!r}, "
                                    "but nothing of that colour is drawn there")
                continue
            warnings.append(f"doc-position: {where} uses {w!r}; re-read it against the "
                            "current figure")
        for quoted in re.findall(r"「([^」]{2,30})」", text):
            if not any(quoted in words[r] for r in refs):
                warnings.append(f"doc-name: {where} quotes 「{quoted}」, which no text in the "
                                "figure carries")
    return len(figs), problems, warnings


def load_svgs(path: Path, index: list[int] | None) -> list[tuple[str, str]]:
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".svg":
        return [(path.stem, text)]
    svgs = re.findall(r"<svg\b.*?</svg>", text, re.S)
    picks = index if index is not None else list(range(len(svgs)))
    return [(f"{path.stem}_svg{i}", svgs[i]) for i in picks if i < len(svgs)]


def _size(s: str) -> tuple[int, int]:
    m = re.search(r'viewBox="[\d.-]+ [\d.-]+ ([\d.]+) ([\d.]+)"', s)
    return (int(float(m.group(1))), int(float(m.group(2)))) if m else (1200, 800)



MEASURE = {"ok": True, "how": "estimated"}


def _cairo_widths(family: str, items: list) -> list[float] | None:
    if not _cairosvg():
        return None
    import cairocffi  # noqa: PLC0415  installed with cairosvg, already loaded

    ctx = cairocffi.Context(cairocffi.ImageSurface(cairocffi.FORMAT_ARGB32, 4, 4))
    out = []
    for text, size, bold in items:
        ctx.select_font_face(family, 0, 1 if bold else 0)
        ctx.set_font_size(size)
        out.append(ctx.text_extents(text)[4])
    return out


def _pango_widths(family: str, items: list) -> list[float] | None:
    vips = _pyvips()
    if not vips:
        return None
    out = []
    for text, size, bold in items:
        if not text.strip():
            out.append(0.0)
            continue
        font = f"{family}{' Bold' if bold else ''} {size}px"
        # vips text() takes Pango markup: escape the label so "<" or "&" is drawn, not parsed
        img = vips.Image.text(html.escape(text, quote=False), font=font, dpi=72)
        out.append(float(img.width))
    return out


def measure_texts(family: str, items: list) -> list[float]:
    """Real text widths with the figure's first font: the wider of Cairo and Pango.

    Cairo's simple text API can pick a lighter face for bold, so it is not trusted alone.
    Falls back to diagram.text_width's estimate (MEASURE["how"] = "estimated").
    """
    fam = family.split(",")[0].strip().strip("\"'")
    widths = {
        name: w
        for name, w in (("Cairo", _cairo_widths(fam, items)), ("Pango", _pango_widths(fam, items)))
        if w is not None
    }
    if widths:
        MEASURE["how"] = f"measured with {' and '.join(widths)} ({fam}, wider of the two)"
        if len(widths) == 1:
            MEASURE["how"] = f"measured with {next(iter(widths))} only ({fam})"
        return [max(ws) for ws in zip(*widths.values())]
    MEASURE["ok"] = False
    import diagram  # noqa: PLC0415  same estimate the figures were built with

    return [diagram.text_width(t, size, bool(bold)) for t, size, bold in items]


def render_cairo(s: str, png: Path, scale: float) -> bool:
    lib = _cairosvg()
    if not lib:
        return False
    w, _ = _size(s)
    lib.svg2png(
        bytestring=s.encode("utf-8"),
        write_to=str(png),
        output_width=int(w * scale),
        background_color="white",
        unsafe=False,  # the default, kept explicit: no XML entities, no external files/URLs
    )
    return png.exists()


def render_librsvg(s: str, png: Path, scale: float) -> bool:
    vips = _pyvips()
    if not vips:
        return False
    w, _ = _size(s)
    img = vips.Image.svgload_buffer(s.encode("utf-8"), scale=scale)
    if img.width != int(w * scale):  # same pixel grid as cairosvg so the two can be compared
        img = img.resize(int(w * scale) / img.width)
    img.flatten(background=255).write_to_file(str(png))
    return png.exists()


ENGINES = {"cairo": render_cairo, "librsvg": render_librsvg}


def engine_diff(a: Path, b: Path, scale: float) -> list[tuple[int, int]]:
    """Top-left SVG coordinates of TILE cells where the two renderings disagree."""
    vips = _pyvips()
    if not vips:
        return []

    def rgb(path: Path):
        img = vips.Image.new_from_file(str(path), access="sequential")
        if img.hasalpha():  # flatten() treats the last band as alpha, so only when there is one
            img = img.flatten(background=255)
        return img.colourspace("srgb")[0:3].gaussblur(BLUR)

    ia, ib = rgb(a), rgb(b)
    w, h = min(ia.width, ib.width), min(ia.height, ib.height)
    differ = ((ia.crop(0, 0, w, h) - ib.crop(0, 0, w, h)).abs() > DIFF_LEVEL).bandor()
    cells = differ.ifthenelse(255, 0).cast("uchar").shrink(TILE, TILE).cast("uchar")
    data = bytes(cells.write_to_memory())
    return [
        (int(i % cells.width * TILE / scale), int(i // cells.width * TILE / scale))
        for i, v in enumerate(data)
        if v > 255 * TILE_FLAG
    ]


def _regions(cells: list[tuple[int, int]], step: float) -> list[str]:
    """Merge flagged cells that touch into boxes, largest first, as 'x,y wxh' strings."""
    left = set(cells)
    boxes = []
    while left:
        stack = [left.pop()]
        xs, ys = [], []
        while stack:
            x, y = stack.pop()
            xs.append(x)
            ys.append(y)
            for c in list(left):
                if abs(c[0] - x) <= step + 1 and abs(c[1] - y) <= step + 1:
                    left.discard(c)
                    stack.append(c)
        x0, y0 = min(xs), min(ys)
        boxes.append((len(xs), x0, y0, max(xs) - x0 + step, max(ys) - y0 + step))
    boxes.sort(reverse=True)
    return [f"{x},{y} {w:.0f}x{h:.0f}" for _, x, y, w, h in boxes]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Check SVG figures and render PNG previews.")
    ap.add_argument("files", nargs="+", type=Path)
    ap.add_argument("--index", nargs="*", type=int, help="which <svg> in an HTML file")
    ap.add_argument("--out", type=Path, default=cache_dir() / "render", help="PNG folder")
    ap.add_argument("--tag", default="", help="suffix for PNG names (avoids stale viewer cache)")
    ap.add_argument("--scale", type=float, default=1.6)
    ap.add_argument("--no-png", action="store_true", help="checks only")
    a = ap.parse_args(argv)
    a.out = a.out.expanduser().resolve()
    a.out.mkdir(parents=True, exist_ok=True)
    ok = True
    skill_dir = Path(__file__).resolve().parent.parent
    for f in a.files:
        if skill_dir in f.resolve().parents:
            print(f"{f}: NG figure-in-skill-dir: figures and the code that draws them belong in "
                  f"your work directory, never under {skill_dir}; move them and re-run")
            ok = False
            continue
        if f.suffix.lower() in (".html", ".htm"):
            n, problems, warnings = doc_rules(f.read_text(encoding="utf-8"))
            ok &= not problems
            line = f"{f.stem}: DOC " + ("OK" if not problems else f"NG ({len(problems)})")
            line += f"  [figures with a number: {n}]"
            line += "".join(f"\n  NG {pr}" for pr in problems)
            line += "".join(f"\n  WARN {w}" for w in warnings)
            print(line)
        for name, s in load_svgs(f, a.index):
            problems, warnings = check(s)
            ok &= not problems
            line = f"{name}: " + ("OK" if not problems else f"NG ({len(problems)})")
            line += f"  [text widths: {MEASURE['how']}]"
            for pr in problems:
                line += f"\n  NG {pr}"
            for w in warnings:
                line += f"\n  WARN {w}"
            if not a.no_png:
                pngs = {}
                for engine, render in ENGINES.items():
                    png = a.out / f"{name}{'_' + a.tag if a.tag else ''}.{engine}.png"
                    png.unlink(missing_ok=True)
                    if render(s, png, a.scale):
                        pngs[engine] = png
                        line += f"\n  -> {png}"
                missing = [e for e in ENGINES if e not in pngs]
                if len(pngs) == 2:
                    cells = engine_diff(pngs["cairo"], pngs["librsvg"], a.scale)
                    if cells:
                        where = "; ".join(_regions(cells, TILE / a.scale)[:5])
                        line += (
                            f"\n  WARN engine-diff: cairo and librsvg disagree in {len(cells)} "
                            f"cell(s), largest at {where} -- compare the two PNGs there"
                        )
                elif pngs:
                    line += f"\n  (only one engine: {', '.join(missing)} unavailable)"
                else:
                    line += "\n  (no png extra: PNG skipped)"
            print(line)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
