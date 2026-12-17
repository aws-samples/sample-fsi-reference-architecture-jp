"""Resolve AWS Architecture Icons by official name and inline them as vector SVG.

Nothing about the icon set is hard-coded here. The index is built by scanning the
Asset Package, which ``icons.py fetch`` downloads into the XDG cache (the release is
pinned in assets/asset-package.toml), so a new release only needs the pin updated and
``icons.py check`` to confirm that the short names (aliases) still resolve.

Icons are inlined as ``<g>`` vector elements rather than ``<image href="data:...">``
so that PowerPoint's "Convert to Shape" keeps them.

CLI::

    uv run --project scripts scripts/icons.py fetch            # once; or --from <zip>
    uv run --project scripts scripts/icons.py search aurora
    uv run --project scripts scripts/icons.py check
    uv run --project scripts scripts/icons.py list --kind group
"""

from __future__ import annotations

import argparse
import hashlib
import http.client
import os
import re
import secrets
import shutil
import sys
import tempfile
import time
import tomllib
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass
from functools import cache
from pathlib import Path

SKILL = "aws-architecture-svg"
HERE = Path(__file__).resolve().parent
BUNDLED_ALIASES = HERE.parent / "assets" / "icon-aliases.toml"
PACKAGE_PIN = HERE.parent / "assets" / "asset-package.toml"
MAX_ZIP = 200 * 1024 * 1024  # the package is ~14 MB; refuse anything far larger
KINDS = ("service", "resource", "group", "category")
_UNSAFE = re.compile(r"<script|<foreignObject|\son\w+\s*=|(?:href|src)\s*=\s*[\"'](?!#)", re.I)
_DRAWABLE = re.compile(r"<(?:path|rect|circle|ellipse|polygon|polyline|line|use)\b", re.I)


@dataclass(frozen=True)
class Icon:
    kind: str  # service / resource / group / category
    name: str  # official name, e.g. "Amazon EC2"
    category: str  # e.g. "Compute" ("" for groups)
    path: Path


def _xdg(var: str, default: str) -> Path:
    return Path(os.environ.get(var) or Path.home() / default) / "fsi-ra" / SKILL


def config_dir() -> Path:
    """$XDG_CONFIG_HOME/fsi-ra/aws-architecture-svg: config.toml, aliases, themes."""
    return _xdg("XDG_CONFIG_HOME", ".config")


def cache_dir() -> Path:
    """$XDG_CACHE_HOME/fsi-ra/aws-architecture-svg: Asset Package, PNG previews."""
    return _xdg("XDG_CACHE_HOME", ".cache")


def load_config() -> dict:
    p = config_dir() / "config.toml"
    if p.is_file():
        with p.open("rb") as f:
            return tomllib.load(f)
    return {}


def pinned() -> dict:
    """The release fetch() downloads: version, url, sha256."""
    with PACKAGE_PIN.open("rb") as f:
        return tomllib.load(f)


def cached_package() -> Path:
    return cache_dir() / "asset-package" / pinned()["version"]


def asset_package() -> Path:
    """Root of the Asset Package: $AWS_ICON_PACKAGE, config.toml, then the cache."""
    p = os.environ.get("AWS_ICON_PACKAGE") or load_config().get("asset_package")
    if p:
        root = Path(p).expanduser()
        if not root.is_dir():
            raise FileNotFoundError(f"Asset Package folder not found: {root}")
        return root
    root = cached_package()
    if not root.is_dir():
        raise FileNotFoundError(
            "AWS Architecture Icons are not downloaded yet. Run "
            "`uv run --project scripts scripts/icons.py fetch` (no internet: download "
            f"{pinned()['url']} elsewhere and run `icons.py fetch --from <zip>`). "
            f"They are kept in {root}."
        )
    return root


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _download(url: str, dest: Path, attempts: int = 3, wait: float = 2.0) -> None:
    """Fetch ``url`` into ``dest``; retry transient network errors with backoff (2 s, 4 s)."""
    if not url.startswith("https://"):
        raise ValueError(f"refusing non-https download: {url}")
    for n in range(1, attempts + 1):
        try:
            resp = urllib.request.urlopen(url, timeout=120)  # noqa: S310  # nosec B310
            with resp as r, dest.open("wb") as f:
                got = 0
                while block := r.read(1 << 20):
                    got += len(block)
                    if got > MAX_ZIP:
                        raise ValueError("download is larger than expected; aborted")
                    f.write(block)
            return
        except urllib.error.HTTPError as e:
            if e.code < 500 or n == attempts:  # 4xx will not change on retry
                raise
        except (urllib.error.URLError, TimeoutError, ConnectionError, http.client.IncompleteRead):
            if n == attempts:
                raise
        print(f"download failed (attempt {n}/{attempts}); retrying", file=sys.stderr)
        time.sleep(wait * 2 ** (n - 1))


