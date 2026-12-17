"""ケースファイルの読み込みと、根拠の決まりのテスト。"""

from pathlib import Path

from casekit import issue_keys, minimal, q
from resinv.caseio import load
from resinv.model import read_case


def test_minimal_case_is_valid() -> None:
    case = read_case(minimal())
    assert case.errors == []
    assert issue_keys(case, "warning") == []


def test_number_without_evidence_is_an_error() -> None:
    data = minimal()
    data["journeys"][0]["max_downtime_h"] = {"value": 2}
    case = read_case(data)
    assert "no_evidence" in issue_keys(case, "error")
    assert case.journeys[0].mad is None


def test_unknown_evidence_id_is_an_error() -> None:
    data = minimal()
    data["scenarios"][0]["overhead_h"] = q(0.5, evidence="E-404")
    assert "unknown_evidence" in issue_keys(read_case(data), "error")


def test_assumption_needs_who_and_when() -> None:
    data = minimal()
    data["evidence"].append({"id": "E-2", "kind": "C", "source": "talk"})
    assert "assumption_unconfirmed" in issue_keys(read_case(data), "error")
    data["evidence"][-1].update(confirmed_by="ops", confirmed_at="2026-11-20")
    case = read_case(data)
    assert case.errors == []
    assert case.evidence["E-2"].confidence == "assumed"


def test_aws_evidence_without_date_is_a_warning() -> None:
    data = minimal()
    data["evidence"].append({"id": "E-2", "kind": "A", "source": "url"})
    assert "a_without_date" in issue_keys(read_case(data), "warning")


def test_unconfirmed_values_are_not_used() -> None:
    data = minimal()
    data["evidence"].append({"id": "E-2", "kind": "B", "source": "memo",
                             "confidence": "要確認"})
    data["journeys"][0]["max_downtime_h"] = q(2, evidence="E-2")
    case = read_case(data)
    assert case.errors == []
    assert "unconfirmed_excluded" in issue_keys(case, "warning")
    assert case.journeys[0].mad is None


def test_estimated_values_are_used_and_asked() -> None:
    data = minimal()
    data["evidence"].append({"id": "E-2", "kind": "B", "source": "diagram",
                             "confidence": "推定"})
    data["scenarios"][0]["recovery_h"]["app"] = q(4, evidence="E-2")
    case = read_case(data)
    assert case.scenarios[0].recovery["app"].base == 4
    assert "estimated_used" in issue_keys(case, "question")


def test_range_must_be_ordered_and_not_negative() -> None:
    data = minimal()
    data["scenarios"][0]["frequency_per_year"] = {
        "low": 0.3, "base": 0.1, "high": 0.5, "evidence": ["E-1"]}
    assert "bad_order" in issue_keys(read_case(data), "error")
    data["scenarios"][0]["frequency_per_year"] = q(-1)
    assert "negative" in issue_keys(read_case(data), "error")


def test_range_defaults_low_and_high_to_base() -> None:
    data = minimal()
    data["scenarios"][0]["frequency_per_year"] = {"base": 0.2, "high": 0.4,
                                                  "evidence": ["E-1"]}
    value = read_case(data).scenarios[0].frequency
    assert (value.low, value.base, value.high) == (0.2, 0.2, 0.4)


def test_schema_version_must_be_supported() -> None:
    data = minimal()
    data["schema_version"] = 2
    assert "schema_version" in issue_keys(read_case(data), "error")


def test_unknown_keys_are_reported() -> None:
    data = minimal()
    data["scenarios"][0]["recovery_hours"] = {"app": q(1)}
    case = read_case(data)
    assert case.errors == []
    assert "unknown_key" in issue_keys(case, "warning")


def test_impact_points_must_increase() -> None:
    data = minimal()
    data["journeys"][0]["impact"]["points"].append(
        {"t_h": 5, "value": 10, "evidence": ["E-1"]})
    assert "bad_points" in issue_keys(read_case(data), "error")


def test_effect_without_a_current_value_is_warned() -> None:
    # データ破損のシナリオに app の今の値がないので、M-1 の効果は計算に入らない
    data = minimal()
    data["scenarios"].append({
        "id": "S-2", "name": "data", "type": "data",
        "recovery_h": {"db": q(8)}, "data_loss_min": {"db": q(60)}})
    data["measures"][0]["effects"] += [
        {"scenario": "S-2", "component": "app", "recovery_h": q(1)},
        {"scenario": "S-2", "component": "app", "data_loss_min": q(5)},
        {"scenario": "S-2", "component": "db", "recovery_h": q(2),
         "data_loss_min": q(5)}]
    case = read_case(data)
    found = [(i.key, i.kwargs()["where"]) for i in case.issues
             if i.key.startswith("effect_no_current")]
    assert found == [
        ("effect_no_current_recovery", "M-1.effects[1].recovery_h"),
        ("effect_no_current_data", "M-1.effects[2].data_loss_min")]


