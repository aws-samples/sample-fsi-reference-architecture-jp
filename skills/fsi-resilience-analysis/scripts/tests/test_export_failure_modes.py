"""Tests for export_failure_modes.py — the RPN arithmetic, bands and guards."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from export_failure_modes import (  # noqa: E402
    CATEGORIES,
    DEFAULT_HIGH,
    PRIORITIES,
    SCORE_FIELDS,
    FailureModeError,
    Thresholds,
    export,
    main,
    rank,
    rpn_for,
    validate,
)


def mode(**overrides):
    base = {
        "id": "FM-01",
        "component": "RDS MySQL (primary)",
        "category": "spof",
        "failure": "the single-AZ instance is lost with the AZ",
        "severity": 5,
        "occurrence": 3,
        "detection": 4,
    }
    base.update(overrides)
    return base


def document(*modes, **extra):
    payload = {"workload": "test workload", "failure_modes": list(modes) or [mode()]}
    payload.update(extra)
    return payload


# ---------------------------------------------------------------------------
# Validation: refuse to rank rather than rank a guess
# ---------------------------------------------------------------------------


def test_a_complete_document_validates():
    validate(document())


@pytest.mark.parametrize("field", ["id", "component", "category", "failure"])
def test_a_missing_required_field_is_refused(field):
    payload = document(mode(**{field: ""}))
    with pytest.raises(FailureModeError, match=field):
        validate(payload)


def test_an_empty_list_is_refused():
    with pytest.raises(FailureModeError, match="non-empty"):
        validate({"failure_modes": []})


def test_a_non_object_top_level_is_refused():
    with pytest.raises(FailureModeError, match="top level"):
        validate([mode()])


def test_an_unknown_category_is_refused_and_names_the_allowed_set():
    with pytest.raises(FailureModeError, match="capacity"):
        validate(document(mode(category="capacity")))


@pytest.mark.parametrize("field", SCORE_FIELDS)
@pytest.mark.parametrize("value", [0, 6, "5", 4.5, None, True])
def test_a_score_outside_one_to_five_is_refused(field, value):
    with pytest.raises(FailureModeError, match=field):
        validate(document(mode(**{field: value})))


def test_duplicate_ids_are_refused():
    with pytest.raises(FailureModeError, match="duplicate ids"):
        validate(document(mode(), mode(occurrence=1)))


def test_an_escalation_without_a_reason_is_refused():
    payload = document(mode(escalate={"to": "High"}))
    with pytest.raises(FailureModeError, match="reason"):
        validate(payload)


def test_an_escalation_to_an_unknown_band_is_refused():
    payload = document(mode(escalate={"to": "Urgent", "reason": "personal data breach"}))
    with pytest.raises(FailureModeError, match="escalate.to"):
        validate(payload)


def test_every_error_is_reported_at_once():
    payload = document(mode(id="", severity=9, category="nope"))
    with pytest.raises(FailureModeError) as caught:
        validate(payload)
    message = str(caught.value)
    assert "'id' is required" in message
    assert "severity" in message
    assert "category" in message


# ---------------------------------------------------------------------------
# Arithmetic
# ---------------------------------------------------------------------------


def test_rpn_is_the_product_of_the_three_scores():
    assert rpn_for(mode(severity=5, occurrence=3, detection=4)) == 60
    assert rpn_for(mode(severity=1, occurrence=1, detection=1)) == 1
    assert rpn_for(mode(severity=5, occurrence=5, detection=5)) == 125


@pytest.mark.parametrize(
    ("rpn", "expected"),
    [(125, "High"), (60, "High"), (59, "Medium"), (30, "Medium"), (29, "Low"), (15, "Low"),
     (14, "Minimal"), (1, "Minimal")],
)
def test_the_bands_follow_the_documented_boundaries(rpn, expected):
    assert Thresholds().band(rpn) == expected


def test_thresholds_must_decrease():
    with pytest.raises(FailureModeError, match="must decrease"):
        Thresholds(high=30, medium=60)


def test_tuned_thresholds_move_the_bands():
    # The rubric's low-risk-appetite tuning: High at 45, Medium at 20.
    strict = Thresholds(high=45, medium=20, low=10)
    assert strict.band(45) == "High"
    assert Thresholds().band(45) == "Medium"


def test_the_axis_and_the_seems_code_come_from_the_category():
    for key, meta in CATEGORIES.items():
        entry = rank(mode(category=key), Thresholds())
        assert entry["axis"] == meta["axis"]
        assert entry["seems_code"] == meta["code"]
        assert entry["category_label"] == meta["label"]


def test_the_agents_prose_is_copied_not_rewritten():
    entry = rank(
        mode(causes=["AZ loss", "operator deletes the instance"], impact="checkout stops",
             mitigations=["enable Multi-AZ"], detected_by="RDS event + CloudWatch alarm"),
        Thresholds(),
    )
    assert entry["causes"] == ["AZ loss", "operator deletes the instance"]
    assert entry["impact"] == "checkout stops"
    assert entry["mitigations"] == ["enable Multi-AZ"]
    assert entry["detected_by"] == "RDS event + CloudWatch alarm"


def test_an_absent_optional_field_is_not_invented():
    assert "impact" not in rank(mode(), Thresholds())


# ---------------------------------------------------------------------------
# Escalation
# ---------------------------------------------------------------------------


def test_an_escalation_raises_the_priority_and_records_why():
    payload = document(
        mode(severity=4, occurrence=1, detection=1,  # rpn 4 — Minimal on the RPN alone
             escalate={"to": "High", "reason": "personal data breach risk"})
    )
    validate(payload)
    entry = export(payload)["failure_modes"][0]
    assert entry["rpn"] == 4
    assert entry["priority"] == "High"
    assert entry["escalation"] == {
        "from": "Minimal", "to": "High", "reason": "personal data breach risk",
    }


def test_an_escalation_never_lowers_a_priority():
    payload = document(
        mode(severity=5, occurrence=5, detection=5,  # rpn 125 — High already
             escalate={"to": "Low", "reason": "the business disagrees"})
    )
    validate(payload)
    entry = export(payload)["failure_modes"][0]
    assert entry["priority"] == "High"
    assert entry["escalation"]["applied"] is False


def test_an_escalated_mode_is_exported_even_below_the_cutoff():
    """The reason to escalate is that the RPN understates the mode."""
    low = mode(id="FM-02", severity=1, occurrence=1, detection=1,
               escalate={"to": "High", "reason": "contractual SLA penalty"})
    payload = document(mode(), low)
    validate(payload)
    result = export(payload)
    assert [entry["id"] for entry in result["failure_modes"]] == ["FM-01", "FM-02"]


def test_a_low_rpn_mode_without_an_escalation_is_left_out():
    quiet = mode(id="FM-02", severity=1, occurrence=1, detection=1)
    payload = document(mode(), quiet)
    validate(payload)
    result = export(payload)
    assert [entry["id"] for entry in result["failure_modes"]] == ["FM-01"]
    assert result["counts"]["total"] == 2
    assert result["counts"]["exported"] == 1


# ---------------------------------------------------------------------------
# The export as a whole
# ---------------------------------------------------------------------------


def test_the_export_is_sorted_by_rpn_descending():
    payload = document(
        mode(id="FM-01", severity=2, occurrence=4, detection=4),  # 32
        mode(id="FM-02", severity=5, occurrence=5, detection=4),  # 100
        mode(id="FM-03", severity=3, occurrence=4, detection=5),  # 60
    )
    validate(payload)
    result = export(payload, min_rpn=0)
    assert [entry["id"] for entry in result["failure_modes"]] == ["FM-02", "FM-03", "FM-01"]
    assert [entry["rpn"] for entry in result["failure_modes"]] == [100, 60, 32]


def test_ties_are_broken_by_id_so_two_runs_agree():
    payload = document(
        mode(id="FM-09", severity=5, occurrence=4, detection=3),
        mode(id="FM-02", severity=3, occurrence=4, detection=5),
        mode(id="FM-05", severity=4, occurrence=5, detection=3),
    )
    validate(payload)
    ids = [entry["id"] for entry in export(payload)["failure_modes"]]
    assert ids == ["FM-02", "FM-05", "FM-09"]


def test_the_counts_describe_every_mode_not_just_the_exported_ones():
    payload = document(
        mode(id="FM-01", severity=5, occurrence=5, detection=5),  # 125 High
        mode(id="FM-02", severity=3, occurrence=4, detection=4),  # 48  Medium
        mode(id="FM-03", severity=2, occurrence=2, detection=4),  # 16  Low
        mode(id="FM-04", severity=1, occurrence=2, detection=2),  # 4   Minimal
    )
    validate(payload)
    result = export(payload)
    assert result["counts"] == {
        "total": 4, "exported": 1, "High": 1, "Medium": 1, "Low": 1, "Minimal": 1,
    }
    assert sorted(PRIORITIES) == sorted(("High", "Medium", "Low", "Minimal"))


def test_the_default_cutoff_is_the_high_threshold():
    payload = document(mode(severity=5, occurrence=3, detection=4))  # exactly 60
    validate(payload)
    result = export(payload)
    assert result["min_rpn"] == DEFAULT_HIGH
    assert len(result["failure_modes"]) == 1


def test_the_thresholds_used_are_recorded_in_the_output():
    payload = document()
    validate(payload)
    result = export(payload, Thresholds(45, 20, 10))
    assert result["thresholds"] == {"high": 45, "medium": 20, "low": 10}
    assert result["min_rpn"] == 45


def test_the_workload_and_date_are_carried_through():
    payload = document(assessment_date="2026-08-29", user_story="a shopper checks out")
    validate(payload)
    result = export(payload)
    assert result["workload"] == "test workload"
    assert result["assessment_date"] == "2026-08-29"
    assert result["user_story"] == "a shopper checks out"


def test_an_empty_export_is_still_a_valid_file():
    payload = document(mode(severity=1, occurrence=1, detection=1))
    validate(payload)
    result = export(payload)
    assert result["failure_modes"] == []
    assert result["counts"]["exported"] == 0


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def test_main_writes_the_export_and_exits_zero(tmp_path):
    source = tmp_path / "failure-modes.json"
    source.write_text(json.dumps(document(), ensure_ascii=False), encoding="utf-8")
    out = tmp_path / "high-rpn.json"
    assert main(["--input", str(source), "--output", str(out)]) == 0
    written = json.loads(out.read_text(encoding="utf-8"))
    assert written["schema_version"] == 1
    assert written["failure_modes"][0]["rpn"] == 60


def test_main_honours_a_lowered_cutoff(tmp_path):
    source = tmp_path / "failure-modes.json"
    payload = document(mode(severity=1, occurrence=2, detection=2))
    source.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    out = tmp_path / "all.json"
    assert main(["--input", str(source), "--output", str(out), "--min-rpn", "0"]) == 0
    assert len(json.loads(out.read_text(encoding="utf-8"))["failure_modes"]) == 1


def test_main_exits_one_and_writes_nothing_on_an_invalid_document(tmp_path):
    source = tmp_path / "failure-modes.json"
    source.write_text(json.dumps(document(mode(severity=9))), encoding="utf-8")
    out = tmp_path / "high-rpn.json"
    assert main(["--input", str(source), "--output", str(out)]) == 1
    assert not out.exists()


def test_main_exits_one_on_contradictory_thresholds(tmp_path):
    source = tmp_path / "failure-modes.json"
    source.write_text(json.dumps(document()), encoding="utf-8")
    assert main(["--input", str(source), "--high-threshold", "10",
                 "--medium-threshold", "20"]) == 1


def test_main_exits_two_on_an_unreadable_input(tmp_path):
    assert main(["--input", str(tmp_path / "nope.json")]) == 2
