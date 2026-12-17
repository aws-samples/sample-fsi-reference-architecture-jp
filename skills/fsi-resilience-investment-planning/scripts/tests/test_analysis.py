"""段階の判定と、対策の判断（必須・実施・頻度で判断など）のテスト。"""

import pytest
from casekit import measure_row, minimal, q, run


def _measure(mid: str, recovery: float, infra: float, **extra) -> dict:
    item = {"id": mid, "name": mid,
            "effects": [{"scenario": "S-1", "component": "app",
                         "recovery_h": q(recovery)}],
            "cost": {"one_time": q(0), "annual_infra": q(infra),
                     "annual_ops": q(0)}}
    item.update(extra)
    return item


def _warning_keys(result) -> list[str]:
    return [item.key for item in result.warnings]


def test_tiers_grow_with_the_inputs() -> None:
    data = minimal()
    del data["scenarios"][0]["recovery_h"]
    data["weaknesses"] = [{"id": "W-1", "component": "app",
                           "scenario": "S-1", "evidence": ["E-1"]}]
    _, result = run(data)
    assert result.tier == 0

    data = minimal()
    del data["journeys"][0]["impact"]
    _, result = run(data)
    assert result.tier == 1
    assert result.targets

    data = minimal()
    del data["measures"][0]["cost"]
    _, result = run(data)
    assert result.tier == 2
    row = measure_row(result, "M-1")
    assert (row.decision, row.reason_key) == ("mandatory",
                                              "reason_tolerance")

    data = minimal()
    del data["scenarios"][0]["frequency_per_year"]
    data["journeys"][0]["max_downtime_h"] = q(5)
    _, result = run(data)
    assert result.tier == 3
    row = measure_row(result, "M-1")
    assert row.decision == "frequency"
    assert row.breakeven["S-1"] == pytest.approx(10 / (450 - 150))

    _, result = run(minimal())
    assert result.tier == 4


def test_nothing_to_calculate_gives_tier_minus_one() -> None:
    data = minimal()
    del data["scenarios"][0]["recovery_h"]
    _, result = run(data)
    assert result.tier == -1
    assert "missing_recovery_any" in [i.key for i in result.missing]


def test_paying_measure_is_done_and_losing_one_is_skipped() -> None:
    data = minimal()
    data["journeys"][0]["max_downtime_h"] = q(10)
    data["measures"] = [_measure("M-1", 0.1, 10),
                        _measure("M-2", 0.1, 10000)]
    _, result = run(data)
    assert result.mandatory == frozenset()
    assert result.recommended == {"M-1"}
    assert measure_row(result, "M-1").decision == "do"
    skipped = measure_row(result, "M-2")
    assert (skipped.decision, skipped.reason_key) == (
        "skip", "reason_no_reduction")


def test_standard_only_measure_is_conditional() -> None:
    data = minimal()
    data["journeys"][0]["max_downtime_h"] = q(10)
    data["scenarios"][0]["frequency_per_year"] = q(0.1, low=0.01)
    data["measures"] = [_measure("M-1", 0.1, 20)]
    _, result = run(data)
    row = measure_row(result, "M-1")
    assert (row.decision, row.reason_key) == ("conditional",
                                              "reason_pays_standard_only")
    assert row.net["standard"] > 0 > row.net["conservative"]


def test_budget_leaves_out_a_paying_measure() -> None:
    data = minimal()
    data["journeys"][0]["max_downtime_h"] = q(10)
    data["scenarios"][0]["frequency_per_year"] = q(1)
    data["measures"] = [
        _measure("M-1", 0.1, 5),
        {"id": "M-2", "effects": [{"scenario": "S-1", "overhead_h": q(0.1)}],
         "cost": {"one_time": q(0), "annual_infra": q(5),
                  "annual_ops": q(0)}}]
    _, result = run(data)
    assert result.recommended == {"M-1", "M-2"}
    data["case"]["budget_per_year"] = q(6)
    _, result = run(data)
    assert result.recommended == {"M-1"}
    assert result.budget_excluded == ["M-2"]
    left_out = measure_row(result, "M-2")
    assert (left_out.decision, left_out.reason_key) == (
        "skip", "reason_over_budget")


def test_mandatory_over_budget_is_warned() -> None:
    data = minimal()
    data["case"]["budget_per_year"] = q(1)
    _, result = run(data)
    assert "mandatory_over_budget" in _warning_keys(result)


def test_budget_with_conservative_costs_is_warned() -> None:
    # 標準の年額 10 は予算 15 に収まるが、保守の年額 20 は超える
    data = minimal()
    data["measures"][0]["cost"]["annual_infra"] = q(10, high=20)
    data["case"]["budget_per_year"] = q(15)
    _, result = run(data)
    assert result.recommended == {"M-1"}
    assert result.budget_conservative == (10, 20)
    assert "budget_conservative" in _warning_keys(result)
    assert "mandatory_over_budget" not in _warning_keys(result)


