"""判断の確かさ（暫定の見立て）と、判断を確かめるための次の工程のテスト。"""

from casekit import minimal, run, sample_data
from resinv.htmlreport import render_html
from resinv.report import RunInfo, render_markdown

INFO = RunInfo("2026-11-26T00:00:00+09:00", "test", "case.yaml", "0" * 64)
HEARING = {"id": "E-H", "kind": "C", "source": "ヒアリング（H2-2）",
           "confirmed_by": "事業部門", "confirmed_at": "2026-11-26"}


def _hearing_case() -> dict:
    """許容限界と現状の復旧時間が、ヒアリングの仮定だけに基づくケース。"""
    data = minimal()
    data["evidence"].append(HEARING)
    data["journeys"][0]["max_downtime_h"]["evidence"] = ["E-H"]
    data["scenarios"][0]["recovery_h"]["app"]["evidence"] = ["E-H"]
    return data


def _keys(result) -> list[str]:
    return [step.key for step in result.steps]


def test_documented_case_is_not_provisional() -> None:
    _, result = run(sample_data())
    assert not result.provisional
    tolerance = next(r for r in result.basis if r.category == "tolerance")
    assert tolerance.counts["assumption"] == 0
    assert "step_bia" not in _keys(result)


def test_hearing_only_case_is_provisional_with_steps() -> None:
    case, result = run(_hearing_case())
    assert result.provisional
    keys = _keys(result)
    # 許容限界（BIA）→ 復旧時間（テスト）の順に出る
    assert keys.index("step_bia") < keys.index("step_recovery")
    assert "step_rh" in keys
    assert "step_after_test" in keys
    bia = next(s for s in result.steps if s.key == "step_bia")
    assert bia.target == "J-1" and bia.reason == "why_assumption"


def test_assessment_refs_remove_the_resilience_hub_step() -> None:
    data = _hearing_case()
    data["weaknesses"] = [{"id": "W-1", "component": "app",
                           "ref": "finding-1", "evidence": ["E-1"]}]
    _, result = run(data)
    assert "step_rh" not in _keys(result)


def test_reports_show_the_banner_basis_and_steps() -> None:
    case, result = run(_hearing_case())
    text = render_markdown(case, result, INFO, "ja")
    assert "**暫定の見立て**" in text
    assert "## 判断の確かさと次にすること" in text
    assert "## まだ確かでない数字" in text
    assert "BIA で、許容限界とその理由を合意する" in text
    page = render_html(case, result, INFO, "ja")
    assert 'class="provisional"' in page
    assert 'class="steps"' in page
    case, result = run(sample_data())
    assert "**暫定の見立て**" not in render_markdown(case, result, INFO, "ja")
