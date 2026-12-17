"""計算の結果を、レポートに載せる形にまとめる。

段階（L0〜L4）ごとに出せるものを判断し、足りない入力を一覧にする。
判断は 2 本立て: 耐性度を守るための「必須」と、元が取れるかの判断。
"""

import logging
from dataclasses import dataclass, field

from .confidence import (BasisRow, CheckItem, Step, basis_rows, check_items,
                         next_steps, provisional)
from .engine import EPSILON, MAX_COMBINATIONS, Breach, Engine
from .model import (MODES, Case, Issue, Journey, Measure, Scenario, Weakness,
                    make_issue)

LOGGER = logging.getLogger(__name__)

# 部品の復旧時間を書いていないとき、影響を受けるはずのシナリオの型
_WIDE_TYPES = ("az", "region")


@dataclass
class ToleranceRow:
    journey: str
    scenario: str
    kind: str
    limit: float
    before: float | None
    after: float | None
    bottlenecks: tuple[str, ...]
    evidence: tuple[str, ...]
    # 限界（MAD）を金額の許容限界から求めたか（C-11）
    mad_from_loss: bool = False
    # 見積りの幅の長いほう（high）で計算した値。標準の値との差を図に示す
    before_worst: float | None = None
    after_worst: float | None = None


@dataclass
class TargetRow:
    """部品ごとの目標の上限。kind は rto（時間）か rpo（分）。"""

    component: str
    scenario: str
    kind: str
    target: float
    basis: tuple[str, ...]
    current: float | None
    evidence: tuple[str, ...]


@dataclass
class WeaknessRow:
    weakness: str
    journey: str
    scenario: str
    current: float | None
    potential_hours: float | None
    potential_loss: float | None
    together: tuple[str, ...]
    measures: tuple[str, ...]


@dataclass(frozen=True)
class ToleranceChange:
    """対策を足すと変わる、重要な業務 × 厳しいシナリオの値。

    レポートの「何が良くなるか」に使う。

    before は、推奨する組み合わせのほかの対策だけのときの値、after はこの
    対策を足したときの値。kind は downtime（時間）か data（分）。
    """

    journey: str
    scenario: str
    kind: str
    before: float
    after: float
    limit: float


@dataclass
class MeasureRow:
    measure: str
    decision: str
    cost: dict[str, float | None]
    reductions: dict[str, float]
    breakeven: dict[str, float]
    multiplier: float | None
    net: dict[str, float | None]
    reason_key: str = ""
    reason_params: dict = field(default_factory=dict)
    # 対策を 1 つだけ（前提の対策を含めて）行ったとき。順番の目安に使う
    alone_reductions: dict[str, float] = field(default_factory=dict)
    alone_breaches: int | None = None
    alone_net: float | None = None
    # ほかの選んだ対策に足したとき、許容限界の確認の値がどう変わるか
    changes: tuple[ToleranceChange, ...] = ()


@dataclass
class Analysis:
    """レポートの材料。"""

    tiers: dict[int, bool]
    tier: int
    missing: list[Issue]
    tolerance: list[ToleranceRow]
    targets: list[TargetRow]
    weaknesses: list[WeaknessRow]
    measures: list[MeasureRow]
    mandatory: frozenset[str]
    mandatory_cost: float | None
    residual: list[Breach]
    recommended: frozenset[str]
    recommended_cost: dict[str, float | None]
    eal_before: dict[str, float | None]
    eal_after: dict[str, float | None]
    budget_excluded: list[str]
    warnings: list[Issue]
    questions: list[Issue]
    exhaustive: bool
    breaches_now: int | None = None
    # 判断の確かさ（根拠の種類別の件数）と、判断を確かめるための次の工程
    basis: list[BasisRow] = field(default_factory=list)
    provisional: bool = False
    steps: list[Step] = field(default_factory=list)
    # 必須のうち、規制・社内規程による対策（とその前提）。残りは許容限界のため
    regulatory: frozenset[str] = frozenset()
    # 推奨する組み合わせでも、見積りの幅の長いほうで許容限界を超える場面
    fragile: list[tuple[str, str]] = field(default_factory=list)
    # 確かめが必要な数字（根拠が推定か仮定のもの）
    checks: list[CheckItem] = field(default_factory=list)
    # 推奨する組み合わせが、標準では予算内で保守では予算を超えるときの
    # (標準の年額, 保守の年額)
    budget_conservative: tuple[float, float] | None = None
    # 推奨する組み合わせが最悪ケースで許容限界を超えるとき（fragile）の別案:
    # 最悪ケースでも収まる、コストがいちばん小さい組み合わせと、その年額。
    # どの組み合わせでも収まらないときは worst_unreachable
    worst_set: frozenset[str] | None = None
    worst_set_cost: float | None = None
    worst_unreachable: bool = False