def test_budget_within_conservative_costs_is_not_warned() -> None:
    data = minimal()
    data["measures"][0]["cost"]["annual_infra"] = q(10, high=15)
    data["case"]["budget_per_year"] = q(15)
    _, result = run(data)
    assert result.budget_conservative is None
    assert "budget_conservative" not in _warning_keys(result)
    # 標準の年額で予算を超えるときは、必須の対策の警告だけを出す
    data["case"]["budget_per_year"] = q(5)
    _, result = run(data)
    assert result.budget_conservative is None
    assert "mandatory_over_budget" in _warning_keys(result)


def _fragile_case() -> dict:
    """標準では M-1 だけで許容限界 1.5 時間ちょうど、最悪ケースでは超える。

    db の今の復旧は長めだと 6 時間。M-2 で db を 0.8 時間以内にすると、
    最悪ケースでも 0.5 + 0.8 = 1.3 時間に収まる。
    """
    data = minimal()
    data["journeys"][0]["max_downtime_h"] = q(1.5)
    data["scenarios"][0]["recovery_h"]["db"] = q(1, high=6)
    data["measures"].append({
        "id": "M-2", "name": "multi-az db",
        "effects": [{"scenario": "S-1", "component": "db",
                     "recovery_h": q(0.5, high=0.8)}],
        "cost": {"one_time": q(0), "annual_infra": q(30),
                 "annual_ops": q(0)}})
    return data


def test_worst_case_set_is_offered_when_the_choice_is_fragile() -> None:
    _, result = run(_fragile_case())
    assert result.mandatory == {"M-1"}
    assert result.recommended == {"M-1"}
    assert result.fragile == [("J-1", "S-1")]
    assert result.worst_set == {"M-1", "M-2"}
    assert result.worst_set_cost == pytest.approx(40)
    assert result.worst_unreachable is False


def test_worst_case_set_that_cannot_be_found_is_said() -> None:
    data = _fragile_case()
    data["measures"].pop()
    _, result = run(data)
    assert result.fragile == [("J-1", "S-1")]
    assert result.worst_set is None
    assert result.worst_unreachable is True


def test_worst_case_set_is_not_searched_without_fragile() -> None:
    _, result = run(minimal())
    assert result.fragile == []
    assert result.worst_set is None
    assert result.worst_unreachable is False


def test_unscoped_detection_time_for_several_journeys_is_asked() -> None:
    data = minimal()
    data["journeys"].append({"id": "J-2", "name": "inquiry",
                             "components": ["db"]})
    data["measures"][0]["effects"].append(
        {"scenario": "S-1", "overhead_h": q(0.1)})
    _, result = run(data)
    asked = [i.kwargs() for i in result.questions
             if i.key == "overhead_scope"]
    assert asked == [{"measure": "M-1", "scenario": "S-1",
                      "journeys": "J-1, J-2"}]
    data["measures"][0]["effects"][-1]["journeys"] = ["J-1"]
    _, result = run(data)
    assert "overhead_scope" not in [i.key for i in result.questions]


def test_excluded_measures_are_never_combined() -> None:
    data = minimal()
    data["journeys"][0]["max_downtime_h"] = q(10)
    data["measures"] = [_measure("M-1", 0.1, 5, excludes=["M-2"]),
                        _measure("M-2", 0.2, 1)]
    _, result = run(data)
    assert result.recommended == {"M-2"}
    row = measure_row(result, "M-1")
    assert (row.decision, row.reason_key) == ("skip", "reason_excluded_by")


def test_required_measure_comes_with_its_dependent() -> None:
    data = minimal()
    data["journeys"][0]["max_downtime_h"] = q(10)
    data["measures"] = [
        {"id": "M-1", "name": "monitoring",
         "effects": [{"scenario": "S-1", "overhead_h": q(0.4)}],
         "cost": {"one_time": q(0), "annual_infra": q(1),
                  "annual_ops": q(0)}},
        _measure("M-2", 0.1, 5, requires=["M-1"])]
    _, result = run(data)
    assert result.recommended == {"M-1", "M-2"}
    row = measure_row(result, "M-1")
    assert (row.decision, row.reason_key) == ("conditional",
                                              "reason_required_by")


def test_regulatory_measure_is_always_mandatory() -> None:
    data = minimal()
    data["journeys"][0]["max_downtime_h"] = q(10)
    data["measures"] = [_measure("M-1", 3.9, 100000, mandatory=True,
                                 mandatory_reason="policy X")]
    _, result = run(data)
    assert result.mandatory == {"M-1"}
    row = measure_row(result, "M-1")
    assert (row.decision, row.reason_key) == ("mandatory",
                                              "reason_regulatory")
    assert row.reason_params == {"reason": "policy X"}


