#!/usr/bin/env python3
"""generate_radar_chart.py — draw the six-axis resiliency radar chart.

Input is the `scores.json` written by compute_score.py. Nothing here recomputes
a score: the axis values, the overall score, the band and the coverage all come
from that file. The axis order and the band table are imported from
compute_score so that there is one definition of each.

    uv run --project <skill>/scripts <skill>/scripts/generate_radar_chart.py \\
        --input scores.json --output-dir ./reports/raf-20260828/

The chart is drawn only when all six axes are scored (`radar_renderable`). A
polygon drawn over an unscored axis reads as a low score rather than as absent
data, so the script exits non-zero and names what is missing instead.

Target scores come from `tier` and `nfr` in the assessment, which compute_score
copies into scores.json; an explicit `targets` object overrides them.
"""

import argparse
import html
import json
import math
import os
import sys
from datetime import date

from compute_score import AXES, level_for

# Vertex order, top-first and clockwise. AXES is the single definition of it.
AXIS_KEYS = list(AXES)

LABELS_EN = {
    "R": "Redundancy",
    "C": "Capacity",
    "T": "Timeliness",
    "Cor": "Correctness",
    "F": "Fault Isolation",
    "Rec": "Recoverability",
}

LABELS_JA = {
    "R": "冗長性",
    "C": "容量",
    "T": "適時性",
    "Cor": "正確性",
    "F": "障害分離",
    "Rec": "復旧性",
}

LANGS = ("ja", "en")
DEFAULT_LANG = "ja"

# Every string the reader sees, per language. The chart title, the axis names in
# the SVG and the level bands stay in English in both languages: they are the
# vocabulary of the framework and the score table repeats them. What changes here
# is the prose the customer reads.
UI_TEXT = {
    "ja": {
        # The ideographic space reads as a space in Japanese and as a stray
        # glyph in English, so the separator is a per-language string.
        "badge_sep": "　|　",
        "th_axis": "観点",
        "th_score": "Score",
        "th_decided": "YES/判定済",
        "th_coverage": "Coverage",
        "th_rationale": "根拠",
        "note": (
            "Score は判定できた項目のうち YES の比率から算出したもの、Coverage は該当項目のうち\n"
            "  判定できた比率である。Coverage が低いスコアは、対策の充実ではなく確認範囲の狭さを\n"
            "  表している可能性がある。両方を併せて読むこと。"
        ),
        "target_met": "🎉 全軸が目標スコアを達成しています！",
        "suggestions_heading": "🚀 目標達成のための推奨アクション",
        "th_action": "アクション",
        "th_tradeoff": "トレードオフ",
        "th_suggested_actions": "推奨アクション",
        "summary_actions": (
            "目標スコア達成には <strong>{axes}軸・計{actions}件</strong> "
            "のアクションが推奨されます。"
        ),
        "summary_gaps": " 特にギャップが大きいのは <strong>{axes_list}</strong> です。",
        "summary_quick_wins": (
            " コスト低・効果高の「クイックウィン」として、"
            "<em>{quick_wins}</em> を優先的に検討してください。"
        ),
        "legend": (
            "  <strong>凡例:</strong>\n"
            "  💰 = AWSコスト増（Low=微増/無料, Med=月$100〜, High=月$1000〜）&nbsp;|&nbsp;\n"
            "  ⚙️ = 実装複雑性（Low=設定変更, Med=コード修正, High=アーキ変更）&nbsp;|&nbsp;\n"
            "  📈 = レジリエンス改善効果（Low=補助的, Med=部分改善, High=大幅改善）"
        ),
    },
    "en": {
        "badge_sep": " | ",
        "th_axis": "Axis",
        "th_score": "Score",
        "th_decided": "YES / decided",
        "th_coverage": "Coverage",
        "th_rationale": "Evidence",
        "note": (
            "Score is the share of YES among the items decided. Coverage is the share of\n"
            "  applicable items that were decided. A high score on low coverage reports the\n"
            "  narrow scope of the review rather than the controls in place. Read the two\n"
            "  numbers together."
        ),
        "target_met": "🎉 Every axis is at or above its target score.",
        "suggestions_heading": "🚀 Actions that close the gap to the target",
        "th_action": "Action",
        "th_tradeoff": "Trade-offs",
        "th_suggested_actions": "Recommended actions",
        "summary_actions": (
            "Reaching the target scores takes <strong>{actions} actions across "
            "{axes} axes</strong>."
        ),
        "summary_gaps": " The widest gaps sit on <strong>{axes_list}</strong>.",
        "summary_quick_wins": (
            " Start with the quick wins — low cost, high impact: <em>{quick_wins}</em>."
        ),
        "legend": (
            "  <strong>Legend:</strong>\n"
            "  💰 = added AWS cost (Low = negligible or none, Med = from $100/month, "
            "High = from $1,000/month)&nbsp;|&nbsp;\n"
            "  ⚙️ = implementation complexity (Low = a configuration change, "
            "Med = a code change, High = an architectural change)&nbsp;|&nbsp;\n"
            "  📈 = resilience gained (Low = supporting, Med = partial, High = substantial)"
        ),
    },
}


def resolve_lang(lang: str) -> str:
    """Fall back to the default rather than raise. The CLI already restricts the choice."""
    return lang if lang in LANGS else DEFAULT_LANG


def text(lang: str, key: str) -> str:
    """Look up one interface string."""
    return UI_TEXT[resolve_lang(lang)][key]


def axis_label(key: str, lang: str) -> str:
    """The axis name as the reader sees it: bilingual in Japanese, English alone in English."""
    if resolve_lang(lang) == "ja":
        return f"{LABELS_EN[key]}（{LABELS_JA[key]}）"
    return LABELS_EN[key]