def _extract_svgs(zip_path: Path, dest: Path) -> int:
    """Extract only the package's .svg files; skip macOS metadata, refuse unsafe paths."""
    n = 0
    with zipfile.ZipFile(zip_path) as z:
        for info in z.infolist():
            parts = Path(info.filename).parts
            if info.is_dir() or not info.filename.lower().endswith(".svg"):
                continue
            if info.filename.startswith(("/", "\\")) or ".." in parts or ":" in parts[0]:
                raise ValueError(f"unsafe path in zip: {info.filename}")
            if parts[0] == "__MACOSX" or any(x.startswith(".") for x in parts):
                continue
            out = dest.joinpath(*parts)
            out.parent.mkdir(parents=True, exist_ok=True)
            with z.open(info) as src, out.open("wb") as dst:
                shutil.copyfileobj(src, dst)
            n += 1
    return n


def fetch(zip_file: Path | None = None, force: bool = False) -> Path:
    """Download (or take ``zip_file``), verify against the pin, extract into the cache."""
    pin, dest = pinned(), cached_package()
    if dest.is_dir() and not force:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".fetch-") as tmp:
        work = Path(tmp)
        zp = work / "package.zip"
        if zip_file:
            shutil.copyfile(Path(zip_file).expanduser(), zp)
        else:
            _download(pin["url"], zp)
        digest = _sha256(zp)
        if digest != pin["sha256"]:
            raise ValueError(
                f"SHA-256 mismatch: got {digest}, expected {pin['sha256']} "
                f"(release {pin['version']}). Use the zip from {pin['url']}."
            )
        unpacked = work / "pkg"
        if not _extract_svgs(zp, unpacked):
            raise ValueError("no .svg icons in the zip")
        if dest.is_dir():
            shutil.rmtree(dest)
        unpacked.rename(dest)
    index.cache_clear()
    return dest


def norm(s: str) -> str:
    """Case/separator-insensitive key: 'Amazon-EC2_Instance' -> 'amazon ec2 instance'."""
    return " ".join(re.sub(r"[-_/&]+", " ", s).lower().split())


def short(key: str) -> str:
    """Drop a leading 'amazon '/'aws ' so 'EC2' finds 'Amazon EC2'."""
    return re.sub(r"^(amazon|aws) ", "", key)


def _classify(rel: Path) -> Icon | None:
    top, stem = rel.parts[0], rel.stem
    if top.startswith("Architecture-Service-Icons"):
        if len(rel.parts) < 4 or rel.parts[2] != "32":
            return None
        cat = rel.parts[1].removeprefix("Arch_").replace("-", " ")
        name = re.sub(r"^Arch_|_32$", "", stem)
        return Icon("service", name.replace("-", " "), cat, rel)
    if top.startswith("Resource-Icons"):
        if "_Dark" in stem:
            return None
        cat = rel.parts[1].removeprefix("Res_").replace("-", " ")
        name = re.sub(r"^Res_|_48(_Light)?$", "", stem)
        return Icon("resource", name.replace("-", " ").replace("_", " "), cat, rel)
    if top.startswith("Architecture-Group-Icons"):
        if not stem.endswith("_32"):
            return None
        return Icon("group", stem.removesuffix("_32").replace("-", " "), "", rel)
    if top.startswith("Category-Icons"):
        if not stem.endswith("_32"):
            return None
        name = re.sub(r"^Arch-Category_|_32$", "", stem).replace("-", " ")
        return Icon("category", name, name, rel)
    return None


@cache
def index() -> tuple[Icon, ...]:
    root = asset_package()
    found = []
    for p in sorted(root.rglob("*.svg")):
        ic = _classify(p.relative_to(root))
        if ic:
            found.append(Icon(ic.kind, ic.name, ic.category, p))
    return tuple(found)


@cache
def aliases() -> dict[str, str]:
    """Bundled aliases overlaid by the user's icon-aliases.toml."""
    out: dict[str, str] = {}
    for p in (BUNDLED_ALIASES, config_dir() / "icon-aliases.toml"):
        if p.is_file():
            with p.open("rb") as f:
                out.update(tomllib.load(f).get("aliases", {}))
    return out


def _split_kind(spec: str) -> tuple[str | None, str]:
    kind, sep, rest = spec.partition(":")
    return (kind, rest) if sep and kind in KINDS else (None, spec)


def _same_art(cands: list[Icon]) -> bool:
    """True when candidates differ only in <title>/ids (same icon filed twice)."""

    def art(c: Icon) -> str:
        _, body, _ = _parts(c.path)
        return re.sub(r'\sid="[^"]*"', "", body)

    digests = {hashlib.sha256(art(c).encode()).hexdigest() for c in cands}
    return len(digests) == 1


def resolve(spec: str) -> Icon:
    """Find one icon.

    ``spec`` = alias | official name | 'kind:official name', optionally followed by
    ' @Category' when the same name is filed under two categories with different art.
    """
    spec = aliases().get(spec, spec)
    kind, name = _split_kind(spec)
    name, _, cat = name.partition(" @")
    pool = [
        i for i in index() if kind in (None, i.kind) and (not cat or norm(i.category) == norm(cat))
    ]
    key = norm(name)
    for match in (
        lambda i: norm(i.name) == key,
        lambda i: short(norm(i.name)) == short(key),
    ):
        cands = [i for i in pool if match(i)]
        if len(cands) == 1 or (cands and _same_art(cands)):
            return cands[0]
        if cands:
            listed = ", ".join(f"'{c.kind}:{c.name} @{c.category}'" for c in cands)
            raise LookupError(f"icon '{spec}' is ambiguous: {listed}")
    hint = ", ".join(f"{i.kind}:{i.name}" for i in search(name)[:8])
    raise LookupError(f"icon '{spec}' not found." + (f" Did you mean: {hint}" if hint else ""))


