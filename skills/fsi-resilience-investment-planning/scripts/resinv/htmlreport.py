"""レポートを 1 つの HTML ファイルで書く（画面で読む・会議で映す・印刷する）。

数字と文言は Markdown のレポートと同じもの（report.py の _Writer）を使う。
JavaScript と外部のファイル（フォント・画像・CSS）は使わない。CSS は
assets/report.css を埋め込む。お客様のデータは、すべて html.escape で逃がす。
"""

import html
import re
from pathlib import Path

from .analysis import Analysis, MeasureRow, ToleranceRow
from .model import EVIDENCE_KINDS, Case
from .report import (FORMULAS, VIEWS, RunInfo, _drop_empty, _money, _num,
                     _plain_num, _Writer)
from .sources import SOURCE_IDS, SOURCES, short_name, sources_for
from .texts import t

CSS_PATH = Path(__file__).resolve().parents[2] / "assets" / "report.css"
# 外部の読み込みとスクリプトを止める（インラインの style だけを許す）
CSP = "default-src 'none'; style-src 'unsafe-inline'; img-src data:"
# 棒のいちばん長いもの（値のラベルを右に置く余白を残す）
BAR_MAX = 72.0
_ITEM = re.compile(r"^(?:- |\d+\. )(.*)$")
_NUMERIC = re.compile(r"^[-+]?[\d,]+(?:\.\d+)?(?: \S{1,3})?$")
_SAFE_ID = re.compile(r"[^A-Za-z0-9_-]")


class Raw(str):
    """逃がし済みの HTML。表のセルなどでそのまま使う。"""


def _e(value: object) -> str:
    return html.escape(str(value), quote=True)


def _anchor(prefix: str, eid: str) -> str:
    return prefix + _SAFE_ID.sub("_", eid)


def _items(lines: list[str]) -> list[str]:
    """Markdown の箇条書きの行から、項目の文だけを取り出す。"""
    found = []
    for line in lines:
        match = _ITEM.match(line)
        if match:
            found.append(match.group(1))
    return found


def _over(value: float | None, limit: float) -> bool | None:
    if value is None:
        return None
    return value > limit + 1e-9


def _pct(value: float | None, scale: float) -> float:
    if value is None or scale <= 0:
        return 0.0
    return max(0.0, min(BAR_MAX, value / scale * BAR_MAX))