def axis_label_lines(key: str, lang: str) -> list:
    """The label lines stacked at a vertex, excluding the score line."""
    if resolve_lang(lang) == "ja":
        return [(LABELS_EN[key], "axis-label"), (f"（{LABELS_JA[key]}）", "axis-ja")]
    return [(LABELS_EN[key], "axis-label")]


LEVEL_COLORS = {
    "Excellent": ("#36b37e", "#e3fcef", "#006644"),
    "Good": ("#0052CC", "#deebff", "#0747a6"),
    "Moderate": ("#ff991f", "#fef3cd", "#856404"),
    "Poor": ("#de350b", "#ffebe6", "#bf2600"),
    "Critical": ("#bf2600", "#ffebe6", "#bf2600"),
}


class ChartError(Exception):
    """Raised when scores.json cannot be drawn as written."""


def _esc(value: object) -> str:
    """Escape a value taken from scores.json before it enters SVG or HTML.

    The workload name, the date and the adjustment rationales are written by the
    agent from customer-supplied material — resource names, document titles — and
    both outputs are opened in a browser. An unescaped `<` there breaks the SVG,
    and in the HTML it would let that material inject script into the report.
    """
    return html.escape(str(value), quote=True)


# =============================================================================
# Input checks
# =============================================================================

def check_renderable(data: dict) -> None:
    """Refuse to draw a chart that would misrepresent the assessment."""
    if data.get("schema_version") != 2:
        raise ChartError(
            f"schema_version is {data.get('schema_version')!r}, expected 2. "
            "Regenerate scores.json with compute_score.py; hand-written score "
            "files and pre-6-axis files are not accepted."
        )

    missing_axes = [key for key in AXIS_KEYS if key not in (data.get("axes") or {})]
    if missing_axes:
        raise ChartError(f"scores.json is missing axes: {missing_axes}")

    if data.get("scoring_suppressed"):
        needed = len(data.get("missing_evidence") or [])
        raise ChartError(
            f"scoring was suppressed (inputs: {data.get('inputs')}), so there is "
            f"nothing to plot. {needed} item(s) still need documents or interview "
            "answers — report those instead of a chart."
        )

    if not data.get("radar_renderable"):
        excluded = data.get("excluded_axes") or []
        raise ChartError(
            f"these axes are unscored: {excluded}. The chart is drawn only when all "
            "six axes are scored — a polygon over an unscored axis reads as a low "
            "score. Report the per-axis table and the evidence gaps instead."
        )


def axis_values(data: dict) -> list:
    return [data["axes"][key]["adjusted"] for key in AXIS_KEYS]


# =============================================================================
# SVG core (shared by the standalone SVG and the inline HTML copy)
# =============================================================================

