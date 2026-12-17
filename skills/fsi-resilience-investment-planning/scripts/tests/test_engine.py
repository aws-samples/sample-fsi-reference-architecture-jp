"""計算式（C-01〜C-04）と、組み合わせの探索のテスト。"""

import pytest
from casekit import minimal, q
from itertools import combinations

from resinv.engine import (MAX_COMBINATIONS, Engine, capital_recovery,
                           interpolate)
from resinv.model import read_case


def _engine(data: dict) -> Engine:
    case = read_case(data)
    assert case.errors == []
    return Engine(case)


def test_interpolate_inside_and_beyond_the_curve() -> None:
    points = [(0.0, 0.0), (1.0, 100.0), (3.0, 500.0)]
    assert interpolate(points, 0.5) == (50.0, False)
    assert interpolate(points, 2.0) == (300.0, False)
    assert interpolate(points, 4.0) == (700.0, True)


def test_capital_recovery_factor() -> None:
    assert capital_recovery(0.0, 5) == pytest.approx(0.2)
    assert capital_recovery(0.05, 10) == pytest.approx(
        0.05 / (1 - 1.05 ** -10))


def test_outage_is_overhead_plus_the_slowest_component() -> None:
    engine = _engine(minimal())
    journey, scenario = engine.case.journeys[0], engine.case.scenarios[0]
    outage = engine.outage(journey, scenario, (), "standard")
    assert outage.hours == pytest.approx(4.5)
    assert outage.bottlenecks == ("app",)
    after = engine.outage(journey, scenario, {"M-1"}, "standard")
    assert after.hours == pytest.approx(1.5)
    assert after.bottlenecks == ("db",)


def test_tied_components_are_both_bottlenecks() -> None:
    data = minimal()
    data["scenarios"][0]["recovery_h"]["db"] = q(4)
    engine = _engine(data)
    outage = engine.outage(engine.case.journeys[0],
                           engine.case.scenarios[0], (), "standard")
    assert outage.bottlenecks == ("app", "db")


def test_unaffected_journey_has_no_outage() -> None:
    data = minimal()
    data["scenarios"][0]["recovery_h"] = {"app": q(0), "db": q(0)}
    engine = _engine(data)
    outage = engine.outage(engine.case.journeys[0],
                           engine.case.scenarios[0], (), "standard")
    assert outage.hours == 0.0


def test_measure_can_shorten_detection_time() -> None:
    data = minimal()
    data["measures"][0]["effects"].append(
        {"scenario": "S-1", "overhead_h": q(0.1)})
    engine = _engine(data)
    after = engine.outage(engine.case.journeys[0],
                          engine.case.scenarios[0], {"M-1"}, "standard")
    assert after.hours == pytest.approx(1.1)


def _two_journeys() -> dict:
    """J-1（app と db）と J-2（db だけ）。どちらも S-1 で止まる。"""
    data = minimal()
    data["journeys"].append({"id": "J-2", "name": "inquiry",
                             "components": ["db"]})
    return data


def test_detection_time_can_be_limited_to_journeys() -> None:
    data = _two_journeys()
    data["measures"][0]["effects"] = [
        {"scenario": "S-1", "overhead_h": q(0.1), "journeys": ["J-2"]}]
    engine = _engine(data)
    first, second = engine.case.journeys
    scenario = engine.case.scenarios[0]
    # J-2 だけが 0.5 → 0.1 時間になり、J-1 は今のまま
    assert engine.outage(first, scenario, {"M-1"}, "standard").hours == (
        pytest.approx(4.5))
    assert engine.outage(second, scenario, {"M-1"}, "standard").hours == (
        pytest.approx(1.1))


def test_detection_time_without_journeys_applies_to_all() -> None:
    data = _two_journeys()
    data["measures"][0]["effects"] = [
        {"scenario": "S-1", "overhead_h": q(0.1)}]
    engine = _engine(data)
    scenario = engine.case.scenarios[0]
    hours = [engine.outage(j, scenario, {"M-1"}, "standard").hours
             for j in engine.case.journeys]
    assert hours == [pytest.approx(4.1), pytest.approx(1.1)]


def test_measures_never_make_recovery_longer() -> None:
    data = minimal()
    data["measures"][0]["effects"][0]["recovery_h"] = q(9)
    engine = _engine(data)
    after = engine.outage(engine.case.journeys[0],
                          engine.case.scenarios[0], {"M-1"}, "standard")
    assert after.hours == pytest.approx(4.5)


def test_loss_from_curve_hourly_and_one_time() -> None:
    data = minimal()
    data["journeys"][0]["impact"]["one_time"] = [
        {"after_h": 2, "amount": q(50), "label": "penalty"}]
    engine = _engine(data)
    journey = engine.case.journeys[0]
    # 2 時間までは一時金なし。2 時間を超えると 50 を足す
    assert engine.loss(journey, 1.0, "standard") == pytest.approx(100.0)
    assert engine.loss(journey, 2.0, "standard") == pytest.approx(200.0)
    assert engine.loss(journey, 4.5, "standard") == pytest.approx(500.0)
    assert engine.notes == []

    data["journeys"][0]["impact"] = {"hourly": q(30)}
    engine = _engine(data)
    assert engine.loss(engine.case.journeys[0], 2.0,
                       "standard") == pytest.approx(60.0)
    assert [n.key for n in engine.notes] == ["hourly_only"]