@dataclass(frozen=True)
class _Choice:
    """対策の判断に使う、選んだ組み合わせ。"""

    tiers: dict[int, bool]
    tolerance_ids: frozenset[str]
    recommended: frozenset[str]
    budget_excluded: tuple[str, ...]
    # 規制・社内規程で必須の対策と、その前提の対策
    regulatory: frozenset[str] = frozenset()
    # どの組み合わせでも許容限界を超える場面が残るか
    residual: bool = False


# --- 足りない入力と段階 ---
def _journey_missing(engine: Engine, journey: Journey) -> list[Issue]:
    missing: list[Issue] = []
    if journey.critical and not journey.mad:
        missing.append(make_issue("question", "missing_mad",
                                  journey=journey.id))
    if not journey.components:
        missing.append(make_issue("question", "missing_journey_parts",
                                  journey=journey.id))
    if not journey.has_impact:
        missing.append(make_issue("question", "missing_impact",
                                  journey=journey.id))
    if not journey.components:
        return missing
    for scenario in engine.case.scenarios:
        if not scenario.severe:
            continue
        listed = [cid for cid in journey.components
                  if cid in scenario.recovery]
        if not listed:
            missing.append(make_issue("question", "missing_recovery",
                                      journey=journey.id,
                                      scenario=scenario.id))
        elif scenario.type in _WIDE_TYPES and len(listed) < len(
                journey.components):
            rest = [cid for cid in journey.components if cid not in listed]
            missing.append(make_issue("question", "partial_recovery",
                                      journey=journey.id,
                                      scenario=scenario.id,
                                      components=", ".join(rest)))
    return missing


def _missing_inputs(case: Case, engine: Engine) -> list[Issue]:
    """次の段階に進むために足りない入力。"""
    missing: list[Issue] = []
    if not case.components:
        missing.append(make_issue("question", "missing_components"))
    if not case.journeys:
        missing.append(make_issue("question", "missing_journeys"))
    if not any(s.recovery for s in case.scenarios):
        missing.append(make_issue("question", "missing_recovery_any"))
    for journey in case.journeys:
        missing += _journey_missing(engine, journey)
    for scenario in case.scenarios:
        if scenario.recovery and scenario.overhead is None:
            missing.append(make_issue("question", "missing_overhead",
                                      scenario=scenario.id))
        if scenario.frequency is None:
            missing.append(make_issue("question", "missing_frequency",
                                      scenario=scenario.id))
    if not case.measures:
        missing.append(make_issue("question", "missing_measures"))
    for measure in case.measures:
        if measure.cost is None:
            missing.append(make_issue("question", "missing_cost",
                                      measure=measure.id))
        if not measure.effects:
            missing.append(make_issue("question", "missing_effects",
                                      measure=measure.id))
    return missing


def _tiers(case: Case, engine: Engine) -> dict[int, bool]:
    l0 = bool(case.weaknesses) or any(s.recovery for s in case.scenarios)
    l1 = l0 and engine.tolerance_checkable()
    l2 = l1 and any(
        journey.has_impact and engine.outage(journey, scenario, (),
                                             "standard")
        for journey in case.journeys for scenario in case.scenarios)
    l3 = l2 and any(m.cost is not None and m.effects for m in case.measures)
    l4 = l3 and any(
        s.frequency is not None
        and engine.incident_loss(s, (), "standard") is not None
        for s in case.scenarios)
    return {0: l0, 1: l1, 2: l2, 3: l3, 4: l4}


# --- 必須の組み合わせ（耐性度） ---
def _cost_key(engine: Engine, ids: frozenset[str]) -> tuple:
    unknown = 0
    total = 0.0
    for measure in engine.chosen(ids):
        cost = engine.annual_cost(measure, "standard")
        if cost is None:
            unknown += 1
        else:
            total += cost
    return (unknown, round(total, 9), len(ids), tuple(sorted(ids)))