def _generate_svg_content(data: dict, show_title: bool = True, lang: str = DEFAULT_LANG) -> str:
    """Build the hexagonal radar chart. show_title=False drops the heading."""

    targets = calculate_targets(data)
    workload_name = _esc(data.get("workload") or "Workload")
    assessment_date = _esc(data.get("assessment_date") or date.today().isoformat())

    current_scores = axis_values(data)
    target_scores = [targets[key] for key in AXIS_KEYS]

    overall = data["overall_score"]
    level = data.get("overall_level") or level_for(overall)
    color_level = LEVEL_COLORS[level][0]
    coverage = data.get("overall_coverage")

    width, height = 660, 720
    cx, cy = 330, 330
    max_radius = 175
    n = len(AXIS_KEYS)
    step_deg = 360 / n

    # Each axis label is a stack of lines drawn from LABEL_RING outward: the
    # axis name, the Japanese name when lang is ja, then the score. The bottom
    # vertex's label therefore reaches further down than the hexagon does, and
    # the summary block below has to clear it — otherwise "4/5" lands on top of
    # the overall score. The English chart is one line shorter per vertex, so
    # the extent follows the label count rather than assuming three lines.
    label_ring = max_radius + 26
    label_line_height = 17
    label_lines = len(axis_label_lines(AXIS_KEYS[0], lang)) + 1
    bottom_label_extent = cy + label_ring + 34 + (label_lines - 1) * label_line_height

    def polar_to_xy(index, radius):
        """Vertex coordinates, starting at the top and going clockwise."""
        angle_rad = math.radians(index * step_deg - 90)
        return cx + radius * math.cos(angle_rad), cy + radius * math.sin(angle_rad)

    def make_polygon(values, max_val=5):
        pts = []
        for i, v in enumerate(values):
            x, y = polar_to_xy(i, (v / max_val) * max_radius)
            pts.append(f"{x:.1f},{y:.1f}")
        return " ".join(pts)

    svg = []
    svg.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" preserveAspectRatio="xMidYMid meet">'
    )
    # 14px floor on the axis labels: 12px is unreadable when projected.
    svg.append('''<style>
  text { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; }
  .title { font-size: 17px; font-weight: 600; fill: #172b4d; }
  .subtitle { font-size: 14px; fill: #5e6c84; }
  .axis-label { font-size: 14px; font-weight: 500; fill: #172b4d; }
  .axis-ja { font-size: 14px; fill: #6b778c; }
  .score-val { font-size: 14px; font-weight: 700; fill: #0052CC; font-family: 'SF Mono', Consolas, monospace; }
  .grid { fill: none; stroke: #dfe1e6; stroke-width: 0.8; }
  .grid-inner { fill: none; stroke: #ebecf0; stroke-width: 0.5; }
  .axis-line { stroke: #dfe1e6; stroke-width: 0.5; }
  .area-current { fill: rgba(0, 82, 204, 0.15); stroke: #0052CC; stroke-width: 2.5; stroke-linejoin: round; }
  .area-target { fill: none; stroke: #E67E22; stroke-width: 1.8; stroke-dasharray: 8 4; stroke-linejoin: round; }
  .dot { fill: #0052CC; stroke: white; stroke-width: 1.5; }
  .dot-target { fill: #E67E22; stroke: white; stroke-width: 1; }
  .overall { font-size: 16px; font-weight: 700; }
  .legend-text { font-size: 14px; fill: #5e6c84; }
</style>''')

    svg.append(f'<rect width="{width}" height="{height}" fill="white" rx="12"/>')

    if show_title:
        svg.append(
            f'<text x="{cx}" y="38" text-anchor="middle" class="title">'
            f'🛡️ Resilience Score: {workload_name}</text>'
        )
        svg.append(
            f'<text x="{cx}" y="60" text-anchor="middle" class="subtitle">'
            f'Assessment: {assessment_date}</text>'
        )

    # Concentric hexagons, one per score level.
    for level_val in range(1, 6):
        r = (level_val / 5) * max_radius
        pts = []
        for i in range(n):
            x, y = polar_to_xy(i, r)
            pts.append(f"{x:.1f},{y:.1f}")
        cls = "grid" if level_val == 5 else "grid-inner"
        svg.append(f'<polygon points="{" ".join(pts)}" class="{cls}"/>')

    for i in range(n):
        x, y = polar_to_xy(i, max_radius)
        svg.append(f'<line x1="{cx}" y1="{cy}" x2="{x:.1f}" y2="{y:.1f}" class="axis-line"/>')

    svg.append(f'<polygon points="{make_polygon(target_scores)}" class="area-target"/>')
    svg.append(f'<polygon points="{make_polygon(current_scores)}" class="area-current"/>')

    # Label placement per vertex: (dx, dy, text-anchor). Hand-tuned so the
    # three-line labels clear the hexagon and each other.
    label_offsets = [
        (0, -34, "middle"),   # 0  top          R
        (14, -6, "start"),    # 1  upper right  C
        (14, 14, "start"),    # 2  lower right  T
        (0, 34, "middle"),    # 3  bottom       Cor
        (-14, 14, "end"),     # 4  lower left   F
        (-14, -6, "end"),     # 5  upper left   Rec
    ]

    for i, key in enumerate(AXIS_KEYS):
        s = current_scores[i]
        x, y = polar_to_xy(i, (s / 5) * max_radius)
        svg.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="5" class="dot"/>')

        ts = target_scores[i]
        tx, ty = polar_to_xy(i, (ts / 5) * max_radius)
        svg.append(f'<circle cx="{tx:.1f}" cy="{ty:.1f}" r="3.5" class="dot-target"/>')

        lx, ly = polar_to_xy(i, label_ring)
        dx, dy, anchor = label_offsets[i]
        lx += dx
        ly += dy
        lines = axis_label_lines(key, lang) + [(f"{s}/5", "score-val")]
        for line_no, (line_text, css_class) in enumerate(lines):
            svg.append(
                f'<text x="{lx:.1f}" y="{ly + line_no * label_line_height:.1f}" '
                f'text-anchor="{anchor}" class="{css_class}">{line_text}</text>'
            )

    summary_y = bottom_label_extent + 34
    svg.append(
        f'<text x="{cx}" y="{summary_y}" text-anchor="middle" class="overall" fill="{color_level}">'
        f'Overall: {overall:.1f} / 5.0 — {level}</text>'
    )
    if coverage is not None:
        svg.append(
            f'<text x="{cx}" y="{summary_y + 22}" text-anchor="middle" class="subtitle">'
            f'Coverage: {coverage:.0%} of applicable items decided</text>'
        )

    ly = summary_y + 52
    svg.append(f'<line x1="200" y1="{ly - 5}" x2="222" y2="{ly - 5}" stroke="#0052CC" stroke-width="2.5"/>')
    svg.append(f'<text x="228" y="{ly}" class="legend-text">Current Score</text>')
    svg.append(
        f'<line x1="380" y1="{ly - 5}" x2="402" y2="{ly - 5}" stroke="#E67E22" '
        f'stroke-width="1.8" stroke-dasharray="6 3"/>'
    )
    svg.append(f'<text x="408" y="{ly}" class="legend-text">Target Score</text>')

    svg.append('</svg>')
    return "\n".join(svg)


# =============================================================================
# Standalone .svg
# =============================================================================

def generate_svg(data: dict, output_path: str, lang: str = DEFAULT_LANG):
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(_generate_svg_content(data, lang=lang))
    print(f"✅ SVG generated ({lang}): {output_path}")


# =============================================================================
# HTML with the SVG inlined — no external requests
# =============================================================================

