"""Validate typed SVG semantics against a source-audit TOML manifest.

Three uses::

    audit.py fig.svg audit.toml          # check one figure against a manifest
    audit.py base.svg --emit > base.toml # write a manifest from a reviewed base figure
    audit.py focus.svg --same-base base.svg  # a derived figure must keep the base intact

A figure may be named inside an HTML page as ``page.html#N`` (the N-th ``<svg>``, from 0).
``--same-base`` compares what the figure is made of -- icons, frames, arrows and their typed
relations, boxes and their positions -- and ignores text, so a focus figure may reword role
lines and dim parts but may not lose, add or move anything.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
import tomllib
from typing import cast


class _Collector(HTMLParser):
    """Collect SVG tags and text without XML entity expansion."""

    def __init__(self) -> None:
        super().__init__()
        self.elements: list[dict[str, object]] = []
        self.stack: list[dict[str, object]] = []

    def _add(self, tag: str, attrs: list[tuple[str, str | None]]) -> dict[str, object]:
        element: dict[str, object] = {
            "tag": tag,
            "attrs": {key: value or "" for key, value in attrs},
            "text": "",
        }
        self.elements.append(element)
        return element

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.stack.append(self._add(tag, attrs))

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._add(tag, attrs)

    def handle_endtag(self, tag: str) -> None:
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index]["tag"] == tag:
                del self.stack[index:]
                break

    def handle_data(self, data: str) -> None:
        for element in reversed(self.stack):
            if element["tag"] == "text":
                element["text"] = str(element["text"]) + data
                break


def _read(path: Path) -> str:
    """Text of one figure: an .svg file, or ``page.html#N`` for the N-th <svg> of a page."""
    name, _, index = str(path).rpartition("#") if "#" in str(path) else (str(path), "", "")
    text = Path(name).read_text(encoding="utf-8")
    if index:
        svgs = re.findall(r"<svg\b.*?</svg>", text, flags=re.S)
        if not index.isdigit() or int(index) >= len(svgs):
            raise SystemExit(f"{path}: no <svg> number {index} (page has {len(svgs)})")
        text = svgs[int(index)]
    return text


def _elements(path: Path) -> list[dict[str, object]]:
    collector = _Collector()
    collector.feed(_read(path))
    return collector.elements


# Roles that make up the drawing itself. Text roles (labels, captions, notes' words) are left
# out so a derived figure may reword them.
STRUCTURE_ROLES = {"icon", "gicon", "group", "span", "span-icon", "arrow", "curve",
                   "legend-sample", "stack-copy", "overlay"}
# data-key is left out: a page with two figures prefixes keys per figure (f1-, f2-).
STRUCTURE_KEYS = ("role", "name", "box", "pts", "flow", "source", "target", "relation")


def structure(elements: list[dict[str, object]]) -> Counter[str]:
    """Multiset of structural elements, each written as one comparable line."""
    found: Counter[str] = Counter()
    for element in elements:
        attrs = cast(dict[str, str], element["attrs"])
        if attrs.get("data-role") not in STRUCTURE_ROLES:
            continue
        if attrs.get("data-role") == "overlay":
            # A note's box stays; its words may change.
            attrs = {k: v for k, v in attrs.items() if k != "data-name"}
        found[" ".join(f"{k}={attrs[f'data-{k}']}" for k in STRUCTURE_KEYS
                       if attrs.get(f"data-{k}"))] += 1
    return found


def same_base(figure: Path, base: Path) -> list[str]:
    """Differences that make ``figure`` no longer a copy of ``base`` (text aside)."""
    have, want = structure(_elements(figure)), structure(_elements(base))
    if not want:
        return [f"base {base} has no tagged elements; draw it with diagram.py"]
    problems = [f"missing from {figure.name}: {line} (x{n})" for line, n in (want - have).items()]
    problems += [f"not in base: {line} (x{n})" for line, n in (have - want).items()]
    return problems


def emit(svg: Path) -> str:
    """A manifest that pins every icon/frame name count and every typed arrow of ``svg``."""
    elements = _elements(svg)
    counts: Counter[str] = Counter()
    relations: Counter[tuple[tuple[str, str], ...]] = Counter()
    names: set[str] = set()
    for element in elements:
        attrs = cast(dict[str, str], element["attrs"])
        role = attrs.get("data-role", "")
        if role in STRUCTURE_ROLES:
            counts[f"role.{role}"] += 1
            if attrs.get("data-name") and role != "overlay":
                names.add(f"name.{attrs['data-name']}")
        if role == "arrow":
            typed = tuple((k, attrs[f"data-{k}"]) for k in ("flow", "source", "target", "relation")
                          if attrs.get(f"data-{k}"))
            if typed:
                relations[typed] += 1
    metrics = _metrics(elements)  # evaluate() counts names over every element, so match it
    counts.update({n: metrics[n] for n in names})

    def q(value: str) -> str:
        # JSON string escapes (\", \\, \n, \uXXXX) are valid TOML basic-string escapes.
        return json.dumps(value, ensure_ascii=False)

    lines = [f"# generated by audit.py --emit from {svg.name}; review before relying on it",
             "[counts]"]
    lines += [f"{q(k)} = {v}" for k, v in sorted(counts.items())]
    for typed, n in sorted(relations.items()):
        lines += ["", "[[required_relations]]"] + [f"{k} = {q(v)}" for k, v in typed]
        lines.append(f"count = {n}")
    return "\n".join(lines) + "\n"