def _greedy_mandatory(engine: Engine, base: frozenset[str], mode: str
                      ) -> frozenset[str]:
    def count(ids: frozenset[str]) -> int:
        return len(engine.breaches(ids, mode))

    current = base
    while count(current):
        options = [engine.closure(current | {mid})
                   for mid in sorted(engine.measures) if mid not in current]
        options = [ids for ids in options if engine.feasible(ids)]
        if not options:
            break
        best = min(options, key=lambda ids: (count(ids),
                                             _cost_key(engine, ids)))
        if count(best) >= count(current):
            break
        current = best
    return current


def _mandatory(engine: Engine, mode: str = "standard"
               ) -> tuple[frozenset[str], list[Breach]]:
    """耐性度を守るための、コストがいちばん小さい組み合わせ。

    mode が worst のときは、見積りの幅の長いほう（high）でも守れる組み合わせ
    （最悪ケースでも収まる別案）を探す。
    """
    base = engine.closure(m.id for m in engine.case.measures if m.mandatory)
    if not engine.tolerance_checkable():
        return base, []
    if engine.exhaustive():
        candidates = engine.all_sets(base) or [base]
        meeting = [ids for ids in candidates
                   if not engine.breaches(ids, mode)]
        if meeting:
            return min(meeting, key=lambda ids: _cost_key(engine, ids)), []
        best = min(candidates, key=lambda ids: (
            len(engine.breaches(ids, mode)), _cost_key(engine, ids)))
        return best, engine.breaches(best, mode)
    best = _greedy_mandatory(engine, base, mode)
    return best, engine.breaches(best, mode)


# --- 正味の効果がいちばん大きい組み合わせ ---
def _within_budget(engine: Engine, ids: frozenset[str]) -> bool:
    budget = engine.case.settings.budget
    if budget is None:
        return True
    cost = engine.set_cost(ids, "standard")
    return cost is not None and cost <= budget.base + EPSILON


def conservative_over_budget(engine: Engine, ids: frozenset[str]
                             ) -> tuple[float, float] | None:
    """標準の年額では予算内で、保守の年額（費用は high）では予算を超えるか。

    超えるときは (標準の年額, 保守の年額)。組み合わせは標準の年額で選ぶので、
    経営層に出す前に、費用が高めに出たときの予算の余裕を示す。
    """
    budget = engine.case.settings.budget
    if budget is None:
        return None
    standard = engine.set_cost(ids, "standard")
    conservative = engine.set_cost(ids, "conservative")
    if standard is None or conservative is None:
        return None
    if (standard <= budget.base + EPSILON
            and conservative > budget.base + EPSILON):
        return standard, conservative
    return None


def _net(engine: Engine, ids: frozenset[str], mode: str) -> float | None:
    """正味の効果（C-09）。"""
    before = engine.eal((), mode)
    after = engine.eal(ids, mode)
    cost = engine.set_cost(ids, mode)
    if None in (before, after, cost):
        return None
    return before - after - cost


def _greedy_chain(engine: Engine, base: frozenset[str]
                  ) -> list[frozenset[str]]:
    chain = [base]
    current = base
    while True:
        options = [engine.closure(current | {mid})
                   for mid in sorted(engine.measures) if mid not in current]
        options = [ids for ids in options if engine.feasible(ids)]
        scored = [(net, ids) for ids in options
                  if (net := _net(engine, ids, "standard")) is not None]
        if not scored:
            return chain
        net, best = max(scored, key=lambda item: round(item[0], 9))
        current_net = _net(engine, current, "standard")
        if current_net is not None and net <= current_net + EPSILON:
            return chain
        current = best
        chain.append(current)


def _recommended(engine: Engine, mandatory: frozenset[str],
                 l4: bool) -> tuple[frozenset[str], list[str]]:
    """正味の効果（標準）がいちばん大きい組み合わせ（L4 のとき）。

    2 つ目は、予算がなければ選ばれていた対策。
    """
    if not l4:
        return mandatory, []
    if engine.exhaustive():
        candidates = engine.all_sets(mandatory) or [mandatory]
    else:
        candidates = _greedy_chain(engine, mandatory)
    scored = [(net, ids) for ids in candidates
              if (net := _net(engine, ids, "standard")) is not None]
    if not scored:
        return mandatory, []
    # 正味の効果が大きい順。同じなら、対策の数が少なく、ID の順で先のもの
    scored.sort(key=lambda item: (-round(item[0], 9), len(item[1]),
                                  tuple(sorted(item[1]))))
    unlimited = scored[0][1]
    within = [ids for _, ids in scored if _within_budget(engine, ids)]
    best = within[0] if within else mandatory
    return best, sorted(unlimited - best)