def test_loss_beyond_the_curve_is_extended_with_a_warning() -> None:
    engine = _engine(minimal())
    value = engine.loss(engine.case.journeys[0], 12.0, "standard")
    assert value == pytest.approx(1200.0)
    assert [n.key for n in engine.notes] == ["extrapolated"]
    engine.loss(engine.case.journeys[0], 15.0, "standard")
    assert len(engine.notes) == 1


def test_annual_cost_spreads_the_one_time_cost() -> None:
    data = minimal()
    data["measures"][0]["cost"] = {"one_time": q(500),
                                   "annual_infra": q(100, high=150),
                                   "annual_ops": q(20)}
    engine = _engine(data)
    measure = engine.case.measures[0]
    assert engine.annual_cost(measure, "standard") == pytest.approx(220.0)
    assert engine.annual_cost(measure, "conservative") == pytest.approx(
        270.0)
    data["case"]["discount_rate"] = 0.05
    engine = _engine(data)
    expected = 500 * capital_recovery(0.05, 5) + 120
    assert engine.annual_cost(engine.case.measures[0],
                              "standard") == pytest.approx(expected)


def test_views_pick_low_base_high() -> None:
    data = minimal()
    data["scenarios"][0]["frequency_per_year"] = q(0.1, low=0.05, high=0.3)
    engine = _engine(data)
    loss = engine.incident_loss(engine.case.scenarios[0], (), "standard")
    assert engine.eal((), "conservative") == pytest.approx(0.05 * loss)
    assert engine.eal((), "optimistic") == pytest.approx(0.3 * loss)


def test_data_loss_is_the_largest_component_value() -> None:
    data = minimal()
    data["scenarios"][0]["data_loss_min"] = {"app": q(0), "db": q(5)}
    data["measures"][0]["effects"].append(
        {"scenario": "S-1", "component": "db", "data_loss_min": q(1)})
    engine = _engine(data)
    journey, scenario = engine.case.journeys[0], engine.case.scenarios[0]
    assert engine.data_loss(journey, scenario, (), "standard") == 5
    assert engine.data_loss(journey, scenario, {"M-1"}, "standard") == 1


def _alternatives(groups: int, size: int) -> list[dict]:
    """size 個から 1 つを選ぶまとまりを groups 個作る（まとまりの中は排他）。

    名前は M-<まとまり>-<番号>。
    """
    measures = []
    for g in range(groups):
        ids = [f"M-{g}-{n}" for n in range(size)]
        for n, mid in enumerate(ids):
            measures.append({
                "id": mid, "name": mid,
                "excludes": [other for other in ids[n + 1:]],
                "effects": [{"scenario": "S-1", "component": "app",
                             "recovery_h": q(3 / (1 + g + n))}],
                "cost": {"one_time": q(0), "annual_infra": q(1 + n),
                         "annual_ops": q(0)}})
    return measures


def test_exclusive_measures_are_counted_as_one_choice() -> None:
    # 3 つから 1 つ（何もしないを含めて 4 通り）が 8 組で 4^8 = 65,536 通り
    data = minimal()
    data["measures"] = _alternatives(8, 3)
    engine = _engine(data)
    assert len(engine.measures) == 24
    assert engine.combinations() == 4 ** 8 == MAX_COMBINATIONS
    assert engine.exhaustive()
    data["measures"] += _alternatives(9, 3)[-3:]
    assert not _engine(data).exhaustive()


def test_independent_measures_keep_the_old_limit() -> None:
    data = minimal()
    data["measures"] = _alternatives(16, 1)
    assert _engine(data).exhaustive()
    data["measures"] = _alternatives(17, 1)
    assert not _engine(data).exhaustive()


def test_grouped_search_finds_the_same_sets_as_brute_force() -> None:
    data = minimal()
    data["measures"] = _alternatives(3, 2) + _alternatives(4, 1)[-1:]
    # まとまりをまたぐ excludes と、requires も混ぜる
    data["measures"][0]["excludes"].append("M-1-1")
    data["measures"][2]["requires"] = ["M-3-0"]
    engine = _engine(data)
    ids = sorted(engine.measures)
    for base in (frozenset(), frozenset({"M-0-1"}), frozenset({"M-1-0"})):
        expected = {frozenset(extra) | base
                    for size in range(len(ids) + 1)
                    for extra in combinations(ids, size)
                    if engine.feasible(frozenset(extra) | base)}
        found = engine.all_sets(base)
        assert len(found) == len(set(found))
        assert set(found) == expected
