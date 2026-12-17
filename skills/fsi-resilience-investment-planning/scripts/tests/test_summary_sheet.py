"""① 判断の要約と ② 判断の理由のテスト（記号を出さない、何が良くなるか）。"""

import re

import pytest
from casekit import measure_row, minimal, q, run, sample_data
from resinv.htmlreport import render_html
from resinv.report import RunInfo, _Writer, render_markdown

INFO = RunInfo("2026-11-27T00:00:00+09:00", "test", "case.yaml", "0" * 64)
# 式・根拠・出典・ケースファイルの ID（例: C-01、E-1、S-01、M-1、J-01、W-01）
CODES = re.compile(r"\b[CESMJW]-\d")
APPENDIX_HTML = '<div class="appendix">'
APPENDIX_MD = "# 検証のための付録"


def _hearing_case() -> dict:
    data = minimal()
    data["evidence"].append({"id": "E-H", "kind": "C",
                             "source": "ヒアリング", "confirmed_by": "部長",
                             "confirmed_at": "2026-11-26"})
    data["journeys"][0]["max_downtime_h"]["evidence"] = ["E-H"]
    data["scenarios"][0]["recovery_h"]["app"]["evidence"] = ["E-H"]
    return data


def _loss_case() -> dict:
    data = minimal()
    del data["journeys"][0]["max_downtime_h"]
    data["journeys"][0]["max_loss"] = q(550)
    return data


def _no_frequency_case() -> dict:
    data = minimal()
    del data["scenarios"][0]["frequency_per_year"]
    return data


CASES = {"sample": sample_data, "hearing": _hearing_case,
         "loss": _loss_case, "no_frequency": _no_frequency_case}


def _front_html(page: str) -> str:
    """① ② の本文（付録と、根拠の折りたたみの中を除いた文字）。"""
    body = page[page.index("<main>"):page.index(APPENDIX_HTML)]
    body = re.sub(r'<details class="basis-refs">.*?</details>', "", body,
                  flags=re.S)
    body = re.sub(r'<(?:a|section|li|tr)\b[^>]*>', " ", body)
    return re.sub(r"<[^>]+>", " ", body)


@pytest.mark.parametrize("name", sorted(CASES))
@pytest.mark.parametrize("lang", ["ja", "en"])
def test_summary_and_reasoning_show_no_codes(name: str, lang: str) -> None:
    case, result = run(CASES[name]())
    front = _front_html(render_html(case, result, INFO, lang))
    assert CODES.findall(front) == [], name
    text = render_markdown(case, result, INFO, lang)
    head = "# 判断の要約" if lang == "ja" else "# Decision summary"
    tail = APPENDIX_MD if lang == "ja" else "# Appendix for verification"
    md_front = text[text.index(head):text.index(tail)]
    assert CODES.findall(md_front) == [], name


def test_appendix_keeps_the_codes_and_the_links() -> None:
    case, result = run(sample_data())
    page = render_html(case, result, INFO, "ja")
    appendix = page[page.index(APPENDIX_HTML):]
    assert 'id="ev-E-01"' in appendix and 'id="f-C-01"' in appendix
    # ① ② の根拠は、名前のリンクで付録の行へ飛ぶ
    front = page[:page.index(APPENDIX_HTML)]
    assert 'class="basis-refs"' in front
    assert '<a href="#ev-E-01">BIA レポート（架空）' in front
    assert '<a href="#f-C-01">業務の停止時間とデータの損失</a>' in front
    assert '<a href="#src-S-01">AWS Well-Architected REL13-BP01</a>' in front


def test_every_measure_says_what_improves_from_the_calculation() -> None:
    case, result = run(sample_data())
    writer = _Writer(case, result, "ja")
    writer.plain = True
    rows = writer.option_rows()
    assert [r[0] for r in rows] == ["アプリ層を複数の AZ に置く",
                                    "DB に待機系を置く（複数の AZ）"]
    assert all(r[3] and r[3] != "-" for r in rows)
    # 数字は計算の結果から: 4.25 → 0.35 時間（許容限界 2 時間）、
    # 年あたりの損失の減少 = 純便益 1,782.5 + 年額 300
    m01 = measure_row(result, "M-01")
    assert m01.net["standard"] + m01.cost["standard"] == pytest.approx(2082.5)
    assert ("AZ 障害のときの停止が 4.25 時間から 0.35 時間に"
            "短くなり、許容限界（2 時間）に収まります。") in rows[0][3]
    assert "年間の予想損失が 2,082.5 万円減ります。" in rows[0][3]


def test_skipped_measure_shows_the_reason() -> None:
    data = minimal()
    data["measures"].append({
        "id": "M-2", "name": "multi-region app",
        "excludes": ["M-1"],
        "effects": [{"scenario": "S-1", "component": "app",
                     "recovery_h": q(0.05)}],
        "cost": {"one_time": q(0), "annual_infra": q(500),
                 "annual_ops": q(0)}})
    case, result = run(data)
    writer = _Writer(case, result, "ja")
    writer.plain = True
    benefit = dict((r[0], r[3]) for r in writer.option_rows())
    assert measure_row(result, "M-2").decision == "skip"
    assert benefit["multi-region app"] == (
        "選んだ「multi-az app」とは同時に行えません。")


