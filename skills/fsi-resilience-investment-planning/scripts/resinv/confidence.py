"""判断の確かさと、判断を確かめるための次の工程。

入力の数値を根拠の種類で 3 つに分ける（資料・AWS の確認済み、推定、仮定）。
次のどちらかに当たれば、レポートを「暫定の見立て」とする。

- 重要な業務の許容限界に、仮定（種類 C）だけを根拠とする値がある
- 現状の復旧時間の半分を超える値が、仮定だけを根拠とする

仮定の根拠の多くはヒアリングの回答で、BIA の合意や Resilience Hub の
評価・テストの代わりにはならないため。検知・判断の時間は、運用チームの
確認した仮定で置くことが多いため、判定には使わず件数だけを示す。

次の工程は、スクリプトが見つけた理由（根拠の種類、長めの値での超過、
判断の種類）から決める。AI の推測は入れない。
"""

from dataclasses import dataclass, field

from .model import Case, Quantity

GRADES = ("document", "estimated", "assumption")
# 確かさの表の行（入力の種類）と、確かめる工程
CATEGORIES = ("tolerance", "recovery", "data", "detection", "impact",
              "frequency", "effects", "cost")


@dataclass
class BasisRow:
    """入力の種類ごとの、根拠の種類別の件数。"""

    category: str
    counts: dict[str, int]
    places: dict[str, list[str]] = field(default_factory=dict)


@dataclass(frozen=True)
class CheckItem:
    """確かめが必要な数字（根拠が推定か仮定のもの）。"""

    category: str
    where: str
    low: float
    base: float
    high: float
    grade: str
    evidence: tuple[str, ...]


@dataclass(frozen=True)
class Step:
    """判断を確かめるための次の工程。"""

    key: str
    target: str
    reason: str
    sources: tuple[str, ...]
    params: tuple[tuple[str, object], ...] = ()

    def kwargs(self) -> dict:
        return dict(self.params)


def grade(case: Case, ids: tuple[str, ...]) -> str:
    """根拠のうち、いちばん弱いものの種類。"""
    items = [case.evidence[eid] for eid in ids if eid in case.evidence]
    if any(item.kind == "C" for item in items):
        return "assumption"
    if any(item.confidence == "estimated" for item in items):
        return "estimated"
    return "document"


def _collect(case: Case) -> dict[str, list[Quantity]]:
    """入力の種類ごとの数値。許容限界と復旧は、重要な業務にかかわるものだけ。"""
    critical = [j for j in case.journeys if j.critical]
    used = {cid for j in critical for cid in j.components}
    found: dict[str, list[Quantity]] = {c: [] for c in CATEGORIES}
    for journey in critical:
        for item in (journey.mad, journey.max_data_loss):
            if item is not None:
                found["tolerance"].append(item)
    for journey in case.journeys:
        found["impact"] += [p.amount for p in journey.points]
        if journey.hourly:
            found["impact"].append(journey.hourly)
        found["impact"] += [item.amount for item in journey.one_time]
    for scenario in case.scenarios:
        if scenario.frequency:
            found["frequency"].append(scenario.frequency)
        if not scenario.severe:
            continue
        if scenario.overhead:
            found["detection"].append(scenario.overhead)
        for cid, item in scenario.recovery.items():
            if cid in used:
                found["recovery"].append(item)
        for cid, item in scenario.data_loss.items():
            if cid in used:
                found["data"].append(item)
    for measure in case.measures:
        for effect in measure.effects:
            for item in (effect.recovery, effect.overhead,
                         effect.data_loss):
                if item:
                    found["effects"].append(item)
        if measure.cost:
            for item in (measure.cost.one_time, measure.cost.annual_infra,
                         measure.cost.annual_ops):
                if item:
                    found["cost"].append(item)
    return found


def basis_rows(case: Case) -> list[BasisRow]:
    """入力の種類ごとに、根拠の種類別の件数を数える。"""
    rows = []
    for category, items in _collect(case).items():
        counts = {g: 0 for g in GRADES}
        places: dict[str, list[str]] = {g: [] for g in GRADES}
        for item in items:
            level = grade(case, item.evidence)
            counts[level] += 1
            places[level].append(item.where)
        rows.append(BasisRow(category, counts, places))
    return rows