def _metrics(elements: list[dict[str, object]]) -> Counter[str]:
    metrics: Counter[str] = Counter()
    for element in elements:
        attrs = cast(dict[str, str], element["attrs"])
        for attribute in ("role", "flow", "relation", "key", "name"):
            value = attrs.get(f"data-{attribute}")
            if value:
                metrics[f"{attribute}.{value}"] += 1
        if element["tag"] == "text":
            text = str(element["text"]).strip()
            if text:
                metrics[f"text.{text}"] += 1
    return metrics


def _matches(element: dict[str, object], rule: dict) -> bool:
    attrs = cast(dict[str, str], element["attrs"])
    return all(
        attrs.get(f"data-{key.replace('_', '-')}") == str(value)
        for key, value in rule.items()
        if key != "count"
    )


def evaluate(svg: Path, manifest: Path) -> list[str]:
    elements = _elements(svg)
    metrics = _metrics(elements)
    with manifest.open("rb") as stream:
        contract = tomllib.load(stream)
    problems: list[str] = []

    for metric, expected in contract.get("counts", {}).items():
        actual = metrics[metric]
        if actual != expected:
            problems.append(f"count {metric}: expected {expected}, found {actual}")

    arrows = [
        element
        for element in elements
        if element["attrs"].get("data-role") == "arrow"  # type: ignore[union-attr]
    ]
    sections = (("required_relations", False), ("forbidden_relations", True))
    for section, forbidden in sections:
        for index, rule in enumerate(contract.get(section, []), 1):
            expected = int(rule.get("count", 0 if forbidden else 1))
            actual = sum(_matches(arrow, rule) for arrow in arrows)
            if actual != expected:
                details = ", ".join(
                    f"{key}={value!r}" for key, value in rule.items() if key != "count"
                )
                problems.append(
                    f"{section}[{index}]: expected {expected}, found {actual}; "
                    f"rule={{{details}}}"
                )

    problems += _link_rules(_read(svg), contract)
    return problems


def _link_rules(text: str, contract: dict) -> list[str]:
    """``[[required_links]]`` / ``[[forbidden_links]]``: arrows judged by what they touch.

    Each rule names the two ends by what a reader sees -- the resource's name or its official
    icon name (``from = "Application Load Balancer"``, ``to = "Amazon ECS"``) -- so the check
    does not trust the ``source``/``target`` fields the drawing's author typed. ``count`` is
    the number of such arrows expected (default 1 / 0), ``both_ways = true`` accepts either
    direction.
    """
    import layout  # local: audit.py stays usable without the layout module for plain counts

    rules = [(r, False) for r in contract.get("required_links", [])]
    rules += [(r, True) for r in contract.get("forbidden_links", [])]
    if not rules:
        return []
    c = layout._Collect()
    c.feed(text)
    nodes = [i for i in c.items if "box" in i and i["role"] in ("icon", "span-icon", "span")]

    def names(i) -> set[str]:
        out = {" ".join(i.get("label", "").split())}
        official = i["meta"].get("icon", "").partition(":")[2]
        if official:
            out.add(official)
        return {n.lower() for n in out if n}

    def touching(pt):
        hits = [i for i in nodes if layout._edge_dist(pt, i["box"]) <= 50 or layout._inside(
            (pt[0], pt[1], 0, 0), i["box"])]
        if not hits:
            return set()
        best = min(hits, key=lambda i: layout._edge_dist(pt, i["box"]))
        return names(best)

    ends = [(touching(a["pts"][0]), touching(a["pts"][-1]), len(a.get("markers", [])) == 2)
            for a in c.items if "pts" in a and a["role"] == "arrow"]
    problems = []
    for rule, forbidden in rules:
        src, dst = str(rule["from"]).lower(), str(rule["to"]).lower()
        either = bool(rule.get("both_ways")) or False
        def match(names_, want):
            return any(want == n or want in n or (len(n) > 3 and n in want) for n in names_)
        found = sum(1 for a, b, two in ends
                    if (match(a, src) and match(b, dst))
                    or ((either or two) and match(a, dst) and match(b, src)))
        expected = int(rule.get("count", 0 if forbidden else 1))
        if (forbidden and found != expected) or (not forbidden and found < expected):
            kind = "forbidden_links" if forbidden else "required_links"
            problems.append(f"{kind}: {rule['from']} -> {rule['to']}: expected "
                            f"{'' if forbidden else 'at least '}{expected}, found {found}")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("svg", type=Path, help="figure: file.svg or page.html#N")
    parser.add_argument("manifest", type=Path, nargs="?")
    parser.add_argument("--emit", action="store_true", help="print a manifest for this figure")
    parser.add_argument("--same-base", type=Path, metavar="BASE",
                        help="fail unless the figure keeps every structural element of BASE")
    args = parser.parse_args()
    name = args.svg.name
    if args.emit:
        print(emit(args.svg), end="")
        return 0
    if not args.manifest and not args.same_base:
        parser.error("give a manifest, --same-base BASE, or --emit")
    problems: list[str] = []
    checked = []
    if args.manifest:
        problems += evaluate(args.svg, args.manifest)
        checked.append(args.manifest.name)
    if args.same_base:
        problems += same_base(args.svg, args.same_base)
        checked.append(f"same base as {args.same_base.name}")
    if problems:
        print(f"{name}: AUDIT NG ({len(problems)})")
        for problem in problems:
            print(f"  NG {problem}")
        return 1
    print(f"{name}: AUDIT OK — {'; '.join(checked)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
