#!/usr/bin/env python3
"""Compute resiliency scores from a per-item assessment.

This script is the single source of truth for the scoring arithmetic. The
skill's prose (SKILL.md, references/scoring-rubric.md) must NOT restate any
formula: two copies of the arithmetic is what made earlier versions of this
skill non-deterministic.

The agent's job is to decide one verdict per item with evidence. This script
does the counting.

    yes / no          -> counted in the denominator
    unknown           -> NOT asked yet; excluded from the denominator
    n/a               -> structurally not applicable; excluded

    denominator = yes + no
    rate        = yes / denominator
    base        = 1 + floor(rate * 4 + 0.5)
    adjusted    = clamp(base + adjustment, 1, 5)
    coverage    = denominator / (item_count - n/a)

An axis whose denominator is below MIN_DENOMINATOR is reported as unscored
("?") rather than given a base score, so that a single YES cannot produce a 5.

Scoring is suppressed entirely when the assessment was built from IaC alone:
only 12 of the 30 items are decidable from IaC, so every axis would be "?".
The first pass therefore returns coverage and a list of the documents and
interview answers still needed.

Usage:
    uv run --project <skill>/scripts <skill>/scripts/compute_score.py \\
        --input assessment.json --output scores.json
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from typing import Any, Optional

SCHEMA_VERSION = 2

# Minimum number of decided items (yes + no) required before an axis is scored.
MIN_DENOMINATOR = 4

# Maximum number of unscored axes tolerated before the overall score is withheld.
MAX_UNSCORED_AXES_FOR_OVERALL = 1

VERDICTS = ("yes", "no", "unknown", "n/a")
INPUT_KINDS = ("iac", "documents", "interview")
ADJUSTMENT_VALUES = (-1, 0, 1)
TIERS = (1, 2, 3, 4)

# Fields copied verbatim from the assessment into scores.json. They are not used
# in the scoring; generate_radar_chart.py reads them from the output so that the
# whole pipeline consumes one file.
PASSTHROUGH_FIELDS = ("assessment_date", "tier", "nfr", "targets")

# Axis order is the report order; it is also the radar chart vertex order.
AXES: dict[str, str] = {
    "R": "Redundancy",
    "C": "Sufficient capacity",
    "T": "Timely output",
    "Cor": "Correct output",
    "F": "Fault isolation",
    "Rec": "Recoverability",
}

# Item registry. See SKILL.md for the judgement criteria behind each id.
#   doc_existence: the item asks whether a document or record exists. Once the
#       interview has been held, "not produced" is a NO, not an unknown.
#   iac_only: the item is decidable from IaC alone.
ITEMS: tuple[dict[str, Any], ...] = (
    {"id": "R1", "axis": "R", "iac_only": True, "doc_existence": False},
    {"id": "R2", "axis": "R", "iac_only": True, "doc_existence": False},
    {"id": "R3", "axis": "R", "iac_only": False, "doc_existence": False},
    {"id": "R4", "axis": "R", "iac_only": False, "doc_existence": True},
    {"id": "R5", "axis": "R", "iac_only": False, "doc_existence": False},
    {"id": "C1", "axis": "C", "iac_only": False, "doc_existence": False},
    {"id": "C2", "axis": "C", "iac_only": True, "doc_existence": False},
    {"id": "C3", "axis": "C", "iac_only": True, "doc_existence": False},
    {"id": "C4", "axis": "C", "iac_only": True, "doc_existence": False},
    {"id": "C5", "axis": "C", "iac_only": False, "doc_existence": False},
    {"id": "C6", "axis": "C", "iac_only": False, "doc_existence": True},
    {"id": "C7", "axis": "C", "iac_only": False, "doc_existence": True},
    {"id": "T1", "axis": "T", "iac_only": False, "doc_existence": False},
    {"id": "T2", "axis": "T", "iac_only": True, "doc_existence": False},
    {"id": "T3", "axis": "T", "iac_only": False, "doc_existence": False},
    {"id": "T4", "axis": "T", "iac_only": False, "doc_existence": True},
    {"id": "Cor1", "axis": "Cor", "iac_only": True, "doc_existence": False},
    {"id": "Cor2", "axis": "Cor", "iac_only": True, "doc_existence": False},
    {"id": "Cor3", "axis": "Cor", "iac_only": False, "doc_existence": True},
    {"id": "Cor4", "axis": "Cor", "iac_only": False, "doc_existence": False},
    {"id": "F1", "axis": "F", "iac_only": False, "doc_existence": True},
    {"id": "F2", "axis": "F", "iac_only": True, "doc_existence": False},
    {"id": "F3", "axis": "F", "iac_only": False, "doc_existence": False},
    {"id": "F4", "axis": "F", "iac_only": True, "doc_existence": False},
    {"id": "F5", "axis": "F", "iac_only": False, "doc_existence": False},
    {"id": "Rec1", "axis": "Rec", "iac_only": True, "doc_existence": False},
    {"id": "Rec2", "axis": "Rec", "iac_only": True, "doc_existence": False},
    {"id": "Rec3", "axis": "Rec", "iac_only": False, "doc_existence": True},
    {"id": "Rec4", "axis": "Rec", "iac_only": False, "doc_existence": True},
    {"id": "Rec5", "axis": "Rec", "iac_only": False, "doc_existence": True},
)

ITEMS_BY_ID: dict[str, dict[str, Any]] = {item["id"]: item for item in ITEMS}

ITEM_COUNT_BY_AXIS: dict[str, int] = {
    axis: sum(1 for item in ITEMS if item["axis"] == axis) for axis in AXES
}

# Overall score bands. Kept here rather than in prose for the same reason as
# the arithmetic: one definition only.
LEVEL_BANDS: tuple[tuple[float, str], ...] = (
    (4.5, "Excellent"),
    (3.5, "Good"),
    (2.5, "Moderate"),
    (1.5, "Poor"),
    (0.0, "Critical"),
)


class AssessmentError(Exception):
    """Raised when the assessment cannot be scored as written."""


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


def validate(assessment: dict[str, Any]) -> None:
    """Reject an assessment that cannot be scored, with the reason.

    Failing loudly is deliberate. A silently defaulted verdict or a missing
    item would show up as a plausible score with no way for the reader to
    tell that it was guessed.
    """
    errors: list[str] = []

    inputs = assessment.get("inputs")
    if not isinstance(inputs, list) or not inputs:
        errors.append("'inputs' must be a non-empty list of " + repr(list(INPUT_KINDS)))
    else:
        unknown_kinds = [k for k in inputs if k not in INPUT_KINDS]
        if unknown_kinds:
            errors.append(f"unknown input kinds: {unknown_kinds}; allowed: {list(INPUT_KINDS)}")

    items = assessment.get("items")
    if not isinstance(items, list):
        raise AssessmentError("'items' must be a list of 30 item verdicts")

    seen: dict[str, int] = {}
    for index, item in enumerate(items):
        where = f"items[{index}]"
        item_id = item.get("id")
        if item_id not in ITEMS_BY_ID:
            errors.append(f"{where}: unknown id {item_id!r}")
            continue
        seen[item_id] = seen.get(item_id, 0) + 1

        expected_axis = ITEMS_BY_ID[item_id]["axis"]
        if item.get("axis") != expected_axis:
            errors.append(
                f"{where} ({item_id}): axis is {item.get('axis')!r}, expected {expected_axis!r}"
            )

        verdict = item.get("verdict")
        if verdict not in VERDICTS:
            errors.append(
                f"{where} ({item_id}): verdict {verdict!r} is not one of {list(VERDICTS)}"
            )
        elif verdict == "unknown" and not str(item.get("missing") or "").strip():
            errors.append(
                f"{where} ({item_id}): verdict 'unknown' requires 'missing' — name the document "
                "or the interview answer needed to decide it"
            )

    duplicates = sorted(item_id for item_id, count in seen.items() if count > 1)
    if duplicates:
        errors.append(f"duplicate items: {duplicates}")

    absent = [item["id"] for item in ITEMS if item["id"] not in seen]
    if absent:
        errors.append(f"missing items ({len(absent)} of {len(ITEMS)}): {absent}")

    errors.extend(_validate_adjustments(assessment.get("adjustments") or {}))
    errors.extend(_validate_interview_completeness(inputs, items))
    errors.extend(_validate_chart_metadata(assessment))

    if errors:
        raise AssessmentError("\n".join(f"- {message}" for message in errors))


def _validate_adjustments(adjustments: Any) -> list[str]:
    if not isinstance(adjustments, dict):
        return ["'adjustments' must be an object keyed by axis"]

    errors: list[str] = []
    for axis, adjustment in adjustments.items():
        if axis not in AXES:
            errors.append(f"adjustments: unknown axis {axis!r}; allowed: {list(AXES)}")
            continue
        if not isinstance(adjustment, dict):
            errors.append(f"adjustments.{axis}: must be an object with 'value' and 'rationale'")
            continue
        value = adjustment.get("value")
        if value not in ADJUSTMENT_VALUES:
            errors.append(
                f"adjustments.{axis}: value {value!r} is not one of {list(ADJUSTMENT_VALUES)}"
            )
        elif value != 0 and not str(adjustment.get("rationale") or "").strip():
            errors.append(f"adjustments.{axis}: a non-zero adjustment requires a 'rationale'")
    return errors


def _validate_chart_metadata(assessment: dict[str, Any]) -> list[str]:
    """Check the optional fields that are passed through for the radar chart.

    tier / nfr / targets / assessment_date belong to the assessment because that
    is the agent-authored file. Carrying them through to scores.json keeps the
    chart generator reading one file, and keeps anyone from hand-editing the
    generated one.
    """
    errors: list[str] = []

    # A bare `tier not in TIERS` would accept True (== 1) and 2.0 (== 2), and
    # the chart's tier lookup would then silently resolve True to tier 1.
    tier = assessment.get("tier")
    if tier is not None and (
        not isinstance(tier, int) or isinstance(tier, bool) or tier not in TIERS
    ):
        errors.append(f"'tier' is {tier!r}; allowed: {list(TIERS)}")

    nfr = assessment.get("nfr")
    if nfr is not None and not isinstance(nfr, dict):
        errors.append("'nfr' must be an object")

    targets = assessment.get("targets")
    if targets is not None:
        if not isinstance(targets, dict):
            errors.append("'targets' must be an object keyed by axis")
        else:
            for axis, value in targets.items():
                if axis not in AXES:
                    errors.append(f"targets: unknown axis {axis!r}; allowed: {list(AXES)}")
                elif not isinstance(value, int) or isinstance(value, bool) or not 1 <= value <= 5:
                    errors.append(f"targets.{axis}: {value!r} is not an integer in 1..5")
    return errors


def _validate_interview_completeness(inputs: Any, items: Any) -> list[str]:
    """Once the interview is held, document-existence items cannot stay unknown.

    An undocumented recovery procedure is a finding, not a gap in our data.
    Leaving these items as 'unknown' would drop them out of the denominator and
    hide the very defect the item exists to catch.
    """
    if not isinstance(inputs, list) or "interview" not in inputs:
        return []

    stale = [
        item.get("id")
        for item in items
        if isinstance(item, dict)
        and item.get("verdict") == "unknown"
        and ITEMS_BY_ID.get(str(item.get("id")), {}).get("doc_existence")
    ]
    if not stale:
        return []
    return [
        "'inputs' includes 'interview' but these document-existence items are still "
        f"'unknown': {stale}. If it was asked for and not produced, the verdict is 'no'."
    ]


# ---------------------------------------------------------------------------
# Arithmetic
# ---------------------------------------------------------------------------


def base_score(yes: int, no: int) -> Optional[int]:
    """Return the base score for an axis, or None when too little is decided.

    floor(x + 0.5) rather than round(): Python's round() is banker's rounding,
    which sends rate 0.5 (a 1-point difference) the counter-intuitive way.
    """
    denominator = yes + no
    if denominator < MIN_DENOMINATOR:
        return None
    rate = yes / denominator
    return 1 + math.floor(rate * 4 + 0.5)


def clamp(value: int, low: int = 1, high: int = 5) -> int:
    return max(low, min(high, value))


def level_for(overall: float) -> str:
    for threshold, label in LEVEL_BANDS:
        if overall >= threshold:
            return label
    return LEVEL_BANDS[-1][1]


# ---------------------------------------------------------------------------
# Scoring
# ---------------------------------------------------------------------------


def compute(assessment: dict[str, Any]) -> dict[str, Any]:
    """Score a validated assessment. Call validate() first."""
    inputs = list(assessment["inputs"])
    items = assessment["items"]
    adjustments = assessment.get("adjustments") or {}

    # IaC alone decides 12 of 30 items, so every axis would fall below
    # MIN_DENOMINATOR. Report what is missing instead of a misleading score.
    scoring_suppressed = not ({"documents", "interview"} & set(inputs))

    verdicts = {item["id"]: item["verdict"] for item in items}
    missing_evidence = [
        {"id": item["id"], "axis": item["axis"], "missing": item["missing"]}
        for item in items
        if item["verdict"] == "unknown"
    ]
    missing_evidence.sort(key=lambda entry: (list(AXES).index(entry["axis"]), entry["id"]))

    axes: dict[str, Any] = {}
    for axis in AXES:
        axis_ids = [item["id"] for item in ITEMS if item["axis"] == axis]
        counts = {verdict: 0 for verdict in VERDICTS}
        for item_id in axis_ids:
            counts[verdicts[item_id]] += 1

        yes, no = counts["yes"], counts["no"]
        na = counts["n/a"]
        denominator = yes + no
        applicable = ITEM_COUNT_BY_AXIS[axis] - na

        axis_result: dict[str, Any] = {
            "name": AXES[axis],
            "yes": yes,
            "no": no,
            "unknown": counts["unknown"],
            "na": na,
            "denominator": denominator,
            "coverage": round(denominator / applicable, 2) if applicable else None,
        }

        if scoring_suppressed:
            axes[axis] = axis_result
            continue

        base = base_score(yes, no)
        adjustment = adjustments.get(axis) or {}
        adjustment_value = adjustment.get("value", 0)

        axis_result.update(
            {
                "rate": round(yes / denominator, 2) if denominator else None,
                "base": base,
                "adjustment": adjustment_value,
                "rationale": adjustment.get("rationale", ""),
                "adjusted": clamp(base + adjustment_value) if base is not None else None,
                "flag": None if base is not None else "?",
            }
        )
        axes[axis] = axis_result

    result: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "workload": assessment.get("workload", ""),
        "inputs": inputs,
        "scoring_suppressed": scoring_suppressed,
        "axes": axes,
        "missing_evidence": missing_evidence,
    }
    result.update(_overall(axes, scoring_suppressed))
    for field in PASSTHROUGH_FIELDS:
        if field in assessment:
            result[field] = assessment[field]
    return result


def _overall(axes: dict[str, Any], scoring_suppressed: bool) -> dict[str, Any]:
    total_denominator = sum(axis["denominator"] for axis in axes.values())
    total_applicable = sum(ITEM_COUNT_BY_AXIS[key] - axes[key]["na"] for key in axes)
    overall_coverage = (
        round(total_denominator / total_applicable, 2) if total_applicable else None
    )

    if scoring_suppressed:
        return {
            "overall_score": None,
            "overall_level": None,
            "overall_coverage": overall_coverage,
            "excluded_axes": list(axes),
            "radar_renderable": False,
        }

    scored = [key for key in axes if axes[key].get("adjusted") is not None]
    excluded = [key for key in axes if key not in scored]

    # A radar polygon drawn over unscored axes reads as a low score rather
    # than as absent data, so it is only drawn when all six axes are scored.
    radar_renderable = not excluded

    if len(excluded) > MAX_UNSCORED_AXES_FOR_OVERALL or not scored:
        overall_score: Optional[float] = None
        overall_level: Optional[str] = None
    else:
        overall_score = round(sum(axes[key]["adjusted"] for key in scored) / len(scored), 1)
        overall_level = level_for(overall_score)

    return {
        "overall_score": overall_score,
        "overall_level": overall_level,
        "overall_coverage": overall_coverage,
        "excluded_axes": excluded,
        "radar_renderable": radar_renderable,
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _summary(result: dict[str, Any]) -> str:
    lines: list[str] = []
    workload = result["workload"] or "Workload"

    if result["scoring_suppressed"]:
        lines.append(
            f"⚠️  {workload} — scoring suppressed: inputs are {result['inputs']}. "
            "Add documents and/or interview answers for a score."
        )
    else:
        score = result["overall_score"]
        headline = f"{score}/5.0 ({result['overall_level']})" if score is not None else "not scored"
        lines.append(f"📊 {workload} — Overall: {headline}")

    coverage = result["overall_coverage"]
    lines.append(f"    coverage: {coverage if coverage is not None else 'n/a'}")

    for axis, values in result["axes"].items():
        adjusted = values.get("adjusted")
        shown = adjusted if adjusted is not None else "?"
        lines.append(
            f"    {axis:<4} {shown}  "
            f"(yes {values['yes']} / no {values['no']} / unknown {values['unknown']} "
            f"/ n/a {values['na']}, coverage {values['coverage']})"
        )

    if result["excluded_axes"]:
        lines.append(f"    unscored axes: {result['excluded_axes']}")
    if result["missing_evidence"]:
        lines.append(f"    evidence still needed: {len(result['missing_evidence'])} item(s)")
    if not result["radar_renderable"]:
        lines.append("    radar chart: not drawn (all six axes must be scored)")

    return "\n".join(lines)


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Compute resiliency scores from a per-item assessment"
    )
    parser.add_argument("--input", "-i", required=True, help="Path to assessment.json")
    parser.add_argument(
        "--output", "-o", help="Path to write scores.json (default: stdout)"
    )
    args = parser.parse_args(argv)

    try:
        with open(args.input, encoding="utf-8") as handle:
            assessment = json.load(handle)
    except (OSError, json.JSONDecodeError) as exc:
        print(f"ERROR: cannot read {args.input}: {exc}", file=sys.stderr)
        return 2

    try:
        validate(assessment)
    except AssessmentError as exc:
        print(f"ERROR: {args.input} cannot be scored as written:\n{exc}", file=sys.stderr)
        return 1

    result = compute(assessment)
    payload = json.dumps(result, ensure_ascii=False, indent=2)

    if args.output:
        with open(args.output, "w", encoding="utf-8") as handle:
            handle.write(payload + "\n")
        print(f"✅ scores written: {args.output}", file=sys.stderr)
    else:
        print(payload)

    print(_summary(result), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
