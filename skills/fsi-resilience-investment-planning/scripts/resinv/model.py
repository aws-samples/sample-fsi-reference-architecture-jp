"""ケースファイルの中身を、型と根拠を確かめながら読み込む。

数値はすべて、低・基準・高（low・base・high）と根拠番号（evidence）を持つ。
根拠のない数値は受け付けない。要確認の根拠に基づく数値は計算に使わない。
"""

from dataclasses import dataclass, field

from .tolerance import time_to_reach

MODES = ("conservative", "standard", "optimistic")
_ROLES = ("loss", "current_recovery", "measure_recovery", "cost",
          "frequency", "overhead", "data_loss")
# 見方ごとに、どの値（low・base・high）を使うか。
# 保守は「投資の効果を小さめに見る」: 損失は低め、今の復旧は短め、
# 対策後の復旧は長め、コストは高め、頻度は低め。
_PICK = {
    "conservative": {
        "loss": "low", "current_recovery": "low",
        "measure_recovery": "high", "cost": "high", "frequency": "low",
        "overhead": "base", "data_loss": "base",
    },
    "standard": {role: "base" for role in _ROLES},
    "optimistic": {
        "loss": "high", "current_recovery": "high",
        "measure_recovery": "low", "cost": "low", "frequency": "high",
        "overhead": "base", "data_loss": "base",
    },
    # 耐性度の確かめ（いちばん悪い場合）: 復旧・判断・データ損失は長め。
    "worst": {role: "high" for role in _ROLES},
}
SCENARIO_TYPES = ("az", "region", "data", "dependency", "deploy", "load",
                  "other")
EVIDENCE_KINDS = ("A", "B", "C")
_CONFIDENCE = {
    "確認済み": "confirmed", "confirmed": "confirmed",
    "推定": "estimated", "estimated": "estimated",
    "要確認": "unconfirmed", "unconfirmed": "unconfirmed",
}
_NULLS = frozenset({"", "null", "Null", "NULL", "~", "None", "none"})
_TRUE = frozenset({"true", "True", "TRUE", "yes", "Yes", "YES"})
_FALSE = frozenset({"false", "False", "FALSE", "no", "No", "NO"})
# 書いてよいキー。ほかのキーは書き間違いの疑いとして注意を出す。
_NOTE = ("note",)
KEYS = {
    "root": ("schema_version", "case", "evidence", "components", "journeys",
             "scenarios", "weaknesses", "measures"),
    "case": ("title", "unit", "horizon_years", "discount_rate",
             "budget_per_year") + _NOTE,
    "evidence": ("id", "kind", "source", "confidence", "confirmed_by",
                 "confirmed_at", "retrieved_at") + _NOTE,
    "quantity": ("value", "low", "base", "high", "evidence") + _NOTE,
    "point": ("t_h", "value", "low", "base", "high", "evidence") + _NOTE,
    "component": ("id", "name", "evidence") + _NOTE,
    "journey": ("id", "name", "critical", "components", "max_downtime_h",
                "max_loss", "max_data_loss_min", "impact") + _NOTE,
    "impact": ("points", "hourly", "one_time") + _NOTE,
    "one_time": ("after_h", "amount", "label") + _NOTE,
    "scenario": ("id", "name", "type", "severe_but_plausible", "overhead_h",
                 "frequency_per_year", "recovery_h", "data_loss_min")
    + _NOTE,
    "weakness": ("id", "component", "scenario", "scenario_type", "category",
                 "severity", "summary", "evidence", "ref") + _NOTE,
    "measure": ("id", "name", "addresses", "effects", "cost", "mandatory",
                "mandatory_reason", "excludes", "requires") + _NOTE,
    "effect": ("scenario", "component", "recovery_h", "overhead_h",
               "data_loss_min", "journeys") + _NOTE,
    "cost": ("one_time", "annual_infra", "annual_ops") + _NOTE,
}
SUPPORTED_SCHEMA = 1
DEFAULT_HORIZON_YEARS = 5.0
DEFAULT_DISCOUNT_RATE = 0.0


@dataclass(frozen=True)
class Issue:
    """確認で見つかったこと。level は error・warning・question。"""

    level: str
    key: str
    params: tuple[tuple[str, object], ...] = ()

    def kwargs(self) -> dict:
        return dict(self.params)