class _HtmlWriter(_Writer):
    def __init__(self, case: Case, result: Analysis, lang: str) -> None:
        super().__init__(case, result, lang)
        self.number = 0
        self.toc: list[tuple[str, list[tuple[str, int, str]]]] = []

    # --- 部品 ---
    def ref(self, rid: str) -> str:
        if rid in FORMULAS:
            return (f'<a class="ref ref-f" href="#{_anchor("f-", rid)}">'
                    f"{_e(rid)}</a>")
        if rid in SOURCE_IDS:
            return (f'<a class="ref ref-f" href="#{_anchor("src-", rid)}">'
                    f"{_e(rid)}</a>")
        if rid in self.case.evidence:
            return (f'<a class="ref" href="#{_anchor("ev-", rid)}">'
                    f"{_e(rid)}</a>")
        return f'<span class="ref">{_e(rid)}</span>'

    def refs(self, formulas: tuple[str, ...], evidence: object = (),
             sources: tuple[str, ...] = ()) -> Raw:
        """根拠。① ② では名前の折りたたみ、③ 付録では記号のリンク。"""
        if self.plain:
            return self.basis_details(formulas, evidence, sources)
        ids = list(formulas) + sorted(set(evidence or ())) + list(sources)
        if not ids:
            return Raw("-")
        return Raw('<span class="refs">'
                   + "".join(self.ref(i) for i in ids) + "</span>")

    def basis_details(self, formulas: object = (), evidence: object = (),
                      sources: object = ()) -> Raw:
        """根拠を名前で示し、付録の行へリンクする（折りたたむ）。"""
        formulas = tuple(dict.fromkeys(formulas or ()))
        if not sources:
            sources = sorted({sid for f in formulas
                              for sid in sources_for(f)})
        evidence = sorted(set(evidence or ()))
        links = {
            "refs_evidence": [
                (_anchor("ev-", e), self.evidence_name(e))
                for e in evidence if e in self.case.evidence],
            "refs_formulas": [(_anchor("f-", f), self.t(f"f_{f}_name"))
                              for f in formulas if f in FORMULAS],
            "refs_sources": [(_anchor("src-", sid),
                              short_name(sid, self.lang))
                             for sid in sources if sid in SOURCE_IDS],
        }
        rows = []
        for key, items in links.items():
            if not items:
                continue
            names = "".join(f'<li><a href="#{a}">{_e(n)}</a></li>'
                            for a, n in dict.fromkeys(items))
            rows.append(f"<dt>{_e(self.t(key))}</dt><dd><ul>{names}</ul>"
                        "</dd>")
        if not rows:
            return Raw("")
        return Raw(f'<details class="basis-refs"><summary>'
                   f'{_e(self.t("h_refs"))}</summary>'
                   f'<dl>{"".join(rows)}</dl></details>')

    def plain_table(self, headers: list[str], rows: list[list[object]],
                    pool: dict, **kwargs: object) -> str:
        """表。① ② では「根拠」の列を落とし、表の後に折りたたみで示す。"""
        if not self.plain:
            return self.table(headers, rows, **kwargs)
        headers, rows = _drop_empty(headers[:-1], [r[:-1] for r in rows])
        return (self.table(headers, rows, **kwargs)
                + self.basis_details(dict.fromkeys(pool.get("f", ())),
                                     pool.get("e", ()), pool.get("s", ())))

    def pooled(self, pool: dict, formulas: tuple[str, ...],
               evidence: object = ()) -> Raw:
        """表の「根拠」の列のセル（① ② では pool に集める）。"""
        pool.setdefault("f", []).extend(formulas)
        pool.setdefault("e", set()).update(evidence or ())
        return Raw("") if self.plain else self.refs(formulas, evidence)

    def status(self, over: bool | None, edge: bool = False) -> Raw:
        if over is None:
            return Raw("-")
        if over:
            return Raw(f'<span class="st st-ng">▲ {_e(self.t("ng"))}</span>')
        if edge:
            return Raw(f'<span class="st st-edge">● {_e(self.t("edge"))}'
                       "</span>")
        return Raw(f'<span class="st st-ok">✓ {_e(self.t("ok"))}</span>')

    def row_status(self, value: float | None, limit: float,
                   worst: float | None) -> Raw:
        """許容限界の判定。標準で収まり、幅の長いほうで超えるときは「境目」。"""
        over = _over(value, limit)
        return self.status(over, edge=bool(worst is not None and not over
                                           and worst > limit + 1e-9))

    def decision(self, decision: str) -> Raw:
        return Raw(f'<span class="dec dec-{_e(decision)}">'
                   f'{_e(self.t(f"decision_{decision}"))}</span>')

    @staticmethod
    def table(headers: list[str], rows: list[list[object]],
              wide: tuple[int, ...] = (), row_ids: list[str] | None = None,
              label: str = "", numbers: bool = True) -> str:
        head = "".join(f'<th scope="col">{_e(h)}</th>' for h in headers)
        body = []
        for n, row in enumerate(rows):
            cells = []
            for i, cell in enumerate(row):
                if isinstance(cell, Raw):
                    text, numeric = str(cell), False
                else:
                    text = _e(cell if cell not in (None, "") else "-")
                    numeric = numbers and bool(_NUMERIC.match(str(cell)))
                classes = []
                if numeric:
                    classes.append("num")
                if i in wide:
                    classes.append("wide")
                attr = f' class="{" ".join(classes)}"' if classes else ""
                cells.append(f"<td{attr}>{text}</td>")
            rid = ""
            if row_ids:
                rid = f' id="{_e(row_ids[n])}"'
            body.append(f"<tr{rid}>{''.join(cells)}</tr>")
        aria = f' aria-label="{_e(label)}"' if label else ""
        return (f'<div class="tbl-wrap" role="region" tabindex="0"{aria}>'
                f"<table><thead><tr>{head}</tr></thead>"
                f"<tbody>{''.join(body)}</tbody></table></div>")

    def note(self, text: str) -> str:
        return f'<p class="note">{_e(text)}</p>'

    def section(self, key: str, title: str, body: str,
                lead: str = "") -> str:
        self.number += 1
        self.toc[-1][1].append((key, self.number, title))
        lead_html = f'<p class="lead">{_e(lead)}</p>' if lead else ""
        return (f'<section id="{key}" aria-labelledby="{key}-h"><header>'
                f'<span class="sec-no">{self.number:02d}</span>'
                f'<h2 id="{key}-h">{_e(title)}</h2>{lead_html}</header>'
                f"{body}</section>")

    def group(self, title: str) -> str:
        self.toc.append((title, []))
        return f'<p class="group-title">{_e(title)}</p>'

    def heading(self, lines: list[str]) -> str:
        """Markdown の節の見出し（## ...）を取り出す。"""
        return lines[0].removeprefix("## ")

    # --- 見出し ---
    def masthead(self, info: RunInfo) -> str:
        s = self.case.settings
        meta = [
            (self.t("generated_at"), _e(info.generated_at)),
            (self.t("unit"), _e(s.unit or "-")),
            (self.t("tool"),
             _e(f"fsi-resilience-investment-planning {info.tool_version}")),
            (self.t("case_file"),
             f'{_e(info.case_path)} <span class="hash" title="SHA-256: '
             f'{_e(info.sha256)}">SHA-256 {_e(info.sha256[:12])}…</span>'),
        ]
        items = "".join(f"<div><dt>{_e(k)}</dt><dd>{v}</dd></div>"
                        for k, v in meta)
        return (f'<header class="masthead">'
                f'<p class="eyebrow">{_e(self.t("html_eyebrow"))}</p>'
                f"<h1>{_e(self.t('report_title', title=s.title))}</h1>"
                f'<p class="value">{_e(self.t("report_value"))}</p>'
                f'<dl class="meta">{items}</dl>'
                f'<p class="purpose">{_e(self.t("report_purpose"))}</p>'
                f'<p class="reading">{_e(self.t("html_reading"))}</p>'
                f"</header>")

    # --- 結論 ---
    def kpi(self, label: str, value: str, sub: str = "",
            hero: bool = False, extra: str = "") -> str:
        cls = "kpi hero" if hero else "kpi"
        sub_html = f'<span class="kpi-sub">{_e(sub)}</span>' if sub else ""
        return (f'<div class="{cls}"><span class="kpi-label">{_e(label)}'
                f'</span><span class="kpi-value">{value}</span>'
                f"{extra}{sub_html}</div>")

    def unit_tag(self, yearly: bool = True) -> str:
        unit = self.case.settings.unit
        text = (unit + (self.t("per_year") if yearly else "")) if unit else ""
        return f'<span class="kpi-unit">{_e(text)}</span>' if text else ""

    def kpis(self) -> str:
        """要旨の数値。どれにも「何を表すか」の説明を付ける。"""
        r = self.result
        tiles = []
        if r.tiers[1] and r.tolerance:
            # 場面（業務 × 障害）で数える。停止時間とデータの損失は 1 つの場面
            pairs = {(row.journey, row.scenario) for row in r.tolerance}
            now = len({(row.journey, row.scenario) for row in r.tolerance
                       if _over(row.before, row.limit)})
            after = len({(row.journey, row.scenario) for row in r.tolerance
                         if _over(row.after, row.limit)})
            tiles.append(self.kpi(
                self.t("html_kpi_breaches"),
                f'{now}<span class="arrow">→</span>{after}',
                self.t("html_kpi_breaches_desc", count=len(pairs))))
        if r.mandatory:
            tiles.append(self.kpi(
                self.t("html_kpi_mandatory"),
                _e(_money(r.mandatory_cost)) + self.unit_tag(),
                self.t("html_kpi_mandatory_desc",
                       measures=self.labels(r.mandatory),
                       years=f"{self.case.settings.horizon_years:g}")))
        if r.tiers[4]:
            before, after = r.eal_before["standard"], r.eal_after["standard"]
            tiles.append(self.kpi(
                self.t("html_kpi_eal"),
                f'<span class="nw">{_e(_money(before))}</span>'
                f'<span class="arrow">→</span><span class="nw">'
                f'{_e(_money(after))}</span>' + self.unit_tag(),
                self.t("html_kpi_eal_desc")))
            reduction = None if None in (before, after) else before - after
            tiles.append(self.kpi(
                self.t("html_kpi_net"),
                _e(_money(self.net("standard"))) + self.unit_tag(),
                self.t("html_kpi_net_desc",
                       reduction=_money(reduction),
                       cost=_money(r.recommended_cost["standard"]),
                       net=_money(self.net("standard")),
                       conservative=_money(self.net("conservative")),
                       optimistic=_money(self.net("optimistic"))),
                hero=True))
        if not tiles:
            return ""
        return f'<div class="kpis">{"".join(tiles)}</div>'

    def banner(self) -> str:
        if not self.result.provisional:
            return ""
        return (f'<aside class="provisional" role="note">'
                f'<p class="provisional-title">'
                f'{_e(self.t("provisional_title"))}</p>'
                f'<p>{_e(self.t("provisional_text"))}</p></aside>')

    # --- ① 判断の要約（A4 横 1 枚） ---
    def summary(self) -> str:
        title = self.t("h_conclusion")
        unit = self.case.settings.unit
        lead = self.t("html_unit_note", unit=unit) if unit else ""
        paragraphs = self.summary_paragraphs()
        if self.result.tier < 0 or not paragraphs:
            paragraphs = [self.t("concl_nothing")]
        text = "".join(f"<p>{_e(p)}</p>" for p in paragraphs)
        body = (self.banner() + f'<div class="summary-text">{text}</div>'
                + self.kpis())
        return self.section("conclusion", title, body, lead)

    def decide(self) -> str:
        items, more = self.shown_decisions()
        if not items:
            body = self.note(self.t("none"))
        else:
            body = ('<ol class="decide">' + "".join(
                f"<li><span>{_e(i)}</span></li>" for i in items) + "</ol>")
            if more:
                body += self.note(more)
        return self.section("decide", self.t("h_decide"), body)

    def options_section(self) -> str:
        title = self.t("h_options")
        if not self.result.measures:
            return self.section("options", title,
                                self.note(self.t("no_measures")))
        rows = []
        for row, cells in zip(self.ordered_measures(), self.option_rows()):
            name, _, cost, benefit = cells
            rows.append([name, self.decision(row.decision), cost, benefit])
        body = (self.table(self.option_headers(), rows, wide=(3,),
                           label=title, numbers=False)
                + "".join(self.note(n) for n in self.options_notes() if n))
        return self.section("options", title, body)

    def confidence_html(self) -> str:
        key = "provisional" if self.result.provisional else "firm"
        steps = self.result.steps
        items = []
        for step in steps[:self.MAX_STEPS]:
            text, target, _ = self.step_text(step)
            items.append(f"<li>{_e(self.step_line(text, target))}</li>")
        more = ""
        if len(steps) > self.MAX_STEPS:
            more = self.note(self.t("confidence_more",
                                    count=len(steps) - self.MAX_STEPS))
        body = (f'<p class="firm firm-{key}"><b>'
                f'{_e(self.t(f"html_kpi_basis_{key}"))}</b>'
                f'{_e(self.t(f"html_kpi_basis_desc_{key}"))}</p>'
                + (f'<ol class="next">{"".join(items)}</ol>' if items
                   else self.note(self.t("steps_none")))
                + more)
        return self.section("confidence", self.t("h_confidence"), body)

    # --- ② 判断の理由 ---
    def terms_section(self) -> str:
        items = "".join(f"<div><dt>{_e(name)}</dt><dd>{_e(text)}</dd></div>"
                        for name, text in self.term_items())
        body = f'<dl class="terms">{items}</dl>'
        return self.section("terms", self.t("h_terms"), body,
                            self.t("terms_lead"))

    def checks_section(self) -> str:
        title = self.t("h_checks")
        if not self.result.checks:
            return self.section("checks", title,
                                self.note(self.t("checks_none")))
        rows = []
        for level, cells in zip(self.check_grades(), self.check_rows()):
            name, value, grade, source, how = cells
            badge = Raw(f'<span class="grade g-{_e(level)}">'
                        f"{_e(grade)}</span>")
            rows.append([name, value, badge, source, how])
        body = (f'<p class="count">{_e(self.check_count())}</p>'
                + self.table(self.check_headers(), rows, wide=(0, 3),
                             label=title, numbers=False))
        return self.section("checks", title, body, self.t("checks_lead"))

    def steps_section(self) -> str:
        title = self.t("h_steps")
        if not self.result.steps:
            return self.section("steps", title,
                                self.note(self.t("steps_none")))
        items = []
        for step in self.result.steps:
            text, target, why = self.step_text(step)
            items.append(
                f'<li><span class="step-target">{_e(target)}</span>'
                f'<span class="step-text">{_e(text)}</span>'
                f'<span class="step-why">{_e(why)}</span>'
                f"{self.refs((), (), step.sources)}</li>")
        body = f'<ol class="steps">{"".join(items)}</ol>'
        return self.section("steps", title, body, self.t("steps_lead"))

    # --- 耐性度 ---
    def bar(self, cls: str, label: str, value: float | None, scale: float,
            text: str, limit_pct: float | None, badge: str = "",
            worst: float | None = None, unit: str = "") -> str:
        width = _pct(value, scale)
        line = ""
        if limit_pct is not None:
            line = f'<i class="limit-line" style="left:{limit_pct:.2f}%"></i>'
        span = ""
        if worst is not None and value is not None and worst > value + 1e-9:
            end = _pct(worst, scale)
            tag = self.t("range_worst", worst=_plain_num(worst), unit=unit)
            span = (f'<i class="range {cls}" style="left:{width:.2f}%;'
                    f'width:{end - width:.2f}%"></i>'
                    f'<span class="range-label" style="left:{end:.2f}%">'
                    f"{_e(tag)}"
                    "</span>")
        return (f'<div class="bar-row"><span class="bar-label">{_e(label)}'
                f'</span><div class="bar-area">{line}{span}'
                f'<span class="bar {cls}" style="width:{width:.2f}%" '
                f'title="{_e(label)}: {_e(text)}"></span>'
                f'<span class="bar-value" style="left:{width:.2f}%">'
                f"{_e(text)}{badge}</span></div></div>")

    def verdict(self, row: ToleranceRow) -> str:
        """図ごとの結論の一文。"""
        unit = self.unit(row.kind)
        now_over = _over(row.before, row.limit)
        after_over = _over(row.after, row.limit)
        worst = row.after_worst
        if after_over:
            text = self.t("verdict_still")
        elif worst is not None and worst > row.limit + 1e-9:
            key = ("verdict_edge" if self.edge(row.after, row.limit)
                   else "verdict_fragile")
            text = self.t(key, worst=_plain_num(worst), unit=unit)
        elif now_over:
            text = self.t("verdict_fixed")
        else:
            text = self.t("verdict_ok")
        unchanged = (row.before is not None and row.after is not None
                     and abs(row.before - row.after) <= 1e-9)
        if (row.kind == "downtime" and unchanged and row.bottlenecks
                and self.result.recommended):
            sep = "" if self.lang == "ja" else " "
            text += sep + self.t("verdict_unchanged")
        return self.tidy(text)

    def gauge(self, row: ToleranceRow) -> str:
        unit = self.unit(row.kind)
        values = [v for v in (row.limit, row.before, row.after,
                              row.before_worst, row.after_worst)
                  if v is not None]
        scale = max(values) if values else 0.0
        if scale <= 0:
            scale = 1.0
        limit_pct = _pct(row.limit, scale)
        after_label = self.t("col_after")
        title = self.t("gauge_title", kind=self.t(f"kind_{row.kind}"),
                       journey=self.name(row.journey),
                       scenario=self.name(row.scenario))
        foot = ""
        if row.kind == "downtime" and row.bottlenecks:
            foot = (f'<span>{_e(self.t("col_bottleneck"))}: '
                    f"{_e(self.labels(row.bottlenecks))}</span>")
        return (
            f'<figure class="chart"><div class="chart-head">'
            f'<span class="chart-title">{_e(title)}</span></div>'
            f'<p class="verdict">{_e(self.verdict(row))}</p>'
            f'<div class="limit-tag"><span style="left:{limit_pct:.2f}%">'
            f'{_e(self.t("col_limit"))} {_e(_plain_num(row.limit))} '
            f"{_e(unit)}</span></div>"
            + self.bar("now", self.t("col_now"), row.before, scale,
                       f"{_plain_num(row.before)} {unit}", limit_pct,
                       self.row_status(row.before, row.limit,
                                       row.before_worst),
                       row.before_worst, unit)
            + self.bar("after", after_label, row.after, scale,
                       f"{_plain_num(row.after)} {unit}", limit_pct,
                       self.row_status(row.after, row.limit,
                                       row.after_worst),
                       row.after_worst, unit)
            + f'<figcaption class="chart-foot">{foot}'
            f"{self.refs(self.tolerance_formulas(row), row.evidence)}"
            "</figcaption></figure>")

    def legend(self, now: str, after: str, limit: bool = True) -> str:
        parts = [f'<span><i class="now"></i>{_e(now)}</span>',
                 f'<span><i class="after"></i>{_e(after)}</span>']
        if limit:
            parts.append(f'<span><i class="limit"></i>'
                         f'{_e(self.t("col_limit"))}</span>')
        return f'<div class="legend">{"".join(parts)}</div>'

    def tolerance_section(self) -> str:
        r = self.result
        title = self.t("h_tolerance")
        if not r.tolerance:
            return self.section("tolerance", title,
                                self.note(self.t("no_tolerance_rows")))
        rows = []
        pool: dict = {}
        for row in r.tolerance:
            unit = self.unit(row.kind)
            parts = "-"
            if row.kind == "downtime" and row.bottlenecks:
                parts = self.labels(row.bottlenecks)
            rows.append([
                self.label(row.journey), self.label(row.scenario),
                self.t(f"kind_{row.kind}"), self.qty(row.limit, unit),
                self.qty(row.before, unit),
                self.row_status(row.before, row.limit, row.before_worst),
                self.qty(row.after, unit),
                self.row_status(row.after, row.limit, row.after_worst),
                parts,
                self.pooled(pool, self.tolerance_formulas(row),
                            row.evidence)])
        after = self.t("col_after")
        if r.recommended:
            after = self.tidy(self.t("legend_after",
                                     measures=self.labels(r.recommended)))
        body = (self.legend(self.t("col_now"), after)
                + '<div class="charts">'
                + "".join(self.gauge(row) for row in r.tolerance)
                + "</div>"
                + f'<details class="more"><summary>'
                f'{_e(self.t("html_show_table"))}</summary>'
                + self.plain_table(
                    [self.t("col_journey"), self.t("col_scenario"),
                     self.t("col_kind"), self.t("col_limit"),
                     self.t("col_now"), self.t("col_judge"),
                     self.t("col_after"), self.t("col_judge"),
                     self.t("col_bottleneck"), self.t("col_basis")],
                    rows, pool, label=title)
                + "</details>"
                + "".join(self.note(text) for text in self.loss_notes())
                + self.note(self.tidy(self.t(
                    "after_note", measures=self.labels(r.recommended)))))
        return self.section("tolerance", title, body,
                            self.t("html_lead_tolerance"))

    # --- 対策 ---
    def reductions(self, values: dict[str, float]) -> str:
        return "; ".join(f"{self.label(sid)}: {self.amount(value)}"
                         for sid, value in sorted(values.items())) or "-"

    def card(self, row: MeasureRow) -> str:
        net = "-"
        if row.net:
            net = '<span class="triple">' + "".join(
                (f"<b>{_e(_money(row.net.get(mode)))}</b>"
                 if mode == "standard"
                 else f"<small>{_e(_money(row.net.get(mode)))}</small>")
                for mode in VIEWS) + "</span>"
        facts = [
            (self.t("col_cost_plain"), _e(self.cost_cell(row))),
            (self.t("col_reduction"), _e(self.reductions(row.reductions))),
            (self.t("col_breakeven"), _e(self.breakeven(row))),
            (self.t("col_net"), net),
        ]
        dl = "".join(f"<dt>{_e(k)}</dt><dd>{v}</dd>" for k, v in facts
                     if v != "-")
        refs = self.refs(self.MEASURE_FORMULAS,
                         self.measure_evidence_ids(row.measure))
        benefit = ""
        if row.decision not in ("skip", "unknown"):
            benefit = f'<p class="benefit">{_e(self.benefit(row))}</p>'
        return (f'<article class="card d-{_e(row.decision)}">'
                f"<h3>{self.decision(row.decision)}"
                f"<span>{_e(self.label(row.measure))}</span></h3>"
                f'<p class="reason">{_e(self.reason(row))}</p>{benefit}'
                f'<dl class="facts">{dl}</dl>{refs}</article>')

    def measures_section(self) -> str:
        r = self.result
        title = self.t("h_measures")
        if not r.measures:
            return self.section("measures", title,
                                self.note(self.t("no_measures")))
        body = ('<div class="cards">'
                + "".join(self.card(row) for row in r.measures) + "</div>"
                + (self.note(self.tidy(self.t(
                    "measure_note", measures=self.labels(r.recommended))))
                   if len(r.recommended) > 1 else ""))
        return self.section("measures", title, body,
                            self.t("html_lead_measures"))

    def order_section(self) -> str:
        r = self.result
        title = self.t("h_order")
        chosen = [row for row in r.measures
                  if row.decision in ("mandatory", "do", "conditional")]
        if not chosen:
            return self.section("order", title, self.note(self.t("none")))
        now = "-" if r.breaches_now is None else str(r.breaches_now)
        rows = []
        pool: dict = {}
        for row in chosen:
            breaches = "-"
            if row.alone_breaches is not None:
                breaches = f"{now} → {row.alone_breaches}"
            rows.append([
                self.label(row.measure), self.decision(row.decision),
                breaches, self.reductions(row.alone_reductions),
                _money(row.alone_net),
                self.pooled(pool, self.ORDER_FORMULAS,
                            self.measure_evidence_ids(row.measure))])
        body = (self.plain_table([self.t("col_measure"),
                                  self.t("col_decision"),
                                  self.t("col_alone_breaches"),
                                  self.t("col_alone_reduction"),
                                  self.t("col_alone_net"),
                                  self.t("col_basis")],
                                 rows, pool, label=title)
                + self.note(self.t("order_note")))
        return self.section("order", title, body,
                            self.t("html_lead_order"))

    def eal_section(self) -> str:
        r = self.result
        title = self.t("h_eal")
        if not r.tiers[4]:
            return self.section("eal", title, self.note(self.t("no_eal")))
        befores = [v for v in r.eal_before.values() if v is not None]
        scale = max(befores) if befores else 0.0
        groups, rows = [], []
        pool: dict = {}
        for mode in VIEWS:
            before, after = r.eal_before[mode], r.eal_after[mode]
            reduction = None if None in (before, after) else before - after
            groups.append(
                f'<div class="bar-group"><div class="bar-group-head">'
                f'<span>{_e(self.t(f"mode_{mode}"))}</span><span>'
                f'{_e(self.t("col_cost_year"))} '
                f"{_e(_money(r.recommended_cost[mode]))} · "
                f'{_e(self.t("col_net_year"))} '
                f"<b>{_e(_money(self.net(mode)))}</b></span></div>"
                + self.bar("now", self.t("col_eal_before"), before, scale,
                           _money(before), None)
                + self.bar("after", self.t("col_eal_after"), after, scale,
                           _money(after), None)
                + "</div>")
            rows.append([self.t(f"mode_{mode}"), _money(before),
                         _money(after), _money(reduction),
                         _money(r.recommended_cost[mode]),
                         _money(self.net(mode)),
                         self.pooled(pool, self.EAL_FORMULAS)])
        body = (self.legend(self.t("col_eal_before"),
                            self.t("col_eal_after"), limit=False)
                + '<div class="charts"><figure class="chart wide">'
                + "".join(groups) + "</figure></div>"
                + self.plain_table([self.t("col_mode"),
                                    self.t("col_eal_before"),
                                    self.t("col_eal_after"),
                                    self.t("col_reduce"),
                                    self.t("col_cost_year"),
                                    self.t("col_net_year"),
                                    self.t("col_basis")],
                                   rows, pool, label=title)
                + self.note(self.tidy(self.t(
                    "eal_note", measures=self.labels(r.recommended)))))
        return self.section("eal", title, body, self.t("html_lead_eal"))

    # --- 確認・注意 ---
    def questions_section(self) -> str:
        lines = self.questions()
        items = _items(lines)
        if not items:
            body = self.note(self.t("none"))
        else:
            body = ('<ol class="callout">'
                    + "".join(f"<li>{_e(i)}</li>" for i in items) + "</ol>")
        return self.section("questions", self.heading(lines), body)

    def notes_section(self) -> str:
        lines = self.notes()
        body = ('<ul class="plain">' + "".join(
            f"<li>{_e(i)}</li>" for i in _items(lines)) + "</ul>")
        return self.section("notes", self.heading(lines), body)

    # --- 構成の分析 ---
    def tiers_section(self) -> str:
        r = self.result
        done = Raw(f'<span class="st st-ok">✓ {_e(self.t("tier_ok"))}'
                   "</span>")
        rows = [[f"L{level}", self.t(f"tier_{level}"),
                 self.t(f"tier_{level}_needs"),
                 done if r.tiers[level] else self.t("tier_ng")]
                for level in range(5)]
        missing = [self.issue(item) for item in r.missing]
        body = self.table([self.t("col_tier"), self.t("col_outputs"),
                           self.t("col_needs"), self.t("col_status")],
                          rows, wide=(2,), label=self.t("h_tiers"))
        body += f'<p class="sub-h">{_e(self.t("next_inputs"))}</p>'
        body += '<ul class="plain">' + "".join(
            f"<li>{_e(i)}</li>" for i in (missing or [self.t("none")])
        ) + "</ul>"
        return self.section("tiers", self.t("h_tiers"), body)

    def targets_section(self) -> str:
        r = self.result
        title = self.t("h_targets")
        if not r.targets:
            return self.section("targets", title,
                                self.note(self.t("no_target_rows")))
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
                current, self.status(_over(row.current, row.target)),
                self.labels(row.basis), self.refs((formula,), row.evidence)])
        body = (self.table([self.t("col_component"), self.t("col_scenario"),
                            self.t("col_kind"), self.t("col_target"),
                            self.t("col_current"), self.t("col_judge"),
                            self.t("col_based_on"), self.t("col_basis")],
                           rows, label=title)
                + self.note(self.t("target_note")))
        return self.section("targets", title, body,
                            self.t("html_lead_targets"))

    def weaknesses_section(self) -> str:
        r = self.result
        title = self.t("h_weaknesses")
        if not r.weaknesses:
            return self.section("weaknesses", title,
                                self.note(self.t("no_weaknesses")))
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
                self.refs(("C-01", "C-02"), weakness.evidence)])
        body = (self.table([self.t("col_weakness"),
                            self.t("col_component"),
                            self.t("col_scenario"), self.t("col_summary"),
                            self.t("col_category"), self.t("col_severity"),
                            self.t("col_confidence"), self.t("col_journey"),
                            self.t("col_now_hours"),
                            self.t("col_potential_hours"),
                            self.t("col_potential_loss"),
                            self.t("col_together"), self.t("col_measures"),
                            self.t("col_basis")], rows, wide=(3,),
                           label=title)
                + self.note(self.t("weakness_note")))
        return self.section("weaknesses", title, body,
                            self.t("html_lead_weaknesses"))

    # --- 付録 ---
    def settings_section(self) -> str:
        lines = self.settings()
        rows = [[cell.strip().replace("\\|", "|")
                 for cell in line.strip("|").split(" | ")]
                for line in lines[4:] if line.startswith("|")]
        body = self.table([self.t("col_item"), self.t("col_value")], rows,
                          label=self.t("h_settings"), numbers=False)
        return self.section("settings", self.t("h_settings"), body)

    def evidence_section(self) -> str:
        title = self.t("h_evidence")
        if not self.case.evidence:
            return self.section("evidence", title, self.note(self.t("none")))
        rows, ids = [], []
        for eid, item in sorted(self.case.evidence.items()):
            who = " ".join(part for part in (item.confirmed_by,
                                             item.confirmed_at,
                                             item.retrieved_at) if part)
            kind = "-"
            if item.kind in EVIDENCE_KINDS:
                kind = self.t(f"kind_{item.kind}")
            rows.append([eid, kind, self.t(f"conf_{item.confidence}"),
                         item.source or "-", item.note or "-", who or "-"])
            ids.append(_anchor("ev-", eid))
        body = self.table([self.t("col_id"), self.t("col_kind_ev"),
                           self.t("col_confidence"), self.t("col_source"),
                           self.t("col_note"), self.t("col_who")], rows,
                          wide=(3, 4), row_ids=ids, label=title)
        return self.section("evidence", title, body)

    def formulas_section(self) -> str:
        title = self.t("h_formulas")
        rows = [[fid, self.t(f"f_{fid}_name"), self.t(f"f_{fid}_text"),
                 self.refs(sources_for(fid))]
                for fid in FORMULAS]
        body = self.table([self.t("col_id"), self.t("col_output"),
                           self.t("col_formula"), self.t("col_sources")],
                          rows, wide=(2,),
                          row_ids=[_anchor("f-", f) for f in FORMULAS],
                          label=title)
        return self.section("formulas", title, body)

    def sources_section(self) -> str:
        title = self.t("h_sources")
        rows = []
        for source in SOURCES:
            # 外部へのリンクは置かない（このファイルからネットワークに出ない）
            link = Raw(f'<span class="url">{_e(source.url)}</span>')
            rows.append([source.id, source.title, link,
                         source.retrieved_at,
                         self.t(f"src_{source.id}_use")])
        body = (self.table([self.t("col_id"), self.t("col_title"),
                            self.t("col_url"), self.t("col_retrieved"),
                            self.t("col_use")], rows, wide=(1, 4),
                           row_ids=[_anchor("src-", s.id) for s in SOURCES],
                           label=title, numbers=False)
                + self.note(self.t("sources_note")))
        return self.section("sources", title, body)

    def nav(self) -> str:
        groups = []
        for title, entries in self.toc:
            links = "".join(f'<li><a href="#{key}"><span>{n:02d}</span>'
                            f"{_e(name)}</a></li>"
                            for key, n, name in entries)
            groups.append(f"<p>{_e(title)}</p><ol>{links}</ol>")
        return (f'<nav class="toc" aria-label="{_e(self.t("html_toc"))}">'
                f'<h2>{_e(self.t("html_toc"))}</h2>{"".join(groups)}</nav>')