def generate_html(data: dict, output_path: str, lang: str = DEFAULT_LANG):
    workload_name = _esc(data.get("workload") or "Workload")
    assessment_date = _esc(data.get("assessment_date") or date.today().isoformat())

    overall = data["overall_score"]
    level = data.get("overall_level") or level_for(overall)
    _, badge_bg, badge_color = LEVEL_COLORS[level]
    coverage = data.get("overall_coverage")
    coverage_text = f"Coverage: {coverage:.0%}" if coverage is not None else "Coverage: n/a"

    score_colors = {1: "#de350b", 2: "#de350b", 3: "#ff991f", 4: "#0052CC", 5: "#36b37e"}
    table_rows = ""
    for key in AXIS_KEYS:
        axis = data["axes"][key]
        s = axis["adjusted"]
        color = score_colors.get(s, "#172b4d")
        table_rows += f"""
    <tr>
      <td><strong>{key}</strong> {axis_label(key, lang)}</td>
      <td style="font-family:monospace;font-weight:600;text-align:center;color:{color}">{_esc(s)}/5</td>
      <td style="font-family:monospace;text-align:center;color:#5e6c84">{_esc(axis['yes'])}/{_esc(axis['denominator'])}</td>
      <td style="font-family:monospace;text-align:center;color:#5e6c84">{_esc(axis['coverage'])}</td>
      <td style="color:#44546f">{_esc(axis.get('rationale') or '—')}</td>
    </tr>"""

    svg_inline = _generate_svg_content(data, show_title=False, lang=lang)
    suggestions_html = _render_suggestions_html(generate_suggestions(data, lang), lang)

    html = f"""<!DOCTYPE html>
<html lang="{lang}">
<head>
<meta charset="UTF-8">
<title>Resilience Radar - {workload_name}</title>
<style>
  :root {{
    --font-sans: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
    --font-mono: 'SF Mono', Consolas, monospace;
  }}
  * {{ margin: 0; padding: 0; box-sizing: border-box; }}
  body {{ font-family: var(--font-sans); color: #172b4d; background: #fff; padding: 24px; font-size: 15px; }}
  .header {{ text-align: center; margin-bottom: 16px; }}
  .header h2 {{ font-size: 20px; font-weight: 600; margin-bottom: 4px; }}
  .header .sub {{ font-size: 14px; color: #5e6c84; }}
  .badge {{ display: inline-block; margin-top: 10px; padding: 6px 16px; border-radius: 100px; background: {badge_bg}; color: {badge_color}; font-weight: 600; font-size: 15px; }}
  .chart-container {{ max-width: 680px; margin: 0 auto; text-align: center; }}
  .chart-container svg {{ max-width: 100%; height: auto; aspect-ratio: 660 / 720; }}
  table {{ width: 100%; max-width: 860px; margin: 16px auto 0; border-collapse: collapse; font-size: 14px; }}
  th {{ text-align: left; color: #5e6c84; font-weight: 500; padding: 8px 10px; border-bottom: 1px solid #dfe1e6; }}
  td {{ padding: 8px 10px; border-bottom: 1px solid #ebecf0; }}
  .note {{ max-width: 860px; margin: 10px auto 0; font-size: 13px; color: #5e6c84; line-height: 1.6; }}
  @media print {{
    body {{ padding: 12px; }}
    .chart-container svg {{ max-width: 520px; }}
  }}
</style>
</head>
<body>
<div class="header">
  <h2>🛡️ Resilience Score: {workload_name}</h2>
  <div class="sub">Assessment: {assessment_date}</div>
  <div class="badge">Overall: {overall:.1f} / 5.0 — {level}{text(lang, "badge_sep")}{coverage_text}</div>
</div>
<div class="chart-container">
{svg_inline}
</div>
<table>
  <thead><tr><th>{text(lang, "th_axis")}</th><th>{text(lang, "th_score")}</th><th>{text(lang, "th_decided")}</th><th>{text(lang, "th_coverage")}</th><th>{text(lang, "th_rationale")}</th></tr></thead>
  <tbody>{table_rows}
  </tbody>
</table>
<p class="note">
  {text(lang, "note")}
</p>
{suggestions_html}
</body>
</html>"""

    with open(output_path, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"✅ HTML generated (inline SVG, no external dependencies): {output_path}")


# =============================================================================
# Improvement suggestions per axis and score gap
# =============================================================================