def make_issue(level: str, key: str, /, **params: object) -> Issue:
    return Issue(level, key, tuple(sorted(params.items())))


@dataclass(frozen=True)
class Quantity:
    """低・基準・高と根拠番号を持つ数値。"""

    low: float
    base: float
    high: float
    evidence: tuple[str, ...]
    where: str

    def pick(self, mode: str, role: str) -> float:
        """見方と役割に合わせて、使う値を選ぶ。"""
        return getattr(self, _PICK[mode][role])


@dataclass
class Evidence:
    """根拠（出どころ）。"""

    id: str
    kind: str
    source: str
    confidence: str
    note: str = ""
    confirmed_by: str = ""
    confirmed_at: str = ""
    retrieved_at: str = ""


@dataclass
class ImpactPoint:
    hours: float
    amount: Quantity


@dataclass
class OneTimeCost:
    after_hours: float
    amount: Quantity
    label: str


@dataclass
class Journey:
    """業務（カスタマージャーニー）。"""

    id: str
    name: str
    critical: bool
    components: list[str]
    mad: Quantity | None = None
    max_data_loss: Quantity | None = None
    # 金額の許容限界（max_loss）と、そこから求めた MAD を使っているか（C-11）
    max_loss: Quantity | None = None
    mad_given: Quantity | None = None
    mad_from_loss: bool = False
    points: list[ImpactPoint] = field(default_factory=list)
    hourly: Quantity | None = None
    one_time: list[OneTimeCost] = field(default_factory=list)

    @property
    def has_impact(self) -> bool:
        return bool(self.points) or self.hourly is not None


@dataclass
class Component:
    id: str
    name: str
    evidence: tuple[str, ...] = ()


@dataclass
class Scenario:
    """止まり方の型（AZ 障害など）。"""

    id: str
    name: str
    type: str
    severe: bool
    overhead: Quantity | None = None
    frequency: Quantity | None = None
    recovery: dict[str, Quantity] = field(default_factory=dict)
    data_loss: dict[str, Quantity] = field(default_factory=dict)


@dataclass
class Weakness:
    id: str
    component: str
    scenario: str | None
    scenario_type: str | None
    category: str
    severity: str
    summary: str
    evidence: tuple[str, ...]
    ref: str = ""


@dataclass
class Effect:
    """対策が、あるシナリオで変えるもの。"""

    scenario: str
    component: str | None
    recovery: Quantity | None = None
    overhead: Quantity | None = None
    data_loss: Quantity | None = None
    # 検知・判断の時間（overhead）の短縮を当てはめる業務。空ならすべての業務
    journeys: tuple[str, ...] = ()

    def shortens_overhead_for(self, journey_id: str) -> bool:
        return self.overhead is not None and (
            not self.journeys or journey_id in self.journeys)


@dataclass
class Cost:
    one_time: Quantity | None
    annual_infra: Quantity | None
    annual_ops: Quantity | None
    missing: list[str]


@dataclass
class Measure:
    """対策。"""

    id: str
    name: str
    addresses: list[str]
    effects: list[Effect]
    cost: Cost | None
    mandatory: bool
    mandatory_reason: str
    excludes: list[str]
    requires: list[str]


@dataclass
class Settings:
    title: str
    unit: str
    horizon_years: float
    discount_rate: float
    budget: Quantity | None


@dataclass
class Case:
    """読み込んだケース。"""

    settings: Settings
    evidence: dict[str, Evidence]
    components: dict[str, Component]
    journeys: list[Journey]
    scenarios: list[Scenario]
    weaknesses: list[Weakness]
    measures: list[Measure]
    issues: list[Issue]

    @property
    def errors(self) -> list[Issue]:
        return [i for i in self.issues if i.level == "error"]


