"""投資判断の計算。式の番号（C-01〜C-11）は references/methodology.md と同じ。

C-11（金額の許容限界から MAD を求める）は tolerance.py にある。

計算はすべて決まった手順で行い、同じ入力からは必ず同じ結果になる。
"""

import logging
from collections.abc import Iterable
from dataclasses import dataclass, field
from itertools import product

from .model import Case, Journey, Measure, Scenario, make_issue

LOGGER = logging.getLogger(__name__)

# 全組み合わせを調べる上限。対策 16 個を全部調べるのと同じ計算量
MAX_COMBINATIONS = 2 ** 16
EPSILON = 1e-9


@dataclass(frozen=True)
class Outage:
    """1 つの業務の、あるシナリオでの停止（C-01）。"""

    hours: float
    bottlenecks: tuple[str, ...]


@dataclass(frozen=True)
class Breach:
    """耐性度を超える組み合わせ。kind は downtime か data。"""

    journey: str
    scenario: str
    kind: str
    value: float
    limit: float


def interpolate(points: list[tuple[float, float]], hours: float
                ) -> tuple[float, bool]:
    """累積損失カーブを直線でつなぐ（C-02）。2 つ目は範囲外を延長したか。"""
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        if hours <= x1:
            return y0 + (y1 - y0) * (hours - x0) / (x1 - x0), False
    (x0, y0), (x1, y1) = points[-2], points[-1]
    return y1 + (y1 - y0) / (x1 - x0) * (hours - x1), True


def capital_recovery(rate: float, years: float) -> float:
    """導入費を年額にならす係数（C-04）。割引率 0 なら 1 ÷ 年数。"""
    if rate <= 0:
        return 1.0 / years
    return rate / (1.0 - (1.0 + rate) ** -years)


