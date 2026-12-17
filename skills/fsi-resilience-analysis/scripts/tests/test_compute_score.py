"""Tests for compute_score.py — the scoring arithmetic and its guards."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from compute_score import (  # noqa: E402
    AXES,
    ITEM_COUNT_BY_AXIS,
    ITEMS,
    ITEMS_BY_ID,
    MIN_DENOMINATOR,
    PASSTHROUGH_FIELDS,
    AssessmentError,
    base_score,
    clamp,
    compute,
    level_for,
    validate,
)

DOC_EXISTENCE_IDS = {item["id"] for item in ITEMS if item["doc_existence"]}
IAC_ONLY_IDS = {item["id"] for item in ITEMS if item["iac_only"]}
FULL_INPUTS = ["iac", "documents", "interview"]


def build(verdicts=None, inputs=None, adjustments=None, default="yes"):
    """Build a complete 30-item assessment, overriding the given ids."""
    verdicts = verdicts or {}
    items = []
    for item in ITEMS:
        verdict = verdicts.get(item["id"], default)
        entry = {"id": item["id"], "axis": item["axis"], "verdict": verdict}
        if verdict == "unknown":
            entry["missing"] = f"evidence for {item['id']}"
        else:
            entry["evidence"] = f"evidence for {item['id']}"
        items.append(entry)
    return {
        "workload": "test workload",
        "inputs": list(inputs if inputs is not None else FULL_INPUTS),
        "items": items,
        "adjustments": adjustments or {},
    }


def score(assessment):
    validate(assessment)
    return compute(assessment)


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------


def test_registry_matches_the_design():
    assert len(ITEMS) == 30
    assert ITEM_COUNT_BY_AXIS == {"R": 5, "C": 7, "T": 4, "Cor": 4, "F": 5, "Rec": 5}
    assert DOC_EXISTENCE_IDS == {
        "R4", "C6", "C7", "T4", "Cor3", "F1", "Rec3", "Rec4", "Rec5",
    }
    assert IAC_ONLY_IDS == {
        "R1", "R2", "C2", "C3", "C4", "T2", "Cor1", "Cor2", "F2", "F4", "Rec1", "Rec2",
    }
    # IaC alone decides 12 of 30; no axis reaches MIN_DENOMINATOR on its own.
    assert len(IAC_ONLY_IDS) == 12
    for axis in AXES:
        decidable = sum(1 for item in ITEMS if item["axis"] == axis and item["iac_only"])
        assert decidable < MIN_DENOMINATOR, axis


# ---------------------------------------------------------------------------
# Base score: every reachable value for each item count
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "item_count,expected",
    [
        (4, [1, 2, 3, 4, 5]),
        (5, [1, 2, 3, 3, 4, 5]),
        (7, [1, 2, 2, 3, 3, 4, 4, 5]),
    ],
)
def test_base_score_over_full_denominator(item_count, expected):
    got = [base_score(yes, item_count - yes) for yes in range(item_count + 1)]
    assert got == expected


@pytest.mark.parametrize("denominator", range(MIN_DENOMINATOR))
def test_base_score_withheld_below_minimum_denominator(denominator):
    assert base_score(denominator, 0) is None


def test_base_score_is_not_bankers_rounding():
    # rate 0.5 must round up to 3, not down to 2 as Python's round() would.
    assert base_score(2, 2) == 3
    assert base_score(3, 3) == 3  # 0.5 on a 6-item denominator


@pytest.mark.parametrize(
    "value,expected", [(-3, 1), (0, 1), (1, 1), (3, 3), (5, 5), (6, 5), (99, 5)]
)
def test_clamp(value, expected):
    assert clamp(value) == expected


@pytest.mark.parametrize(
    "overall,expected",
    [
        (5.0, "Excellent"),
        (4.5, "Excellent"),
        (4.4, "Good"),
        (3.5, "Good"),
        (3.4, "Moderate"),
        (2.5, "Moderate"),
        (2.4, "Poor"),
        (1.5, "Poor"),
        (1.4, "Critical"),
        (1.0, "Critical"),
    ],
)
def test_level_bands(overall, expected):
    assert level_for(overall) == expected


# ---------------------------------------------------------------------------
# Verdict vocabulary: what lands in the denominator
# ---------------------------------------------------------------------------


def test_all_yes_scores_five_everywhere():
    result = score(build())
    assert result["overall_score"] == 5.0
    assert result["overall_level"] == "Excellent"
    assert result["overall_coverage"] == 1.0
    assert result["radar_renderable"] is True
    assert result["excluded_axes"] == []
    assert all(axis["adjusted"] == 5 for axis in result["axes"].values())


def test_all_no_scores_one_everywhere():
    result = score(build(default="no"))
    assert result["overall_score"] == 1.0
    assert result["overall_level"] == "Critical"
    assert result["overall_coverage"] == 1.0


def test_unknown_leaves_the_denominator_and_lowers_coverage():
    # C has 7 items; two unknowns leave a denominator of 5 with 5 yes.
    # C1 and C5 are not document-existence items, so they may stay unknown.
    result = score(build({"C1": "unknown", "C5": "unknown"}))
    c = result["axes"]["C"]
    assert (c["yes"], c["no"], c["unknown"]) == (5, 0, 2)
    assert c["denominator"] == 5
    assert c["rate"] == 1.0
    assert c["adjusted"] == 5  # unknown does not drag the score down
    assert c["coverage"] == round(5 / 7, 2)
    assert [entry["id"] for entry in result["missing_evidence"]] == ["C1", "C5"]


def test_na_leaves_both_the_denominator_and_the_coverage_base():
    result = score(build({"C5": "n/a", "C6": "n/a"}))
    c = result["axes"]["C"]
    assert (c["denominator"], c["na"]) == (5, 2)
    assert c["coverage"] == 1.0  # 5 decided of 5 applicable


def test_four_item_axis_goes_unscored_on_a_single_unknown():
    # Intended: a 4-item axis requires every item to be decided.
    result = score(build({"T1": "unknown"}))
    t = result["axes"]["T"]
    assert t["denominator"] == 3
    assert t["base"] is None
    assert t["adjusted"] is None
    assert t["flag"] == "?"
    assert result["excluded_axes"] == ["T"]
    assert result["radar_renderable"] is False
    # One unscored axis still yields an overall score, over the other five.
    assert result["overall_score"] == 5.0


def test_two_unscored_axes_withhold_the_overall_score():
    result = score(build({"T1": "unknown", "Cor3": "no", "Cor4": "unknown"}))
    assert sorted(result["excluded_axes"]) == ["Cor", "T"]
    assert result["overall_score"] is None
    assert result["overall_level"] is None
    assert result["radar_renderable"] is False
    # Coverage is still reported: it is what tells the reader why.
    assert result["overall_coverage"] is not None


def test_all_unknown_yields_no_score_at_all():
    assessment = build(default="unknown", inputs=["iac", "documents"])
    result = score(assessment)
    assert result["overall_score"] is None
    assert result["overall_coverage"] == 0.0
    assert sorted(result["excluded_axes"]) == sorted(AXES)
    assert len(result["missing_evidence"]) == 30


def test_axis_of_only_na_reports_null_coverage_not_a_score():
    verdicts = {item["id"]: "n/a" for item in ITEMS if item["axis"] == "T"}
    result = score(build(verdicts))
    t = result["axes"]["T"]
    assert (t["na"], t["denominator"]) == (4, 0)
    assert t["coverage"] is None
    assert t["adjusted"] is None
    assert result["overall_coverage"] == 1.0  # the other 26 items are all decided


# ---------------------------------------------------------------------------
# Adjustment
# ---------------------------------------------------------------------------


def test_adjustment_applies_and_clamps_at_both_ends():
    high = score(build(adjustments={"R": {"value": 1, "rationale": "chaos tested"}}))
    assert high["axes"]["R"]["base"] == 5
    assert high["axes"]["R"]["adjusted"] == 5  # clamped, not 6

    low = score(build(default="no", adjustments={"R": {"value": -1, "rationale": "shallow"}}))
    assert low["axes"]["R"]["base"] == 1
    assert low["axes"]["R"]["adjusted"] == 1  # clamped, not 0


def test_adjustment_moves_the_score_within_range():
    result = score(
        build({"R1": "no", "R2": "no"}, adjustments={"R": {"value": -1, "rationale": "shallow"}})
    )
    r = result["axes"]["R"]
    assert (r["yes"], r["no"]) == (3, 2)
    assert r["base"] == 3  # rate 0.6 -> 1 + floor(2.9)
    assert r["adjusted"] == 2


def test_adjustment_on_an_unscored_axis_does_not_invent_a_score():
    result = score(
        build({"T1": "unknown"}, adjustments={"T": {"value": -1, "rationale": "shallow"}})
    )
    assert result["axes"]["T"]["adjusted"] is None


# ---------------------------------------------------------------------------
# Two-pass gate
# ---------------------------------------------------------------------------


def test_iac_only_input_suppresses_scoring_and_returns_what_is_needed():
    verdicts = {item["id"]: "yes" if item["iac_only"] else "unknown" for item in ITEMS}
    result = score(build(verdicts, inputs=["iac"]))

    assert result["scoring_suppressed"] is True
    assert result["overall_score"] is None
    assert result["radar_renderable"] is False
    assert sorted(result["excluded_axes"]) == sorted(AXES)
    # No axis carries a score, only counts and coverage.
    for axis in result["axes"].values():
        assert "adjusted" not in axis
        assert "base" not in axis
        assert axis["coverage"] is not None
    # The output doubles as the document request list.
    assert len(result["missing_evidence"]) == 18
    assert all(entry["missing"] for entry in result["missing_evidence"])


@pytest.mark.parametrize("inputs", [["iac", "documents"], ["iac", "interview"], ["documents"]])
def test_documents_or_interview_enables_scoring(inputs):
    verdicts = {}
    if "interview" not in inputs:
        # Document-existence items may only stay unknown before the interview.
        verdicts = {item_id: "unknown" for item_id in DOC_EXISTENCE_IDS}
    result = score(build(verdicts, inputs=inputs))
    assert result["scoring_suppressed"] is False


def test_same_input_scores_the_same_twice():
    assessment = build({"C1": "no", "T1": "unknown", "F3": "n/a"})
    assert score(assessment) == score(assessment)


# ---------------------------------------------------------------------------
# Validation: fail loud
# ---------------------------------------------------------------------------


def test_missing_item_is_rejected():
    assessment = build()
    del assessment["items"][7]
    with pytest.raises(AssessmentError, match="missing items"):
        validate(assessment)


def test_duplicate_item_is_rejected():
    assessment = build()
    assessment["items"].append(dict(assessment["items"][0]))
    with pytest.raises(AssessmentError, match="duplicate items"):
        validate(assessment)


def test_unknown_id_is_rejected():
    assessment = build()
    assessment["items"][0]["id"] = "R9"
    with pytest.raises(AssessmentError, match="unknown id"):
        validate(assessment)


def test_wrong_axis_for_a_known_id_is_rejected():
    assessment = build()
    assessment["items"][0]["axis"] = "F"
    with pytest.raises(AssessmentError, match="expected 'R'"):
        validate(assessment)


@pytest.mark.parametrize("verdict", ["YES", "true", "partial", "", None])
def test_verdict_outside_the_vocabulary_is_rejected(verdict):
    assessment = build()
    assessment["items"][0]["verdict"] = verdict
    with pytest.raises(AssessmentError, match="is not one of"):
        validate(assessment)


@pytest.mark.parametrize("missing", [None, "", "   "])
def test_unknown_without_a_missing_field_is_rejected(missing):
    assessment = build({"R3": "unknown"})
    for item in assessment["items"]:
        if item["id"] == "R3":
            item["missing"] = missing
    with pytest.raises(AssessmentError, match="requires 'missing'"):
        validate(assessment)


@pytest.mark.parametrize("value", [-2, 2, 0.5, "-1", None])
def test_adjustment_outside_minus_one_to_plus_one_is_rejected(value):
    assessment = build(adjustments={"R": {"value": value, "rationale": "x"}})
    with pytest.raises(AssessmentError, match="is not one of"):
        validate(assessment)


@pytest.mark.parametrize("rationale", [None, "", "  "])
def test_nonzero_adjustment_without_a_rationale_is_rejected(rationale):
    assessment = build(adjustments={"R": {"value": -1, "rationale": rationale}})
    with pytest.raises(AssessmentError, match="requires a 'rationale'"):
        validate(assessment)


def test_zero_adjustment_needs_no_rationale():
    validate(build(adjustments={"R": {"value": 0}}))


def test_unknown_adjustment_axis_is_rejected():
    assessment = build(adjustments={"Integrity": {"value": 0}})
    with pytest.raises(AssessmentError, match="unknown axis"):
        validate(assessment)


@pytest.mark.parametrize("item_id", sorted(DOC_EXISTENCE_IDS))
def test_document_existence_item_cannot_stay_unknown_after_the_interview(item_id):
    assessment = build({item_id: "unknown"}, inputs=FULL_INPUTS)
    with pytest.raises(AssessmentError, match="the verdict is 'no'"):
        validate(assessment)


def test_document_existence_item_may_be_unknown_before_the_interview():
    assessment = build({"Rec3": "unknown"}, inputs=["iac", "documents"])
    validate(assessment)


def test_non_document_existence_item_may_stay_unknown_after_the_interview():
    assert not ITEMS_BY_ID["R3"]["doc_existence"]
    validate(build({"R3": "unknown"}, inputs=FULL_INPUTS))


# ---------------------------------------------------------------------------
# Chart metadata: validated here, passed through untouched
# ---------------------------------------------------------------------------


def test_chart_metadata_is_copied_into_the_output_verbatim():
    """The chart generator reads scores.json only, so these must survive."""
    metadata = {
        "assessment_date": "2026-08-29",
        "tier": 2,
        "nfr": {"rto_minutes": 15, "regulation": "FISC"},
        "targets": {"R": 5, "Rec": 4},
    }
    assessment = build()
    assessment.update(metadata)
    result = score(assessment)
    for field, value in metadata.items():
        assert result[field] == value


def test_absent_chart_metadata_is_not_invented():
    result = score(build())
    for field in PASSTHROUGH_FIELDS:
        assert field not in result


def test_chart_metadata_does_not_affect_the_score():
    plain = score(build({"C1": "no"}))
    with_metadata = build({"C1": "no"})
    with_metadata.update({"tier": 4, "nfr": {"traffic_spike": True}, "targets": {"C": 5}})
    scored = score(with_metadata)
    for field in PASSTHROUGH_FIELDS:
        scored.pop(field, None)
    assert scored == plain


@pytest.mark.parametrize("tier", [0, 5, -1, "2", 2.0, True])
def test_a_tier_outside_one_to_four_is_rejected(tier):
    assessment = build()
    assessment["tier"] = tier
    with pytest.raises(AssessmentError, match="'tier' is"):
        validate(assessment)


@pytest.mark.parametrize("tier", [1, 2, 3, 4, None])
def test_a_valid_tier_is_accepted(tier):
    assessment = build()
    assessment["tier"] = tier
    validate(assessment)


@pytest.mark.parametrize("nfr", ["FISC", ["FISC"], 3])
def test_a_non_object_nfr_is_rejected(nfr):
    assessment = build()
    assessment["nfr"] = nfr
    with pytest.raises(AssessmentError, match="'nfr' must be an object"):
        validate(assessment)


def test_unknown_target_axis_is_rejected():
    assessment = build()
    assessment["targets"] = {"integrity": 4}
    with pytest.raises(AssessmentError, match="targets: unknown axis"):
        validate(assessment)


@pytest.mark.parametrize("value", [0, 6, -1, "4", 4.0, True, None])
def test_a_target_outside_one_to_five_is_rejected(value):
    assessment = build()
    assessment["targets"] = {"R": value}
    with pytest.raises(AssessmentError, match="is not an integer in 1..5"):
        validate(assessment)


def test_a_non_object_targets_is_rejected():
    assessment = build()
    assessment["targets"] = [5, 5, 5, 5, 5, 5]
    with pytest.raises(AssessmentError, match="'targets' must be an object"):
        validate(assessment)


@pytest.mark.parametrize("inputs", [[], "iac", None, ["kiro"], ["iac", "guess"]])
def test_bad_inputs_list_is_rejected(inputs):
    assessment = build()
    assessment["inputs"] = inputs
    with pytest.raises(AssessmentError):
        validate(assessment)


def test_items_must_be_a_list():
    assessment = build()
    assessment["items"] = {}
    with pytest.raises(AssessmentError, match="must be a list"):
        validate(assessment)


def test_every_error_is_reported_not_just_the_first():
    assessment = build()
    assessment["items"][0]["verdict"] = "maybe"
    assessment["items"][1]["axis"] = "F"
    del assessment["items"][2]
    with pytest.raises(AssessmentError) as caught:
        validate(assessment)
    message = str(caught.value)
    assert "is not one of" in message
    assert "expected 'R'" in message
    assert "missing items" in message
