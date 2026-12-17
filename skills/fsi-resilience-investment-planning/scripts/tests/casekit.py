"""テストで使うケースを作る道具。"""

import copy
from pathlib import Path

from resinv.analysis import Analysis, analyze
from resinv.caseio import load
from resinv.model import Case, read_case

SKILL_DIR = Path(__file__).resolve().parents[2]
SAMPLE = SKILL_DIR / "assets" / "examples" / "sample-payments.case.yaml"


def q(value: float, low: float | None = None, high: float | None = None,
      evidence: str = "E-1") -> dict:
    """根拠つきの数値。low と high を渡すと幅を持つ。"""
    if low is None and high is None:
        return {"value": value, "evidence": [evidence]}
    return {"low": value if low is None else low, "base": value,
            "high": value if high is None else high,
            "evidence": [evidence]}


def minimal() -> dict:
    """L4 まで計算できる、いちばん小さいケース。

    S-1 の今の停止時間は 0.5 + 4 = 4.5 時間で、MAD の 2 時間を超える。
    M-1 で app を 0.1 時間にすると 0.5 + 1 = 1.5 時間になる。
    """
    return {
        "schema_version": 1,
        "case": {"title": "test", "unit": "万円", "horizon_years": 5,
                 "discount_rate": 0},
        "evidence": [{"id": "E-1", "kind": "B", "source": "doc"}],
        "components": [{"id": "app"}, {"id": "db"}],
        "journeys": [{
            "id": "J-1", "name": "journey", "critical": True,
            "components": ["app", "db"], "max_downtime_h": q(2),
            "impact": {"points": [
                {"t_h": 1, "value": 100, "evidence": ["E-1"]},
                {"t_h": 10, "value": 1000, "evidence": ["E-1"]}]},
        }],
        "scenarios": [{
            "id": "S-1", "name": "az", "type": "az",
            "severe_but_plausible": True, "overhead_h": q(0.5),
            "frequency_per_year": q(0.1),
            "recovery_h": {"app": q(4), "db": q(1)},
        }],
        "weaknesses": [],
        "measures": [{
            "id": "M-1", "name": "multi-az app",
            "effects": [{"scenario": "S-1", "component": "app",
                         "recovery_h": q(0.1)}],
            "cost": {"one_time": q(0), "annual_infra": q(10),
                     "annual_ops": q(0)},
        }],
    }


def sample_data() -> dict:
    """架空の決済サービスの例（assets/examples）の中身。"""
    loaded = load(SAMPLE)
    if loaded.error is not None:
        raise RuntimeError(f"cannot read the sample case: {loaded.error}")
    return copy.deepcopy(loaded.data)


def run(data: object) -> tuple[Case, Analysis]:
    case = read_case(data)
    return case, analyze(case)


def issue_keys(case: Case, level: str | None = None) -> list[str]:
    return [i.key for i in case.issues if level in (None, i.level)]


def measure_row(result: Analysis, measure_id: str):
    return next(row for row in result.measures if row.measure == measure_id)
