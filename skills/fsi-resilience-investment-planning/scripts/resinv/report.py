"""レポート（Markdown の表・JSON・CSV）を書く。HTML は htmlreport.py。

数字には、表の「根拠」の列で、式の番号（C-01〜C-11）と根拠番号を付ける。
計算と判断のしかたの出典（S-01〜）は、付録の「方法の根拠」に載せる。
"""

import csv
import io
import json
import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from .analysis import Analysis, MeasureRow
from .confidence import Step
from .model import EVIDENCE_KINDS, Case, Issue
from .sources import SOURCES, short_name, sources_for
from .texts import messages, t

# JSON の出力の形の版（references/report.schema.json など）
REPORT_SCHEMA_VERSION = 1
FORMULAS = tuple(f"C-{n:02d}" for n in range(1, 12))
VIEWS = ("conservative", "standard", "optimistic")
MAX_CELL = 300


@dataclass
class RunInfo:
    """実行の情報（レポートの見出しに使う）。"""

    generated_at: str
    tool_version: str
    case_path: str
    sha256: str


def _cell(value: object) -> str:
    """表のセル。改行をなくし、| を逃がし、長すぎる文は切る。"""
    text = " ".join(str(value).split())
    if len(text) > MAX_CELL:
        text = text[:MAX_CELL - 1] + "…"
    return text.replace("|", "\\|") or "-"


def _table(headers: list[str], rows: list[list[object]]) -> list[str]:
    lines = ["| " + " | ".join(headers) + " |",
             "|" + "|".join("---" for _ in headers) + "|"]
    lines += ["| " + " | ".join(_cell(c) for c in row) + " |"
              for row in rows]
    return lines


def _round(value: float, places: str) -> Decimal:
    """四捨五入する（表示用。計算は丸めない）。"""
    return Decimal(repr(value)).quantize(Decimal(places),
                                         rounding=ROUND_HALF_UP)


def _money(value: float | None) -> str:
    """金額。小数第 1 位まで。小数部が 0 なら整数で書く（例: 153.0 → 153）。"""
    if value is None:
        return "-"
    rounded = _round(value, "0.1")
    if rounded == rounded.to_integral_value():
        return f"{rounded.to_integral_value():,}"
    return f"{rounded:,}"


def _num(value: float | None) -> str:
    return "-" if value is None else f"{_round(value, '0.01'):,}"


# 「名前」の前後の空白（日本語の文の中だけ。コロンの後の空白は残す）
_SPACE_BEFORE = re.compile(r"(?<=[^\s:：、]) 「")
_SPACE_AFTER = re.compile(r"」 (?=[^\s(（A-Za-z0-9])")


def _short_text(text: str, limit: int = 40) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[:limit - 1] + "…"


def _plain_num(value: float | None) -> str:
    """文の中の数値。小数第 2 位までで、末尾の 0 は書かない（2.00 → 2）。"""
    if value is None:
        return "-"
    text = f"{_round(value, '0.01'):,}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def _drop_empty(headers: list[str], rows: list[list[object]]
                ) -> tuple[list[str], list[list[object]]]:
    """すべての行が「-」か空の列を除く（最初の列は残す）。"""
    keep = [i for i in range(len(headers))
            if i == 0 or any(str(r[i]) not in ("-", "", "None")
                             for r in rows)]
    return ([headers[i] for i in keep],
            [[r[i] for i in keep] for r in rows])


def _plain_text_num(value: object) -> object:
    """指摘の文に入っている数値（例: "24.00"）を、文の中の書き方にする。"""
    try:
        return _plain_num(float(str(value).replace(",", "")))
    except ValueError:
        return value


def _refs(ids: object) -> str:
    items = sorted(set(ids)) if ids else []
    return ", ".join(items) if items else "-"