class _Reader:
    """ケースファイルの辞書を読み、見つけたことを issues に記録する。"""

    def __init__(self) -> None:
        self.issues: list[Issue] = []
        self.evidence: dict[str, Evidence] = {}
        self._estimated: dict[str, set[str]] = {}

    # --- 記録 ---
    def error(self, key: str, /, **params: object) -> None:
        self.issues.append(make_issue("error", key, **params))

    def warn(self, key: str, /, **params: object) -> None:
        self.issues.append(make_issue("warning", key, **params))

    def ask(self, key: str, /, **params: object) -> None:
        self.issues.append(make_issue("question", key, **params))

    # --- 基本の型 ---
    def mapping(self, value: object, where: str) -> dict | None:
        if isinstance(value, dict):
            return value
        self.error("not_mapping", where=where)
        return None

    def keys(self, obj: dict, kind: str, where: str) -> None:
        """書いてよいキーの一覧にないキーに、注意を出す。"""
        for key in obj:
            if str(key) not in KEYS[kind]:
                self.warn("unknown_key", where=where, key=key)

    def listing(self, value: object, where: str) -> list:
        if value is None or (isinstance(value, str) and value in _NULLS):
            return []
        if isinstance(value, list):
            return value
        self.error("not_list", where=where)
        return []

    def text(self, obj: dict, key: str, where: str,
             required: bool = False) -> str:
        value = obj.get(key)
        if value is None or (isinstance(value, str)
                             and value.strip() in _NULLS):
            if required:
                self.error("missing_key", where=where, key=key)
            return ""
        return str(value).strip()

    def number(self, value: object, where: str, key: str) -> float | None:
        if isinstance(value, bool):
            self.error("bad_number", where=where, key=key, value=value)
            return None
        try:
            return float(str(value).strip())
        except ValueError:
            self.error("bad_number", where=where, key=key, value=value)
            return None

    def boolean(self, obj: dict, key: str, where: str,
                default: bool = False) -> bool:
        value = obj.get(key)
        if value is None or (isinstance(value, str) and value in _NULLS):
            return default
        if isinstance(value, bool):
            return value
        if str(value) in _TRUE:
            return True
        if str(value) in _FALSE:
            return False
        self.error("bad_bool", where=where, key=key, value=value)
        return default

    def id_list(self, obj: dict, key: str, where: str) -> list[str]:
        return [str(item).strip()
                for item in self.listing(obj.get(key), f"{where}.{key}")
                if str(item).strip()]

    # --- 根拠 ---
    def read_evidence(self, items: list) -> None:
        for index, raw in enumerate(items):
            obj = self.mapping(raw, f"evidence[{index}]")
            if obj is None:
                continue
            eid = self.text(obj, "id", f"evidence[{index}]", required=True)
            if not eid:
                continue
            self.keys(obj, "evidence", eid)
            if eid in self.evidence:
                self.error("duplicate_id", id=eid)
                continue
            kind = self.text(obj, "kind", eid, required=True).upper()
            if kind and kind not in EVIDENCE_KINDS:
                self.error("bad_kind", id=eid, value=kind)
            source = self.text(obj, "source", eid)
            if not source:
                self.error("no_source", id=eid)
            raw_conf = self.text(obj, "confidence", eid)
            confidence = _CONFIDENCE.get(raw_conf, "")
            if raw_conf and not confidence:
                self.error("bad_confidence", id=eid, value=raw_conf)
            if not confidence:
                confidence = "assumed" if kind == "C" else "confirmed"
            evidence = Evidence(
                id=eid, kind=kind, source=source, confidence=confidence,
                note=self.text(obj, "note", eid),
                confirmed_by=self.text(obj, "confirmed_by", eid),
                confirmed_at=self.text(obj, "confirmed_at", eid),
                retrieved_at=self.text(obj, "retrieved_at", eid),
            )
            if kind == "C" and not (evidence.confirmed_by
                                    and evidence.confirmed_at):
                self.error("assumption_unconfirmed", id=eid)
            if kind == "A" and not evidence.retrieved_at:
                self.warn("a_without_date", id=eid)
            self.evidence[eid] = evidence

    def evidence_ids(self, obj: dict, where: str) -> tuple[str, ...] | None:
        ids = self.id_list(obj, "evidence", where)
        if not ids:
            self.error("no_evidence", where=where)
            return None
        unknown = [eid for eid in ids if eid not in self.evidence]
        for eid in unknown:
            self.error("unknown_evidence", where=where, id=eid)
        return None if unknown else tuple(ids)

    def usable(self, ids: tuple[str, ...], where: str) -> bool:
        """要確認の根拠に基づく値は使わない。推定の根拠は質問に回す。"""
        blocked = [eid for eid in ids
                   if self.evidence[eid].confidence == "unconfirmed"]
        for eid in blocked:
            self.warn("unconfirmed_excluded", id=eid, where=where)
        for eid in ids:
            if self.evidence[eid].confidence == "estimated":
                self._estimated.setdefault(eid, set()).add(where)
        return not blocked

    def estimated_questions(self) -> None:
        for eid, places in sorted(self._estimated.items()):
            self.ask("estimated_used", id=eid,
                     source=self.evidence[eid].source,
                     where=", ".join(sorted(places)))

    # --- 数量 ---
    def quantity(self, raw: object, where: str,
                 kind: str = "quantity") -> Quantity | None:
        if raw is None or (isinstance(raw, str) and raw.strip() in _NULLS):
            return None
        obj = self.mapping(raw, where)
        if obj is None:
            return None
        self.keys(obj, kind, where)
        if "value" in obj:
            value = self.number(obj["value"], where, "value")
            low = base = high = value
        else:
            if "base" not in obj:
                self.error("missing_key", where=where, key="base")
                return None
            base = self.number(obj["base"], where, "base")
            low = (self.number(obj["low"], where, "low")
                   if "low" in obj else base)
            high = (self.number(obj["high"], where, "high")
                    if "high" in obj else base)
        ids = self.evidence_ids(obj, where)
        if None in (low, base, high) or ids is None:
            return None
        if min(low, base, high) < 0:
            self.error("negative", where=where, value=min(low, base, high))
            return None
        if not low <= base <= high:
            self.error("bad_order", where=where, low=low, base=base,
                       high=high)
            return None
        if not self.usable(ids, where):
            return None
        return Quantity(low=low, base=base, high=high, evidence=ids,
                        where=where)