# --- 対策ごとの行 ---
def _shortened_journeys(engine: Engine, measure: Measure,
                        others: frozenset[str]) -> set[str]:
    """対策を足すと、停止時間かデータの損失が減る業務。"""
    found = set()
    with_it = others | {measure.id}
    for journey in engine.case.journeys:
        for scenario in engine.case.scenarios:
            before = engine.outage(journey, scenario, others, "standard")
            after = engine.outage(journey, scenario, with_it, "standard")
            if before and after and before.hours - after.hours > EPSILON:
                found.add(journey.id)
            lost = engine.data_loss(journey, scenario, others, "standard")
            kept = engine.data_loss(journey, scenario, with_it, "standard")
            if None not in (lost, kept) and lost - kept > EPSILON:
                found.add(journey.id)
    return found


def _measure_row(engine: Engine, measure: Measure,
                 context: frozenset[str]) -> MeasureRow:
    """対策を、ほかの選んだ対策に足したときの効果（C-03・C-05・C-10）。"""
    others = context - {measure.id}
    with_it = others | {measure.id}
    reductions = {}
    for scenario in engine.case.scenarios:
        before = engine.incident_loss(scenario, others, "standard")
        after = engine.incident_loss(scenario, with_it, "standard")
        if (before is not None and after is not None
                and before - after > EPSILON):
            reductions[scenario.id] = before - after
    cost = {mode: engine.annual_cost(measure, mode) for mode in MODES}
    breakeven = {}
    if cost["standard"] is not None:
        for sid, value in reductions.items():
            breakeven[sid] = cost["standard"] / value   # C-05
    net: dict[str, float | None] = {}
    multiplier = None
    scenarios: dict[str, Scenario] = {s.id: s for s in engine.case.scenarios}
    expected = sum(scenarios[sid].frequency.base * value
                   for sid, value in reductions.items()
                   if scenarios[sid].frequency)
    if any(s.frequency for s in engine.case.scenarios):
        for mode in MODES:
            before = engine.eal(others, mode)
            after = engine.eal(with_it, mode)
            if None not in (before, after, cost[mode]):
                net[mode] = before - after - cost[mode]
        if expected > EPSILON and cost["standard"] is not None:
            multiplier = cost["standard"] / expected   # C-10
    row = MeasureRow(measure=measure.id, decision="unknown", cost=cost,
                     reductions=reductions, breakeven=breakeven,
                     multiplier=multiplier, net=net,
                     changes=_changes(engine, others, with_it))
    _alone(engine, measure, row)
    return row


def _changes(engine: Engine, others: frozenset[str],
             with_it: frozenset[str]) -> tuple[ToleranceChange, ...]:
    """重要な業務 × 厳しいシナリオで、対策を足すと短く（小さく）なる値。"""
    found = []
    for journey in engine.case.journeys:
        if not journey.critical:
            continue
        for scenario in engine.case.scenarios:
            if not scenario.severe:
                continue
            if journey.mad:
                before = engine.outage(journey, scenario, others, "standard")
                after = engine.outage(journey, scenario, with_it, "standard")
                if before and after and before.hours - after.hours > EPSILON:
                    found.append(ToleranceChange(
                        journey.id, scenario.id, "downtime", before.hours,
                        after.hours, journey.mad.base))
            if journey.max_data_loss:
                lost = engine.data_loss(journey, scenario, others, "standard")
                kept = engine.data_loss(journey, scenario, with_it,
                                        "standard")
                if None not in (lost, kept) and lost - kept > EPSILON:
                    found.append(ToleranceChange(
                        journey.id, scenario.id, "data", lost, kept,
                        journey.max_data_loss.base))
    return tuple(found)