def _page(lang: str, title: str, body: str) -> str:
    css = CSS_PATH.read_text(encoding="utf-8")
    return (f'<!DOCTYPE html>\n<html lang="{_e(lang)}">\n<head>\n'
            '<meta charset="utf-8">\n'
            f'<meta http-equiv="Content-Security-Policy" content="{CSP}">\n'
            '<meta name="viewport" '
            'content="width=device-width, initial-scale=1">\n'
            '<meta name="referrer" content="no-referrer">\n'
            f"<title>{_e(title)}</title>\n<style>\n{css}</style>\n"
            f"</head>\n<body>\n{body}\n</body>\n</html>\n")


def render_html(case: Case, result: Analysis, info: RunInfo,
                lang: str) -> str:
    """1 つの HTML ファイルでレポートを書く。

    ① 判断の要約（決裁者向け、A4 横 1 枚）→ ② 判断の理由（事業部門・
    システム部門向け）→ ③ 検証のための付録（確かめる担当者向け）。
    ① ② では記号を出さず、根拠は名前の折りたたみで示す。
    """
    w = _HtmlWriter(case, result, lang)
    w.plain = True
    sheet = [w.group(w.t("html_group_sheet")), w.summary(), w.decide(),
             w.options_section(), w.confidence_html()]
    reason = [w.group(w.t("html_group_reason")), w.terms_section(),
              w.tolerance_section(), w.measures_section()]
    if result.tiers[4]:
        reason.append(w.eal_section())
    if len(w.chosen_rows()) > 1:
        reason.append(w.order_section())
    reason += [w.checks_section(), w.steps_section(),
               w.questions_section(), w.notes_section()]
    w.plain = False
    appendix = [w.group(w.t("html_group_appendix")), w.evidence_section(),
                w.formulas_section(), w.sources_section(),
                w.settings_section(), w.targets_section(),
                w.weaknesses_section(), w.tiers_section()]
    footer = (f'<footer class="foot">{_e(w.t("report_purpose"))}<br>'
              f"fsi-resilience-investment-planning {_e(info.tool_version)}"
              f" · {_e(info.generated_at)}</footer>")
    body = (w.masthead(info) + '<div class="page">' + w.nav() + "<main>"
            + '<div class="sheet">' + "".join(sheet) + "</div>"
            + '<div class="reason">' + "".join(reason) + "</div>"
            + '<div class="appendix">' + "".join(appendix) + "</div>"
            + footer + "</main></div>")
    title = t("report_title", lang, title=case.settings.title)
    return _page(lang, title, body)


def render_validation_html(text: str, lang: str) -> str:
    """ケースファイルにエラーがあるときの確認結果を HTML で包む。"""
    body = (f'<div class="page"><main><pre class="tbl-wrap" '
            f'style="padding:1.2rem;white-space:pre-wrap">{_e(text)}</pre>'
            "</main></div>")
    return _page(lang, t("v_title", lang), body)