def test_without_frequency_benefit_uses_the_break_even() -> None:
    case, result = run(_no_frequency_case())
    writer = _Writer(case, result, "ja")
    writer.plain = True
    benefit = writer.option_rows()[0][3]
    assert "年に 1 回以上起これば、費用に見合います。" in benefit


def test_decisions_are_at_most_three_in_the_summary() -> None:
    case, result = run(sample_data())
    writer = _Writer(case, result, "ja")
    writer.plain = True
    lines = writer.decisions()
    assert sum(1 for line in lines if re.match(r"^\d\. ", line)) <= 3
    assert lines[2].startswith(
        "1. 「アプリ層を複数の AZ に置く」の実施の時期と順序をお決めください")


def test_terms_are_only_those_used_in_the_summary() -> None:
    case, result = run(_no_frequency_case())
    writer = _Writer(case, result, "ja")
    names = [name for name, _ in writer.term_items()]
    assert "元が取れる発生頻度" in names
    assert "純便益" not in names
    case, result = run(sample_data())
    names = [name for name, _ in _Writer(case, result, "ja").term_items()]
    assert "純便益" in names and "元が取れる発生頻度" not in names


def test_summary_sheet_order_in_html() -> None:
    case, result = run(_hearing_case())
    page = render_html(case, result, INFO, "ja")
    keys = ["conclusion", "decide", "options", "confidence", "terms",
            "tolerance", "measures", "checks", "steps", "evidence",
            "formulas", "sources", "settings", "targets", "tiers"]
    positions = [page.index(f'<section id="{k}"') for k in keys]
    assert positions == sorted(positions)
    sheet = page[page.index('<div class="sheet">'):page.index(
        '<div class="reason">')]
    assert 'class="provisional"' in sheet
    assert "暫定の見立て" in sheet
    assert "BIA で、許容限界とその理由を合意する" in sheet
    assert 'id="basis"' not in page


def test_mandatory_that_costs_more_than_it_saves_is_said_plainly() -> None:
    data = minimal()
    data["measures"][0]["cost"]["annual_infra"] = q(10000)
    case, result = run(data)
    assert result.recommended == result.mandatory == {"M-1"}
    writer = _Writer(case, result, "ja")
    writer.plain = True
    text = " ".join(writer.summary_paragraphs())
    assert "許容限界を守るための投資としてお考えください" in text


def _plain(data: dict) -> tuple:
    case, result = run(data)
    writer = _Writer(case, result, "ja")
    writer.plain = True
    return result, writer


def test_residual_breach_is_not_called_kept_and_uses_after_values() -> None:
    # 許容限界 0.2 時間には、どの組み合わせでも収まらない
    data = sample_data()
    data["journeys"][0]["max_downtime_h"]["value"] = 0.2
    result, writer = _plain(data)
    text = "".join(writer.summary_paragraphs())
    assert "許容限界を守るには" not in text
    # 推奨する組み合わせを行ったあとの値（表と同じ 0.35 時間）を示す
    assert "（対策後も 0.35 時間止まります。許容限界は 0.2 時間）" in text
    after = [row.after for row in result.tolerance if row.kind == "downtime"]
    assert after == pytest.approx([0.35, 0.35])
    assert any("検討した対策では許容限界に収まりません" in item
               for item in writer.decision_items())


def test_regulatory_mandatory_is_not_described_as_tolerance() -> None:
    data = sample_data()
    data["journeys"][0]["max_downtime_h"]["value"] = 5
    data["measures"].append({
        "id": "M-03", "name": "バックアップの暗号化", "mandatory": True,
        "mandatory_reason": "社内規程で必須", "effects": [],
        "cost": {"one_time": q(0, evidence="E-09"),
                 "annual_infra": q(50, evidence="E-09"),
                 "annual_ops": q(0, evidence="E-09")}})
    result, writer = _plain(data)
    text = "".join(writer.summary_paragraphs())
    assert "超える場面はありません" in text
    assert "許容限界を守るには" not in text
    assert "規制・社内規程により、「バックアップの暗号化」が必須です。" in text
    assert writer.decision_items()[0] == (
        "「バックアップの暗号化」の実施の時期と順序をお決めください"
        "（50 万円/年）。規制・社内規程で必須の対策です。")


def test_kpi_counts_situations_not_rows() -> None:
    case, result = run(sample_data())
    page = render_html(case, result, INFO, "ja")
    # 1 つの業務 × 2 つの障害 = 2 つの場面（停止時間とデータの損失の行は 4）
    assert len(result.tolerance) == 4
    assert "確かめた 2 つの場面" in page