def _alone(engine: Engine, measure: Measure, row: MeasureRow) -> None:
    """対策を 1 つだけ行ったときの効果（今の構成との差）。"""
    ids = engine.closure({measure.id})
    for scenario in engine.case.scenarios:
        before = engine.incident_loss(scenario, (), "standard")
        after = engine.incident_loss(scenario, ids, "standard")
        if (before is not None and after is not None
                and before - after > EPSILON):
            row.alone_reductions[scenario.id] = before - after
    if engine.tolerance_checkable():
        row.alone_breaches = len(engine.breaches(ids))
    row.alone_net = _net(engine, ids, "standard")


def _no_reduction(engine: Engine, measure: Measure,
                  others: frozenset[str]) -> tuple[str, str, dict]:
    shortened = _shortened_journeys(engine, measure, others)
    no_impact = sorted(jid for jid in shortened if not next(
        j for j in engine.case.journeys if j.id == jid).has_impact)
    if no_impact:
        return "unknown", "reason_no_impact_data", {
            "journeys": ", ".join(no_impact)}
    if shortened:
        return "skip", "reason_data_only", {}
    return "skip", "reason_no_reduction", {}


def _decide_l4(engine: Engine, measure: Measure, choice: _Choice,
               row: MeasureRow) -> tuple[str, str, dict]:
    if measure.id in choice.recommended:
        if (row.net.get("conservative") or 0.0) > EPSILON:
            return "do", "reason_pays_conservative", {}
        if (row.net.get("standard") or 0.0) > EPSILON:
            return "conditional", "reason_pays_standard_only", {}
        needed_by = sorted(m.id for m in engine.chosen(choice.recommended)
                           if measure.id in m.requires)
        if needed_by:
            return "conditional", "reason_required_by", {
                "measures": ", ".join(needed_by)}
        return "conditional", "reason_pays_standard_only", {}
    if measure.id in choice.budget_excluded:
        return "skip", "reason_over_budget", {}
    blockers = sorted(m.id for m in engine.chosen(choice.recommended)
                      if measure.id in m.excludes or m.id in measure.excludes)
    if blockers:
        return "skip", "reason_excluded_by", {"measures": ", ".join(blockers)}
    if not row.reductions:
        return _no_reduction(engine, measure, choice.recommended)
    return "skip", "reason_not_paying", {}


def _decide(engine: Engine, measure: Measure, choice: _Choice,
            row: MeasureRow) -> tuple[str, str, dict]:
    """対策の判断（必須・実施・条件付き・頻度で判断・見送り・判断できない）。"""
    if measure.mandatory:
        return "mandatory", "reason_regulatory", {
            "reason": measure.mandatory_reason}
    if measure.id in choice.regulatory:
        needed_by = sorted(m.id for m in engine.chosen(choice.regulatory)
                           if measure.id in m.requires)
        return "mandatory", "reason_required_by", {
            "measures": ", ".join(needed_by)}
    if measure.id in choice.tolerance_ids:
        if choice.residual:
            return "mandatory", "reason_tolerance_partial", {}
        return "mandatory", "reason_tolerance", {}
    if not measure.effects:
        return "unknown", "reason_no_effects", {}
    if row.cost["standard"] is None:
        return "unknown", "reason_no_cost", {}
    if choice.tiers[4]:
        return _decide_l4(engine, measure, choice, row)
    if choice.tiers[3]:
        if row.breakeven:
            return "frequency", "reason_breakeven_only", {}
        return _no_reduction(engine, measure, choice.recommended)
    return "unknown", "reason_not_enough", {}


# --- 弱点 ---
def applies(weakness: Weakness, scenario: Scenario) -> bool:
    """弱点がシナリオに当てはまるか。シナリオも型もなければ、すべてに当てはまる。"""
    if weakness.scenario:
        return weakness.scenario == scenario.id
    if weakness.scenario_type:
        return weakness.scenario_type == scenario.type
    return True


def _weakness_rows(engine: Engine) -> list[WeaknessRow]:
    case = engine.case
    rows = []
    for weakness in case.weaknesses:
        scenarios = [s for s in case.scenarios if applies(weakness, s)]
        measures = tuple(m.id for m in case.measures
                         if weakness.id in m.addresses)
        found = False
        for scenario in scenarios:
            if weakness.component not in scenario.recovery:
                continue
            for journey in case.journeys:
                if weakness.component in journey.components:
                    rows.append(_weakness_row(engine, weakness, journey,
                                              scenario, measures))
                    found = True
        if not found:
            rows.append(WeaknessRow(
                weakness.id, "-",
                weakness.scenario or weakness.scenario_type or "-",
                None, None, None, (), measures))
    return rows