class _Writer:
    def __init__(self, case: Case, result: Analysis, lang: str) -> None:
        self.case = case
        self.result = result
        self.lang = lang
        self.names = {j.id: j.name for j in case.journeys}
        self.names.update({s.id: s.name for s in case.scenarios})
        self.names.update({c.id: c.name for c in case.components.values()})
        self.names.update({m.id: m.name for m in case.measures})
        self.measure_ids = {m.id for m in case.measures}
        # 業務と対策の名前は動詞を含むことが多い（例: 振込を受け付ける）ため、
        # 日本語の文では「」で区切る。障害と構成要素の名前はそのまま書く
        self.quoted_ids = self.measure_ids | {j.id for j in case.journeys}
        # 弱点には名前がないため、内容（summary）を名前の代わりにする
        self.weakness_names = {w.id: _short_text(w.summary or w.id)
                               for w in case.weaknesses}

    def t(self, key: str, **params: object) -> str:
        return t(key, self.lang, **params)

    # ① 判断の要約・② 判断の理由では、ID や記号（C-xx・E-xx・S-xx）を出さず、
    # 名前で書く（plain）。③ 付録では ID を付け、行どうしをつなぐ目印にする。
    plain = False

    def label(self, eid: str) -> str:
        name = self.names.get(eid)
        if self.plain:
            return name or self.weakness_names.get(eid, eid)
        return f"{eid} {name}" if name and name != eid else eid

    def labels(self, ids: object) -> str:
        """文の中で使う名前の列。日本語では「名前」で囲み、読点でつなぐ。"""
        items = sorted(ids) if ids else []
        if not items:
            return self.t("none")
        if self.lang != "ja":
            return ", ".join(self.label(i) for i in items)
        names = []
        for eid in items:
            name = self.names.get(eid)
            if self.plain:
                # 対策の名前は文に溶け込みやすいので「」で区切る。業務・障害・
                # 構成要素の名前はそのまま書く
                text = self.label(eid)
                names.append(f"「{text}」" if eid in self.quoted_ids
                             else text)
            else:
                names.append(f"{eid}「{name}」" if name and name != eid
                             else eid)
        return "、".join(names)

    def evidence_name(self, eid: str) -> str:
        """根拠の名前（ケースファイルの evidence の source）。"""
        item = self.case.evidence.get(eid)
        return item.source if item and item.source else eid

    # 入力の場所（例: M-01.effects[0].recovery_h）を、読める言葉にする
    FIELDS = ("cost", "effects", "recovery_h", "data_loss_min", "overhead_h",
              "max_downtime_h", "max_loss", "max_data_loss_min", "impact",
              "frequency_per_year", "budget_per_year")

    # ① ② で、入力の場所（項目）を言葉にする
    PLACE_FIELDS = {"max_downtime_h": "tolerance_downtime",
                    "max_data_loss_min": "tolerance_data",
                    "max_loss": "tolerance_loss", "overhead_h": "overhead",
                    "frequency_per_year": "frequency",
                    "one_time": "one_time", "annual_infra": "annual_infra",
                    "annual_ops": "annual_ops", "impact": "impact",
                    "budget_per_year": "budget"}

    def plain_place(self, where: str) -> str:
        """例: S-01.recovery_h.app → AZ の障害のときのアプリの復旧時間。"""
        head, _, rest = where.partition(".")
        name = self.name(head)
        field, _, sub = rest.partition(".")
        if field in ("recovery_h", "data_loss_min") and sub in self.names:
            return self.t(f"pp_{field}", scenario=name,
                          component=self.name(sub))
        if field.startswith("effects"):
            kind = "recovery_h" if "recovery_h" in rest else (
                "data_loss_min" if "data_loss_min" in rest else "overhead_h")
            return self.t(f"pp_effect_{kind}",
                          measure=self.labels([head]))
        if field == "cost":
            key = self.PLACE_FIELDS.get(sub, "cost")
            return self.t(f"pp_{key}", measure=self.labels([head]))
        key = self.PLACE_FIELDS.get(field)
        if key is None and "impact" in field:
            key = "impact"
        if key:
            return self.t(f"pp_{key}", name=name)
        return name

    def place(self, where: str) -> str:
        if self.plain:
            return self.plain_place(where)
        head, _, rest = where.partition(".")
        field, _, cid = rest.partition(".")
        if (field in ("recovery_h", "data_loss_min") and cid
                and cid in self.names):
            return self.t("place_recovery", scenario=self.labels([head]),
                          component=self.labels([cid]),
                          field=self.t(f"field_{field}"))
        field = next((f for f in reversed(self.FIELDS) if f in rest), "")
        known = head in self.names or head in self.weakness_names
        name = self.labels([head]) if known else head
        if not field:
            return name
        return self.t("place_item", name=name, field=self.t(f"field_{field}"))

    def places(self, where: str) -> str:
        parts = [p.strip() for p in str(where).split(",")]
        sep = "、" if self.lang == "ja" else "; "
        return sep.join(dict.fromkeys(self.place(p) for p in parts))

    def plain_value(self, value: object) -> object:
        """ID の並び（例: "J-1, J-2"）を、名前の並びにする。"""
        parts = [p.strip() for p in str(value).split(",")]
        if not all(p in self.names or p in self.weakness_names
                   for p in parts):
            return value
        return self.labels(parts)

    def issue(self, item: Issue) -> str:
        params = item.kwargs()
        key = item.key
        if "where" in params and (key == "estimated_used" or self.plain):
            params["where"] = self.places(params["where"])
        if self.plain:
            if key in ("estimated_used", "unconfirmed_excluded"):
                params["source"] = self.evidence_name(str(params["id"]))
                del params["id"]
            for name, value in params.items():
                if name in ("journey", "scenario", "first", "second"):
                    params[name] = self.name(str(value))
                elif name not in ("where", "source"):
                    params[name] = self.plain_value(value)
            for name in ("value", "limit", "max", "hours"):
                if name in params:
                    params[name] = _plain_text_num(params[name])
            if f"{key}_plain" in messages():
                key += "_plain"
        return self.tidy(self.t(key, **params))

    def tidy(self, text: str) -> str:
        """日本語で「名前」の前後に入った余計な空白を除く。"""
        if self.lang != "ja" or not self.plain:
            return text
        text = _SPACE_BEFORE.sub("「", text)
        return _SPACE_AFTER.sub("」", text)

    def unit(self, kind: str) -> str:
        if kind in ("downtime", "rto"):
            return self.t("unit_hours")
        return self.t("unit_minutes")

    def judge(self, value: float | None, limit: float,
              worst: float | None = None) -> str:
        if value is None:
            return "-"
        if value > limit + 1e-9:
            return self.t("ng")
        if worst is not None and worst > limit + 1e-9:
            return self.t("edge")
        return self.t("ok")

    def qty(self, value: float | None, unit: str) -> str:
        """表の数値と単位（① ② では 2.00 → 2 のように書く）。"""
        if value is None:
            return "-"
        return f"{_plain_num(value) if self.plain else _num(value)} {unit}"

    def net(self, mode: str) -> float | None:
        r = self.result
        values = (r.eal_before[mode], r.eal_after[mode],
                  r.recommended_cost[mode])
        if None in values:
            return None
        return values[0] - values[1] - values[2]

    # --- 見出しと結論 ---
    def header(self, info: RunInfo) -> list[str]:
        settings = self.case.settings
        return [
            f"# {self.t('report_title', title=settings.title)}", "",
            self.t("report_value"), "",
            f"- {self.t('generated_at')}: {info.generated_at}",
            f"- {self.t('tool')}: fsi-resilience-investment-planning "
            f"{info.tool_version}",
            f"- {self.t('case_file')}: {info.case_path}"
            f" (SHA-256: {info.sha256})",
            f"- {self.t('unit')}: {settings.unit or '-'}",
            f"- {self.t('report_purpose')}",
            "",
        ]

    def provisional(self) -> list[str]:
        """暫定の見立てであることの表示（仮定に基づく入力があるとき）。"""
        if not self.result.provisional:
            return []
        return [f"> **{self.t('provisional_title')}**: "
                f"{self.t('provisional_text')}", ""]

    # --- ① 判断の要約（決裁者向け、A4 横 1 枚） ---
    TERMS = ("tolerance", "scenario", "situation", "downtime", "mandatory",
             "views",
             "eal", "net", "annual_cost", "breakeven", "evidence")
    # 判断の並び（投資案の一覧の順）
    DECISION_ORDER = ("mandatory", "do", "conditional", "frequency",
                      "unknown", "skip")
    MAX_SUMMARY_ITEMS = 2
    # 表ごとの式（③ 付録の「計算式」の番号）
    MEASURE_FORMULAS = ("C-03", "C-04", "C-05", "C-10")
    ORDER_FORMULAS = ("C-01", "C-03", "C-09")
    EAL_FORMULAS = ("C-08", "C-09")
    MAX_DECISIONS = 3
    MAX_STEPS = 3

    def amount(self, value: float | None, yearly: bool = False) -> str:
        """金額に単位を付ける（例: 153 万円/年）。"""
        text = _money(value)
        unit = self.case.settings.unit
        if value is None:
            return text
        if unit:
            text = f"{text} {unit}"
        if yearly:
            text += self.t("per_year")
        return text

    def name(self, eid: str) -> str:
        """文の中の名前。日本語の ① ② では、業務と対策を「」で囲む。"""
        text = self.names.get(eid) or self.weakness_names.get(eid, eid)
        if self.plain and self.lang == "ja" and eid in self.quoted_ids:
            return f"「{text}」"
        return text

    def summary_paragraphs(self) -> list[str]:
        """結論の文章。数字はすべて計算の結果から取る。

        現状で守れない場面 → 必須の投資と金額 → 見積りによって超える場面 →
        費用対効果（推奨する組み合わせ、または元が取れる頻度）。
        """
        r = self.result
        out = []
        if r.tiers[1]:
            items = [self.t(f"sum_now_item_{row.kind}",
                            journey=self.name(row.journey),
                            scenario=self.name(row.scenario),
                            value=_plain_num(row.before),
                            limit=_plain_num(row.limit))
                     for row in r.tolerance
                     if row.before is not None
                     and row.before > row.limit + 1e-9]
            if items:
                shown = items[:self.MAX_SUMMARY_ITEMS]
                if len(items) > len(shown):
                    shown.append(self.t("sum_more",
                                        count=len(items) - len(shown)))
                out.append(self.t("sum_now_breach",
                                  items="".join(shown)).strip())
            else:
                out.append(self.t("sum_now_ok"))
            if items and not r.measures:
                out.append(self.t("sum_no_measures"))
        out += self.mandatory_sentences()
        if r.tiers[1] and not r.mandatory and self.remaining() \
                and r.measures:
            out.append(self.t("sum_residual_only",
                              items=self.remaining_items()))
        out += self.fragile_sentences()
        out += self.worst_set_sentences()
        if r.tiers[4]:
            params = {"measures": self.labels(r.recommended),
                      "cost": self.amount(r.recommended_cost["standard"]),
                      "before": self.amount(r.eal_before["standard"]),
                      "after": self.amount(r.eal_after["standard"]),
                      "net": self.amount(self.net("standard"))}
            net = self.net("standard")
            if (r.recommended == r.mandatory and net is not None
                    and net <= 1e-9):
                # 必須の対策だけで、費用が損失の減少を上回る
                key = "sum_mandatory_negative"
            else:
                key = ("sum_recommended_one" if len(r.recommended) == 1
                       else "sum_recommended")
            out.append(self.t(key, **params))
        elif r.tiers[3]:
            out.append(self.t("sum_breakeven"))
        elif r.tiers[1] and not r.tiers[2]:
            out.append(self.t("sum_no_impact"))
        return [self.tidy(p) for p in out]

    @staticmethod
    def edge(value: float | None, limit: float) -> bool:
        return value is not None and abs(value - limit) <= 1e-9

    def fragile_rows(self) -> list:
        """推奨する組み合わせの後、標準では収まるが、幅の長いほうで超える場面。"""
        return [row for row in self.result.tolerance
                if row.after is not None and row.after <= row.limit + 1e-9
                and row.after_worst is not None
                and row.after_worst > row.limit + 1e-9]

    def fragile_sentences(self) -> list[str]:
        out = []
        for row in self.fragile_rows()[:self.MAX_SUMMARY_ITEMS]:
            params = {"journey": self.name(row.journey),
                      "scenario": self.name(row.scenario),
                      "value": _plain_num(row.after),
                      "worst": _plain_num(row.after_worst),
                      "limit": _plain_num(row.limit)}
            if row.kind == "downtime" and self.edge(row.after, row.limit):
                out.append(self.t("sum_edge_downtime", **params))
            else:
                out.append(self.t(f"sum_fragile_{row.kind}", **params))
        return out

    def worst_set_sentences(self) -> list[str]:
        """最悪ケース（見積りの幅の厳しいほう）でも収まる別案。"""
        r = self.result
        if r.worst_unreachable:
            return [self.t("sum_worst_none")]
        if r.worst_set is None:
            return []
        return [self.t("sum_worst_set",
                       measures=self.labels(r.worst_set),
                       cost=self.cost_text(sorted(r.worst_set)),
                       mandatory=self.cost_text(sorted(r.mandatory)))]

    def mandatory_parts(self) -> tuple[list[str], list[str]]:
        """必須の対策を、許容限界のためのものと、規制・社内規程によるものに分ける。"""
        r = self.result
        regulatory = sorted(r.mandatory & r.regulatory)
        tolerance = sorted(r.mandatory - r.regulatory)
        return tolerance, regulatory

    def set_cost(self, ids: list[str]) -> float | None:
        costs = [row.cost["standard"] for row in self.result.measures
                 if row.measure in ids]
        return None if None in costs else sum(costs)

    def remaining(self) -> list:
        """推奨する組み合わせを行っても、許容限界を超える場面（表と同じ値）。"""
        return [row for row in self.result.tolerance
                if row.after is not None and row.after > row.limit + 1e-9]

    def remaining_items(self) -> str:
        sep = "、" if self.lang == "ja" else "; "
        return sep.join(self.t(f"residual_item_{row.kind}",
                               journey=self.name(row.journey),
                               scenario=self.name(row.scenario),
                               value=_plain_num(row.after),
                               limit=_plain_num(row.limit))
                        for row in self.remaining())

    def mandatory_sentences(self) -> list[str]:
        r = self.result
        if not r.mandatory:
            return []
        tolerance, regulatory = self.mandatory_parts()
        out = []
        if tolerance:
            key = ("sum_mandatory_partial" if self.remaining()
                   else "sum_mandatory_tolerance")
            out.append(self.t(key, measures=self.labels(tolerance)))
        if regulatory:
            out.append(self.t("sum_mandatory_regulatory",
                              measures=self.labels(regulatory)))
        if r.mandatory_cost is None:
            out.append(self.t("sum_mandatory_nocost"))
        else:
            out.append(self.t("sum_mandatory_cost",
                              cost=self.amount(r.mandatory_cost)))
        if self.remaining():
            out.append(self.t("sum_residual", items=self.remaining_items()))
        sep = "" if self.lang == "ja" else " "
        return [sep.join(out)]

    def conclusion(self) -> list[str]:
        lines = [f"## {self.t('h_conclusion')}", ""]
        paragraphs = self.summary_paragraphs()
        if self.result.tier < 0 or not paragraphs:
            return lines + [self.t("concl_nothing"), ""]
        sep = "" if self.lang == "ja" else " "
        return lines + [sep.join(paragraphs), ""]

    def first_breakeven(self, row: MeasureRow) -> tuple[str, float] | None:
        """元が取れる頻度のうち、最も低いもの（シナリオ、何年に 1 回）。"""
        rates = [(sid, rate) for sid, rate in row.breakeven.items()
                 if rate > 0]
        if not rates:
            return None
        sid, rate = min(rates, key=lambda item: (item[1], item[0]))
        return sid, 1 / rate

    def budget_item(self, row: MeasureRow) -> str | None:
        measure = self.labels([row.measure])
        if row.decision == "do":
            return self.t("budget_item_do", measure=measure)
        if row.decision == "conditional":
            if row.reason_key == "reason_required_by":
                return self.t("budget_item_required", measure=measure,
                              measures=self.plain_value(
                                  row.reason_params["measures"]))
            return self.t("budget_item_conditional", measure=measure)
        if row.decision == "frequency":
            found = self.first_breakeven(row)
            if found:
                return self.t("budget_item_frequency", measure=measure,
                              scenario=self.name(found[0]),
                              years=_money(found[1]))
        return None

    def decision_items(self) -> list[str]:
        """ご判断いただきたい事項。必須の時期と順序 → 予算に入れるか →
        保守の費用での予算の余裕 → 残る超過への対応 → 予算の見直し →
        判断できない対策 の順。"""
        r = self.result
        items = []
        sep = "、" if self.lang == "ja" else "; "
        tolerance, regulatory = self.mandatory_parts()
        if tolerance:
            key = ("decide_mandatory_partial" if self.remaining()
                   else "decide_mandatory")
            items.append(self.t(key, measures=self.labels(tolerance),
                                cost=self.cost_text(tolerance)))
        if regulatory:
            items.append(self.t("decide_regulatory",
                                measures=self.labels(regulatory),
                                cost=self.cost_text(regulatory)))
        fragile = self.fragile_rows()
        if fragile:
            situations = sep.join(
                self.t(f"fragile_item_{row.kind}",
                       journey=self.name(row.journey),
                       scenario=self.name(row.scenario))
                for row in fragile)
            if r.worst_set is not None:
                items.append(self.t(
                    "decide_fragile_worst_set", items=situations,
                    measures=self.labels(r.worst_set),
                    cost=self.cost_text(sorted(r.worst_set))))
            else:
                items.append(self.t("decide_fragile", items=situations))
        budget = [text for row in self.ordered_measures()
                  if (text := self.budget_item(row))]
        if budget:
            sep = "、" if self.lang == "ja" else "; "
            items.append(self.t("decide_budget_group",
                                items=sep.join(budget)))
        if r.budget_conservative and self.case.settings.budget:
            standard, conservative = r.budget_conservative
            items.append(self.t(
                "decide_budget_conservative",
                standard=self.amount(standard),
                conservative=self.amount(conservative),
                budget=self.amount(self.case.settings.budget.base)))
        if self.remaining() and r.measures:
            items.append(self.t("decide_residual_group",
                                items=self.remaining_items()))
        elif self.remaining():
            items.append(self.t("decide_no_measures", items=sep.join(
                dict.fromkeys(self.t("situation_item",
                                     journey=self.name(row.journey),
                                     scenario=self.name(row.scenario))
                              for row in self.remaining()))))
        if r.budget_excluded:
            items.append(self.t("decide_budget",
                                measures=self.labels(r.budget_excluded)))
        for row in r.measures:
            if row.decision == "unknown":
                items.append(self.t(
                    "decide_unknown", measure=self.labels([row.measure]),
                    reason=self.reason(row)))
        return [self.tidy(i) for i in items]

    def cost_text(self, ids: list[str]) -> str:
        cost = self.set_cost(ids)
        if cost is None:
            return self.t("cost_unknown")
        return self.amount(cost, yearly=True)

    def shown_decisions(self) -> tuple[list[str], str]:
        """① に載せる事項（3 件まで）と、残りがあるときの案内。"""
        items = self.decision_items()
        more = ""
        if len(items) > self.MAX_DECISIONS:
            more = self.t("decide_more",
                          count=len(items) - self.MAX_DECISIONS)
        return items[:self.MAX_DECISIONS], more

    def decisions(self) -> list[str]:
        items, more = self.shown_decisions()
        lines = [f"## {self.t('h_decide')}", ""]
        if not items:
            return lines + [f"- {self.t('none')}", ""]
        lines += [f"{n}. {item}" for n, item in enumerate(items, start=1)]
        return lines + (["", more] if more else []) + [""]

    def reason(self, row: MeasureRow) -> str:
        params = {k: self.plain_value(v) if self.plain else v
                  for k, v in row.reason_params.items()}
        return self.tidy(self.t(row.reason_key, **params))

    def ordered_measures(self) -> list[MeasureRow]:
        rank = {d: n for n, d in enumerate(self.DECISION_ORDER)}
        return sorted(self.result.measures,
                      key=lambda row: rank.get(row.decision, len(rank)))

    def change_text(self, change: object) -> str:
        if change.after <= change.limit + 1e-9 < change.before:
            verb = "fix"
        elif change.after > change.limit + 1e-9:
            verb = "still"
        else:
            verb = "cut"
        critical = [j for j in self.case.journeys if j.critical]
        if len(critical) > 1:
            where = self.t("where_both", journey=self.name(change.journey),
                           scenario=self.name(change.scenario))
        else:
            where = self.t("where_scenario",
                           scenario=self.name(change.scenario))
        return self.t(f"benefit_{verb}_{change.kind}", where=where,
                      before=_plain_num(change.before),
                      after=_plain_num(change.after),
                      limit=_plain_num(change.limit))

    MAX_CHANGES = 2

    def main_changes(self, changes: tuple) -> list:
        """「何が良くなるか」で示す変化。許容限界に収まるものはすべて
        （上限 2 件）、なければ最も大きく短くなるもの 1 件。"""
        def fixed(c: object) -> bool:
            return c.after <= c.limit + 1e-9 < c.before

        def score(c: object) -> tuple:
            return (not fixed(c), c.kind != "downtime",
                    -(c.before - c.after), c.journey, c.scenario)
        ordered = sorted(changes, key=score)
        chosen = [c for c in ordered if fixed(c)][:self.MAX_CHANGES]
        return chosen or ordered[:1]

    def benefit(self, row: MeasureRow) -> str:
        """何が良くなるか。数字はすべて計算の結果から取る。"""
        if row.decision in ("skip", "unknown"):
            return self.reason(row)
        parts = []
        if row.reason_key == "reason_regulatory":
            parts.append(self.reason(row))
        shown = self.main_changes(row.changes)
        parts += [self.change_text(c) for c in shown]
        if len(row.changes) > len(shown):
            parts.append(self.t("benefit_more",
                                count=len(row.changes) - len(shown)))
        if self.result.tiers[4]:
            net, cost = row.net.get("standard"), row.cost.get("standard")
            if net is not None and cost is not None and net + cost > 1e-9:
                parts.append(self.t("benefit_eal",
                                    amount=self.amount(net + cost)))
                if row.reason_key == "reason_pays_standard_only":
                    parts.append(self.t("benefit_conditional"))
        elif (found := self.first_breakeven(row)) is not None:
            parts.append(self.t("benefit_breakeven",
                                scenario=self.name(found[0]),
                                years=_money(found[1])))
        if not parts:
            parts.append(self.reason(row))
        sep = "" if self.lang == "ja" else " "
        return self.tidy(sep.join(parts))

    def option_rows(self) -> list[list[str]]:
        """投資案の一覧（対策・判断・年あたりの費用・何が良くなるか）。"""
        return [[self.label(row.measure),
                 self.t(f"decision_{row.decision}"),
                 self.amount(row.cost["standard"], yearly=True),
                 self.benefit(row)]
                for row in self.ordered_measures()]

    def option_headers(self) -> list[str]:
        return [self.t("col_measure"), self.t("col_decision"),
                self.t("col_cost_short"), self.t("col_benefit")]

    def options(self) -> list[str]:
        lines = [f"## {self.t('h_options')}", ""]
        if not self.result.measures:
            return lines + [self.t("no_measures"), ""]
        lines += _table(self.option_headers(), self.option_rows())
        return lines + ["", *self.options_notes()]

    def options_notes(self) -> list[str]:
        """推奨する組み合わせが 2 つ以上のときだけ、差であることを書く。"""
        if len(self.result.recommended) > 1:
            return [self.t("options_note"), ""]
        return []

    def firmness(self) -> str:
        """判断の確かさを 1 文で。"""
        key = "provisional" if self.result.provisional else "firm"
        head = self.t(f"html_kpi_basis_{key}")
        sep = "。" if self.lang == "ja" else ". "
        return f"**{head}**{sep}" + self.t(f"html_kpi_basis_desc_{key}")

    def confidence_section(self) -> list[str]:
        lines = [f"## {self.t('h_confidence')}", "", self.firmness(), ""]
        steps = self.result.steps
        for n, step in enumerate(steps[:self.MAX_STEPS], start=1):
            text, target, _ = self.step_text(step)
            lines.append(f"{n}. {self.step_line(text, target)}")
        if len(steps) > self.MAX_STEPS:
            lines += ["", self.t("confidence_more",
                                 count=len(steps) - self.MAX_STEPS)]
        return lines + [""]

    def step_line(self, text: str, target: str) -> str:
        if target in ("-", ""):
            return text
        sep = ": " if self.lang != "ja" else "："
        return f"{target}{sep}{text}"

    def used_terms(self) -> list[str]:
        """① 判断の要約で使った言葉だけを、用語の章に載せる。"""
        r = self.result
        used = {"evidence"}
        if r.tiers[1]:
            used |= {"tolerance", "scenario", "situation", "downtime"}
        if r.mandatory:
            used.add("mandatory")
        if r.measures:
            used |= {"annual_cost", "views"}
        if r.tiers[4]:
            used |= {"views", "eal", "net"}
        elif r.tiers[3] or any(row.decision == "frequency"
                               for row in r.measures):
            used.add("breakeven")
        return [key for key in self.TERMS if key in used]

    def term_items(self) -> list[tuple[str, str]]:
        found = []
        for key in self.used_terms():
            name, _, text = self.t(f"term_{key}").partition("|")
            found.append((name, text))
        return found

    # --- 根拠（① ② では名前、③ では記号） ---
    def basis_names(self, formulas: object = (), evidence: object = (),
                    sources: object = ()) -> list[tuple[str, list[str]]]:
        """根拠を名前で示す（数値の出どころ・計算式・参照した文書）。"""
        groups = []
        ev = [self.evidence_name(e) for e in sorted(set(evidence or ()))]
        if ev:
            groups.append(("refs_evidence", list(dict.fromkeys(ev))))
        fs = [self.t(f"f_{f}_name") for f in formulas or ()]
        if fs:
            groups.append(("refs_formulas", list(dict.fromkeys(fs))))
        ss = [short_name(sid, self.lang) for sid in sources or ()]
        if ss:
            groups.append(("refs_sources", list(dict.fromkeys(ss))))
        return groups

    def basis_lines(self, formulas: object = (), evidence: object = (),
                    sources: object = ()) -> list[str]:
        """Markdown の ① ② で、表の後ろに置く「根拠」（名前の箇条書き）。"""
        groups = self.basis_names(formulas, evidence, sources)
        if not groups:
            return []
        sep = "、" if self.lang == "ja" else "; "
        return [f"**{self.t('h_refs')}**", ""] + [
            f"- {self.t(key)}: " + sep.join(names) for key, names in groups]

    def refcell(self, formulas: tuple[str, ...], evidence: object,
                pool: dict) -> str:
        """表の「根拠」の列。plain のときは列を作らず、pool に集める。"""
        if self.plain:
            pool.setdefault("f", []).extend(formulas)
            pool.setdefault("e", set()).update(evidence or ())
            return ""
        return f"{', '.join(formulas)}; {_refs(evidence)}"

    def emit(self, headers: list[str], rows: list[list[object]],
             pool: dict) -> list[str]:
        """表を書く。plain のときは「根拠」の列を落とし、表の後にまとめる。"""
        if not self.plain:
            return _table(headers, rows)
        headers, rows = _drop_empty(headers[:-1], [r[:-1] for r in rows])
        lines = _table(headers, rows)
        extra = self.basis_lines(dict.fromkeys(pool.get("f", ())),
                                 pool.get("e", ()), pool.get("s", ()))
        return lines + ([""] + extra if extra else [])

    def terms(self) -> list[str]:
        lines = [f"## {self.t('h_terms')}", "", self.t("terms_lead"), ""]
        lines += [f"- **{name}**: {text}" for name, text in self.term_items()]
        return lines + [""]

    # --- まだ確かでない数字 ---
    # 入力の種類ごとの単位（許容限界は項目で決める）
    CHECK_UNITS = {"recovery": "h", "data": "min", "detection": "h",
                   "impact": "money", "frequency": "freq", "cost": "money"}

    def check_unit(self, item: object) -> str:
        unit = self.CHECK_UNITS.get(item.category)
        if unit is None:
            where = item.where
            if "max_data_loss_min" in where or "data_loss_min" in where:
                unit = "min"
            elif "max_loss" in where:
                unit = "money"
            else:
                unit = "h"
        return unit

    def check_value(self, item: object) -> str:
        """例: 4 時間（0.5〜24 時間）、360 万円。"""
        unit = self.check_unit(item)
        if unit == "money":
            text = self.amount(item.base)
            span = (f"{self.amount(item.low)}〜{self.amount(item.high)}"
                    if self.lang == "ja" else
                    f"{self.amount(item.low)} to {self.amount(item.high)}")
        else:
            low, base, high = item.low, item.base, item.high
            if unit == "h" and 0 < high < 1:
                unit = "min"
                low, base, high = (round(v * 60) for v in (low, base, high))
            item = type(item)(item.category, item.where, low, base, high,
                              item.grade, item.evidence)
            word = {"h": self.t("unit_hours"), "min": self.t("unit_minutes"),
                    "freq": self.t("per_year_count")}[unit]
            text = f"{_plain_num(item.base)} {word}"
            span = (f"{_plain_num(item.low)}〜{_plain_num(item.high)} {word}"
                    if self.lang == "ja" else
                    f"{_plain_num(item.low)} to {_plain_num(item.high)} "
                    f"{word}")
        if abs(item.high - item.low) > 1e-9:
            text += f"（{span}）" if self.lang == "ja" else f" ({span})"
        return text

    def check_groups(self) -> list[list]:
        """確かでない数字。同じ対策の費用の内訳は 1 つにまとめる。"""
        groups: list[list] = []
        for item in self.result.checks:
            head = item.where.partition(".")[0]
            last = groups[-1] if groups else None
            if (item.category == "cost" and last
                    and last[0].category == "cost"
                    and last[0].where.partition(".")[0] == head):
                last.append(item)
            else:
                groups.append([item])
        return groups

    def check_rows(self) -> list[list[str]]:
        sep = "、" if self.lang == "ja" else "; "
        rows = []
        for group in self.check_groups():
            first = group[0]
            grade = ("assumption" if any(i.grade == "assumption"
                                         for i in group) else "estimated")
            sources = sep.join(dict.fromkeys(
                self.evidence_name(e) for i in group for e in i.evidence))
            if len(group) == 1:
                name, value = self.plain_place(first.where), \
                    self.check_value(first)
            else:
                head = first.where.partition(".")[0]
                name = self.t("cost_parts", measure=self.labels([head]))
                value = sep.join(
                    self.t(f"field_{i.where.rsplit('.', 1)[-1]}")
                    + f" {self.check_value(i)}" for i in group)
            rows.append([name, value, self.t(f"check_grade_{grade}"),
                         sources, self.t(f"how_{first.category}")])
        return rows

    def check_grades(self) -> list[str]:
        return ["assumption" if any(i.grade == "assumption" for i in g)
                else "estimated" for g in self.check_groups()]

    def check_headers(self) -> list[str]:
        return [self.t("col_check_item"), self.t("col_value"),
                self.t("col_check_grade"), self.t("col_source"),
                self.t("col_check_how")]

    def check_count(self) -> str:
        items = self.result.checks
        return self.t("checks_count", total=len(items),
                      assumption=sum(1 for c in items
                                     if c.grade == "assumption"),
                      estimated=sum(1 for c in items
                                    if c.grade == "estimated"))

    def checks(self) -> list[str]:
        lines = [f"## {self.t('h_checks')}", ""]
        if not self.result.checks:
            return lines + [self.t("checks_none"), ""]
        lines += [self.t("checks_lead") + self.check_count(), ""]
        return lines + _table(self.check_headers(), self.check_rows()) + [""]

    def step_text(self, step: Step) -> tuple[str, str, str]:
        """工程の文、対象、理由。"""
        params = step.kwargs()
        if "scenario" in params:
            sid = str(params["scenario"])
            params["scenario"] = (self.labels([sid]) if self.plain
                                  else self.label(sid))
        if "measures" in params:
            params["measures"] = self.labels(
                str(params["measures"]).split(", "))
        target = "-"
        if step.target != "-":
            target = self.labels(step.target.split(", "))
        return (self.tidy(self.t(step.key, **params)), target,
                self.t(step.reason))

    def steps(self) -> list[str]:
        lines = [f"## {self.t('h_steps')}", "", self.t("steps_lead"), ""]
        if not self.result.steps:
            return lines + [self.t("steps_none"), ""]
        rows = []
        pool: dict = {"s": []}
        for n, step in enumerate(self.result.steps, start=1):
            text, target, why = self.step_text(step)
            pool["s"].extend(step.sources)
            rows.append([str(n), target, text, why, ", ".join(step.sources)])
        pool["s"] = list(dict.fromkeys(pool["s"]))
        return lines + self.emit(["#", self.t("col_target_item"),
                                  self.t("col_step"), self.t("col_why"),
                                  self.t("col_sources")], rows, pool) + [""]

    # --- 段階 ---
    def tiers(self) -> list[str]:
        r = self.result
        rows = [[f"L{level}", self.t(f"tier_{level}"),
                 self.t(f"tier_{level}_needs"),
                 self.t("tier_ok") if r.tiers[level] else self.t("tier_ng")]
                for level in range(5)]
        lines = [f"## {self.t('h_tiers')}", ""]
        lines += _table([self.t("col_tier"), self.t("col_outputs"),
                         self.t("col_needs"), self.t("col_status")], rows)
        lines += ["", self.t("next_inputs"), ""]
        if r.missing:
            lines += [f"- {self.issue(item)}" for item in r.missing]
        else:
            lines.append(f"- {self.t('none')}")
        return lines + [""]

    def breakeven(self, row: MeasureRow) -> str:
        if not row.breakeven:
            return "-"
        parts = []
        for sid, rate in sorted(row.breakeven.items()):
            if rate <= 0:
                parts.append(self.t("breakeven_free",
                                    scenario=(self.labels([sid])
                                              if self.plain
                                              else self.label(sid))))
            else:
                parts.append(self.t("breakeven_item",
                                    scenario=(self.labels([sid])
                                              if self.plain
                                              else self.label(sid) + " "),
                                    rate=f"{rate:.3g}",
                                    years=_money(1 / rate)))
        return "; ".join(parts)

    # --- 耐性度・目標 ---
    @staticmethod
    def tolerance_formulas(row: object) -> tuple[str, ...]:
        """耐性度の行の式。MAD を金額の許容限界から求めたら C-11 も付ける。"""
        if getattr(row, "mad_from_loss", False):
            return ("C-01", "C-11")
        return ("C-01",)

    def loss_notes(self) -> list[str]:
        """金額の許容限界から MAD を求めた業務の説明（C-11）。"""
        notes = []
        for journey in self.case.journeys:
            if journey.mad_from_loss and journey.max_loss and journey.mad:
                notes.append(self.t(
                    "loss_tolerance_note", journey=self.name(journey.id),
                    limit=self.amount(journey.max_loss.base),
                    hours=_plain_num(journey.mad.base)))
        return notes

    def tolerance(self) -> list[str]:
        r = self.result
        lines = [f"## {self.t('h_tolerance')}", ""]
        if not r.tolerance:
            return lines + [self.t("no_tolerance_rows"), ""]
        rows = []
        pool: dict = {}
        for row in r.tolerance:
            unit = self.unit(row.kind)
            bottlenecks = self.labels(row.bottlenecks) \
                if row.bottlenecks else "-"
            if row.kind != "downtime" and self.plain:
                bottlenecks = "-"
            rows.append([
                self.label(row.journey), self.label(row.scenario),
                self.t(f"kind_{row.kind}"), self.qty(row.limit, unit),
                self.qty(row.before, unit),
                self.judge(row.before, row.limit, row.before_worst),
                self.qty(row.after, unit),
                self.judge(row.after, row.limit, row.after_worst),
                bottlenecks,
                self.refcell(self.tolerance_formulas(row), row.evidence,
                             pool)])
        pool["s"] = sorted({sid for f in pool.get("f", ())
                            for sid in sources_for(f)})
        lines += self.emit([self.t("col_journey"), self.t("col_scenario"),
                            self.t("col_kind"), self.t("col_limit"),
                            self.t("col_now"), self.t("col_judge"),
                            self.t("col_after"), self.t("col_judge"),
                            self.t("col_bottleneck"), self.t("col_basis")],
                           rows, pool)
        lines += [""] + [f"- {note}" for note in self.loss_notes()]
        return lines + ["", self.tidy(self.t(
            "after_note", measures=self.labels(r.recommended))), ""]

    def targets(self) -> list[str]:
        r = self.result
        lines = [f"## {self.t('h_targets')}", ""]
        if not r.targets:
            return lines + [self.t("no_target_rows"), ""]
        rows = []
        for row in r.targets:
            unit = self.unit(row.kind)
            current = "-"
            if row.current is not None:
                current = f"{_num(row.current)} {unit}"
            formula = "C-06" if row.kind == "rto" else "C-07"
            rows.append([
                self.label(row.component), self.label(row.scenario),
                self.t(f"kind_{row.kind}"), f"{_num(row.target)} {unit}",
                current, self.judge(row.current, row.target),
                self.labels(row.basis), f"{formula}; {_refs(row.evidence)}"])
        lines += _table([self.t("col_component"), self.t("col_scenario"),
                         self.t("col_kind"), self.t("col_target"),
                         self.t("col_current"), self.t("col_judge"),
                         self.t("col_based_on"), self.t("col_basis")], rows)
        return lines + ["", self.t("target_note"), ""]

    # --- 弱点・対策 ---
    def confidence(self, ids: tuple[str, ...]) -> str:
        levels = {self.case.evidence[eid].confidence for eid in ids
                  if eid in self.case.evidence}
        for level in ("unconfirmed", "estimated", "assumed", "confirmed"):
            if level in levels:
                return self.t(f"conf_{level}")
        return "-"

    def weaknesses(self) -> list[str]:
        r = self.result
        lines = [f"## {self.t('h_weaknesses')}", ""]
        if not r.weaknesses:
            return lines + [self.t("no_weaknesses"), ""]
        index = {w.id: w for w in self.case.weaknesses}
        rows = []
        for row in r.weaknesses:
            weakness = index[row.weakness]
            journey = self.label(row.journey) if row.journey != "-" else "-"
            summary = weakness.summary
            if weakness.ref:
                summary = f"{summary} [{weakness.ref}]"
            rows.append([
                row.weakness, self.label(weakness.component),
                self.label(row.scenario), summary,
                weakness.category, weakness.severity,
                self.confidence(weakness.evidence), journey,
                _num(row.current), _num(row.potential_hours),
                _money(row.potential_loss),
                ", ".join(row.together) or self.t("none"),
                ", ".join(row.measures) or self.t("none"),
                f"C-01, C-02; {_refs(weakness.evidence)}"])
        lines += _table([self.t("col_weakness"), self.t("col_component"),
                         self.t("col_scenario"), self.t("col_summary"),
                         self.t("col_category"), self.t("col_severity"),
                         self.t("col_confidence"), self.t("col_journey"),
                         self.t("col_now_hours"),
                         self.t("col_potential_hours"),
                         self.t("col_potential_loss"),
                         self.t("col_together"), self.t("col_measures"),
                         self.t("col_basis")], rows)
        return lines + ["", self.t("weakness_note"), ""]

    def measure_evidence(self, measure_id: str) -> str:
        return _refs(self.measure_evidence_ids(measure_id))

    def measure_evidence_ids(self, measure_id: str) -> set[str]:
        measure = next(m for m in self.case.measures if m.id == measure_id)
        found: set[str] = set()
        for effect in measure.effects:
            for part in (effect.recovery, effect.overhead, effect.data_loss):
                if part:
                    found |= set(part.evidence)
        if measure.cost:
            for part in (measure.cost.one_time, measure.cost.annual_infra,
                         measure.cost.annual_ops):
                if part:
                    found |= set(part.evidence)
        return found

    def cost_cell(self, row: MeasureRow) -> str:
        standard, conservative = row.cost["standard"], row.cost["conservative"]
        if not self.plain:
            return f"{_money(standard)} ({_money(conservative)})"
        text = self.amount(standard, yearly=True)
        if None not in (standard, conservative) and \
                abs(standard - conservative) > 1e-9:
            text += self.t("cost_conservative",
                           cost=self.amount(conservative, yearly=True))
        return text

    def measures(self) -> list[str]:
        r = self.result
        lines = [f"## {self.t('h_measures')}", ""]
        if not r.measures:
            return lines + [self.t("no_measures"), ""]
        rows = []
        pool: dict = {"s": sorted({sid for f in self.MEASURE_FORMULAS
                                   for sid in sources_for(f)})}
        for row in r.measures:
            reductions = "; ".join(
                f"{self.label(sid)}: {_money(value)}"
                for sid, value in sorted(row.reductions.items())) or "-"
            net = "-"
            if row.net:
                net = " / ".join(_money(row.net.get(mode))
                                 for mode in VIEWS)
            multiplier = "-"
            if row.multiplier is not None:
                multiplier = f"{row.multiplier:.2f}"
            rows.append([
                self.label(row.measure), self.t(f"decision_{row.decision}"),
                self.reason(row), self.cost_cell(row),
                reductions, self.breakeven(row), multiplier, net,
                self.refcell(self.MEASURE_FORMULAS,
                             self.measure_evidence_ids(row.measure), pool)])
        lines += self.emit([self.t("col_measure"), self.t("col_decision"),
                            self.t("col_reason"),
                            self.t("col_cost_plain" if self.plain
                                   else "col_cost"),
                            self.t("col_reduction"), self.t("col_breakeven"),
                            self.t("col_multiplier"), self.t("col_net"),
                            self.t("col_basis")], rows, pool)
        if len(r.recommended) > 1:
            lines += ["", self.tidy(self.t(
                "measure_note", measures=self.labels(r.recommended)))]
        return lines + [""]

    def order(self) -> list[str]:
        """順番の目安: 選んだ対策を 1 つだけ行ったときの効果。"""
        r = self.result
        lines = [f"## {self.t('h_order')}", ""]
        chosen = [row for row in r.measures
                  if row.decision in ("mandatory", "do", "conditional")]
        if not chosen:
            return lines + [self.t("none"), ""]
        now = "-" if r.breaches_now is None else str(r.breaches_now)
        rows = []
        pool: dict = {"s": sorted({sid for f in self.ORDER_FORMULAS
                                   for sid in sources_for(f)})}
        for row in chosen:
            breaches = "-"
            if row.alone_breaches is not None:
                breaches = f"{now} → {row.alone_breaches}"
            reductions = "; ".join(
                f"{self.label(sid)}: {_money(value)}"
                for sid, value in sorted(row.alone_reductions.items()))
            rows.append([
                self.label(row.measure), self.t(f"decision_{row.decision}"),
                breaches, reductions or self.t("none"),
                _money(row.alone_net),
                self.refcell(self.ORDER_FORMULAS,
                             self.measure_evidence_ids(row.measure), pool)])
        lines += self.emit([self.t("col_measure"), self.t("col_decision"),
                            self.t("col_alone_breaches"),
                            self.t("col_alone_reduction"),
                            self.t("col_alone_net"), self.t("col_basis")],
                           rows, pool)
        return lines + ["", self.t("order_note"), ""]

    def chosen_rows(self) -> list[MeasureRow]:
        return [row for row in self.result.measures
                if row.decision in ("mandatory", "do", "conditional")]

    def reason_parts(self) -> list:
        """② 判断の理由の節。中身のない節は出さない。"""
        parts = [self.terms, self.tolerance, self.measures]
        if self.result.tiers[4]:
            parts.append(self.eal)
        if len(self.chosen_rows()) > 1:
            parts.append(self.order)
        return parts + [self.checks, self.steps, self.questions, self.notes]

    def eal(self) -> list[str]:
        r = self.result
        lines = [f"## {self.t('h_eal')}", ""]
        if not r.tiers[4]:
            return lines + [self.t("no_eal"), ""]
        rows = []
        pool: dict = {"s": sorted({sid for f in self.EAL_FORMULAS
                                   for sid in sources_for(f)})}
        for mode in VIEWS:
            before, after = r.eal_before[mode], r.eal_after[mode]
            reduction = None if None in (before, after) else before - after
            rows.append([self.t(f"mode_{mode}"), _money(before),
                         _money(after), _money(reduction),
                         _money(r.recommended_cost[mode]),
                         _money(self.net(mode)),
                         self.refcell(self.EAL_FORMULAS, (), pool)])
        lines += self.emit([self.t("col_mode"), self.t("col_eal_before"),
                            self.t("col_eal_after"), self.t("col_reduce"),
                            self.t("col_cost_year"), self.t("col_net_year"),
                            self.t("col_basis")], rows, pool)
        return lines + ["", self.tidy(self.t(
            "eal_note", measures=self.labels(r.recommended))), ""]

    # --- 質問・注意・前提・根拠・式 ---
    def questions(self) -> list[str]:
        r = self.result
        lines = [f"## {self.t('h_questions')}", ""]
        found = r.questions + r.missing
        if self.plain:
            found = [i for i in found if i.key != "estimated_used"]
        items = [self.issue(item) for item in found]
        if not items:
            return lines + [self.t("none"), ""]
        return lines + [f"{n}. {item}" for n, item in
                        enumerate(dict.fromkeys(items), start=1)] + [""]

    def notes(self) -> list[str]:
        lines = [f"## {self.t('h_notes')}", ""]
        warnings = self.result.warnings
        if self.plain:
            # ① に載せたものは、② では繰り返さない
            warnings = [i for i in warnings
                        if not i.key.startswith("fragile_")
                        and i.key != "budget_conservative"]
        lines += [f"- {self.issue(item)}" for item in warnings]
        lines += [f"- {self.t(key)}" for key in self.limit_keys()]
        return lines + [""]

    def limit_keys(self) -> list[str]:
        """前提の限界のうち、このケースに当てはまるもの。"""
        r, case = self.result, self.case
        keys = []
        if any(s.frequency for s in case.scenarios):
            keys.append("limit_frequency")
        tested = any(s.key == "step_after_test" for s in r.steps)
        if any(m.effects for m in case.measures) and not (
                self.plain and tested):
            keys.append("limit_design_values")
        if len(case.journeys) > 1:
            keys.append("limit_double_count")
        keys.append("limit_series")
        if r.tiers[2] and any(j.max_data_loss for j in case.journeys):
            keys.append("limit_data_money")
        keys.append("limit_scope")
        return keys

    def settings(self) -> list[str]:
        s = self.case.settings
        budget = self.t("none")
        if s.budget is not None:
            budget = f"{_money(s.budget.base)} ({_refs(s.budget.evidence)})"
        search = self.t("search_all")
        if not self.result.exhaustive:
            search = self.t("search_greedy")
        rows = [[self.t("set_horizon"), f"{s.horizon_years:g}"],
                [self.t("set_rate"), f"{s.discount_rate:g}"],
                [self.t("set_budget"), budget],
                [self.t("set_modes"), self.t("set_modes_text")],
                [self.t("set_search"), search]]
        lines = [f"## {self.t('h_settings')}", ""]
        lines += _table([self.t("col_item"), self.t("col_value")], rows)
        return lines + [""]

    def evidence(self) -> list[str]:
        lines = [f"## {self.t('h_evidence')}", ""]
        if not self.case.evidence:
            return lines + [self.t("none"), ""]
        rows = []
        for eid, item in sorted(self.case.evidence.items()):
            who = " ".join(part for part in (item.confirmed_by,
                                             item.confirmed_at,
                                             item.retrieved_at) if part)
            kind = "-"
            if item.kind in EVIDENCE_KINDS:
                kind = self.t(f"kind_{item.kind}")
            rows.append([eid, kind, self.t(f"conf_{item.confidence}"),
                         item.source or "-", item.note or "-", who or "-"])
        lines += _table([self.t("col_id"), self.t("col_kind_ev"),
                         self.t("col_confidence"), self.t("col_source"),
                         self.t("col_note"), self.t("col_who")], rows)
        return lines + [""]

    def formulas(self) -> list[str]:
        rows = [[fid, self.t(f"f_{fid}_name"), self.t(f"f_{fid}_text"),
                 ", ".join(sources_for(fid)) or "-"]
                for fid in FORMULAS]
        lines = [f"## {self.t('h_formulas')}", ""]
        lines += _table([self.t("col_id"), self.t("col_output"),
                         self.t("col_formula"), self.t("col_sources")], rows)
        return lines + [""]

    def sources(self) -> list[str]:
        """方法の根拠: 計算と判断のしかたの出典。"""
        rows = [[s.id, s.title, s.url, s.retrieved_at,
                 self.t(f"src_{s.id}_use")] for s in SOURCES]
        lines = [f"## {self.t('h_sources')}", ""]
        lines += _table([self.t("col_id"), self.t("col_title"),
                         self.t("col_url"), self.t("col_retrieved"),
                         self.t("col_use")], rows)
        return lines + ["", self.t("sources_note"), ""]


