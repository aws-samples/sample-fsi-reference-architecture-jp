"""レポートの出力と、コマンドの動きのテスト。"""

import csv
import io
import json
from pathlib import Path

import pytest
import resilience_plan
from casekit import SAMPLE, minimal, q, run, sample_data
from resinv.report import (RunInfo, _cell, _money, render_csv, render_json,
                           render_markdown)


def _info() -> RunInfo:
    return RunInfo(generated_at="2026-11-24T10:00:00+09:00",
                   tool_version="1.0.0", case_path="case.yaml",
                   sha256="0" * 64)


@pytest.fixture
def workdir(tmp_path: Path, monkeypatch) -> Path:
    """今いるフォルダを一時フォルダにする（出力先はその中に限られるため）。"""
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _main(*args: str) -> int:
    return resilience_plan.main(list(args))


def test_cells_escape_pipes_and_newlines() -> None:
    assert _cell("a | b\nc") == "a \\| b c"
    assert _cell("") == "-"
    assert len(_cell("x" * 500)) == 300


def test_money_rounds_half_up() -> None:
    assert _money(2971.25) == "2,971.3"
    assert _money(-0.05) == "-0.1"
    assert _money(None) == "-"


def test_markdown_report_in_japanese_and_english() -> None:
    case, result = run(sample_data())
    text = render_markdown(case, result, _info(), "ja")
    # ① 判断の要約 → ② 判断の理由 → ③ 検証のための付録 の順
    headings = ["# 判断の要約", "## 結論", "## ご判断いただきたい事項",
                "## 投資案の一覧", "## 判断の確かさと次にすること",
                "# 判断の理由", "## 業務の許容限界の確認", "## 対策ごとの判断",
                "## 年間の予想損失", "## まだ確かでない数字",
                "## 判断を確かめるための次の工程",
                "# 検証のための付録", "## 根拠の一覧", "## 計算式"]
    positions = [text.index(h) for h in headings]
    assert positions == sorted(positions)
    assert "4,012.5" in text
    # ① ② は名前で、③ 付録は ID 付きで書く
    assert "| アプリ層を複数の AZ に置く | 必須 | 300 万円/年 |" in text
    assert "判断の確かさの内訳" not in text
    assert "| M-01 アプリ層を複数の AZ に置く |" not in text.split(
        "# 検証のための付録")[0]
    english = render_markdown(case, result, _info(), "en")
    assert "## Conclusion" in english
    assert "| DB に待機系を置く（複数の AZ） | Do |" in english


def test_json_report_has_the_decisions() -> None:
    case, result = run(sample_data())
    payload = json.loads(render_json(case, result, _info(), "en"))
    assert payload["tier"] == 4
    assert payload["mandatory"] == ["M-01"]
    assert payload["recommended"] == ["M-01", "M-02"]
    assert payload["eal_before"]["standard"] == pytest.approx(5562.5)
    decisions = {m["measure"]: m["decision"] for m in payload["measures"]}
    assert decisions == {"M-01": "mandatory", "M-02": "do"}
    assert payload["evidence"]["E-04"]["confirmed_by"] == "運用担当（架空）"


def test_csv_text_never_runs_as_a_formula() -> None:
    data = minimal()
    data["measures"][0]["name"] = '=HYPERLINK("https://example.com","x")'
    case, result = run(data)
    rows = list(csv.reader(io.StringIO(render_csv(case, result, "ja"))))
    assert rows[1][1] == """'=HYPERLINK("https://example.com","x")"""
    assert not any(cell.startswith(("=", "+", "@")) for cell in rows[1])
    # 数値は文字列にしない（負の値もそのまま）
    assert float(rows[1][4]) == 10


def test_csv_has_one_row_per_measure() -> None:
    case, result = run(sample_data())
    lines = render_csv(case, result, "ja").splitlines()
    assert lines[0].startswith("measure,name,decision")
    assert len(lines) == 3


def test_zero_cost_measure_does_not_divide_by_zero() -> None:
    data = minimal()
    data["journeys"][0]["max_downtime_h"] = q(10)
    del data["scenarios"][0]["frequency_per_year"]
    data["measures"][0]["cost"]["annual_infra"] = q(0)
    case, result = run(data)
    text = render_markdown(case, result, _info(), "ja")
    assert "年額が 0 のため" in text


def test_cli_validate_and_report(workdir: Path, capsys) -> None:
    case = workdir / "case.yaml"
    case.write_bytes(SAMPLE.read_bytes())
    assert _main("validate", "case.yaml") == 0
    assert "計算に使えます" in capsys.readouterr().out

    assert _main("report", "case.yaml", "--output", "out/report.md",
                 "--csv", "out/measures.csv") == 0
    report = (workdir / "out" / "report.md").read_text(encoding="utf-8")
    assert "SHA-256" in report
    assert (workdir / "out" / "measures.csv").read_bytes().startswith(
        b"\xef\xbb\xbf")

    assert _main("report", "case.yaml", "--format", "json",
                 "--lang", "en") == 0
    assert json.loads(capsys.readouterr().out)["lang"] == "en"


def test_cli_case_errors_exit_with_one(workdir: Path, capsys) -> None:
    data = minimal()
    data["journeys"][0]["max_downtime_h"] = {"value": 2}
    (workdir / "bad.json").write_text(json.dumps(data), encoding="utf-8")
    assert _main("validate", "bad.json") == 1
    assert "根拠番号（evidence）がありません" in capsys.readouterr().out
    assert _main("report", "bad.json") == 1
    captured = capsys.readouterr()
    assert "レポートは作りませんでした" in captured.err
    assert "## 結論" not in captured.out


def test_cli_cannot_run_exits_with_two(workdir: Path, capsys) -> None:
    assert _main("validate", "missing.yaml") == 2
    (workdir / "broken.yaml").write_text("case:\n  title: 例: x\n",
                                         encoding="utf-8")
    assert _main("validate", "broken.yaml") == 2
    assert "全角の「：」" in capsys.readouterr().err
    (workdir / "case.yaml").write_bytes(SAMPLE.read_bytes())
    outside = workdir.parent / "outside-report.md"
    assert _main("report", "case.yaml", "--output", str(outside)) == 2
    assert not outside.exists()
    assert _main("report", "case.yaml", "--output", "case.yaml") == 2
    assert (workdir / "case.yaml").read_bytes() == SAMPLE.read_bytes()


def test_cli_init_writes_templates(workdir: Path) -> None:
    assert _main("init") == 0
    assert (workdir / "case.yaml").is_file()
    assert _main("init") == 2
    assert _main("init", "--force", "--lang", "en") == 0
    assert "Case file for resilience" in (workdir / "case.yaml").read_text(
        encoding="utf-8")
    assert _main("init", "sample.yaml", "--example") == 0
    assert _main("validate", "sample.yaml") == 0
    for name in ("ja", "en"):
        path = f"t-{name}.yaml"
        assert _main("init", path, "--lang", name) == 0
        assert _main("validate", path) == 0


def test_cli_logs_go_to_stderr(workdir: Path, capsys, monkeypatch) -> None:
    monkeypatch.setenv("LOG_LEVEL", "INFO")
    (workdir / "case.yaml").write_bytes(SAMPLE.read_bytes())
    assert _main("report", "case.yaml", "--output", "r.md") == 0
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "Analysis done" in captured.err