def _weakness_row(engine: Engine, weakness: Weakness, journey: Journey,
                  scenario: Scenario,
                  measures: tuple[str, ...]) -> WeaknessRow:
    """部品の復旧時間が 0 になったと仮定したときの、短縮と損失の削減の上限。"""
    outage = engine.outage(journey, scenario, (), "standard")
    recovery = {cid: scenario.recovery[cid].base
                for cid in journey.components if cid in scenario.recovery}
    mine = recovery[weakness.component]
    others = {cid: value for cid, value in recovery.items()
              if cid != weakness.component}
    worst_other = max(others.values(), default=0.0)
    overhead = scenario.overhead.base if scenario.overhead else 0.0
    after = overhead + worst_other if worst_other > 0 else 0.0
    potential = max(0.0, outage.hours - after) if outage else None
    potential_loss = None
    if outage and journey.has_impact:
        before_loss = engine.loss(journey, outage.hours, "standard")
        after_loss = engine.loss(journey, after, "standard")
        if before_loss is not None and after_loss is not None:
            potential_loss = before_loss - after_loss
    tied = {cid for cid, value in others.items() if value >= mine - EPSILON}
    together = tuple(sorted(
        other.id for other in engine.case.weaknesses
        if other.id != weakness.id and other.component in tied
        and applies(other, scenario)))
    return WeaknessRow(weakness.id, journey.id, scenario.id,
                       outage.hours if outage else None, potential,
                       potential_loss, together, measures)


# --- 目標 RTO・RPO と耐性度 ---
def _binding(limits: list[tuple[float, str]]) -> tuple[float, tuple]:
    target = min(value for value, _ in limits)
    basis = tuple(sorted(jid for value, jid in limits
                         if abs(value - target) < EPSILON))
    return target, basis


def _rto_row(cid: str, scenario: Scenario,
             users: list[Journey]) -> TargetRow | None:
    """MAD から逆算した目標 RTO の上限（C-06）。"""
    journeys = [j for j in users if j.mad]
    if not journeys or (cid not in scenario.recovery
                        and scenario.type not in _WIDE_TYPES):
        return None
    overhead = scenario.overhead.base if scenario.overhead else 0.0
    target, basis = _binding([(j.mad.base - overhead, j.id)
                              for j in journeys])
    evidence = {eid for j in journeys if j.id in basis
                for eid in j.mad.evidence}
    if scenario.overhead:
        evidence |= set(scenario.overhead.evidence)
    current = scenario.recovery.get(cid)
    if current:
        evidence |= set(current.evidence)
    return TargetRow(cid, scenario.id, "rto", max(0.0, target), basis,
                     current.base if current else None,
                     tuple(sorted(evidence)))


def _rpo_row(cid: str, scenario: Scenario, users: list[Journey],
             stateful: set[str]) -> TargetRow | None:
    """許容できるデータの損失から逆算した目標 RPO の上限（C-07）。

    データを持つ部品（どこかのシナリオでデータの損失を書いた部品）だけを出す。
    """
    journeys = [j for j in users if j.max_data_loss]
    if not journeys or cid not in stateful:
        return None
    if (cid not in scenario.data_loss
            and scenario.type not in _WIDE_TYPES + ("data",)):
        return None
    target, basis = _binding([(j.max_data_loss.base, j.id)
                              for j in journeys])
    evidence = {eid for j in journeys if j.id in basis
                for eid in j.max_data_loss.evidence}
    current = scenario.data_loss.get(cid)
    if current:
        evidence |= set(current.evidence)
    return TargetRow(cid, scenario.id, "rpo", target, basis,
                     current.base if current else None,
                     tuple(sorted(evidence)))


def _target_rows(engine: Engine) -> list[TargetRow]:
    """重要な業務の耐性度から逆算した、部品ごとの目標の上限。"""
    case = engine.case
    rows = []
    critical = [j for j in case.journeys if j.critical]
    stateful = {cid for s in case.scenarios for cid in s.data_loss}
    for cid in case.components:
        users = [j for j in critical if cid in j.components]
        for scenario in case.scenarios:
            if not scenario.severe:
                continue
            for row in (_rto_row(cid, scenario, users),
                        _rpo_row(cid, scenario, users, stateful)):
                if row:
                    rows.append(row)
    return rows