def search(q: str, kind: str | None = None) -> list[Icon]:
    words = norm(q).split()
    return [
        i
        for i in index()
        if kind in (None, i.kind) and all(w in norm(i.name + " " + i.category) for w in words)
    ]


# ------------------------------------------------------------------ inlining
_ns = secrets.token_hex(2)  # per-process namespace: figures built separately don't collide
_count = [0]


def set_id_namespace(ns: str) -> None:
    """Fix the id prefix used for icon-internal ids (deterministic output)."""
    global _ns
    _ns = re.sub(r"[^A-Za-z0-9_-]", "", ns) or "i"
    _count[0] = 0


@cache
def _parts(path: Path) -> tuple[list[float], str, str]:
    text = path.read_text(encoding="utf-8")
    if _UNSAFE.search(text):
        raise ValueError(f"{path.name}: unexpected script/external reference in icon SVG")
    m = re.search(r"<svg\b([^>]*)>(.*)</svg>", text, re.S)
    if not m:
        raise ValueError(f"{path.name}: not an SVG")
    attrs, body = m.groups()
    vb = re.search(r'viewBox="([^"]+)"', attrs)
    box = [float(v) for v in vb.group(1).replace(",", " ").split()] if vb else [0, 0, 40, 40]
    body = re.sub(r"<title>.*?</title>|<desc>.*?</desc>|<!--.*?-->", "", body, flags=re.S)
    body = body.strip()
    if not _DRAWABLE.search(body):
        raise ValueError(f"{path.name}: icon SVG has no drawable vector element")
    fill = re.search(r'\sfill="([^"]+)"', attrs)
    return box, body, fill.group(1) if fill else ""


def vector(spec: str, x: float, y: float, size: float = 32) -> str:
    """The icon as a vector ``<g>`` placed at (x, y) with width/height ``size``."""
    box, body, fill = _parts(resolve(spec).path)
    _count[0] += 1
    pre = f"{_ns}{_count[0]}_"
    used = set(re.findall(r"url\(#([^)]+)\)|href=\"#([^\"]+)\"", body))
    used = {a or b for a, b in used}
    body = re.sub(
        r'\sid="([^"]+)"',
        lambda m: f' id="{pre}{m.group(1)}"' if m.group(1) in used else "",
        body,
    )
    body = re.sub(r"url\(#([^)]+)\)", lambda m: f"url(#{pre}{m.group(1)})", body)
    body = re.sub(r'href="#([^"]+)"', lambda m: f'href="#{pre}{m.group(1)}"', body)
    k = size / box[2]
    fa = f' fill="{fill}"' if fill else ""
    return (
        f'<g transform="translate({x:g},{y:g}) scale({k:g}) '
        f'translate({-box[0]:g},{-box[1]:g})"{fa}>{body}</g>'
    )


# ------------------------------------------------------------------ CLI
def _row(i: Icon) -> str:
    return f"{i.kind}:{i.name} @{i.category}" if i.category else f"{i.kind}:{i.name}"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Search and check AWS Architecture Icons.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("search", help="find icons whose name contains all words")
    s.add_argument("words", nargs="+")
    s.add_argument("--kind", choices=KINDS)
    lst = sub.add_parser("list", help="list every icon")
    lst.add_argument("--kind", choices=KINDS)
    sub.add_parser("check", help="verify every alias resolves to exactly one icon")
    fe = sub.add_parser("fetch", help="download the pinned Asset Package into the cache")
    fe.add_argument("--from", dest="zip_file", type=Path, help="use this downloaded zip")
    fe.add_argument("--force", action="store_true", help="replace the cached copy")
    a = ap.parse_args(argv)
    if a.cmd == "fetch":
        try:
            root = fetch(a.zip_file, a.force)
        except (OSError, ValueError, zipfile.BadZipFile) as e:
            print(f"fetch failed: {e}", file=sys.stderr)
            return 1
        print(f"Asset Package {pinned()['version']}: {root} ({len(index())} icons)")
        return 0
    if a.cmd == "search":
        hits = search(" ".join(a.words), a.kind)
        print("\n".join(_row(i) for i in hits) or "no match")
        return 0 if hits else 1
    if a.cmd == "list":
        for i in index():
            if a.kind in (None, i.kind):
                print(_row(i))
        return 0
    bad = 0
    for k, v in sorted(aliases().items()):
        try:
            resolve(k)
        except LookupError as e:
            bad += 1
            print(f"NG {k} = {v}: {e}")
    print(f"{len(aliases()) - bad}/{len(aliases())} aliases resolve ({len(index())} icons)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