# {"action": {"ja": str, "en": str}, "cost": Low|Med|High, "complexity": ..., "impact": ...}
# cost: added AWS spend, complexity: implementation and operational burden,
# impact: resilience gained.
#
# Both languages sit on the same entry rather than in two catalogues. A rung
# added to one language only would show the customer a different action list
# depending on the report language, and nothing would catch it.
IMPROVEMENT_SUGGESTIONS = {
    "R": {
        "1→2": [
            {"action": {"ja": "バックアップポリシーの策定（AWS Backup導入）",
                        "en": "Define a backup policy and adopt AWS Backup"},
             "cost": "Low", "complexity": "Low", "impact": "Med"},
            {"action": {"ja": "主要コンポーネントの冗長化計画を作成",
                        "en": "Write the redundancy plan for the principal components"},
             "cost": "Low", "complexity": "Low", "impact": "Low"},
        ],
        "2→3": [
            {"action": {"ja": "RDS Multi-AZ化", "en": "Turn on RDS Multi-AZ"},
             "cost": "Med", "complexity": "Low", "impact": "High"},
            {"action": {"ja": "NAT Gateway を各AZに配置",
                        "en": "Place a NAT Gateway in every AZ"},
             "cost": "Med", "complexity": "Low", "impact": "High"},
            {"action": {"ja": "ElastiCache Replication Group化",
                        "en": "Move ElastiCache to a replication group"},
             "cost": "Med", "complexity": "Med", "impact": "High"},
        ],
        "3→4": [
            {"action": {"ja": "全コンポーネントのMulti-AZ化完了",
                        "en": "Complete Multi-AZ across every component"},
             "cost": "Med", "complexity": "Med", "impact": "High"},
            {"action": {"ja": "外部依存ごとの代替経路・縮退運転の定義",
                        "en": "Define a fallback path and a degraded mode for each "
                              "external dependency"},
             "cost": "Low", "complexity": "Med", "impact": "High"},
            {"action": {"ja": "コンポーネント障害時の影響範囲を文書化",
                        "en": "Document the blast radius of each component failure"},
             "cost": "Low", "complexity": "Low", "impact": "Med"},
        ],
        "4→5": [
            {"action": {"ja": "Multi-Region対応（Aurora Global Database, S3 CRR）",
                        "en": "Extend to Multi-Region (Aurora Global Database, "
                              "S3 cross-Region replication)"},
             "cost": "High", "complexity": "High", "impact": "High"},
            {"action": {"ja": "AZ全損に耐えることの根拠を実測で示す",
                        "en": "Show by measurement that the workload survives the loss of an AZ"},
             "cost": "Low", "complexity": "Med", "impact": "High"},
            {"action": {"ja": "Route 53ヘルスチェック + フェイルオーバー",
                        "en": "Add Route 53 health checks and failover routing"},
             "cost": "Low", "complexity": "Med", "impact": "High"},
        ],
    },
    "C": {
        "1→2": [
            {"action": {"ja": "基本的なAuto Scaling設定（ECS/EC2）",
                        "en": "Configure basic auto scaling (ECS, EC2)"},
             "cost": "Low", "complexity": "Low", "impact": "High"},
            {"action": {"ja": "現行リソース使用率のCloudWatch監視",
                        "en": "Monitor current resource utilisation in CloudWatch"},
             "cost": "Low", "complexity": "Low", "impact": "Med"},
        ],
        "2→3": [
            {"action": {"ja": "Auto Scaling ポリシーの最適化（ターゲット追跡スケーリング）",
                        "en": "Tune the auto-scaling policy (target tracking)"},
             "cost": "Low", "complexity": "Med", "impact": "High"},
            {"action": {"ja": "超過しうるサービスクォータの棚卸しとアラーム設定",
                        "en": "Inventory the service quotas that could be exceeded, "
                              "and alarm on them"},
             "cost": "Low", "complexity": "Low", "impact": "Med"},
        ],
        "3→4": [
            {"action": {"ja": "負荷テストの実施とピーク倍率の実測",
                        "en": "Run a load test and measure the peak multiple"},
             "cost": "Low", "complexity": "Med", "impact": "High"},
            {"action": {"ja": "Rate limiting実装（API Gateway / ALB）",
                        "en": "Implement rate limiting (API Gateway, ALB)"},
             "cost": "Low", "complexity": "Med", "impact": "High"},
            {"action": {"ja": "バックログ上限の設定（キュー深度上限・DLQ）",
                        "en": "Bound the backlog with a queue-depth limit and a DLQ"},
             "cost": "Low", "complexity": "Med", "impact": "Med"},
        ],
        "4→5": [
            {"action": {"ja": "定期的な負荷テストの自動化",
                        "en": "Automate the load test on a schedule"},
             "cost": "Low", "complexity": "Med", "impact": "Med"},
            {"action": {"ja": "クォータ管理の自動化（Service Quotas + CloudWatch）",
                        "en": "Automate quota management (Service Quotas with CloudWatch)"},
             "cost": "Low", "complexity": "Med", "impact": "Med"},
            {"action": {"ja": "ロードシェディング実装", "en": "Implement load shedding"},
             "cost": "Low", "complexity": "High", "impact": "High"},
        ],
    },
    "T": {
        "1→2": [
            {"action": {"ja": "全HTTP接続にタイムアウト設定",
                        "en": "Set a timeout on every HTTP connection"},
             "cost": "Low", "complexity": "Low", "impact": "High"},
            {"action": {"ja": "基本的なリトライ（Exponential backoff + jitter）",
                        "en": "Add retries with exponential backoff and jitter"},
             "cost": "Low", "complexity": "Low", "impact": "High"},
        ],
        "2→3": [
            {"action": {"ja": "サーキットブレーカー導入（主要な外部依存に対して）",
                        "en": "Add a circuit breaker on each principal external dependency"},
             "cost": "Low", "complexity": "Med", "impact": "High"},
            {"action": {"ja": "キャッシュ戦略の設計（ElastiCache / CloudFront）",
                        "en": "Design the caching strategy (ElastiCache, CloudFront)"},
             "cost": "Med", "complexity": "Med", "impact": "High"},
        ],
        "3→4": [
            {"action": {"ja": "レイテンシ悪化・TCP reset 時の挙動の確認と監視追加",
                        "en": "Establish the behaviour under latency degradation and "
                              "TCP resets, and monitor for it"},
             "cost": "Low", "complexity": "Med", "impact": "High"},
            {"action": {"ja": "P99レイテンシSLOの定義と監視",
                        "en": "Define the p99 latency SLO and monitor it"},
             "cost": "Low", "complexity": "Low", "impact": "Med"},
            {"action": {"ja": "非同期化（SQS/EventBridge）でクリティカルパス短縮",
                        "en": "Shorten the critical path by moving work to asynchronous "
                              "processing (SQS, EventBridge)"},
             "cost": "Low", "complexity": "High", "impact": "High"},
        ],
        "4→5": [
            {"action": {"ja": "Adaptive Timeout導入", "en": "Adopt adaptive timeouts"},
             "cost": "Low", "complexity": "High", "impact": "Med"},
            {"action": {"ja": "ヘッジリクエスト検討", "en": "Consider hedged requests"},
             "cost": "Med", "complexity": "High", "impact": "Med"},
            {"action": {"ja": "キャッシュ最適化（多層キャッシュ）",
                        "en": "Optimise caching with a multi-layer cache"},
             "cost": "Med", "complexity": "Med", "impact": "Med"},
            {"action": {"ja": "レイテンシバジェット管理", "en": "Manage a latency budget"},
             "cost": "Low", "complexity": "Med", "impact": "Med"},
        ],
    },
    "Cor": {
        "1→2": [
            {"action": {"ja": "IaC化（CloudFormation / Terraform / CDK）",
                        "en": "Move the infrastructure into code (CloudFormation, "
                              "Terraform, CDK)"},
             "cost": "Low", "complexity": "Med", "impact": "High"},
            {"action": {"ja": "基本的なCI/CDパイプライン構築",
                        "en": "Build a basic CI/CD pipeline"},
             "cost": "Low", "complexity": "Med", "impact": "High"},
        ],
        "2→3": [
            {"action": {"ja": "Secrets Manager導入（ハードコードされたシークレット排除）",
                        "en": "Adopt Secrets Manager and remove the hard-coded secrets"},
             "cost": "Low", "complexity": "Low", "impact": "High"},
            {"action": {"ja": "Blue/Greenデプロイ設定",
                        "en": "Set up blue/green deployment"},
             "cost": "Low", "complexity": "Med", "impact": "High"},
            {"action": {"ja": "証明書・資格情報の棚卸しと更新自動化",
                        "en": "Inventory the certificates and credentials, and automate "
                              "their renewal"},
             "cost": "Low", "complexity": "Low", "impact": "Med"},
        ],
        "3→4": [
            {"action": {"ja": "Canaryデプロイ導入", "en": "Adopt canary deployment"},
             "cost": "Low", "complexity": "Med", "impact": "High"},
            {"action": {"ja": "自動ロールバック設定（CloudWatch Alarm連動）",
                        "en": "Roll back automatically on a CloudWatch alarm"},
             "cost": "Low", "complexity": "Med", "impact": "High"},
            {"action": {"ja": "非定型作業の手順書化と承認フロー整備",
                        "en": "Write runbooks for non-routine work and put an approval "
                              "flow around it"},
             "cost": "Low", "complexity": "Low", "impact": "Med"},
        ],
        "4→5": [
            {"action": {"ja": "設定バリデーションの自動化（Config Rules / pre-deploy チェック）",
                        "en": "Automate configuration validation (Config rules, "
                              "pre-deploy checks)"},
             "cost": "Low", "complexity": "Med", "impact": "Med"},
            {"action": {"ja": "テストカバレッジ80%以上",
                        "en": "Raise test coverage above 80%"},
             "cost": "Low", "complexity": "High", "impact": "Med"},
            {"action": {"ja": "全変更のChange Management承認フロー",
                        "en": "Route every change through change-management approval"},
             "cost": "Low", "complexity": "Med", "impact": "Med"},
        ],
    },
    "F": {
        "1→2": [
            {"action": {"ja": "VPC内サブネット分離（Public/Private/DB）",
                        "en": "Separate the subnets in the VPC (public, private, database)"},
             "cost": "Low", "complexity": "Low", "impact": "Med"},
            {"action": {"ja": "障害分離境界の定義と文書化",
                        "en": "Define and document the fault-isolation boundaries"},
             "cost": "Low", "complexity": "Low", "impact": "Med"},
        ],
        "2→3": [
            {"action": {"ja": "共有DB・共有キャッシュの分離",
                        "en": "Split the shared database and the shared cache"},
             "cost": "Med", "complexity": "Med", "impact": "High"},
            {"action": {"ja": "疎結合化（SQS/SNS/EventBridge導入）",
                        "en": "Loosen the coupling (SQS, SNS, EventBridge)"},
             "cost": "Low", "complexity": "Med", "impact": "High"},
            {"action": {"ja": "Bulkheadパターン検討（接続プール・スレッドプール分離）",
                        "en": "Consider the bulkhead pattern: separate connection pools "
                              "and thread pools"},
             "cost": "Low", "complexity": "Med", "impact": "Med"},
        ],
        "3→4": [
            {"action": {"ja": "デプロイ単位を障害分離境界以下に縮小（one-box ステージ）",
                        "en": "Shrink the deployment unit below the fault-isolation "
                              "boundary (a one-box stage)"},
             "cost": "Low", "complexity": "Med", "impact": "High"},
            {"action": {"ja": "グレースフルデグラデーション実装",
                        "en": "Implement graceful degradation"},
             "cost": "Low", "complexity": "High", "impact": "High"},
            {"action": {"ja": "マルチアカウント戦略",
                        "en": "Adopt a multi-account strategy"},
             "cost": "Med", "complexity": "High", "impact": "Med"},
        ],
        "4→5": [
            {"action": {"ja": "セルベースアーキテクチャ検討",
                        "en": "Consider a cell-based architecture"},
             "cost": "High", "complexity": "High", "impact": "High"},
            {"action": {"ja": "Shuffle Sharding", "en": "Adopt shuffle sharding"},
             "cost": "Low", "complexity": "High", "impact": "High"},
            {"action": {"ja": "ARC Zonal Shift対応", "en": "Adopt ARC zonal shift"},
             "cost": "Low", "complexity": "Med", "impact": "High"},
            {"action": {"ja": "Gray Failure検知", "en": "Detect gray failures"},
             "cost": "Low", "complexity": "High", "impact": "Med"},
        ],
    },
    "Rec": {
        "1→2": [
            {"action": {"ja": "主要障害モードに対する検知メトリクスとアラームの定義",
                        "en": "Define the detection metric and the alarm for each "
                              "principal failure mode"},
             "cost": "Low", "complexity": "Low", "impact": "High"},
            {"action": {"ja": "復旧手順の書き起こし（現行構成に合わせる）",
                        "en": "Write down the recovery procedure against the current "
                              "configuration"},
             "cost": "Low", "complexity": "Low", "impact": "High"},
        ],
        "2→3": [
            {"action": {"ja": "外側からの合成監視導入（CloudWatch Synthetics）",
                        "en": "Add synthetic monitoring from outside "
                              "(CloudWatch Synthetics)"},
             "cost": "Low", "complexity": "Low", "impact": "High"},
            {"action": {"ja": "Runbook を実行可能な形に整備（対象リソース名まで書く）",
                        "en": "Make the runbook executable, down to the resource names"},
             "cost": "Low", "complexity": "Med", "impact": "Med"},
        ],
        "3→4": [
            {"action": {"ja": "フェイルオーバー・待機系切替の実地テスト",
                        "en": "Exercise failover and the switch to standby for real"},
             "cost": "Low", "complexity": "Med", "impact": "High"},
            {"action": {"ja": "RTO/RPO の実測値の取得と記録",
                        "en": "Measure the RTO and the RPO, and record the values"},
             "cost": "Low", "complexity": "Med", "impact": "High"},
        ],
        "4→5": [
            {"action": {"ja": "定期的なゲームデイ/DR演習の実施と記録",
                        "en": "Hold game days and DR exercises on a cadence, and record them"},
             "cost": "Low", "complexity": "Med", "impact": "High"},
            {"action": {"ja": "カオステスト導入（AWS FIS）",
                        "en": "Adopt chaos testing (AWS FIS)"},
             "cost": "Low", "complexity": "High", "impact": "High"},
            {"action": {"ja": "復旧手順の自動化（一部を人手から外す）",
                        "en": "Automate part of the recovery procedure, taking it out of "
                              "human hands"},
             "cost": "Low", "complexity": "High", "impact": "High"},
        ],
    },
}