def _read_settings(reader: _Reader, data: dict) -> Settings:
    obj = reader.mapping(data.get("case", {}), "case") or {}
    reader.keys(obj, "case", "case")
    horizon = DEFAULT_HORIZON_YEARS
    if "horizon_years" in obj:
        value = reader.number(obj["horizon_years"], "case", "horizon_years")
        horizon = value if value else DEFAULT_HORIZON_YEARS
    else:
        reader.warn("default_used", key="horizon_years", value=horizon)
    rate = DEFAULT_DISCOUNT_RATE
    if "discount_rate" in obj:
        value = reader.number(obj["discount_rate"], "case", "discount_rate")
        rate = value if value is not None else DEFAULT_DISCOUNT_RATE
    else:
        reader.warn("default_used", key="discount_rate", value=rate)
    if horizon <= 0:
        reader.error("negative", where="case.horizon_years", value=horizon)
        horizon = DEFAULT_HORIZON_YEARS
    return Settings(
        title=reader.text(obj, "title", "case") or "-",
        unit=reader.text(obj, "unit", "case") or "",
        horizon_years=horizon,
        discount_rate=rate,
        budget=reader.quantity(obj.get("budget_per_year"),
                               "case.budget_per_year"),
    )


def _read_components(reader: _Reader, data: dict) -> dict[str, Component]:
    found: dict[str, Component] = {}
    for index, raw in enumerate(reader.listing(data.get("components"),
                                               "components")):
        obj = reader.mapping(raw, f"components[{index}]")
        if obj is None:
            continue
        cid = reader.text(obj, "id", f"components[{index}]", required=True)
        if not cid:
            continue
        if cid in found:
            reader.error("duplicate_id", id=cid)
            continue
        reader.keys(obj, "component", cid)
        ids = tuple(reader.id_list(obj, "evidence", cid))
        for eid in ids:
            if eid not in reader.evidence:
                reader.error("unknown_evidence", where=cid, id=eid)
        found[cid] = Component(id=cid, name=reader.text(obj, "name", cid)
                               or cid, evidence=ids)
    return found


