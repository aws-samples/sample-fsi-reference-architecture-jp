"""金額の許容限界から MAD を求める（C-11）と、方法の根拠（S-xx）のテスト。"""

import json
import re

import pytest
from casekit import SKILL_DIR, issue_keys, minimal, q, run
from resinv.htmlreport import render_html
from resinv.report import RunInfo, render_json, render_markdown
from resinv.sources import SOURCES, sources_for
from resinv.tolerance import time_to_reach

POINTS = [(1.0, 100.0), (10.0, 1000.0)]
INFO = RunInfo("2026-11-26T00:00:00+09:00", "test", "case.yaml", "0" * 64)


def test_reads_the_curve_between_points() -> None:
    assert time_to_reach(POINTS, None, [], 550.0) == pytest.approx(
        (5.5, False))


def test_one_time_amount_reaches_the_limit_at_its_after_h() -> None:
    # 3 時間を超えると 1,000 が加わる。3 時間ちょうどでは加わらない
    hours, extended = time_to_reach(POINTS, None, [(3.0, 1000.0)], 500.0)
    assert hours == pytest.approx(3.0)
    assert extended is False


def test_hourly_loss_is_a_straight_line() -> None:
    assert time_to_reach([], 100.0, [], 250.0) == pytest.approx((2.5, False))


def test_beyond_the_last_point_is_extended_and_flagged() -> None:
    assert time_to_reach(POINTS, None, [], 1500.0) == pytest.approx(
        (15.0, True))


def test_flat_curve_never_reaches() -> None:
    assert time_to_reach([(1.0, 100.0), (2.0, 100.0)], None, [],
                         200.0) is None


def _loss_case(**journey: object) -> dict:
    data = minimal()
    del data["journeys"][0]["max_downtime_h"]
    data["journeys"][0].update(journey)
    return data


def test_mad_is_derived_from_the_loss_tolerance() -> None:
    case, result = run(_loss_case(max_loss=q(550, low=280, high=1000)))
    journey = case.journeys[0]
    assert journey.mad_from_loss
    # base: 550 に達するのは 5.5 時間。low・high は限界の幅から
    assert journey.mad.base == pytest.approx(5.5)
    assert journey.mad.low == pytest.approx(2.8)
    assert journey.mad.high == pytest.approx(10.0)
    row = result.tolerance[0]
    assert row.limit == pytest.approx(5.5)
    assert row.mad_from_loss


def test_stricter_of_time_and_loss_tolerance_is_used() -> None:
    data = minimal()
    data["journeys"][0]["max_loss"] = q(550)
    case, _ = run(data)
    assert case.journeys[0].mad.base == pytest.approx(2.0)
    assert not case.journeys[0].mad_from_loss
    assert "mad_both" in issue_keys(case, "warning")


def test_loss_tolerance_without_impact_is_asked() -> None:
    data = _loss_case(max_loss=q(550))
    del data["journeys"][0]["impact"]
    case, _ = run(data)
    assert case.journeys[0].mad is None
    assert "max_loss_needs_impact" in issue_keys(case, "question")


def test_report_shows_c11_and_the_method_sources() -> None:
    case, result = run(_loss_case(max_loss=q(550)))
    text = render_markdown(case, result, INFO, "ja")
    # ② では式の名前で、③ 付録では番号で示す
    assert ("計算式: 業務の停止時間とデータの損失、"
            "金額の許容限界から求めた MAD") in text
    assert "| C-11 | 金額の許容限界から求めた MAD |" in text
    assert "累積損失カーブが金額の許容限界" in text
    assert "（C-11）" not in text.split("# 検証のための付録")[0]
    for source in SOURCES:
        assert source.url in text
    payload = json.loads(render_json(case, result, INFO, "en"))
    assert [s["id"] for s in payload["sources"]] == [s.id for s in SOURCES]
    page = render_html(case, result, INFO, "ja")
    assert 'id="src-S-01"' in page
    assert 'href="#src-S-05"' in page


def test_every_source_is_documented_and_formulas_exist() -> None:
    assert sources_for("C-11") == ("S-05",)
    for source in SOURCES:
        assert source.url.startswith("https://")
        for formula in source.formulas:
            assert formula in {f"C-{n:02d}" for n in range(1, 12)}


def test_docs_cite_only_known_sources_and_list_them_all() -> None:
    known = {s.id for s in SOURCES}
    refs = SKILL_DIR / "references"
    listed = set(re.findall(r"^\| (S-\d{2}) \|",
                            (refs / "sources.md").read_text("utf-8"),
                            re.MULTILINE))
    assert listed == known
    cited = set(re.findall(r"\bS-\d{2}\b",
                           (refs / "hearing-guide.md").read_text("utf-8")))
    assert cited <= known
    for source in SOURCES:
        assert source.url in (refs / "sources.md").read_text("utf-8")
