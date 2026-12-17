"""画面とレポートの文言（messages.json）を読む。"""

import json
from functools import lru_cache
from pathlib import Path

MESSAGES_PATH = Path(__file__).with_name("messages.json")
LANGS = ("ja", "en")


class _SafeDict(dict):
    """足りない差し込み値を {key} のまま残す。"""

    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


@lru_cache(maxsize=1)
def messages() -> dict:
    """messages.json の中身。"""
    return json.loads(MESSAGES_PATH.read_text(encoding="utf-8"))


def t(key: str, lang: str, /, **params: object) -> str:
    """文言を言語に合わせて返し、{名前} に値を差し込む。"""
    texts = messages()[key]
    template = texts.get(lang) or texts.get("en") or ""
    return template.format_map(_SafeDict(params))