def render_markdown(case: Case, result: Analysis, info: RunInfo,
                    lang: str) -> str:
    """Markdown の表でレポートを書く（HTML と同じ順）。

    ① 判断の要約 → ② 判断の理由 → ③ 検証のための付録。① ② では記号
    （C-xx・E-xx・S-xx）を出さず、根拠は表や節の後ろに名前でまとめる。
    """
    w = _Writer(case, result, lang)
    lines = w.header(info)
    w.plain = True
    lines += [f"# {w.t('html_group_sheet')}", ""] + w.provisional()
    for part in (w.conclusion, w.decisions, w.options, w.confidence_section):
        lines += part()
    lines += [f"# {w.t('html_group_reason')}", ""]
    for part in w.reason_parts():
        lines += part()
    w.plain = False
    lines += [f"# {w.t('html_group_appendix')}", ""]
    for part in (w.evidence, w.formulas, w.sources, w.settings, w.targets,
                 w.weaknesses, w.tiers):
        lines += part()
    return "\n".join(lines).rstrip() + "\n"


def render_validation(case: Case, result: Analysis | None, info: RunInfo,
                      lang: str, fmt: str) -> str:
    """ケースファイルの確認結果（validate）を書く。"""
    errors = [i for i in case.issues if i.level == "error"]
    warnings = [i for i in case.issues if i.level == "warning"]
    questions = [i for i in case.issues if i.level == "question"]
    missing: list[Issue] = []
    if result is not None:
        warnings, questions = result.warnings, result.questions
        missing = result.missing
    if fmt == "json":
        payload = {
            "report_schema_version": REPORT_SCHEMA_VERSION,
            "tool": {"name": "fsi-resilience-investment-planning",
                     "version": info.tool_version},
            "generated_at": info.generated_at,
            "case_file": info.case_path,
            "sha256": info.sha256,
            "lang": lang,
            "valid": not errors,
            "tier": None if result is None else result.tier,
            "tiers": None if result is None else {
                f"L{k}": v for k, v in sorted(result.tiers.items())},
            "errors": [issue_json(i, lang) for i in errors],
            "warnings": [issue_json(i, lang) for i in warnings],
            "questions": [issue_json(i, lang) for i in questions],
            "missing": [issue_json(i, lang) for i in missing],
        }
        return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    if errors:
        verdict = t("v_result_ng", lang, count=len(errors))
        tier = t("v_tier_after_fix", lang)
    else:
        verdict = t("v_result_ok", lang)
        tier = t("none", lang)
        if result is not None and result.tier >= 0:
            tier = f"L{result.tier} ({t(f'tier_{result.tier}', lang)})"
    lines = [f"# {t('v_title', lang)}", "",
             f"- {t('v_file', lang)}: {info.case_path}"
             f" (SHA-256: {info.sha256})",
             f"- {t('v_result', lang)}: {verdict}",
             f"- {t('v_tier', lang)}: {tier}",
             "- " + t("v_counts", lang, errors=len(errors),
                      warnings=len(warnings), questions=len(questions)),
             ""]
    for key, items in (("v_errors", errors), ("v_warnings", warnings),
                       ("v_questions", questions), ("v_missing", missing)):
        lines += [f"## {t(key, lang)}", ""]
        texts = list(dict.fromkeys(t(i.key, lang, **i.kwargs())
                                   for i in items))
        if texts:
            lines += [f"{n}. {text}" for n, text in
                      enumerate(texts, start=1)]
        else:
            lines.append(t("none", lang))
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def issue_json(item: Issue, lang: str) -> dict:
    """見つけたことを JSON の形にする。"""
    return {"level": item.level, "key": item.key,
            "params": {k: str(v) for k, v in item.params},
            "message": t(item.key, lang, **item.kwargs())}


