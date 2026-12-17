"""Resilience Hub（次世代版）の弱点の一覧を、ケースファイルの下書きにする。

入力は ``aws resiliencehubv2 list-failure-mode-findings`` の出力（JSON）。
応答の形は ``{"findingsSummary": [...], "nextToken": ...}``。
形は references/ngrh-findings.schema.json に書いた。
取り込んだ文章はデータとして扱い、YAML の文字列として必ず引用符で囲む。
"""

import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path

from .caseio import decode_text
from .texts import t

LOGGER = logging.getLogger(__name__)

MAX_BYTES = 10 * 1024 * 1024
MAX_SUMMARY = 300
# policyComponent → シナリオの型。ほかの値は other にして、利用者に確かめる。
POLICY_TYPES = {
    "MULTI_AZ_DISASTER_RECOVERY": "az",
    "MULTI_REGION_DISASTER_RECOVERY": "region",
    "DATA_RECOVERY": "data",
}
_FIELDS = ("findingId", "name", "description", "failureCategory",
           "severity", "status", "policyComponent")
# 今の弱点として数える status。API の値は OPEN・RESOLVED・IRRELEVANT。
# RESOLVED と IRRELEVANT には、消すかどうかを確かめる注記を付ける。
OPEN_STATUSES = frozenset({"", "OPEN"})


@dataclass(frozen=True)
class Finding:
    """弱点 1 件（使う項目だけ）。"""

    finding_id: str
    name: str
    description: str
    category: str
    severity: str
    status: str
    policy: str


@dataclass
class Parsed:
    findings: list[Finding]
    skipped: int


def clean(value: object, limit: int = MAX_SUMMARY) -> str:
    """文字列だけを受け取り、改行と制御文字をなくして、長すぎれば切る。"""
    if not isinstance(value, str):
        return ""
    text = " ".join(value.split())
    text = "".join(ch for ch in text if ch.isprintable())
    if len(text) > limit:
        text = text[:limit - 1] + "…"
    return text


def _items(data: object) -> list | None:
    """弱点の一覧を探す。

    一覧そのものか、findingId を持つ項目の一覧を値に持つキーの値。
    """
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for value in data.values():
            if isinstance(value, list) and any(
                    isinstance(item, dict) and "findingId" in item
                    for item in value):
                return value
    return None


def parse(data: object) -> Parsed:
    """JSON の中身から弱点を取り出す。findingId のない項目は数えて飛ばす。"""
    items = _items(data) or []
    findings: list[Finding] = []
    skipped = 0
    for item in items:
        if not isinstance(item, dict) or not clean(item.get("findingId")):
            skipped += 1
            continue
        values = {key: clean(item.get(key)) for key in _FIELDS}
        findings.append(Finding(
            finding_id=values["findingId"], name=values["name"],
            description=values["description"],
            category=values["failureCategory"],
            severity=values["severity"], status=values["status"],
            policy=values["policyComponent"]))
    LOGGER.debug("Parsed %d findings (%d skipped)", len(findings), skipped)
    return Parsed(findings, skipped)


def read(path: Path) -> object:
    """JSON のファイルを読む。読めなければ ValueError（理由つき）。"""
    if path.stat().st_size > MAX_BYTES:
        raise ValueError(f"larger than {MAX_BYTES} bytes")
    try:
        return json.loads(decode_text(path.read_bytes()))
    except (UnicodeDecodeError, json.JSONDecodeError,
            RecursionError) as exc:
        raise ValueError(" ".join(str(exc).split())[:300]) from exc


def _q(value: str) -> str:
    """YAML の二重引用符の文字列（JSON の書き方は YAML でも正しい）。"""
    return json.dumps(value, ensure_ascii=False)


@dataclass
class Batch:
    """1 つのファイル（1 つのサービス）から取り込む弱点と、その根拠。"""

    findings: list[Finding]
    component: str
    evidence_id: str
    source: str
    retrieved_at: str


@dataclass
class Options:
    """書き出しの設定（すべてのファイルに共通）。"""

    scenario_map: dict[str, str]
    id_prefix: str
    lang: str


def numbered(evidence_id: str, index: int) -> str:
    """2 つ目以降のファイルの根拠番号。末尾の数字を 1 ずつ増やす。

    例: E-RH-01 → E-RH-02。末尾が数字でなければ -2、-3 を付ける。
    """
    if index == 0:
        return evidence_id
    match = re.search(r"(\d+)$", evidence_id)
    if match is None:
        return f"{evidence_id}-{index + 1}"
    digits = match.group(1)
    number = str(int(digits) + index).zfill(len(digits))
    return evidence_id[:match.start()] + number


def to_yaml(batches: list[Batch], options: Options
            ) -> tuple[str, list[str]]:
    """evidence と weaknesses の下書き（YAML）と、確かめてほしいことの一覧。

    根拠はファイルごとに 1 つ、弱点の ID はファイルをまたいで通し番号にする。
    """
    lang = options.lang
    notes: list[str] = []
    # 取り込んだだけの指摘は、まだ確かめていない（evidence-policy の推定）
    confidence = "推定" if lang == "ja" else "estimated"
    lines = [
        f"# {t('ngrh_header', lang)}",
        f"# {t('ngrh_data_only', lang)}",
        f"# {t('ngrh_estimated', lang)}",
        "evidence:",
    ]
    for batch in batches:
        lines += [
            f"  - id: {_q(batch.evidence_id)}",
            "    kind: \"A\"",
            f"    confidence: {_q(confidence)}",
            f"    source: {_q(batch.source)}",
            f"    retrieved_at: {_q(batch.retrieved_at)}",
        ]
    lines.append("weaknesses:")
    items = [(batch, finding) for batch in batches
             for finding in batch.findings]
    width = max(2, len(str(len(items))))
    for number, (batch, finding) in enumerate(items, start=1):
        wid = f"{options.id_prefix}{number:0{width}d}"
        comments = []
        if finding.policy in options.scenario_map:
            place = f"    scenario: {_q(options.scenario_map[finding.policy])}"
        else:
            stype = POLICY_TYPES.get(finding.policy, "other")
            if finding.policy not in POLICY_TYPES:
                comments.append(t("ngrh_unknown_policy", lang, id=wid,
                                  value=finding.policy or "-"))
            place = f"    scenario_type: {_q(stype)}"
        if finding.status.upper() not in OPEN_STATUSES:
            comments.append(t("ngrh_status", lang, id=wid,
                              value=finding.status))
        summary = clean(": ".join(part for part in (finding.name,
                                                     finding.description)
                                  if part) or finding.finding_id)
        notes += comments
        lines += [f"  # {comment}" for comment in comments]
        lines += [
            f"  - id: {_q(wid)}",
            f"    component: {_q(batch.component)}",
            place,
            f"    category: {_q(finding.category or '-')}",
            f"    severity: {_q(finding.severity or '-')}",
            f"    summary: {_q(summary)}",
            f"    ref: {_q(finding.finding_id)}",
            f"    evidence: [{_q(batch.evidence_id)}]",
        ]
    return "\n".join(lines) + "\n", notes
