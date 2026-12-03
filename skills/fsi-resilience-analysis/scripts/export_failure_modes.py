#!/usr/bin/env python3
"""Export the high-RPN failure modes as JSON, for use as exercise material.

Step 4 of the skill produces the failure modes and Step 5 scores each one on
severity, occurrence and detection. This script turns those judgements into a
ranked JSON list. It is the single source of truth for the RPN arithmetic and
for the priority bands, for the same reason as compute_score.py: a second copy
in prose drifts.

    rpn      = severity x occurrence x detection      (each 1..5, so 1..125)
    priority = High    when rpn >= --high-threshold   (default 60)
               Medium  when rpn >= --medium-threshold (default 30)
               Low     when rpn >= --low-threshold    (default 15)
               Minimal otherwise

The thresholds are adjustable because a bank and an internal tool do not share
a risk appetite; references/prioritization-rubric.md gives the tuning guidance.

A failure mode may carry an `escalate` object, which raises its priority with a
recorded reason — the rubric's severity-correction rule (safety of life, data
breach, financial crime, regulatory breach, contractual SLA penalty) is applied
this way. The reason is mandatory, so an escalation is always explainable.

The output is a self-contained file. It is written for a human to read
alongside the report, and as material for planning a game day or a chaos
experiment. **No downstream tool is assumed to consume it**: nothing outside
this skill is required to change for the export to be useful.

Usage:
    uv run --project <skill>/scripts <skill>/scripts/export_failure_modes.py \\
        --input failure-modes.json --output high-rpn-failure-modes.json
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any, Optional

SCHEMA_VERSION = 1

# Priority bands. references/prioritization-rubric.md documents the tuning
# guidance; these are the defaults it recommends.
DEFAULT_HIGH = 60
DEFAULT_MEDIUM = 30
DEFAULT_LOW = 15

SCORE_RANGE = (1, 5)
SCORE_FIELDS = ("severity", "occurrence", "detection")
PRIORITIES = ("High", "Medium", "Low", "Minimal")

# The five SEEMS categories, and the score axis each one feeds. S and E each
# appear twice in "SEEMS", so the keys spell the category out rather than
# reusing the letter.
CATEGORIES: dict[str, dict[str, str]] = {
    "spof": {"code": "S", "label": "Single point of failure", "axis": "R"},
    "excessive_load": {"code": "E", "label": "Excessive load", "axis": "C"},
    "excessive_latency": {"code": "E", "label": "Excessive latency", "axis": "T"},
    "misconfiguration": {"code": "M", "label": "Misconfiguration and bugs", "axis": "Cor"},
    "shared_fate": {"code": "S", "label": "Shared fate", "axis": "F"},
}

REQUIRED_FIELDS = ("id", "component", "category", "failure")

# Fields copied through to the export when present. Everything here is the
# agent's prose; the script neither invents nor rewrites any of it.
OPTIONAL_FIELDS = ("user_story", "causes", "impact", "mitigations", "detected_by", "axis_note")

PASSTHROUGH_FIELDS = ("workload", "assessment_date", "user_story")


class FailureModeError(Exception):
    """Raised when the failure-mode list cannot be exported as written."""


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


def validate(document: dict[str, Any]) -> None:
    """Reject a failure-mode list that cannot be ranked, with the reason.

    Ranking a list with a guessed severity would produce a plausible order that
    nobody could trace back to a judgement, so every field is required to be
    present and in range.
    """
    if not isinstance(document, dict):
        raise FailureModeError("the top level must be an object with 'failure_modes'")

    modes = document.get("failure_modes")
    if not isinstance(modes, list) or not modes:
        raise FailureModeError("'failure_modes' must be a non-empty list")

    errors: list[str] = []
    seen: dict[str, int] = {}

    for index, mode in enumerate(modes):
        where = f"failure_modes[{index}]"
        if not isinstance(mode, dict):
            errors.append(f"{where}: must be an object")
            continue

        for field in REQUIRED_FIELDS:
            if not str(mode.get(field) or "").strip():
                errors.append(f"{where}: '{field}' is required")

        mode_id = str(mode.get("id") or "").strip()
        if mode_id:
            seen[mode_id] = seen.get(mode_id, 0) + 1

        category = mode.get("category")
        if category is not None and category not in CATEGORIES:
            errors.append(
                f"{where} ({mode_id or '?'}): category {category!r} is not one of "
                f"{list(CATEGORIES)}"
            )

        errors.extend(_validate_scores(mode, where, mode_id))
        errors.extend(_validate_escalation(mode.get("escalate"), where, mode_id))

    duplicates = sorted(mode_id for mode_id, count in seen.items() if count > 1)
    if duplicates:
        errors.append(f"duplicate ids: {duplicates}")

    if errors:
        raise FailureModeError("\n".join(f"- {message}" for message in errors))


def _validate_scores(mode: dict[str, Any], where: str, mode_id: str) -> list[str]:
    low, high = SCORE_RANGE
    errors: list[str] = []
    for field in SCORE_FIELDS:
        value = mode.get(field)
        # `isinstance(True, int)` is True, and True would silently score as 1.
        if not isinstance(value, int) or isinstance(value, bool) or not low <= value <= high:
            errors.append(
                f"{where} ({mode_id or '?'}): '{field}' is {value!r}; "
                f"expected an integer in {low}..{high}"
            )
    return errors


def _validate_escalation(escalate: Any, where: str, mode_id: str) -> list[str]:
    if escalate is None:
        return []
    if not isinstance(escalate, dict):
        return [f"{where} ({mode_id or '?'}): 'escalate' must be an object with 'to' and 'reason'"]

    errors: list[str] = []
    target = escalate.get("to")
    if target not in PRIORITIES:
        errors.append(
            f"{where} ({mode_id or '?'}): escalate.to is {target!r}; allowed: {list(PRIORITIES)}"
        )
    if not str(escalate.get("reason") or "").strip():
        errors.append(
            f"{where} ({mode_id or '?'}): an escalation requires a 'reason' — name the rule "
            "or the condition that raises it"
        )
    return errors


# ---------------------------------------------------------------------------
# Arithmetic
# ---------------------------------------------------------------------------


class Thresholds:
    """The RPN boundaries between the four priority bands."""

    def __init__(self, high: int = DEFAULT_HIGH, medium: int = DEFAULT_MEDIUM,
                 low: int = DEFAULT_LOW) -> None:
        if not high > medium > low:
            raise FailureModeError(
                f"thresholds must decrease: high ({high}) > medium ({medium}) > low ({low})"
            )
        self.high = high
        self.medium = medium
        self.low = low

    def band(self, rpn: int) -> str:
        if rpn >= self.high:
            return "High"
        if rpn >= self.medium:
            return "Medium"
        if rpn >= self.low:
            return "Low"
        return "Minimal"

    def as_dict(self) -> dict[str, int]:
        return {"high": self.high, "medium": self.medium, "low": self.low}


def rpn_for(mode: dict[str, Any]) -> int:
    return int(mode["severity"]) * int(mode["occurrence"]) * int(mode["detection"])


def rank(mode: dict[str, Any], thresholds: Thresholds) -> dict[str, Any]:
    """Return one export entry: the agent's fields, plus rpn and priority."""
    rpn = rpn_for(mode)
    computed = thresholds.band(rpn)
    escalate = mode.get("escalate")

    priority = computed
    escalation: Optional[dict[str, Any]] = None
    if isinstance(escalate, dict):
        target = escalate["to"]
        # An escalation raises the priority; it never lowers one.
        if PRIORITIES.index(target) < PRIORITIES.index(computed):
            priority = target
            escalation = {"from": computed, "to": target, "reason": escalate["reason"]}
        else:
            escalation = {"from": computed, "to": computed, "reason": escalate["reason"],
                          "applied": False}

    category = CATEGORIES[mode["category"]]
    entry: dict[str, Any] = {
        "id": mode["id"],
        "component": mode["component"],
        "category": mode["category"],
        "seems_code": category["code"],
        "category_label": category["label"],
        "axis": category["axis"],
        "failure": mode["failure"],
        "severity": mode["severity"],
        "occurrence": mode["occurrence"],
        "detection": mode["detection"],
        "rpn": rpn,
        "priority": priority,
        "escalation": escalation,
    }
    for field in OPTIONAL_FIELDS:
        if field in mode:
            entry[field] = mode[field]
    return entry


