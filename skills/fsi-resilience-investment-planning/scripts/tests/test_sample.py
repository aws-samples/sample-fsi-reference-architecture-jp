"""架空の決済サービスの例で、設計の計算例と同じ数字になることを確かめる。"""

import pytest
from casekit import measure_row, run, sample_data
from resinv.engine import Engine


@pytest.fixture(scope="module")
def sample():
    return run(sample_data())


def test_sample_has_no_errors_and_reaches_l4(sample) -> None:
    case, result = sample
    assert case.errors == []
    assert result.tier == 4
    assert all(result.tiers.values())


def test_expected_annual_loss_in_three_views(sample) -> None:
    _, result = sample
    assert result.eal_before == pytest.approx(
        {"conservative": 4468.75, "standard": 5562.5, "optimistic": 9937.5})
    assert result.eal_after == pytest.approx(
        {"conservative": 577.5, "standard": 630.0, "optimistic": 840.0})


def test_net_benefit_matches_the_design_example(sample) -> None:
    _, result = sample
    nets = {mode: result.eal_before[mode] - result.eal_after[mode]
            - result.recommended_cost[mode]
            for mode in ("conservative", "standard", "optimistic")}
    assert nets == pytest.approx(
        {"conservative": 2971.25, "standard": 4012.5, "optimistic": 8177.5})


def test_mandatory_and_recommended_sets(sample) -> None:
    _, result = sample
    assert result.mandatory == {"M-01"}
    assert result.mandatory_cost == pytest.approx(300.0)
    assert result.recommended == {"M-01", "M-02"}
    assert result.recommended_cost["standard"] == pytest.approx(920.0)
    assert result.residual == []


def test_combination_is_not_the_sum_of_single_measures(sample) -> None:
    case, _ = sample
    engine = Engine(case)
    base = engine.eal((), "standard")
    alone_1 = base - engine.eal({"M-01"}, "standard")
    alone_2 = base - engine.eal({"M-02"}, "standard")
    both = base - engine.eal({"M-01", "M-02"}, "standard")
    assert (alone_1, alone_2) == pytest.approx((1512.5, 2850.0))
    assert both == pytest.approx(4932.5)
    assert alone_1 + alone_2 != pytest.approx(both)


def test_decisions_and_reasons(sample) -> None:
    _, result = sample
    first, second = measure_row(result, "M-01"), measure_row(result, "M-02")
    assert (first.decision, first.reason_key) == ("mandatory",
                                                  "reason_tolerance")
    assert (second.decision, second.reason_key) == (
        "do", "reason_pays_conservative")


def test_breakeven_and_frequency_multiplier(sample) -> None:
    _, result = sample
    first, second = measure_row(result, "M-01"), measure_row(result, "M-02")
    assert first.reductions == pytest.approx({"S-01": 20825.0})
    assert first.breakeven["S-01"] == pytest.approx(300 / 20825)
    assert second.reductions == pytest.approx({"S-01": 5700.0,
                                               "S-02": 5700.0})
    assert second.multiplier == pytest.approx(620 / 3420)
    assert second.net == pytest.approx(
        {"conservative": 2515.0, "standard": 2800.0, "optimistic": 3940.0})


def test_tolerance_rows(sample) -> None:
    _, result = sample
    rows = {(r.journey, r.scenario, r.kind): r for r in result.tolerance}
    az = rows[("J-01", "S-01", "downtime")]
    assert (az.limit, az.before, az.after) == pytest.approx((2.0, 4.25,
                                                             0.35))
    assert az.bottlenecks == ("app",)
    assert set(az.evidence) == {"E-01", "E-03", "E-04", "E-05"}
    data = rows[("J-01", "S-01", "data")]
    assert (data.limit, data.before, data.after) == pytest.approx(
        (15.0, 5.0, 0.0))


def test_target_rto_and_rpo(sample) -> None:
    _, result = sample
    rows = {(r.component, r.scenario, r.kind): r for r in result.targets}
    app = rows[("app", "S-01", "rto")]
    assert (app.target, app.current) == pytest.approx((1.75, 4.0))
    assert app.basis == ("J-01",)
    db = rows[("db", "S-01", "rpo")]
    assert (db.target, db.current) == pytest.approx((15.0, 5.0))
    assert ("app", "S-01", "rpo") not in rows


def test_weakness_potential_and_fix_together(sample) -> None:
    _, result = sample
    rows = {(r.weakness, r.scenario): r for r in result.weaknesses}
    app = rows[("W-01", "S-01")]
    assert (app.potential_hours, app.potential_loss) == pytest.approx(
        (2.5, 15125.0))
    db_az = rows[("W-02", "S-01")]
    assert db_az.potential_hours == pytest.approx(0.0)
    assert db_az.together == ("W-01",)
    db_alone = rows[("W-02", "S-02")]
    assert (db_alone.potential_hours, db_alone.potential_loss) == \
        pytest.approx((1.75, 6750.0))


def test_estimated_evidence_becomes_questions(sample) -> None:
    _, result = sample
    asked = {dict(item.params)["id"] for item in result.questions
             if item.key == "estimated_used"}
    assert asked == {"E-03", "E-08"}
    assert result.missing == []
    assert result.warnings == []


def test_each_selected_measure_alone_gives_order_hints(sample) -> None:
    _, result = sample
    assert result.breaches_now == 1
    first, second = measure_row(result, "M-01"), measure_row(result, "M-02")
    assert first.alone_reductions == pytest.approx({"S-01": 15125.0})
    assert (first.alone_breaches, first.alone_net) == (0, pytest.approx(
        1212.5))
    assert second.alone_reductions == pytest.approx({"S-02": 5700.0})
    assert (second.alone_breaches, second.alone_net) == (1, pytest.approx(
        2230.0))