def _decreasing(reader: _Reader, last: Quantity, amount: Quantity,
                where: str) -> bool:
    """累積損失カーブが、前の点より小さくなっていないか（low・base・high）。"""
    for curve in ("low", "base", "high"):
        before, after = getattr(last, curve), getattr(amount, curve)
        if after < before - 1e-9:
            reader.error("points_decreasing", where=where, curve=curve,
                         previous=f"{before:g}", value=f"{after:g}")
            return True
    return False


def _read_impact(reader: _Reader, journey: Journey, obj: dict) -> None:
    impact = obj.get("impact")
    if impact is None:
        return
    where = f"{journey.id}.impact"
    impact = reader.mapping(impact, where) or {}
    reader.keys(impact, "impact", where)
    previous = 0.0
    last: Quantity | None = None
    for index, raw in enumerate(reader.listing(impact.get("points"),
                                               f"{where}.points")):
        point_where = f"{where}.points[{index}]"
        point = reader.mapping(raw, point_where)
        if point is None:
            continue
        if "t_h" not in point:
            reader.error("missing_key", where=point_where, key="t_h")
            continue
        hours = reader.number(point.get("t_h"), point_where, "t_h")
        amount = reader.quantity(point, point_where, "point")
        if hours is None or amount is None:
            continue
        if hours <= previous:
            reader.error("bad_points", where=point_where)
            continue
        if last is not None and _decreasing(reader, last, amount,
                                            point_where):
            continue
        previous = hours
        last = amount
        journey.points.append(ImpactPoint(hours=hours, amount=amount))
    journey.hourly = reader.quantity(impact.get("hourly"), f"{where}.hourly")
    for index, raw in enumerate(reader.listing(impact.get("one_time"),
                                               f"{where}.one_time")):
        item_where = f"{where}.one_time[{index}]"
        item = reader.mapping(raw, item_where)
        if item is None:
            continue
        reader.keys(item, "one_time", item_where)
        if "after_h" not in item:
            reader.error("missing_key", where=item_where, key="after_h")
            continue
        after = reader.number(item.get("after_h"), item_where, "after_h")
        amount = reader.quantity(item.get("amount"), f"{item_where}.amount")
        if after is not None and amount is not None:
            journey.one_time.append(OneTimeCost(
                after_hours=after, amount=amount,
                label=reader.text(item, "label", item_where)))


def _loss_hours(journey: Journey, curve: str, limit: float
                ) -> tuple[float, bool] | None:
    """累積損失カーブの low・base・high のどれかで、limit に達する時間。"""
    points = [(p.hours, getattr(p.amount, curve)) for p in journey.points]
    hourly = getattr(journey.hourly, curve) if journey.hourly else None
    one_time = [(item.after_hours, getattr(item.amount, curve))
                for item in journey.one_time]
    return time_to_reach(points, hourly, one_time, limit)


def _loss_evidence(journey: Journey) -> tuple[str, ...]:
    ids = list(journey.max_loss.evidence)
    for point in journey.points:
        ids += point.amount.evidence
    if journey.hourly:
        ids += journey.hourly.evidence
    for item in journey.one_time:
        ids += item.amount.evidence
    return tuple(dict.fromkeys(ids))


def _apply_loss_tolerance(reader: _Reader, journey: Journey) -> None:
    """金額の許容限界から MAD を求め、時間の MAD と比べて厳しい方を使う。

    式は C-11。
    標準（base）は、基準のカーブが基準の限界に達する時間。短めの値（low）は、
    損失が大きめのカーブ（high）が小さめの限界（low）に達する時間、長めの値
    （high）はその逆。耐性度の確かめには base を使う。
    """
    journey.mad_given = journey.mad
    limit = journey.max_loss
    if limit is None:
        return
    if not journey.has_impact:
        reader.ask("max_loss_needs_impact", journey=journey.id)
        return
    base = _loss_hours(journey, "base", limit.base)
    if base is None:
        reader.warn("max_loss_not_reached", journey=journey.id,
                    limit=f"{limit.base:,.1f}")
        return
    if base[1]:
        reader.warn("max_loss_extrapolated", journey=journey.id,
                    limit=f"{limit.base:,.1f}", hours=f"{base[0]:.2f}")
    values = [base[0]]
    for curve, bound in (("high", limit.low), ("low", limit.high)):
        found = _loss_hours(journey, curve, bound)
        if found is not None:
            values.append(found[0])
    derived = Quantity(low=min(values), base=base[0], high=max(values),
                       evidence=_loss_evidence(journey),
                       where=f"{journey.id}.max_loss")
    given = journey.mad
    if given is not None:
        binding = "max_loss" if derived.base < given.base else \
            "max_downtime_h"
        reader.warn("mad_both", journey=journey.id,
                    given=f"{given.base:g}", derived=f"{derived.base:.2f}",
                    binding=binding)
        if derived.base >= given.base:
            return
    journey.mad = derived
    journey.mad_from_loss = True