def _row_json(row: object) -> dict:
    result = {}
    for key, value in vars(row).items():
        if isinstance(value, (set, frozenset)):
            value = sorted(value)
        elif isinstance(value, tuple):
            value = [vars(v) if hasattr(v, "__dataclass_fields__") else v
                     for v in value]
        result[key] = value
    return result


def _budget_json(over: tuple[float, float] | None) -> dict | None:
    if over is None:
        return None
    return {"standard": over[0], "conservative": over[1]}


def render_json(case: Case, result: Analysis, info: RunInfo,
                lang: str) -> str:
    """JSON でレポートを書く（references/report.schema.json の形）。"""
    payload = {
        "report_schema_version": REPORT_SCHEMA_VERSION,
        "tool": {"name": "fsi-resilience-investment-planning",
                 "version": info.tool_version},
        "generated_at": info.generated_at,
        "case_file": info.case_path,
        "sha256": info.sha256,
        "lang": lang,
        "title": case.settings.title,
        "unit": case.settings.unit,
        "tier": result.tier,
        "tiers": {f"L{k}": v for k, v in sorted(result.tiers.items())},
        "mandatory": sorted(result.mandatory),
        "mandatory_cost": result.mandatory_cost,
        "residual_breaches": [_row_json(b) for b in result.residual],
        "recommended": sorted(result.recommended),
        "recommended_cost": result.recommended_cost,
        "eal_before": result.eal_before,
        "eal_after": result.eal_after,
        "budget_excluded": list(result.budget_excluded),
        "budget_conservative": _budget_json(result.budget_conservative),
        "breaches_now": result.breaches_now,
        "provisional": result.provisional,
        "basis": [{"category": row.category, "counts": row.counts}
                  for row in result.basis],
        "fragile": [list(pair) for pair in result.fragile],
        "worst_set": (None if result.worst_set is None
                      else sorted(result.worst_set)),
        "worst_set_cost": result.worst_set_cost,
        "worst_unreachable": result.worst_unreachable,
        "checks": [vars(item) | {"evidence": list(item.evidence)}
                   for item in result.checks],
        "steps": [{"key": s.key, "target": s.target, "reason": s.reason,
                   "sources": list(s.sources),
                   "params": {k: str(v) for k, v in s.params}}
                  for s in result.steps],
        "tolerance": [_row_json(row) for row in result.tolerance],
        "targets": [_row_json(row) for row in result.targets],
        "weaknesses": [_row_json(row) for row in result.weaknesses],
        "measures": [_row_json(row) for row in result.measures],
        "missing": [issue_json(i, lang) for i in result.missing],
        "questions": [issue_json(i, lang) for i in result.questions],
        "warnings": [issue_json(i, lang) for i in result.warnings],
        "evidence": {eid: vars(item)
                     for eid, item in sorted(case.evidence.items())},
        "sources": [{"id": s.id, "title": s.title, "url": s.url,
                     "retrieved_at": s.retrieved_at,
                     "formulas": list(s.formulas),
                     "use": t(f"src_{s.id}_use", lang)} for s in SOURCES],
    }
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"


