"""SKILL.md（英語）と SKILL_ja.md（日本語）の構成がそろっているかのテスト。

文の訳は比べられないので、訳しても変わらないものを比べる: 見出しの階層の
並び、コードブロック、リンク先、コマンドのオプション、表の行の数。
片方だけを直したときに、ここで気づけるようにする。
"""

import re

import pytest
from casekit import SKILL_DIR

EN = SKILL_DIR / "SKILL.md"
JA = SKILL_DIR / "SKILL_ja.md"
# 互いへのリンクは、片方にしかないのが正しい
COUNTERPARTS = {"SKILL.md", "SKILL_ja.md"}


def _split(path) -> tuple[str, str]:
    """フロントマター（--- で囲んだ部分）と本文。"""
    text = path.read_text(encoding="utf-8")
    _, front, body = text.split("---\n", 2)
    return front, body


def _name(front: str) -> str:
    return re.search(r"^name:\s*(\S+)", front, re.M).group(1)


def _headings(body: str) -> list[int]:
    return [len(m.group(1)) for m in re.finditer(r"^(#+) ", body, re.M)]


def _code_blocks(body: str) -> list[str]:
    return re.findall(r"^```[a-z]*\n(.*?)^```", body, re.M | re.S)


def _links(body: str) -> set[str]:
    targets = {target.split("#")[0]
               for target in re.findall(r"\]\(([^)]+)\)", body)}
    return {t for t in targets if t} - COUNTERPARTS


def _options(body: str) -> set[str]:
    return set(re.findall(r"(?<![\w-])--[a-z][a-z-]+", body))


def _table_rows(body: str) -> int:
    return len(re.findall(r"^\|", body, re.M))


@pytest.mark.parametrize("part", [_headings, _code_blocks, _links,
                                  _options, _table_rows])
def test_english_and_japanese_skill_have_the_same_structure(part) -> None:
    assert part(_split(EN)[1]) == part(_split(JA)[1])


def test_english_and_japanese_skill_have_the_same_name() -> None:
    assert _name(_split(EN)[0]) == _name(_split(JA)[0])


def test_counterpart_links_point_to_each_other() -> None:
    assert "](SKILL_ja.md)" in EN.read_text(encoding="utf-8")
    assert "](SKILL.md)" in JA.read_text(encoding="utf-8")