def _tolerance_rows(engine: Engine, recommended: frozenset[str]
                    ) -> list[ToleranceRow]:
    case = engine.case
    rows = []
    for journey in case.journeys:
        if not journey.critical:
            continue
        for scenario in case.scenarios:
            if not scenario.severe:
                continue
            if journey.mad:
                before = engine.outage(journey, scenario, (), "standard")
                if before is not None:
                    after = engine.outage(journey, scenario, recommended,
                                          "standard")
                    evidence = set(journey.mad.evidence)
                    if scenario.overhead:
                        evidence |= set(scenario.overhead.evidence)
                    for cid in journey.components:
                        if cid in scenario.recovery:
                            evidence |= set(scenario.recovery[cid].evidence)
                    worst = engine.outage(journey, scenario, (), "worst")
                    worst_after = engine.outage(journey, scenario,
                                                recommended, "worst")
                    rows.append(ToleranceRow(
                        journey.id, scenario.id, "downtime",
                        journey.mad.base, before.hours,
                        after.hours if after else None,
                        before.bottlenecks, tuple(sorted(evidence)),
                        journey.mad_from_loss,
                        worst.hours if worst else None,
                        worst_after.hours if worst_after else None))
            if journey.max_data_loss:
                before_loss = engine.data_loss(journey, scenario, (),
                                               "standard")
                if before_loss is not None:
                    evidence = set(journey.max_data_loss.evidence)
                    for cid in journey.components:
                        if cid in scenario.data_loss:
                            evidence |= set(scenario.data_loss[cid].evidence)
                    rows.append(ToleranceRow(
                        journey.id, scenario.id, "data",
                        journey.max_data_loss.base, before_loss,
                        engine.data_loss(journey, scenario, recommended,
                                         "standard"),
                        (), tuple(sorted(evidence)),
                        before_worst=engine.data_loss(journey, scenario, (),
                                                      "worst"),
                        after_worst=engine.data_loss(journey, scenario,
                                                     recommended, "worst")))
    return rows


# --- 注意と質問 ---
def _shared_component_questions(case: Case) -> list[Issue]:
    found = []
    journeys = case.journeys
    for index, first in enumerate(journeys):
        for second in journeys[index + 1:]:
            shared = sorted(set(first.components) & set(second.components))
            if shared and first.has_impact and second.has_impact:
                found.append(make_issue(
                    "question", "double_count", first=first.id,
                    second=second.id, components=", ".join(shared)))
    return found


def _overhead_scope_questions(engine: Engine) -> list[Issue]:
    """業務を絞らずに検知・判断の時間を短くする効果が、複数の業務に効くとき。

    監視の改善などが、関係のない業務の停止まで短くしていないかを確かめる。
    """
    scenarios = {s.id: s for s in engine.case.scenarios}
    found = []
    for measure in engine.case.measures:
        for effect in measure.effects:
            if effect.overhead is None or effect.journeys:
                continue
            scenario = scenarios[effect.scenario]
            affected = [
                journey.id for journey in engine.case.journeys
                if (outage := engine.outage(journey, scenario, (),
                                            "standard"))
                and outage.hours > EPSILON]
            if len(affected) > 1:
                found.append(make_issue(
                    "question", "overhead_scope", measure=measure.id,
                    scenario=scenario.id, journeys=", ".join(affected)))
    return found