# 表計算ソフトが式として読む先頭の文字（CSV インジェクション、CWE-1236）
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def _csv_text(value: object) -> object:
    """文字列のセルが式として実行されないように、先頭に ' を付ける。

    対策の名前や理由にはケースファイルの文がそのまま入る。数値はそのまま。
    """
    if isinstance(value, str) and value.startswith(_FORMULA_START):
        return "'" + value
    return value


def render_csv(case: Case, result: Analysis, lang: str) -> str:
    """対策の判断表を CSV で書く（表計算ソフトで開くため）。"""
    buffer = io.StringIO()
    out = csv.writer(buffer, lineterminator="\n")
    out.writerow(["measure", "name", "decision", "reason",
                  "annual_cost_standard", "annual_cost_conservative",
                  "annual_cost_optimistic", "reduction_per_incident",
                  "breakeven_per_year", "frequency_multiplier",
                  "net_conservative", "net_standard", "net_optimistic",
                  "alone_reduction_per_incident", "alone_breaches",
                  "alone_net_standard"])
    names = {m.id: m.name for m in case.measures}
    for row in result.measures:
        out.writerow([_csv_text(cell) for cell in (
            row.measure, names.get(row.measure, ""),
            t(f"decision_{row.decision}", lang),
            t(row.reason_key, lang, **row.reason_params),
            row.cost["standard"], row.cost["conservative"],
            row.cost["optimistic"],
            "; ".join(f"{k}={v:.6g}" for k, v in
                      sorted(row.reductions.items())),
            "; ".join(f"{k}={v:.6g}" for k, v in
                      sorted(row.breakeven.items())),
            row.multiplier, row.net.get("conservative"),
            row.net.get("standard"), row.net.get("optimistic"),
            "; ".join(f"{k}={v:.6g}" for k, v in
                      sorted(row.alone_reductions.items())),
            row.alone_breaches, row.alone_net)])
    return buffer.getvalue()
