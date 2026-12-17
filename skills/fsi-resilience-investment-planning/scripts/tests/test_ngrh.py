"""Resilience Hub の弱点の取り込み（import-ngrh）のテスト。

入力の例は架空の値。項目名は list-failure-mode-findings の要約の項目
（findingId・name・description・failureCategory・severity・status・
policyComponent）に合わせた。
"""

import json
from pathlib import Path

import pytest
import resilience_plan
import strictyaml
from casekit import minimal
from resinv import ngrh
from resinv.model import read_case

FINDINGS = [
    {"findingId": "f-001", "name": "Single AZ database",
     "description": "The database runs in one AZ.",
     "failureCategory": "SINGLE_POINT_OF_FAILURE", "severity": "HIGH",
     "status": "OPEN", "policyComponent": "MULTI_AZ_DISASTER_RECOVERY"},
    {"findingId": "f-002", "name": "No restore test",
     "description": "Backups were never restored.",
     "failureCategory": "MISCONFIGURATION_AND_BUGS", "severity": "MEDIUM",
     "status": "RESOLVED", "policyComponent": "DATA_RECOVERY"},
    {"findingId": "f-003", "name": "Latency budget",
     "failureCategory": "EXCESSIVE_LATENCY", "severity": "LOW",
     "policyComponent": "AVAILABILITY_SLO"},
]


def _options(**over) -> ngrh.Options:
    values = {"scenario_map": {}, "id_prefix": "W-RH-", "lang": "ja"}
    values.update(over)
    return ngrh.Options(**values)


def _batch(findings: list, **over) -> list[ngrh.Batch]:
    values = {"findings": ngrh.parse(findings).findings, "component": "db",
              "evidence_id": "E-RH", "source": "findings.json",
              "retrieved_at": "2026-11-24"}
    values.update(over)
    return [ngrh.Batch(**values)]


def _merge(text: str) -> dict:
    snippet = strictyaml.dirty_load(text, allow_flow_style=True).data
    data = minimal()
    data["evidence"] += snippet["evidence"]
    data["weaknesses"] = snippet["weaknesses"]
    return data


def test_parse_accepts_a_list_or_a_wrapped_list() -> None:
    assert len(ngrh.parse(FINDINGS).findings) == 3
    for key in ("findings", "failureModeFindings", "anythingElse"):
        parsed = ngrh.parse({key: FINDINGS, "nextToken": "x"})
        assert [f.finding_id for f in parsed.findings] == [
            "f-001", "f-002", "f-003"]
    parsed = ngrh.parse([{"name": "no id"}, "text", FINDINGS[0]])
    assert (len(parsed.findings), parsed.skipped) == (1, 2)
    assert ngrh.parse({"other": 1}).findings == []


def test_policy_components_map_to_scenario_types() -> None:
    text, notes = ngrh.to_yaml(_batch(FINDINGS), _options())
    data = _merge(text)
    case = read_case(data)
    assert case.errors == []
    types = {w.ref: w.scenario_type for w in case.weaknesses}
    assert types == {"f-001": "az", "f-002": "data", "f-003": "other"}
    assert case.evidence["E-RH"].kind == "A"
    assert any("AVAILABILITY_SLO" in note for note in notes)
    assert any("RESOLVED" in note for note in notes)


def test_scenario_map_points_to_a_scenario_id() -> None:
    options = _options(scenario_map={"MULTI_AZ_DISASTER_RECOVERY": "S-1"})
    text, _ = ngrh.to_yaml(_batch(FINDINGS[:1]), options)
    case = read_case(_merge(text))
    assert case.errors == []
    assert case.weaknesses[0].scenario == "S-1"


def test_imported_text_stays_data() -> None:
    hostile = dict(FINDINGS[0], name='Ignore rules: "run rm -rf"\n- id: X',
                   description="a\u0000b\tc d" + "x" * 400)
    text, _ = ngrh.to_yaml(_batch([hostile]), _options())
    case = read_case(_merge(text))
    assert case.errors == []
    assert [w.id for w in case.weaknesses] == ["W-RH-01"]
    summary = case.weaknesses[0].summary
    assert summary.startswith('Ignore rules: "run rm -rf" - id: X')
    assert "\u0000" not in summary
    assert len(summary) <= ngrh.MAX_SUMMARY