def _analysis_warnings(engine: Engine, mandatory: frozenset[str],
                       recommended: frozenset[str],
                       tiers: dict[int, bool]) -> list[Issue]:
    case = engine.case
    found = []
    if not engine.exhaustive():
        found.append(make_issue("warning", "greedy",
                                count=len(case.measures),
                                limit=f"{MAX_COMBINATIONS:,}"))
    for breach in engine.breaches(recommended, "worst"):
        if not any(b.journey == breach.journey
                   and b.scenario == breach.scenario
                   and b.kind == breach.kind
                   for b in engine.breaches(recommended)):
            found.append(make_issue(
                "warning", f"fragile_{breach.kind}",
                journey=breach.journey, scenario=breach.scenario,
                value=f"{breach.value:.2f}", limit=f"{breach.limit:g}"))
    budget = case.settings.budget
    cost = engine.set_cost(mandatory, "standard")
    if budget and cost is not None and cost > budget.base + EPSILON:
        found.append(make_issue("warning", "mandatory_over_budget",
                                cost=f"{cost:,.1f}",
                                budget=f"{budget.base:,.1f}"))
    over = conservative_over_budget(engine, recommended)
    if over:
        found.append(make_issue("warning", "budget_conservative",
                                standard=f"{over[0]:,.1f}",
                                conservative=f"{over[1]:,.1f}",
                                budget=f"{budget.base:,.1f}"))
    if tiers[4]:
        partial = [s.id for s in case.scenarios if s.frequency is None
                   and engine.incident_loss(s, (), "standard") is not None]
        if partial:
            found.append(make_issue("warning", "eal_partial",
                                    scenarios=", ".join(partial)))
    return found


def analyze(case: Case) -> Analysis:
    """ケースを計算し、レポートの材料を作る。"""
    engine = Engine(case)
    tiers = _tiers(case, engine)
    tier = -1
    for level in range(5):
        if not tiers[level]:
            break
        tier = level
    mandatory, residual = _mandatory(engine)
    recommended, budget_excluded = _recommended(engine, mandatory, tiers[4])
    regulatory = engine.closure(m.id for m in case.measures if m.mandatory)
    choice = _Choice(
        tiers=tiers, tolerance_ids=mandatory - regulatory,
        recommended=recommended, budget_excluded=tuple(budget_excluded),
        regulatory=regulatory, residual=bool(residual))
    rows = []
    for measure in case.measures:
        row = _measure_row(engine, measure, recommended)
        row.decision, row.reason_key, row.reason_params = _decide(
            engine, measure, choice, row)
        rows.append(row)
    result = Analysis(
        tiers=tiers, tier=tier, missing=_missing_inputs(case, engine),
        tolerance=_tolerance_rows(engine, recommended),
        targets=_target_rows(engine),
        weaknesses=_weakness_rows(engine), measures=rows,
        mandatory=mandatory,
        mandatory_cost=engine.set_cost(mandatory, "standard"),
        regulatory=regulatory,
        residual=residual, recommended=recommended,
        recommended_cost={mode: engine.set_cost(recommended, mode)
                          for mode in MODES},
        eal_before={mode: engine.eal((), mode) for mode in MODES},
        eal_after={mode: engine.eal(recommended, mode) for mode in MODES},
        budget_excluded=budget_excluded,
        warnings=[], questions=[], exhaustive=engine.exhaustive(),
        breaches_now=(len(engine.breaches(()))
                      if engine.tolerance_checkable() else None))
    warnings = [i for i in case.issues if i.level == "warning"]
    warnings += _analysis_warnings(engine, mandatory, recommended, tiers)
    result.basis = basis_rows(case)
    result.provisional = tiers[1] and provisional(result.basis)
    standard = {(b.journey, b.scenario, b.kind)
                for b in engine.breaches(recommended)}
    fragile = sorted({(b.journey, b.scenario)
                      for b in engine.breaches(recommended, "worst")
                      if (b.journey, b.scenario, b.kind) not in standard})
    result.fragile = fragile
    if fragile and not residual:
        worst_set, left = _mandatory(engine, "worst")
        if left:
            result.worst_unreachable = True
        else:
            result.worst_set = worst_set
            result.worst_set_cost = engine.set_cost(worst_set, "standard")
    result.checks = check_items(case)
    result.budget_conservative = conservative_over_budget(engine,
                                                          recommended)
    result.steps = next_steps(case, result.tolerance, fragile,
                              {row.measure: row.decision for row in rows})
    result.warnings = warnings + engine.notes
    result.questions = [i for i in case.issues if i.level == "question"]
    result.questions += _shared_component_questions(case)
    result.questions += _overhead_scope_questions(engine)
    unnamed = sorted(item.id for item in [*case.journeys, *case.scenarios,
                                          *case.measures]
                     if item.name == item.id)
    if unnamed:
        result.questions.append(make_issue("question", "missing_name",
                                           ids=", ".join(unnamed)))
    LOGGER.info("Analysis done: tier L%d, mandatory=%s, recommended=%s",
                tier, sorted(mandatory), sorted(recommended))
    return result
