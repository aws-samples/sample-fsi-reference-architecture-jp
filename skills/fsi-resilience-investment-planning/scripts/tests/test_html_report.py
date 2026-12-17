"""HTML のレポート（--format html）のテスト。"""

import json
import re
from pathlib import Path

import pytest
import resilience_plan
from casekit import SAMPLE, minimal, q, run, sample_data
from resinv.htmlreport import render_html
from resinv.report import RunInfo

EVIL = '<script>alert("x")</script><img src=x onerror=alert(1)>'


def _info() -> RunInfo:
    return RunInfo(generated_at="2026-11-24T10:00:00+09:00",
                   tool_version="1.0.0", case_path="case.yaml",
                   sha256="0" * 64)


@pytest.fixture
def workdir(tmp_path: Path, monkeypatch) -> Path:
    """今いるフォルダを一時フォルダにする（出力先はその中に限られるため）。"""
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_html_report_has_the_sections_and_numbers() -> None:
    case, result = run(sample_data())
    text = render_html(case, result, _info(), "ja")
    assert text.startswith("<!DOCTYPE html>")
    assert '<html lang="ja">' in text
    for key in ("conclusion", "decide", "tolerance", "measures", "order",
                "eal", "questions", "notes", "tiers", "targets",
                "weaknesses", "settings", "evidence", "formulas"):
        assert f'<section id="{key}"' in text
    assert "4,012.5" in text
    assert "5,562.5" in text
    assert 'class="dec dec-mandatory"' in text
    assert "▲ 超過" in text
    english = render_html(case, result, _info(), "en")
    assert '<html lang="en">' in english
    assert "Conclusion" in english


def test_html_report_is_self_contained() -> None:
    case, result = run(sample_data())
    text = render_html(case, result, _info(), "ja")
    assert "Content-Security-Policy" in text
    assert "default-src 'none'" in text
    assert "<script" not in text
    assert not re.search(r"""(?:src|href)=["']?(?:https?:)?//""", text)
    assert "<link" not in text


def test_every_reference_links_to_an_anchor() -> None:
    case, result = run(sample_data())
    text = render_html(case, result, _info(), "ja")
    targets = set(re.findall(r'href="#([^"]+)"', text))
    anchors = set(re.findall(r'id="([^"]+)"', text))
    assert targets
    assert targets <= anchors
    assert {"ev-E-01", "f-C-01"} <= anchors


def test_customer_text_is_escaped() -> None:
    data = sample_data()
    data["case"]["title"] = EVIL
    data["evidence"][0]["source"] = EVIL
    data["weaknesses"][0]["summary"] = EVIL
    data["measures"][0]["name"] = EVIL
    case, result = run(data)
    text = render_html(case, result, _info(), "ja")
    assert "<script>alert" not in text
    assert "<img src=x" not in text
    assert "&lt;script&gt;" in text


def test_partial_case_still_renders() -> None:
    data = minimal()
    del data["scenarios"][0]["frequency_per_year"]
    data["measures"][0]["cost"]["annual_infra"] = q(0)
    case, result = run(data)
    text = render_html(case, result, _info(), "ja")
    assert result.tier < 4
    # 年間の予想損失は計算できないため、節を出さない
    assert '<section id="eal"' not in text
    assert '<section id="checks"' in text
    assert "html_" not in text


def test_cli_writes_html(workdir: Path) -> None:
    (workdir / "case.yaml").write_bytes(SAMPLE.read_bytes())
    assert resilience_plan.main(["report", "case.yaml", "--format", "html",
                                 "--output", "report.html"]) == 0
    text = (workdir / "report.html").read_text(encoding="utf-8")
    assert "<section id=\"conclusion\"" in text


def test_cli_html_with_case_errors(workdir: Path) -> None:
    data = minimal()
    data["journeys"][0]["max_downtime_h"] = {"value": 2}
    (workdir / "bad.json").write_text(json.dumps(data), encoding="utf-8")
    assert resilience_plan.main(["report", "bad.json", "--format", "html",
                                 "--output", "bad.html"]) == 1
    text = (workdir / "bad.html").read_text(encoding="utf-8")
    assert text.startswith("<!DOCTYPE html>")
    assert "<section" not in text