# =============================================================================
# Target scores from tier + NFR
# =============================================================================

TIER_BASE_SCORES = {
    1: {"R": 5, "C": 5, "T": 5, "Cor": 5, "F": 5, "Rec": 5},
    2: {"R": 4, "C": 4, "T": 4, "Cor": 4, "F": 4, "Rec": 4},
    3: {"R": 3, "C": 3, "T": 3, "Cor": 3, "F": 3, "Rec": 3},
    4: {"R": 2, "C": 2, "T": 2, "Cor": 2, "F": 2, "Rec": 2},
}

# Tier standards for RTO and RPO, in minutes.
TIER_RTO_STANDARD = {1: 5, 2: 30, 3: 240, 4: 1440}
TIER_RPO_STANDARD = {1: 1, 2: 15, 3: 60, 4: 1440}

DEFAULT_TIER = 2


def calculate_targets(data: dict) -> dict:
    """Derive the target score per axis from `tier` and `nfr`.

    An explicit `targets` object overrides the axes it names, and only those:
    a partial override on a tier 1 workload must not quietly drop the rest to
    tier 2. All three fields come from the assessment, which compute_score.py
    copies into scores.json.

    nfr:
      {
        "rto_minutes": 15,       # tolerated outage
        "rpo_minutes": 15,       # tolerated data loss
        "sla_percent": 99.9,     # recorded, not used in the derivation
        "traffic_spike": true,
        "external_deps": 3,
        "regulation": "FISC"     # "FISC" | "PCI-DSS" | "SOC2" | "none" | ""
      }
    """
    tier = data.get("tier") or DEFAULT_TIER
    nfr = data.get("nfr") or {}

    targets = dict(TIER_BASE_SCORES.get(tier, TIER_BASE_SCORES[DEFAULT_TIER]))
    adjustments = {key: 0 for key in AXIS_KEYS}

    rto = nfr.get("rto_minutes")
    rpo = nfr.get("rpo_minutes")
    rto_std = TIER_RTO_STANDARD.get(tier, TIER_RTO_STANDARD[DEFAULT_TIER])
    rpo_std = TIER_RPO_STANDARD.get(tier, TIER_RPO_STANDARD[DEFAULT_TIER])

    # A tight RTO needs isolation and a recovery path that has been exercised.
    if rto is not None and rto <= rto_std / 2:
        adjustments["R"] = 1
        adjustments["F"] = 1
        adjustments["Rec"] = 1

    # A tight RPO needs redundancy and deployment safety.
    if rpo is not None and rpo <= rpo_std / 2:
        adjustments["R"] = 1
        adjustments["Cor"] = 1

    if nfr.get("traffic_spike"):
        adjustments["C"] = 1

    if nfr.get("external_deps", 0) >= 3:
        adjustments["F"] = 1
        adjustments["T"] = 1

    regulation = nfr.get("regulation", "")
    if regulation and str(regulation).lower() not in ("none", "", "なし"):
        adjustments["Cor"] = 1
        adjustments["R"] = 1
        adjustments["Rec"] = 1

    for key in targets:
        targets[key] = min(5, targets[key] + adjustments[key])

    # An explicit target is the customer's own number; it wins over the
    # derivation, but only for the axes it names.
    for key, value in (data.get("targets") or {}).items():
        if key in targets:
            targets[key] = value

    return targets