def _read_journeys(reader: _Reader, data: dict,
                   components: dict[str, Component]) -> list[Journey]:
    found: list[Journey] = []
    seen: set[str] = set()
    for index, raw in enumerate(reader.listing(data.get("journeys"),
                                               "journeys")):
        obj = reader.mapping(raw, f"journeys[{index}]")
        if obj is None:
            continue
        jid = reader.text(obj, "id", f"journeys[{index}]", required=True)
        if not jid:
            continue
        if jid in seen:
            reader.error("duplicate_id", id=jid)
            continue
        seen.add(jid)
        reader.keys(obj, "journey", jid)
        refs = reader.id_list(obj, "components", jid)
        for cid in refs:
            if cid not in components:
                reader.error("unknown_ref", where=jid, kind="component",
                             id=cid)
        journey = Journey(
            id=jid,
            name=reader.text(obj, "name", jid) or jid,
            critical=reader.boolean(obj, "critical", jid),
            components=[cid for cid in refs if cid in components],
            mad=reader.quantity(obj.get("max_downtime_h"),
                                f"{jid}.max_downtime_h"),
            max_data_loss=reader.quantity(obj.get("max_data_loss_min"),
                                          f"{jid}.max_data_loss_min"),
        )
        _read_impact(reader, journey, obj)
        journey.max_loss = reader.quantity(obj.get("max_loss"),
                                           f"{jid}.max_loss")
        _apply_loss_tolerance(reader, journey)
        found.append(journey)
    return found


def _component_quantities(reader: _Reader, raw: object, where: str,
                          components: dict[str, Component]
                          ) -> dict[str, Quantity]:
    result: dict[str, Quantity] = {}
    if raw is None:
        return result
    obj = reader.mapping(raw, where) or {}
    for cid, value in obj.items():
        if cid not in components:
            reader.error("unknown_ref", where=where, kind="component",
                         id=cid)
            continue
        quantity = reader.quantity(value, f"{where}.{cid}")
        if quantity is not None:
            result[cid] = quantity
    return result


def _read_scenarios(reader: _Reader, data: dict,
                    components: dict[str, Component]) -> list[Scenario]:
    found: list[Scenario] = []
    seen: set[str] = set()
    for index, raw in enumerate(reader.listing(data.get("scenarios"),
                                               "scenarios")):
        obj = reader.mapping(raw, f"scenarios[{index}]")
        if obj is None:
            continue
        sid = reader.text(obj, "id", f"scenarios[{index}]", required=True)
        if not sid:
            continue
        if sid in seen:
            reader.error("duplicate_id", id=sid)
            continue
        seen.add(sid)
        reader.keys(obj, "scenario", sid)
        stype = reader.text(obj, "type", sid) or "other"
        if stype not in SCENARIO_TYPES:
            reader.error("bad_type", id=sid, value=stype)
            stype = "other"
        found.append(Scenario(
            id=sid,
            name=reader.text(obj, "name", sid) or sid,
            type=stype,
            severe=reader.boolean(obj, "severe_but_plausible", sid),
            overhead=reader.quantity(obj.get("overhead_h"),
                                     f"{sid}.overhead_h"),
            frequency=reader.quantity(obj.get("frequency_per_year"),
                                      f"{sid}.frequency_per_year"),
            recovery=_component_quantities(
                reader, obj.get("recovery_h"), f"{sid}.recovery_h",
                components),
            data_loss=_component_quantities(
                reader, obj.get("data_loss_min"), f"{sid}.data_loss_min",
                components),
        ))
    return found