def test_more_than_three_decisions_point_to_the_rest() -> None:
    data = sample_data()
    data["case"]["budget_per_year"] = {"value": 500, "evidence": ["E-09"]}
    data["journeys"][0]["max_downtime_h"]["value"] = 0.2
    data["measures"].append({
        "id": "M-03", "name": "監視基盤", "effects": [],
        "cost": {"one_time": q(0, evidence="E-09"),
                 "annual_infra": q(50, evidence="E-09"),
                 "annual_ops": q(0, evidence="E-09")}})
    data["measures"].append({
        "id": "M-04", "name": "規程の対策", "mandatory": True,
        "mandatory_reason": "規程", "effects": [],
        "cost": {"one_time": q(0, evidence="E-09"),
                 "annual_infra": q(10, evidence="E-09"),
                 "annual_ops": q(0, evidence="E-09")}})
    _, writer = _plain(data)
    items, more = writer.shown_decisions()
    assert len(items) == 3
    assert len(writer.decision_items()) > 3
    assert more.startswith("このほかに 2 件あります")


def test_missing_names_are_asked() -> None:
    data = sample_data()
    del data["measures"][0]["name"]
    case, result = run(data)
    keys = [i.key for i in result.questions]
    assert "missing_name" in keys


def test_unknown_cost_and_missing_measures_are_said_in_words() -> None:
    # 必須の対策に費用がないときは「-」ではなく、未見積りと書く
    data = minimal()
    del data["measures"][0]["cost"]
    result, writer = _plain(data)
    text = "".join(writer.summary_paragraphs())
    assert "費用はまだ見積もっていません。" in text
    assert "年 -" not in text
    assert "（費用は未見積り）" in writer.decision_items()[0]
    # 対策がないときは「検討した対策では収まらない」とは言わない
    data = minimal()
    data["measures"] = []
    result, writer = _plain(data)
    items = writer.decision_items()
    assert not any("検討した対策" in i for i in items)
    assert any("対策の候補がまだありません" in i for i in items)


def test_edge_of_tolerance_is_shown_with_the_longer_estimate() -> None:
    # 対策後の停止がちょうど許容限界で、見積りの幅の長いほうでは超える
    data = minimal()
    data["journeys"][0]["max_downtime_h"]["value"] = 1.5
    data["scenarios"][0]["recovery_h"]["db"] = q(1, high=6)
    result, writer = _plain(data)
    row = next(r for r in result.tolerance if r.kind == "downtime")
    assert row.after == pytest.approx(1.5)
    assert row.after_worst == pytest.approx(6.5)
    text = "".join(writer.summary_paragraphs())
    assert "許容限界ちょうどです" in text and "6.5 時間" in text
    assert any("見積りによっては許容限界を超えます" in i
               for i in writer.decision_items())
    page = render_html(*run(data), INFO, "ja")
    assert "境目" in page


def test_unclear_numbers_are_listed_with_how_to_confirm() -> None:
    data = minimal()
    data["evidence"].append({"id": "E-H", "kind": "C",
                             "source": "ヒアリング", "confirmed_by": "部長",
                             "confirmed_at": "2026-11-26"})
    data["journeys"][0]["max_downtime_h"]["evidence"] = ["E-H"]
    case, result = run(data)
    assert [c.where for c in result.checks] == ["J-1.max_downtime_h"]
    writer = _Writer(case, result, "ja")
    writer.plain = True
    assert writer.check_rows() == [[
        "「journey」の許容限界（停止時間）", "2 時間", "ヒアリングの回答だけ",
        "ヒアリング", "BIA で合意する"]]


def test_budget_with_conservative_costs_is_a_decision() -> None:
    data = minimal()
    data["measures"][0]["cost"]["annual_infra"] = q(10, high=20)
    data["case"]["budget_per_year"] = q(15)
    _, writer = _plain(data)
    items = writer.decision_items()
    assert any("費用を高めに見ると年 20 万円となり、予算を超えます" in i
               for i in items)
    # ① に載せたので、② の注意には繰り返さない
    assert not any("保守の見積り" in line for line in writer.notes())


def test_worst_case_set_is_on_the_first_page() -> None:
    data = minimal()
    data["journeys"][0]["max_downtime_h"]["value"] = 1.5
    data["scenarios"][0]["recovery_h"]["db"] = q(1, high=6)
    data["measures"].append({
        "id": "M-2", "name": "multi-az db",
        "effects": [{"scenario": "S-1", "component": "db",
                     "recovery_h": q(0.5, high=0.8)}],
        "cost": {"one_time": q(0), "annual_infra": q(30),
                 "annual_ops": q(0)}})
    _, writer = _plain(data)
    text = "".join(writer.summary_paragraphs())
    assert ("最も費用が小さいのは「multi-az app」、「multi-az db」です"
            "（40 万円/年。標準の見積りで必須の対策は 10 万円/年）") in text
    assert any("別案（「multi-az app」、「multi-az db」、40 万円/年）" in i
               for i in writer.decision_items())
    assert not CODES.search(text)
    page = render_html(*run(data), INFO, "ja")
    assert "見積りの幅を厳しいほうに取っても収まる別案" in page