def generate_suggestions(data: dict, lang: str = DEFAULT_LANG) -> list:
    """List the actions that would close each axis's gap to its target.

    The action text is resolved to one language here, so the renderer holds no
    language logic of its own.
    """
    targets = calculate_targets(data)
    action_lang = resolve_lang(lang)

    suggestions = []
    for key in AXIS_KEYS:
        current = data["axes"][key]["adjusted"]
        target = targets[key]
        if current >= target:
            continue

        actions = []
        for level in range(current, target):
            for entry in IMPROVEMENT_SUGGESTIONS.get(key, {}).get(f"{level}→{level + 1}", []):
                actions.append({**entry, "action": entry["action"][action_lang]})

        if actions:
            suggestions.append({
                "axis": key,
                "label": axis_label(key, lang),
                "current": current,
                "target": target,
                "gap": target - current,
                "actions": actions,
            })

    suggestions.sort(key=lambda entry: -entry["gap"])
    return suggestions


def _render_suggestions_html(suggestions: list, lang: str = DEFAULT_LANG) -> str:
    if not suggestions:
        return ('<p style="color:#36b37e;font-weight:600;text-align:center;margin-top:24px">'
                f'{text(lang, "target_met")}</p>')

    badge_colors = {"Low": "#36b37e", "Med": "#ff991f", "High": "#de350b"}

    def _badge(label, value):
        color = badge_colors.get(value, "#5e6c84")
        return (f'<span style="background:{color};color:white;padding:1px 6px;border-radius:8px;'
                f'font-size:11px;font-weight:500;white-space:nowrap">{label}:{value}</span>')

    rows = ""
    for s in suggestions:
        gap = s["gap"]
        color = "#de350b" if gap >= 3 else "#ff991f" if gap >= 2 else "#36b37e"
        priority_badge = (f'<span style="background:{color};color:white;padding:2px 8px;'
                          f'border-radius:10px;font-size:12px;font-weight:600">Gap: +{gap}</span>')

        actions_html = "<table style='width:100%;font-size:13px;border:none;margin:4px 0'>"
        actions_html += ("<tr style='border-bottom:1px solid #eee'>"
                         "<th style='text-align:left;padding:2px 4px;color:#5e6c84;font-weight:500'>"
                         f"{text(lang, 'th_action')}</th>"
                         "<th style='text-align:center;padding:2px 4px;color:#5e6c84;font-weight:500;width:180px'>"
                         f"{text(lang, 'th_tradeoff')}</th></tr>")
        for action in s["actions"]:
            tradeoff = (f'{_badge("💰", action["cost"])} {_badge("⚙️", action["complexity"])} '
                        f'{_badge("📈", action["impact"])}')
            actions_html += (f"<tr style='border-bottom:1px solid #f5f5f5'>"
                             f"<td style='padding:4px'>{action['action']}</td>"
                             f"<td style='padding:4px;text-align:center'>{tradeoff}</td></tr>")
        actions_html += "</table>"

        rows += f"""
    <tr>
      <td style="white-space:nowrap"><strong>{s['label']}</strong><br>{priority_badge}</td>
      <td style="font-family:monospace;text-align:center;white-space:nowrap;width:60px">{s['current']} → {s['target']}</td>
      <td>{actions_html}</td>
    </tr>"""

    total_actions = sum(len(s["actions"]) for s in suggestions)
    quick_wins = [
        action["action"]
        for s in suggestions
        for action in s["actions"]
        if action.get("impact") == "High" and action.get("cost") == "Low"
    ]

    gap_axes = [s["label"].split("（")[0] for s in suggestions]
    summary = text(lang, "summary_actions").format(axes=len(suggestions), actions=total_actions)
    summary += text(lang, "summary_gaps").format(axes_list=", ".join(gap_axes[:3]))
    if quick_wins:
        summary += text(lang, "summary_quick_wins").format(
            quick_wins=" / ".join(quick_wins[:3])
        )

    legend = f"""
<div style="margin-top:8px;font-size:13px;color:#5e6c84">
{text(lang, "legend")}
</div>
"""

    return f"""
<h3 style="margin-top:24px;color:#0052CC;border-bottom:2px solid #0052CC;padding-bottom:6px">
  {text(lang, "suggestions_heading")}
</h3>
<p style="margin:12px 0;font-size:14px;color:#44546f;line-height:1.6">{summary}</p>
{legend}
<table>
  <thead><tr><th>{text(lang, "th_axis")}</th><th>{text(lang, "th_score")}</th><th>{text(lang, "th_suggested_actions")}</th></tr></thead>
  <tbody>{rows}
  </tbody>
</table>"""