def _read_weaknesses(reader: _Reader, data: dict,
                     components: dict[str, Component],
                     scenario_ids: set[str]) -> list[Weakness]:
    found: list[Weakness] = []
    seen: set[str] = set()
    for index, raw in enumerate(reader.listing(data.get("weaknesses"),
                                               "weaknesses")):
        obj = reader.mapping(raw, f"weaknesses[{index}]")
        if obj is None:
            continue
        wid = reader.text(obj, "id", f"weaknesses[{index}]", required=True)
        if not wid:
            continue
        if wid in seen:
            reader.error("duplicate_id", id=wid)
            continue
        seen.add(wid)
        reader.keys(obj, "weakness", wid)
        cid = reader.text(obj, "component", wid, required=True)
        if cid and cid not in components:
            reader.error("unknown_ref", where=wid, kind="component", id=cid)
        sid = reader.text(obj, "scenario", wid) or None
        if sid and sid not in scenario_ids:
            reader.error("unknown_ref", where=wid, kind="scenario", id=sid)
        stype = reader.text(obj, "scenario_type", wid) or None
        if stype and stype not in SCENARIO_TYPES:
            reader.error("bad_type", id=wid, value=stype)
        ids = reader.evidence_ids(obj, wid) or ()
        if ids:
            reader.usable(ids, wid)
        found.append(Weakness(
            id=wid, component=cid, scenario=sid, scenario_type=stype,
            category=reader.text(obj, "category", wid) or "-",
            severity=reader.text(obj, "severity", wid) or "-",
            summary=reader.text(obj, "summary", wid) or "-",
            evidence=ids,
            ref=reader.text(obj, "ref", wid),
        ))
    return found


def _check_effect(reader: _Reader, effect: Effect, where: str,
                  scenario: Scenario) -> None:
    """効果を当てはめる今の値が、シナリオにあるかを確かめる（C-01）。

    対策の値は、シナリオにある今の値と比べて小さいときだけ置き換わる。
    今の値がないと、その効果は計算に入らない。AZ・リージョンのシナリオでは
    質問（partial_recovery）が出るが、ほかの型では出ないので、ここで知らせる。
    """
    if effect.recovery and effect.component not in scenario.recovery:
        reader.warn("effect_no_current_recovery",
                    where=f"{where}.recovery_h", scenario=scenario.id,
                    component=effect.component)
    if effect.data_loss and effect.component not in scenario.data_loss:
        reader.warn("effect_no_current_data",
                    where=f"{where}.data_loss_min", scenario=scenario.id,
                    component=effect.component)


def _effect_journeys(reader: _Reader, item: dict, where: str,
                     journey_ids: set[str]) -> tuple[str, ...]:
    ids = reader.id_list(item, "journeys", where)
    for jid in ids:
        if jid not in journey_ids:
            reader.error("unknown_ref", where=where, kind="journey", id=jid)
    return tuple(jid for jid in ids if jid in journey_ids)


def _read_effects(reader: _Reader, obj: dict, mid: str,
                  components: dict[str, Component],
                  scenarios: dict[str, Scenario],
                  journey_ids: set[str]) -> list[Effect]:
    effects: list[Effect] = []
    for index, raw in enumerate(reader.listing(obj.get("effects"),
                                               f"{mid}.effects")):
        where = f"{mid}.effects[{index}]"
        item = reader.mapping(raw, where)
        if item is None:
            continue
        reader.keys(item, "effect", where)
        sid = reader.text(item, "scenario", where, required=True)
        if sid and sid not in scenarios:
            reader.error("unknown_ref", where=where, kind="scenario", id=sid)
            continue
        cid = reader.text(item, "component", where) or None
        if cid and cid not in components:
            reader.error("unknown_ref", where=where, kind="component",
                         id=cid)
            continue
        effect = Effect(
            scenario=sid, component=cid,
            recovery=reader.quantity(item.get("recovery_h"),
                                     f"{where}.recovery_h"),
            overhead=reader.quantity(item.get("overhead_h"),
                                     f"{where}.overhead_h"),
            data_loss=reader.quantity(item.get("data_loss_min"),
                                      f"{where}.data_loss_min"),
            journeys=_effect_journeys(reader, item, where, journey_ids),
        )
        if effect.journeys and "overhead_h" not in item:
            reader.warn("effect_journeys_unused", where=where)
        if (effect.recovery or effect.data_loss) and not cid:
            reader.error("missing_key", where=where, key="component")
            continue
        if effect.recovery or effect.overhead or effect.data_loss:
            if sid:
                _check_effect(reader, effect, where, scenarios[sid])
            effects.append(effect)
    return effects