@dataclass
class Engine:
    """ケースに対して計算を行う。"""

    case: Case
    notes: list = field(default_factory=list)

    def __post_init__(self) -> None:
        self.measures = {m.id: m for m in self.case.measures}
        self._noted: set = set()
        self.conflicts = self._conflicts()
        self.groups = self._exclusion_groups()
        self._choices = [self._group_choices(group)
                         for group in self.groups]

    def note(self, key: str, /, **params: object) -> None:
        issue = make_issue("warning", key, **params)
        if issue not in self._noted:
            self._noted.add(issue)
            self.notes.append(issue)

    def chosen(self, ids: Iterable[str]) -> list[Measure]:
        return [self.measures[mid] for mid in sorted(ids)]

    # C-01 業務の停止時間
    def outage(self, journey: Journey, scenario: Scenario,
               ids: Iterable[str], mode: str) -> Outage | None:
        recovery = {
            cid: scenario.recovery[cid].pick(mode, "current_recovery")
            for cid in journey.components if cid in scenario.recovery
        }
        if not recovery:
            return None
        overhead = (scenario.overhead.pick(mode, "overhead")
                    if scenario.overhead else 0.0)
        for measure in self.chosen(ids):
            for effect in measure.effects:
                if effect.scenario != scenario.id:
                    continue
                if effect.recovery and effect.component in recovery:
                    recovery[effect.component] = min(
                        recovery[effect.component],
                        effect.recovery.pick(mode, "measure_recovery"))
                if effect.shortens_overhead_for(journey.id):
                    overhead = min(overhead, effect.overhead.pick(
                        mode, "measure_recovery"))
        worst = max(recovery.values())
        if worst <= 0:
            return Outage(0.0, ())
        bottlenecks = tuple(sorted(cid for cid, value in recovery.items()
                                   if abs(value - worst) < EPSILON))
        return Outage(overhead + worst, bottlenecks)

    def data_loss(self, journey: Journey, scenario: Scenario,
                  ids: Iterable[str], mode: str) -> float | None:
        """業務のデータの損失（分）。部品の損失の最大値。"""
        loss = {
            cid: scenario.data_loss[cid].pick(mode, "data_loss")
            for cid in journey.components if cid in scenario.data_loss
        }
        if not loss:
            return None
        for measure in self.chosen(ids):
            for effect in measure.effects:
                if (effect.scenario == scenario.id and effect.data_loss
                        and effect.component in loss):
                    loss[effect.component] = min(
                        loss[effect.component],
                        effect.data_loss.pick(mode, "data_loss"))
        return max(loss.values())

    # C-02 1 回の停止による損失
    def loss(self, journey: Journey, hours: float, mode: str
             ) -> float | None:
        if not journey.has_impact:
            return None
        if hours <= 0:
            return 0.0
        if journey.points:
            points = [(0.0, 0.0)] + [
                (p.hours, p.amount.pick(mode, "loss"))
                for p in journey.points]
            value, extended = interpolate(points, hours)
            if extended:
                self.note("extrapolated", journey=journey.id,
                          max=f"{journey.points[-1].hours:g}")
        else:
            value = journey.hourly.pick(mode, "loss") * hours
            self.note("hourly_only", journey=journey.id)
        for item in journey.one_time:
            if hours > item.after_hours:
                value += item.amount.pick(mode, "loss")
        return value

    def incident_loss(self, scenario: Scenario, ids: Iterable[str],
                      mode: str) -> float | None:
        """シナリオが 1 回起きたときの、すべての業務の損失の合計。"""
        ids = frozenset(ids)
        total = None
        for journey in self.case.journeys:
            outage = self.outage(journey, scenario, ids, mode)
            if outage is None:
                continue
            loss = self.loss(journey, outage.hours, mode)
            if loss is not None:
                total = (total or 0.0) + loss
        return total

    # C-04 対策の年額
    def annual_cost(self, measure: Measure, mode: str) -> float | None:
        cost = measure.cost
        if cost is None:
            return None
        settings = self.case.settings
        factor = capital_recovery(settings.discount_rate,
                                  settings.horizon_years)
        total = 0.0
        if cost.one_time:
            total += cost.one_time.pick(mode, "cost") * factor
        for part in (cost.annual_infra, cost.annual_ops):
            if part:
                total += part.pick(mode, "cost")
        return total

    def set_cost(self, ids: Iterable[str], mode: str) -> float | None:
        total = 0.0
        for measure in self.chosen(ids):
            cost = self.annual_cost(measure, mode)
            if cost is None:
                return None
            total += cost
        return total

    # C-08 年間の予想損失
    def eal(self, ids: Iterable[str], mode: str) -> float | None:
        total = None
        for scenario in self.case.scenarios:
            if scenario.frequency is None:
                continue
            loss = self.incident_loss(scenario, ids, mode)
            if loss is not None:
                frequency = scenario.frequency.pick(mode, "frequency")
                total = (total or 0.0) + frequency * loss
        return total

    # 耐性度
    def breaches(self, ids: Iterable[str], mode: str = "standard"
                 ) -> list[Breach]:
        """重要な業務 × 厳しいが起こり得るシナリオで、耐性度を超えるもの。

        mode が worst のときは、復旧時間などを長めの値（high）で確かめる。
        """
        ids = frozenset(ids)
        found = []
        for journey in self.case.journeys:
            if not journey.critical:
                continue
            for scenario in self.case.scenarios:
                if not scenario.severe:
                    continue
                if journey.mad:
                    outage = self.outage(journey, scenario, ids, mode)
                    limit = journey.mad.base
                    if outage and outage.hours > limit + EPSILON:
                        found.append(Breach(journey.id, scenario.id,
                                            "downtime", outage.hours, limit))
                if journey.max_data_loss:
                    loss = self.data_loss(journey, scenario, ids, mode)
                    limit = journey.max_data_loss.base
                    if loss is not None and loss > limit + EPSILON:
                        found.append(Breach(journey.id, scenario.id, "data",
                                            loss, limit))
        return found

    def tolerance_checkable(self) -> bool:
        """耐性度を確かめられる業務とシナリオの組み合わせがあるか。"""
        for journey in self.case.journeys:
            if not journey.critical or not (journey.mad
                                            or journey.max_data_loss):
                continue
            for scenario in self.case.scenarios:
                if scenario.severe and (
                        self.outage(journey, scenario, (), "standard")
                        or self.data_loss(journey, scenario, (),
                                          "standard") is not None):
                    return True
        return False

    # 組み合わせ
    def feasible(self, ids: frozenset[str]) -> bool:
        for measure in self.chosen(ids):
            if any(other in ids for other in measure.excludes):
                return False
            if any(other not in ids for other in measure.requires):
                return False
        return True

    def closure(self, ids: Iterable[str]) -> frozenset[str]:
        """前提の対策（requires）を含めた集合。"""
        result = set(ids)
        changed = True
        while changed:
            changed = False
            for measure in self.chosen(result):
                for other in measure.requires:
                    if other not in result:
                        result.add(other)
                        changed = True
        return frozenset(result)

    def _conflicts(self) -> dict[str, set[str]]:
        """同時に行えない対策（excludes を両向きにしたもの）。"""
        found: dict[str, set[str]] = {mid: set() for mid in self.measures}
        for measure in self.measures.values():
            for other in measure.excludes:
                if other in self.measures and other != measure.id:
                    found[measure.id].add(other)
                    found[other].add(measure.id)
        return found

    def _exclusion_groups(self) -> list[tuple[str, ...]]:
        """excludes でつながる対策のまとまり。

        ほかの対策とつながらない対策は、それだけで 1 つのまとまりになる。
        """
        groups, seen = [], set()
        for start in sorted(self.measures):
            if start in seen:
                continue
            group, stack = set(), [start]
            while stack:
                mid = stack.pop()
                if mid in group:
                    continue
                group.add(mid)
                stack += sorted(self.conflicts[mid] - group)
            seen |= group
            groups.append(tuple(sorted(group)))
        return groups

    def _group_choices(self, group: tuple[str, ...]
                       ) -> list[frozenset[str]] | None:
        """まとまりの中で、同時に選べる対策の組み合わせ（何も選ばないも含む）。

        k 個から 1 つを選ぶまとまりなら k + 1 通り。上限を超えたら None。
        """
        found = [frozenset()]
        for mid in group:
            found += [ids | {mid} for ids in found
                      if not ids & self.conflicts[mid]]
            if len(found) > MAX_COMBINATIONS:
                return None
        return found

    def combinations(self) -> int | None:
        """調べる組み合わせの数。上限を超えたら None。

        requires は数えないので、実際に調べる数はこれ以下になる。
        """
        total = 1
        for choices in self._choices:
            if choices is None:
                return None
            total *= len(choices)
            if total > MAX_COMBINATIONS:
                return None
        return total

    def all_sets(self, base: frozenset[str]) -> list[frozenset[str]]:
        """base を含み、制約を満たすすべての組み合わせ。

        同時に行えない対策のまとまりごとに選び方を決めて掛け合わせるので、
        excludes のある組み合わせは最初から数えない。
        """
        options = []
        for group, choices in zip(self.groups, self._choices):
            need = base & frozenset(group)
            options.append([ids for ids in choices or () if need <= ids])
        found = []
        for parts in product(*options):
            ids = base.union(*parts)
            if self.feasible(ids):
                found.append(ids)
        return found

    def exhaustive(self) -> bool:
        """すべての組み合わせを調べられるか（MAX_COMBINATIONS 通りまで）。"""
        return self.combinations() is not None