def check_items(case: Case) -> list[CheckItem]:
    """確かめが必要な数字。入力の種類の順に、仮定を推定より先に並べる。"""
    found = []
    order = {"assumption": 0, "estimated": 1}
    for category, items in _collect(case).items():
        weak = []
        for item in items:
            level = grade(case, item.evidence)
            if level != "document":
                weak.append(CheckItem(category, item.where, item.low,
                                      item.base, item.high, level,
                                      tuple(item.evidence)))
        found += sorted(weak, key=lambda c: order[c.grade])
    return found


def provisional(rows: list[BasisRow]) -> bool:
    """暫定の見立てか（モジュールの説明の 2 つの条件）。"""
    by = {row.category: row.counts for row in rows}
    if by["tolerance"]["assumption"]:
        return True
    recovery = by["recovery"]
    return recovery["assumption"] * 2 > sum(recovery.values())


def _journey_steps(case: Case) -> list[Step]:
    steps = []
    for journey in case.journeys:
        if not journey.critical or journey.mad is None:
            continue
        level = grade(case, journey.mad.evidence)
        if level != "document":
            steps.append(Step("step_bia", journey.id, f"why_{level}",
                              ("S-05", "S-07", "S-14")))
    return steps


def _recovery_steps(case: Case, rows: list, fragile: list) -> list[Step]:
    """耐性度の行のボトルネックで、根拠が弱い、または長めの値で超えるもの。"""
    steps: dict[tuple[str, str], Step] = {}
    scenarios = {s.id: s for s in case.scenarios}
    for row in rows:
        if row.kind != "downtime":
            continue
        scenario = scenarios[row.scenario]
        for cid in row.bottlenecks:
            item = scenario.recovery.get(cid)
            if item is None:
                continue
            level = grade(case, item.evidence)
            if level != "document" and (cid, row.scenario) not in steps:
                steps[(cid, row.scenario)] = Step(
                    "step_recovery", cid, f"why_{level}", ("S-03", "S-06"),
                    (("scenario", row.scenario),))
    for journey, scenario in fragile:
        key = (journey, scenario)
        if key not in steps:
            steps[key] = Step("step_fragile", journey, "why_fragile",
                              ("S-03", "S-06"), (("scenario", scenario),))
    return list(steps.values())


def _measure_steps(case: Case, decisions: dict[str, str]) -> list[Step]:
    steps = []
    chosen = [m for m in case.measures
              if decisions.get(m.id) in ("mandatory", "do", "conditional")]
    for measure in chosen:
        if measure.cost:
            parts = [p for p in (measure.cost.one_time,
                                 measure.cost.annual_infra,
                                 measure.cost.annual_ops) if p]
            levels = {grade(case, p.evidence) for p in parts}
            if levels - {"document"}:
                steps.append(Step("step_cost", measure.id,
                                  "why_cost_unconfirmed", ("S-04",)))
    for measure in chosen:
        if measure.effects:
            steps.append(Step("step_after_test", measure.id,
                              "why_design_value", ("S-03", "S-06")))
    return steps


def _frequency_steps(case: Case, decisions: dict[str, str]) -> list[Step]:
    pending = sorted(mid for mid, d in decisions.items()
                     if d in ("conditional", "frequency"))
    if not pending:
        return []
    weak = [s.id for s in case.scenarios
            if s.frequency is None
            or grade(case, s.frequency.evidence) != "document"]
    if not weak:
        return []
    return [Step("step_frequency", ", ".join(weak), "why_frequency",
                 ("S-11", "S-12"), (("measures", ", ".join(pending)),))]


def next_steps(case: Case, tolerance_rows: list, fragile: list,
               decisions: dict[str, str]) -> list[Step]:
    """判断を確かめるための工程。許容限界 → 復旧 → 頻度 → 弱点 → 対策の順。"""
    steps = _journey_steps(case)
    steps += _recovery_steps(case, tolerance_rows, fragile)
    steps += _frequency_steps(case, decisions)
    if not any(w.ref for w in case.weaknesses):
        steps.append(Step("step_rh", "-", "why_no_assessment", ("S-06",
                                                                  "S-10")))
    steps += _measure_steps(case, decisions)
    return steps