def test_effect_journeys_must_exist_and_need_overhead() -> None:
    data = minimal()
    data["measures"][0]["effects"] += [
        {"scenario": "S-1", "overhead_h": q(0.1), "journeys": ["J-404"]},
        {"scenario": "S-1", "component": "db", "recovery_h": q(0.5),
         "journeys": ["J-1"]}]
    case = read_case(data)
    assert "unknown_ref" in issue_keys(case, "error")
    assert issue_keys(case, "warning") == ["effect_journeys_unused"]


def test_cumulative_loss_must_not_go_down() -> None:
    data = minimal()
    points = data["journeys"][0]["impact"]["points"]
    points[1] = {"t_h": 10, "value": 90, "evidence": ["E-1"]}
    case = read_case(data)
    found = [i.kwargs() for i in case.issues
             if i.key == "points_decreasing"]
    assert found == [{"where": "J-1.impact.points[1]", "curve": "low",
                      "previous": "100", "value": "90"}]
    # base は増えていても、high が減っていればエラー
    points[0] = {"t_h": 1, "low": 50, "base": 100, "high": 300,
                 "evidence": ["E-1"]}
    points[1] = {"t_h": 10, "low": 60, "base": 200, "high": 250,
                 "evidence": ["E-1"]}
    assert "points_decreasing" in issue_keys(read_case(data), "error")
    # 同じ額が続くのはよい
    points[1] = {"t_h": 10, "low": 50, "base": 100, "high": 300,
                 "evidence": ["E-1"]}
    assert issue_keys(read_case(data), "error") == []


def test_duplicate_ids_and_unknown_references() -> None:
    data = minimal()
    data["components"].append({"id": "app"})
    data["journeys"][0]["components"].append("cache")
    data["measures"][0]["requires"] = ["M-404"]
    keys = issue_keys(read_case(data), "error")
    assert "duplicate_id" in keys
    assert keys.count("unknown_ref") == 2


def test_booleans_numbers_and_nulls_from_yaml_strings() -> None:
    data = minimal()
    data["journeys"][0]["critical"] = "yes"
    data["scenarios"][0]["frequency_per_year"] = "null"
    data["scenarios"][0]["overhead_h"] = {"value": "0.5",
                                          "evidence": ["E-1"]}
    case = read_case(data)
    assert case.errors == []
    assert case.journeys[0].critical is True
    assert case.scenarios[0].frequency is None
    assert case.scenarios[0].overhead.base == 0.5
    data["journeys"][0]["critical"] = "maybe"
    data["scenarios"][0]["overhead_h"] = {"value": "abc",
                                          "evidence": ["E-1"]}
    keys = issue_keys(read_case(data), "error")
    assert "bad_bool" in keys
    assert "bad_number" in keys


def test_missing_defaults_are_warned() -> None:
    data = minimal()
    del data["case"]["horizon_years"]
    case = read_case(data)
    assert "default_used" in issue_keys(case, "warning")
    assert case.settings.horizon_years == 5


def test_load_yaml_json_and_hints(tmp_path: Path) -> None:
    good = tmp_path / "case.yaml"
    good.write_text("schema_version: 1\ncase: {title: x}\n",
                    encoding="utf-8")
    loaded = load(good)
    assert loaded.error is None
    assert loaded.data["case"]["title"] == "x"
    assert len(loaded.sha256) == 64

    as_json = tmp_path / "case.json"
    as_json.write_text('{"schema_version": 1}', encoding="utf-8")
    assert load(as_json).data == {"schema_version": 1}

    colon = tmp_path / "colon.yaml"
    colon.write_text("case:\n  title: 例: x\n", encoding="utf-8")
    assert load(colon).hint == "hint_colon"

    tab = tmp_path / "tab.yaml"
    tab.write_text("case:\n\ttitle: x\n", encoding="utf-8")
    assert load(tab).hint == "hint_tab"

    twice = tmp_path / "twice.yaml"
    twice.write_text("a: 1\na: 2\n", encoding="utf-8")
    assert load(twice).hint == "hint_duplicate"

    latin = tmp_path / "latin.yaml"
    latin.write_bytes("title: caf\xe9\n".encode("latin-1"))
    assert load(latin).error == "the file is not UTF-8"


def test_deeply_nested_json_is_a_load_error(tmp_path: Path) -> None:
    deep = tmp_path / "deep.json"
    deep.write_text("[" * 200_000, encoding="utf-8")
    assert load(deep).error


def test_bom_and_utf16_files_are_read(tmp_path: Path) -> None:
    content = "schema_version: 1\ncase: {title: 日本語}\n"
    with_bom = tmp_path / "bom.yaml"
    with_bom.write_bytes(content.encode("utf-8-sig"))
    assert load(with_bom).data["schema_version"] == "1"
    utf16 = tmp_path / "utf16.yaml"
    utf16.write_bytes(content.encode("utf-16"))
    assert load(utf16).data["case"]["title"] == "日本語"


def test_yaml_tags_and_anchors_are_rejected(tmp_path: Path) -> None:
    risky = tmp_path / "risky.yaml"
    risky.write_text("a: !!python/object:os.system 'echo hi'\n",
                     encoding="utf-8")
    assert load(risky).error
    anchors = tmp_path / "anchors.yaml"
    anchors.write_text("a: &x 1\nb: *x\n", encoding="utf-8")
    assert load(anchors).error