def _read_cost(reader: _Reader, obj: dict, mid: str) -> Cost | None:
    raw = obj.get("cost")
    if raw is None or (isinstance(raw, str) and raw.strip() in _NULLS):
        return None
    cost_obj = reader.mapping(raw, f"{mid}.cost") or {}
    reader.keys(cost_obj, "cost", f"{mid}.cost")
    parts = {}
    for key in ("one_time", "annual_infra", "annual_ops"):
        parts[key] = reader.quantity(cost_obj.get(key), f"{mid}.cost.{key}")
    if not any(parts.values()):
        return None
    missing = [key for key, value in parts.items() if value is None]
    if missing:
        reader.warn("cost_part_missing", measure=mid,
                    parts=", ".join(missing))
    return Cost(one_time=parts["one_time"],
                annual_infra=parts["annual_infra"],
                annual_ops=parts["annual_ops"], missing=missing)


def _read_measures(reader: _Reader, data: dict,
                   components: dict[str, Component],
                   scenarios: dict[str, Scenario],
                   weakness_ids: set[str],
                   journey_ids: set[str]) -> list[Measure]:
    found: list[Measure] = []
    seen: set[str] = set()
    raw_items = reader.listing(data.get("measures"), "measures")
    for index, raw in enumerate(raw_items):
        obj = reader.mapping(raw, f"measures[{index}]")
        if obj is None:
            continue
        mid = reader.text(obj, "id", f"measures[{index}]", required=True)
        if not mid:
            continue
        if mid in seen:
            reader.error("duplicate_id", id=mid)
            continue
        seen.add(mid)
        reader.keys(obj, "measure", mid)
        addresses = reader.id_list(obj, "addresses", mid)
        for wid in addresses:
            if wid not in weakness_ids:
                reader.error("unknown_ref", where=mid, kind="weakness",
                             id=wid)
        mandatory = reader.boolean(obj, "mandatory", mid)
        reason = reader.text(obj, "mandatory_reason", mid)
        if mandatory and not reason:
            reader.error("missing_key", where=mid, key="mandatory_reason")
        found.append(Measure(
            id=mid,
            name=reader.text(obj, "name", mid) or mid,
            addresses=addresses,
            effects=_read_effects(reader, obj, mid, components,
                                  scenarios, journey_ids),
            cost=_read_cost(reader, obj, mid),
            mandatory=mandatory,
            mandatory_reason=reason,
            excludes=reader.id_list(obj, "excludes", mid),
            requires=reader.id_list(obj, "requires", mid),
        ))
    known = {m.id for m in found}
    for measure in found:
        for other in measure.excludes + measure.requires:
            if other not in known:
                reader.error("unknown_ref", where=measure.id,
                             kind="measure", id=other)
    return found


def read_case(data: object) -> Case:
    """辞書からケースを作る。問題は Case.issues に入る。"""
    reader = _Reader()
    root = reader.mapping(data, "(file)") or {}
    reader.keys(root, "root", "(file)")
    version = root.get("schema_version")
    if str(version).strip() != str(SUPPORTED_SCHEMA):
        reader.error("schema_version", value=version)
    reader.read_evidence(reader.listing(root.get("evidence"), "evidence"))
    settings = _read_settings(reader, root)
    components = _read_components(reader, root)
    journeys = _read_journeys(reader, root, components)
    scenarios = _read_scenarios(reader, root, components)
    scenario_ids = {s.id for s in scenarios}
    weaknesses = _read_weaknesses(reader, root, components, scenario_ids)
    measures = _read_measures(reader, root, components,
                              {s.id: s for s in scenarios},
                              {w.id for w in weaknesses},
                              {j.id for j in journeys})
    reader.estimated_questions()
    return Case(settings=settings, evidence=reader.evidence,
                components=components, journeys=journeys,
                scenarios=scenarios, weaknesses=weaknesses,
                measures=measures, issues=reader.issues)