def _was_escalated(entry: dict[str, Any]) -> bool:
    """True when an escalation actually raised this entry's priority."""
    escalation = entry.get("escalation")
    return isinstance(escalation, dict) and escalation.get("applied") is not False


def export(
    document: dict[str, Any],
    thresholds: Optional[Thresholds] = None,
    min_rpn: Optional[int] = None,
) -> dict[str, Any]:
    """Rank a validated document and keep the modes at or above min_rpn.

    An escalated mode is kept whatever its RPN: the reason it was escalated is
    precisely that its RPN understates it.
    """
    thresholds = thresholds or Thresholds()
    cutoff = thresholds.high if min_rpn is None else min_rpn

    ranked = [rank(mode, thresholds) for mode in document["failure_modes"]]
    ranked.sort(key=lambda entry: (-entry["rpn"], str(entry["id"])))

    kept = [entry for entry in ranked if entry["rpn"] >= cutoff or _was_escalated(entry)]

    counts = {
        priority: sum(1 for entry in ranked if entry["priority"] == priority)
        for priority in PRIORITIES
    }
    result: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "thresholds": thresholds.as_dict(),
        "min_rpn": cutoff,
        "counts": {"total": len(ranked), "exported": len(kept), **counts},
        "failure_modes": kept,
    }
    for field in PASSTHROUGH_FIELDS:
        if field in document:
            result[field] = document[field]
    return result


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _summary(result: dict[str, Any]) -> str:
    lines = [
        f"🔎 {result.get('workload') or 'Workload'} — "
        f"{result['counts']['exported']} of {result['counts']['total']} failure mode(s) exported "
        f"(RPN >= {result['min_rpn']})",
        "    bands: "
        + ", ".join(f"{priority} {result['counts'][priority]}" for priority in PRIORITIES),
    ]
    for entry in result["failure_modes"]:
        lines.append(
            f"    {entry['rpn']:>3}  {entry['priority']:<7} {entry['id']:<8} "
            f"{entry['component']} — {entry['failure']}"
        )
    if not result["failure_modes"]:
        lines.append("    nothing above the cutoff; lower --min-rpn to export the rest")
    return "\n".join(lines)


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Export the high-RPN failure modes as ranked JSON"
    )
    parser.add_argument("--input", "-i", required=True, help="Path to failure-modes.json")
    parser.add_argument("--output", "-o", help="Path to write the export (default: stdout)")
    parser.add_argument(
        "--min-rpn", type=int, default=None,
        help="Keep failure modes with this RPN or above (default: the High threshold)",
    )
    parser.add_argument("--high-threshold", type=int, default=DEFAULT_HIGH)
    parser.add_argument("--medium-threshold", type=int, default=DEFAULT_MEDIUM)
    parser.add_argument("--low-threshold", type=int, default=DEFAULT_LOW)
    args = parser.parse_args(argv)

    try:
        with open(args.input, encoding="utf-8") as handle:
            document = json.load(handle)
    except (OSError, json.JSONDecodeError) as exc:
        print(f"ERROR: cannot read {args.input}: {exc}", file=sys.stderr)
        return 2

    try:
        thresholds = Thresholds(args.high_threshold, args.medium_threshold, args.low_threshold)
        validate(document)
        result = export(document, thresholds, args.min_rpn)
    except FailureModeError as exc:
        print(f"ERROR: {args.input} cannot be exported as written:\n{exc}", file=sys.stderr)
        return 1

    payload = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        with open(args.output, "w", encoding="utf-8") as handle:
            handle.write(payload + "\n")
        print(f"✅ failure modes written: {args.output}", file=sys.stderr)
    else:
        print(payload)

    print(_summary(result), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