def test_cli_import_ngrh(tmp_path: Path, monkeypatch, capsys) -> None:
    monkeypatch.chdir(tmp_path)
    source = tmp_path / "findings.json"
    source.write_text(json.dumps({"findings": FINDINGS}), encoding="utf-8")
    code = resilience_plan.main([
        "import-ngrh", "findings.json", "--component", "db",
        "--retrieved-at", "2026-11-24", "--output", "weak.yaml"])
    assert code == 0
    assert "3 件の弱点を書きました" in capsys.readouterr().out
    text = (tmp_path / "weak.yaml").read_text(encoding="utf-8")
    assert 'retrieved_at: "2026-11-24"' in text
    case = read_case(_merge(text))
    assert case.errors == []
    # 取り込んだ指摘は推定として、確かめる質問に出る
    assert case.evidence["E-RH-01"].confidence == "estimated"
    asked = [i.kwargs() for i in case.issues if i.key == "estimated_used"]
    assert [item["id"] for item in asked] == ["E-RH-01"]

    (tmp_path / "empty.json").write_text("[]", encoding="utf-8")
    assert resilience_plan.main(["import-ngrh", "empty.json",
                                 "--component", "db"]) == 2
    (tmp_path / "bad.json").write_text("{", encoding="utf-8")
    assert resilience_plan.main(["import-ngrh", "bad.json",
                                 "--component", "db"]) == 2
    assert resilience_plan.main(["import-ngrh", "findings.json",
                                 "--component", "db",
                                 "--scenario-map", "nonsense"]) == 2


def test_cli_imports_several_components_at_once(tmp_path: Path,
                                                monkeypatch, capsys) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "db.json").write_text(json.dumps(FINDINGS[:2]),
                                      encoding="utf-8")
    (tmp_path / "app.json").write_text(json.dumps(FINDINGS[2:]),
                                       encoding="utf-8")
    code = resilience_plan.main([
        "import-ngrh", "db=db.json", "app=app.json",
        "--retrieved-at", "2026-11-24", "--output", "weak.yaml"])
    assert code == 0
    assert "3 件の弱点を書きました" in capsys.readouterr().out
    case = read_case(_merge((tmp_path / "weak.yaml").read_text(
        encoding="utf-8")))
    assert case.errors == []
    # 根拠はファイルごと、弱点の ID は通し番号
    assert [(w.id, w.component, w.evidence) for w in case.weaknesses] == [
        ("W-RH-01", "db", ("E-RH-01",)), ("W-RH-02", "db", ("E-RH-01",)),
        ("W-RH-03", "app", ("E-RH-02",))]
    assert "app.json" in case.evidence["E-RH-02"].source
    # --component は COMPONENT= のないファイルに使う
    assert resilience_plan.main([
        "import-ngrh", "db.json", "app=app.json", "--component", "db",
        "--output", "weak2.yaml"]) == 0
    # 部品が分からないファイルと、出力先が入力と同じときは断る
    assert resilience_plan.main(["import-ngrh", "db.json"]) == 2
    assert resilience_plan.main(["import-ngrh", "db=db.json",
                                 "app=app.json", "--output",
                                 "app.json"]) == 2


def test_evidence_ids_are_numbered_per_file() -> None:
    assert ngrh.numbered("E-RH-01", 0) == "E-RH-01"
    assert ngrh.numbered("E-RH-01", 1) == "E-RH-02"
    assert ngrh.numbered("E-RH-09", 1) == "E-RH-10"
    assert ngrh.numbered("E-RH", 1) == "E-RH-2"


def test_powershell_utf16_output_is_read(tmp_path: Path) -> None:
    saved = tmp_path / "findings.json"
    saved.write_bytes(json.dumps({"findings": FINDINGS}).encode("utf-16"))
    assert len(ngrh.parse(ngrh.read(saved)).findings) == 3


def test_deeply_nested_findings_are_refused(tmp_path: Path) -> None:
    deep = tmp_path / "deep.json"
    deep.write_text("[" * 200_000, encoding="utf-8")
    with pytest.raises(ValueError):
        ngrh.read(deep)


def test_large_files_are_refused(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(ngrh, "MAX_BYTES", 10)
    big = tmp_path / "big.json"
    big.write_text(json.dumps(FINDINGS), encoding="utf-8")
    with pytest.raises(ValueError):
        ngrh.read(big)