def test_residual_breach_when_no_measure_is_enough() -> None:
    data = minimal()
    data["measures"][0]["effects"][0]["recovery_h"] = q(3)
    _, result = run(data)
    assert [(b.journey, b.scenario, b.kind) for b in result.residual] == [
        ("J-1", "S-1", "downtime")]


def test_fragile_tolerance_with_long_design_values() -> None:
    data = minimal()
    data["measures"][0]["effects"][0]["recovery_h"] = q(0.1, high=3)
    _, result = run(data)
    assert result.residual == []
    assert "fragile_downtime" in _warning_keys(result)


def test_greedy_search_for_many_measures() -> None:
    data = minimal()
    data["measures"] = [_measure(f"M-{n:02d}", 4 - n * 0.2, n)
                        for n in range(1, 18)]
    _, result = run(data)
    assert result.exhaustive is False
    assert "greedy" in _warning_keys(result)
    assert result.residual == []


def test_partial_frequency_and_shared_components_are_flagged() -> None:
    data = minimal()
    data["scenarios"].append({
        "id": "S-2", "type": "other", "severe_but_plausible": False,
        "overhead_h": q(0.1), "recovery_h": {"db": q(2)}})
    data["journeys"].append({
        "id": "J-2", "components": ["db"],
        "impact": {"hourly": q(10)}})
    _, result = run(data)
    assert "eal_partial" in _warning_keys(result)
    assert "double_count" in [i.key for i in result.questions]


def test_partial_recovery_in_an_az_scenario_is_asked() -> None:
    data = minimal()
    del data["scenarios"][0]["recovery_h"]["db"]
    _, result = run(data)
    assert "partial_recovery" in [i.key for i in result.missing]


def test_measures_without_cost_or_effects_cannot_be_decided() -> None:
    data = minimal()
    data["journeys"][0]["max_downtime_h"] = q(10)
    data["measures"] = [
        {"id": "M-1", "effects": [{"scenario": "S-1", "component": "app",
                                   "recovery_h": q(0.1)}]},
        {"id": "M-2", "cost": {"annual_infra": q(1)}},
        _measure("M-3", 0.1, 1)]
    case, result = run(data)
    assert "cost_part_missing" in [i.key for i in case.issues]
    assert measure_row(result, "M-1").reason_key == "reason_no_cost"
    assert measure_row(result, "M-2").reason_key == "reason_no_effects"


def test_shortening_a_journey_without_loss_data_is_unknown() -> None:
    data = minimal()
    data["journeys"][0]["max_downtime_h"] = q(10)
    data["components"].append({"id": "batch"})
    data["journeys"].append({"id": "J-2", "components": ["batch"]})
    data["scenarios"][0]["recovery_h"]["batch"] = q(5)
    data["measures"] = [
        _measure("M-1", 0.1, 1),
        {"id": "M-2", "effects": [{"scenario": "S-1", "component": "batch",
                                   "recovery_h": q(1)}],
         "cost": {"one_time": q(0), "annual_infra": q(1),
                  "annual_ops": q(0)}}]
    _, result = run(data)
    row = measure_row(result, "M-2")
    assert (row.decision, row.reason_key) == ("unknown",
                                              "reason_no_impact_data")


def test_two_measures_needed_together_and_order_hints() -> None:
    data = minimal()
    data["journeys"][0]["max_downtime_h"] = q(1)
    data["journeys"][0]["impact"]["points"] = [
        {"t_h": t, "value": v, "evidence": ["E-1"]}
        for t, v in ((0.5, 500), (1, 1500), (3, 6000), (8, 20000))]
    scenario = data["scenarios"][0]
    del scenario["frequency_per_year"]
    scenario["overhead_h"] = q(1 / 3)
    scenario["recovery_h"] = {"app": q(2), "db": q(1.5)}
    data["measures"] = [
        _measure("M-1", 5 / 60, 120, cost={"one_time": q(200),
                                           "annual_infra": q(120),
                                           "annual_ops": q(0)}),
        {"id": "M-2", "effects": [{"scenario": "S-1", "component": "db",
                                   "recovery_h": q(2 / 60)}],
         "cost": {"one_time": q(50), "annual_infra": q(360),
                  "annual_ops": q(0)}}]
    _, result = run(data)
    assert result.tier == 3
    assert result.mandatory == {"M-1", "M-2"}
    assert result.mandatory_cost == pytest.approx(530.0)
    first, second = measure_row(result, "M-1"), measure_row(result, "M-2")
    # 上乗せの差（対策ごとの判断）と、1 つだけ行ったとき（順番の目安）
    # は違う
    assert first.reductions["S-1"] == pytest.approx(4500 - 1250 / 3)
    assert first.alone_reductions == pytest.approx({"S-1": 1125.0})
    assert second.alone_reductions == {}
    assert (first.alone_breaches, second.alone_breaches) == (1, 1)
    assert first.alone_net is None
