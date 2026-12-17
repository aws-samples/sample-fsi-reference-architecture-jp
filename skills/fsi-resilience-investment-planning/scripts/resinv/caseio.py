"""ケースファイル（YAML または JSON）を読む。

YAML は strictyaml で読む。値はすべて文字列として返るので、数値への変換は
model.py で明示的に行う（型の取り違えを防ぐため）。1 行の書き方
（{low: 1, base: 2} など）も使えるように、flow style を許可する。
"""

import hashlib
import json
import logging
from dataclasses import dataclass
from pathlib import Path

import strictyaml

LOGGER = logging.getLogger(__name__)

# ケースファイルの大きさの上限。これより大きいものは読まない。
MAX_BYTES = 5 * 1024 * 1024


# よくある書き間違いと、直し方の手がかり（messages.json のキー）
_HINTS = (
    ("mapping values are not allowed", "hint_colon"),
    ("found character '\\t'", "hint_tab"),
    ("Duplicate key", "hint_duplicate"),
    ("found duplicate key", "hint_duplicate"),
    ("while scanning a quoted scalar", "hint_quote"),
)


@dataclass
class Loaded:
    """読み込んだ結果。hint は直し方の手がかり（messages.json のキー）。"""

    data: object | None
    sha256: str
    error: str | None = None
    hint: str | None = None


def decode_text(raw: bytes) -> str:
    """UTF-8（BOM があってもよい）か、BOM 付きの UTF-16 の文字を読む。

    Windows PowerShell 5.1 で「>」を使って保存したファイルは UTF-16 になり、
    メモ帳などで保存したファイルには BOM が付くことがあるため。
    読めなければ UnicodeDecodeError。
    """
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16")
    return raw.decode("utf-8-sig")


def _hint(detail: str) -> str | None:
    for pattern, key in _HINTS:
        if pattern in detail:
            return key
    return None


def load(path: Path) -> Loaded:
    """ファイルを読み、中身とハッシュを返す。

    読めなければ error に理由を入れる。
    """
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    try:
        text = decode_text(raw)
    except UnicodeDecodeError:
        return Loaded(None, digest, "the file is not UTF-8")
    try:
        if path.suffix.lower() == ".json":
            data = json.loads(text)
        else:
            data = strictyaml.dirty_load(text, allow_flow_style=True).data
    except (json.JSONDecodeError, strictyaml.YAMLError,
            strictyaml.StrictYAMLError, RecursionError) as exc:
        # RecursionError: 入れ子が深すぎる JSON（[[[[...）を、読めない
        # ファイルとして扱う
        detail = " ".join(str(exc).split())[:300]
        return Loaded(None, digest, detail, _hint(str(exc)))
    LOGGER.debug("Loaded %s (sha256=%s)", path, digest)
    return Loaded(data, digest)