# =============================================================================
# CLI
# =============================================================================

def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Generate the six-axis resilience radar chart (HTML + SVG)"
    )
    parser.add_argument("--input", "-i", required=True, help="scores.json from compute_score.py")
    parser.add_argument("--output-dir", "-o", default=".", help="Output directory")
    parser.add_argument(
        "--lang", "-l", choices=LANGS, default=DEFAULT_LANG,
        help="Report language: ja (default) or en. Pass the language the report is "
             "written in — the chart is delivered next to it.",
    )
    args = parser.parse_args(argv)

    try:
        with open(args.input, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        print(f"ERROR: cannot read {args.input}: {exc}", file=sys.stderr)
        return 2

    try:
        check_renderable(data)
    except ChartError as exc:
        print(f"ERROR: {args.input} cannot be charted:\n- {exc}", file=sys.stderr)
        return 1

    os.makedirs(args.output_dir, exist_ok=True)
    generate_html(data, os.path.join(args.output_dir, "resilience-radar.html"), args.lang)
    generate_svg(data, os.path.join(args.output_dir, "resilience-radar.svg"), args.lang)

    values = axis_values(data)
    coverage = data.get("overall_coverage")
    print(f"\n📊 {data.get('workload') or 'Workload'} — "
          f"Overall: {data['overall_score']}/5.0 ({data.get('overall_level')})")
    print("   " + "  ".join(f"{key}:{value}" for key, value in zip(AXIS_KEYS, values)))
    print(f"   coverage: {coverage if coverage is not None else 'n/a'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
