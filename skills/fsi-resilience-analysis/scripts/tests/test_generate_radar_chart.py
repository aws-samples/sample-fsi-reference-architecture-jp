"""Tests for generate_radar_chart.py — geometry, guards and target scores.

The fixtures are built by running compute_score.py rather than by hand-writing a
scores.json, so a change to the scoring output that breaks the chart shows up
here instead of at the next assessment.
"""

import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from compute_score import AXES, ITEMS, compute, validate  # noqa: E402
from generate_radar_chart import (  # noqa: E402
    AXIS_KEYS,
    IMPROVEMENT_SUGGESTIONS,
    LABELS_EN,
    LABELS_JA,
    LANGS,
    TIER_BASE_SCORES,
    UI_TEXT,
    ChartError,
    axis_label,
    axis_values,
    calculate_targets,
    check_renderable,
    generate_html,
    generate_suggestions,
    generate_svg,
    main,
    text,
)

FULL_INPUTS = ["iac", "documents", "interview"]

# CJK punctuation (including the ideographic space), kana, CJK ideographs and
# the fullwidth forms. An English report that reaches the customer with any of
# these in it is a defect: the chart is delivered beside English prose.
JAPANESE = re.compile(r"[　-ヿ㐀-鿿＀-･]")


def scores(verdicts=None, default="yes", inputs=None, extra=None):
    """Build a scores.json payload the way the pipeline does."""
    verdicts = verdicts or {}
    items = []
    for item in ITEMS:
        verdict = verdicts.get(item["id"], default)
        entry = {"id": item["id"], "axis": item["axis"], "verdict": verdict}
        if verdict == "unknown":
            entry["missing"] = f"evidence for {item['id']}"
        items.append(entry)
    assessment = {
        "workload": "test workload",
        "inputs": list(inputs if inputs is not None else FULL_INPUTS),
        "items": items,
        "adjustments": {},
    }
    assessment.update(extra or {})
    validate(assessment)
    return compute(assessment)


def polygon_points(svg, css_class):
    match = re.search(rf'<polygon points="([^"]+)" class="{css_class}"/>', svg)
    assert match, f"no polygon with class {css_class}"
    return match.group(1).split()


# ---------------------------------------------------------------------------
# The chart consumes compute_score's output, not a hand-written file
# ---------------------------------------------------------------------------


def test_axis_order_comes_from_compute_score():
    assert AXIS_KEYS == list(AXES)
    assert AXIS_KEYS == ["R", "C", "T", "Cor", "F", "Rec"]


def test_every_axis_has_both_labels_and_a_tier_row():
    for key in AXIS_KEYS:
        assert key in LABELS_EN
        assert key in LABELS_JA
    for tier, row in TIER_BASE_SCORES.items():
        assert sorted(row) == sorted(AXIS_KEYS), tier


def test_improvement_suggestions_cover_every_axis_and_every_rung():
    assert sorted(IMPROVEMENT_SUGGESTIONS) == sorted(AXIS_KEYS)
    for key, rungs in IMPROVEMENT_SUGGESTIONS.items():
        assert sorted(rungs) == ["1→2", "2→3", "3→4", "4→5"], key
        for rung, actions in rungs.items():
            assert actions, f"{key} {rung} is empty"
            for action in actions:
                assert set(action) == {"action", "cost", "complexity", "impact"}
                assert action["cost"] in ("Low", "Med", "High")
                assert action["complexity"] in ("Low", "Med", "High")
                assert action["impact"] in ("Low", "Med", "High")


def test_every_suggested_action_is_written_in_both_languages():
    """A rung translated in one language only would give the customer a shorter list."""
    for key, rungs in IMPROVEMENT_SUGGESTIONS.items():
        for rung, actions in rungs.items():
            for action in actions:
                assert set(action["action"]) == set(LANGS), f"{key} {rung}"
                for lang in LANGS:
                    assert action["action"][lang].strip(), f"{key} {rung} {lang}"
                assert not JAPANESE.search(action["action"]["en"]), f"{key} {rung}"


def test_both_languages_define_the_same_interface_strings():
    assert sorted(UI_TEXT) == sorted(LANGS)
    assert sorted(UI_TEXT["ja"]) == sorted(UI_TEXT["en"])
    for key, value in UI_TEXT["en"].items():
        assert not JAPANESE.search(value), key


def test_an_unknown_language_falls_back_rather_than_raising():
    """A caller outside the CLI cannot break the chart by passing a third language."""
    assert text("fr", "th_axis") == text("ja", "th_axis")
    assert axis_label("R", "fr") == axis_label("R", "ja")


def test_axis_values_follow_the_vertex_order():
    data = scores({"C1": "no", "C2": "no", "C3": "no", "C4": "no"})
    assert axis_values(data) == [data["axes"][key]["adjusted"] for key in AXIS_KEYS]


# ---------------------------------------------------------------------------
# Guards: refuse to draw rather than draw something misleading
# ---------------------------------------------------------------------------


def test_a_fully_scored_assessment_is_renderable():
    check_renderable(scores())


@pytest.mark.parametrize("version", [1, 3, None, "2"])
def test_wrong_schema_version_is_refused(version):
    data = scores()
    data["schema_version"] = version
    with pytest.raises(ChartError, match="schema_version"):
        check_renderable(data)


def test_missing_axis_is_refused():
    data = scores()
    del data["axes"]["Rec"]
    with pytest.raises(ChartError, match=r"missing axes: \['Rec'\]"):
        check_renderable(data)


def test_iac_only_pass_is_refused_and_names_the_evidence_gap():
    verdicts = {item["id"]: "yes" if item["iac_only"] else "unknown" for item in ITEMS}
    data = scores(verdicts, inputs=["iac"])
    with pytest.raises(ChartError) as caught:
        check_renderable(data)
    message = str(caught.value)
    assert "scoring was suppressed" in message
    assert "18 item(s)" in message


def test_an_unscored_axis_is_refused_and_named():
    # T has four items; one unknown drops it below the minimum denominator.
    data = scores({"T1": "unknown"})
    assert data["overall_score"] is not None  # an overall score alone is not enough
    with pytest.raises(ChartError, match=r"unscored: \['T'\]"):
        check_renderable(data)


# ---------------------------------------------------------------------------
# Geometry: six vertices, not five
# ---------------------------------------------------------------------------


def test_the_polygons_have_six_vertices(tmp_path):
    out = tmp_path / "radar.svg"
    generate_svg(scores(), str(out))
    svg = out.read_text(encoding="utf-8")

    assert len(polygon_points(svg, "area-current")) == 6
    assert len(polygon_points(svg, "area-target")) == 6
    # Five concentric rings, one per score level, each a hexagon.
    rings = re.findall(r'<polygon points="([^"]+)" class="grid(?:-inner)?"/>', svg)
    assert len(rings) == 5
    assert {len(ring.split()) for ring in rings} == {6}


def test_the_first_vertex_is_at_the_top_and_the_ring_is_regular(tmp_path):
    out = tmp_path / "radar.svg"
    generate_svg(scores(), str(out))
    svg = out.read_text(encoding="utf-8")

    ring = [tuple(map(float, p.split(","))) for p in polygon_points(svg, "grid")]
    cx = sum(x for x, _ in ring) / 6
    cy = sum(y for _, y in ring) / 6
    # First vertex directly above the centre.
    assert ring[0][0] == pytest.approx(cx, abs=0.2)
    assert ring[0][1] < cy
    # Equal radii: a regular hexagon, not a pentagon stretched to six points.
    radii = [((x - cx) ** 2 + (y - cy) ** 2) ** 0.5 for x, y in ring]
    assert max(radii) - min(radii) < 0.5


def test_all_axis_labels_appear_in_both_languages(tmp_path):
    """The Japanese chart carries both names; that is the default output."""
    out = tmp_path / "radar.svg"
    generate_svg(scores(), str(out))
    svg = out.read_text(encoding="utf-8")
    for key in AXIS_KEYS:
        assert LABELS_EN[key] in svg
        assert f"（{LABELS_JA[key]}）" in svg


def test_the_english_svg_names_the_axes_in_english_alone(tmp_path):
    out = tmp_path / "radar.svg"
    generate_svg(scores(), str(out), lang="en")
    svg = out.read_text(encoding="utf-8")
    for key in AXIS_KEYS:
        assert LABELS_EN[key] in svg
        assert LABELS_JA[key] not in svg
    assert not JAPANESE.search(svg)
    # One label line fewer per vertex, so the score sits directly under the name.
    assert svg.count('class="axis-ja"') == 0
    assert svg.count('class="score-val"') == len(AXIS_KEYS)


@pytest.mark.parametrize("lang", LANGS)
def test_nothing_is_drawn_outside_the_viewbox(tmp_path, lang):
    """Anything past the viewBox is clipped, and clipping is silent."""
    out = tmp_path / "radar.svg"
    generate_svg(scores(), str(out), lang=lang)
    svg = out.read_text(encoding="utf-8")

    viewbox = re.search(r'viewBox="0 0 (\d+) (\d+)"', svg)
    assert viewbox
    width, height = int(viewbox.group(1)), int(viewbox.group(2))

    xs = [float(v) for v in re.findall(r'\b(?:x|x1|x2|cx)="(-?[\d.]+)"', svg)]
    ys = [float(v) for v in re.findall(r'\b(?:y|y1|y2|cy)="(-?[\d.]+)"', svg)]
    for x, y in (tuple(map(float, p.split(","))) for p in polygon_points(svg, "grid")):
        xs.append(x)
        ys.append(y)

    assert xs and ys
    assert min(xs) >= 0 and max(xs) <= width
    # Leave room for the descenders of the lowest line of text.
    assert min(ys) >= 0 and max(ys) <= height - 12


@pytest.mark.parametrize("lang", LANGS)
def test_the_bottom_axis_label_does_not_collide_with_the_overall_score(tmp_path, lang):
    """The bottom vertex's label hangs below the hexagon; the summary clears it."""
    out = tmp_path / "radar.svg"
    generate_svg(scores(), str(out), lang=lang)
    svg = out.read_text(encoding="utf-8")

    score_lines = [float(y) for y in re.findall(r'y="([\d.]+)"[^>]*class="score-val"', svg)]
    overall = re.search(r'y="([\d.]+)"[^>]*class="overall"', svg)
    assert overall
    assert max(score_lines) + 16 <= float(overall.group(1))


def test_axis_label_fonts_are_at_least_14px(tmp_path):
    """12px is unreadable when projected; the floor is 14px."""
    out = tmp_path / "radar.svg"
    generate_svg(scores(), str(out))
    svg = out.read_text(encoding="utf-8")
    sizes = [int(size) for size in re.findall(r"font-size: (\d+)px", svg)]
    assert sizes
    assert min(sizes) >= 14


# ---------------------------------------------------------------------------
# Target scores from tier and NFR
# ---------------------------------------------------------------------------


def test_an_explicit_target_overrides_only_the_axes_it_names():
    data = scores(extra={"tier": 4, "targets": {"R": 5, "Rec": 5}})
    targets = calculate_targets(data)
    assert (targets["R"], targets["Rec"]) == (5, 5)
    # The unnamed axes keep the tier 4 derivation, not a tier 2 fallback.
    assert [targets[k] for k in ("C", "T", "Cor", "F")] == [2, 2, 2, 2]
    assert sorted(targets) == sorted(AXIS_KEYS)


def test_an_explicit_target_overrides_an_nfr_adjustment():
    nfr = {"traffic_spike": True}
    assert calculate_targets(scores(extra={"tier": 3, "nfr": nfr}))["C"] == 4
    data = scores(extra={"tier": 3, "nfr": nfr, "targets": {"C": 3}})
    assert calculate_targets(data)["C"] == 3


def test_an_explicit_target_may_sit_below_the_tier_base():
    data = scores(extra={"tier": 1, "targets": {"Rec": 2}})
    targets = calculate_targets(data)
    assert targets["Rec"] == 2
    assert targets["R"] == 5


@pytest.mark.parametrize("tier", [1, 2, 3, 4])
def test_tier_alone_gives_the_base_row(tier):
    data = scores(extra={"tier": tier})
    assert calculate_targets(data) == TIER_BASE_SCORES[tier]


def test_a_tight_rto_raises_redundancy_isolation_and_recoverability():
    data = scores(extra={"tier": 3, "nfr": {"rto_minutes": 60}})  # tier 3 standard is 240
    targets = calculate_targets(data)
    assert (targets["R"], targets["F"], targets["Rec"]) == (4, 4, 4)
    assert (targets["C"], targets["T"], targets["Cor"]) == (3, 3, 3)


def test_a_tight_rpo_raises_redundancy_and_correctness():
    data = scores(extra={"tier": 3, "nfr": {"rpo_minutes": 15}})  # tier 3 standard is 60
    targets = calculate_targets(data)
    assert (targets["R"], targets["Cor"]) == (4, 4)
    assert (targets["F"], targets["Rec"]) == (3, 3)


def test_a_traffic_spike_raises_capacity_only():
    data = scores(extra={"tier": 3, "nfr": {"traffic_spike": True}})
    targets = calculate_targets(data)
    assert targets["C"] == 4
    assert [targets[k] for k in ("R", "T", "Cor", "F", "Rec")] == [3, 3, 3, 3, 3]


def test_three_or_more_external_dependencies_raise_isolation_and_timeliness():
    data = scores(extra={"tier": 3, "nfr": {"external_deps": 3}})
    targets = calculate_targets(data)
    assert (targets["F"], targets["T"]) == (4, 4)
    assert (targets["R"], targets["C"], targets["Cor"], targets["Rec"]) == (3, 3, 3, 3)


def test_two_external_dependencies_change_nothing():
    data = scores(extra={"tier": 3, "nfr": {"external_deps": 2}})
    assert calculate_targets(data) == TIER_BASE_SCORES[3]


@pytest.mark.parametrize("regulation", ["FISC", "PCI-DSS", "SOC2"])
def test_a_regulation_raises_correctness_redundancy_and_recoverability(regulation):
    data = scores(extra={"tier": 3, "nfr": {"regulation": regulation}})
    targets = calculate_targets(data)
    assert (targets["Cor"], targets["R"], targets["Rec"]) == (4, 4, 4)


@pytest.mark.parametrize("regulation", ["", "none", "None", "なし"])
def test_no_regulation_changes_nothing(regulation):
    data = scores(extra={"tier": 3, "nfr": {"regulation": regulation}})
    assert calculate_targets(data) == TIER_BASE_SCORES[3]


def test_targets_never_exceed_five():
    data = scores(extra={"tier": 1, "nfr": {"rto_minutes": 1, "regulation": "FISC"}})
    assert all(value == 5 for value in calculate_targets(data).values())


def test_targets_default_to_tier_two_when_nothing_is_given():
    assert calculate_targets(scores()) == TIER_BASE_SCORES[2]


# ---------------------------------------------------------------------------
# Suggestions
# ---------------------------------------------------------------------------


def test_no_suggestions_when_every_axis_is_at_or_above_target():
    assert generate_suggestions(scores(extra={"tier": 3})) == []


def test_suggestions_are_ordered_by_the_widest_gap():
    # All NO gives every axis a 1; tier 2 targets 4, so every axis has gap 3.
    data = scores(default="no", extra={"tier": 2})
    suggestions = generate_suggestions(data)
    assert [s["axis"] for s in suggestions] == AXIS_KEYS
    assert all(s["gap"] == 3 for s in suggestions)
    gaps = [s["gap"] for s in suggestions]
    assert gaps == sorted(gaps, reverse=True)


def test_the_action_text_follows_the_requested_language():
    data = scores(default="no", extra={"tier": 2})
    for suggestion in generate_suggestions(data, "en"):
        assert not JAPANESE.search(suggestion["label"])
        for action in suggestion["actions"]:
            assert isinstance(action["action"], str)
            assert not JAPANESE.search(action["action"])
    japanese = generate_suggestions(data, "ja")
    assert any(JAPANESE.search(a["action"]) for s in japanese for a in s["actions"])
    # Same axes, same count of actions — only the wording changes.
    assert [s["axis"] for s in japanese] == [s["axis"] for s in generate_suggestions(data, "en")]
    assert [len(s["actions"]) for s in japanese] == [
        len(s["actions"]) for s in generate_suggestions(data, "en")
    ]


def test_a_recoverability_gap_produces_recoverability_actions():
    data = scores(default="no", extra={"tier": 2})
    rec = next(s for s in generate_suggestions(data) if s["axis"] == "Rec")
    assert rec["current"] == 1
    assert rec["target"] == 4
    # One rung per level climbed: 1→2, 2→3, 3→4.
    expected = sum(len(IMPROVEMENT_SUGGESTIONS["Rec"][rung]) for rung in ("1→2", "2→3", "3→4"))
    assert len(rec["actions"]) == expected


# ---------------------------------------------------------------------------
# Output files
# ---------------------------------------------------------------------------


def test_html_is_self_contained_and_reports_coverage(tmp_path):
    out = tmp_path / "radar.html"
    generate_html(scores({"C1": "no"}, extra={"tier": 2}), str(out))
    html = out.read_text(encoding="utf-8")

    assert "<svg" in html  # the chart is inlined, not linked
    # Nothing is fetched at render time. The xmlns URI is a namespace
    # declaration rather than a request, so drop it before looking for URLs.
    fetchable = re.sub(r'xmlns="[^"]*"', "", html)
    assert "src=" not in fetchable
    assert "<link" not in fetchable and "<script" not in fetchable
    assert "http://" not in fetchable and "https://" not in fetchable
    assert "Coverage" in html
    for key in AXIS_KEYS:
        assert LABELS_EN[key] in html


def test_the_html_declares_japanese_and_labels_in_japanese_by_default(tmp_path):
    out = tmp_path / "radar.html"
    generate_html(scores({"C1": "no"}, extra={"tier": 2}), str(out))
    html = out.read_text(encoding="utf-8")
    assert '<html lang="ja">' in html
    assert "観点" in html
    assert JAPANESE.search(html)


def test_the_english_html_carries_no_japanese_anywhere(tmp_path):
    """Every score is a 1 against a target of 4, so the suggestion table is populated."""
    out = tmp_path / "radar.html"
    generate_html(scores(default="no", extra={"tier": 2}), str(out), lang="en")
    html = out.read_text(encoding="utf-8")

    assert '<html lang="en">' in html
    assert JAPANESE.search(html) is None, JAPANESE.search(html)
    for key in AXIS_KEYS:
        assert LABELS_EN[key] in html
    assert UI_TEXT["en"]["suggestions_heading"] in html
    assert "Coverage" in html


def test_the_english_html_reports_the_target_being_met_in_english(tmp_path):
    out = tmp_path / "radar.html"
    generate_html(scores(extra={"tier": 3}), str(out), lang="en")
    html = out.read_text(encoding="utf-8")
    assert UI_TEXT["en"]["target_met"] in html
    assert JAPANESE.search(html) is None


def test_main_writes_both_files_and_exits_zero(tmp_path):
    source = tmp_path / "scores.json"
    source.write_text(json.dumps(scores(extra={"tier": 2}), ensure_ascii=False), encoding="utf-8")
    out_dir = tmp_path / "reports"
    assert main(["--input", str(source), "--output-dir", str(out_dir)]) == 0
    assert (out_dir / "resilience-radar.html").exists()
    assert (out_dir / "resilience-radar.svg").exists()


def test_main_writes_an_english_pair_when_asked_and_japanese_when_not(tmp_path):
    source = tmp_path / "scores.json"
    source.write_text(
        json.dumps(scores(default="no", extra={"tier": 2}), ensure_ascii=False),
        encoding="utf-8",
    )

    english = tmp_path / "en"
    assert main(["--input", str(source), "--output-dir", str(english), "--lang", "en"]) == 0
    for name in ("resilience-radar.html", "resilience-radar.svg"):
        assert JAPANESE.search((english / name).read_text(encoding="utf-8")) is None

    default = tmp_path / "default"
    assert main(["--input", str(source), "--output-dir", str(default)]) == 0
    assert JAPANESE.search((default / "resilience-radar.html").read_text(encoding="utf-8"))


def test_main_rejects_a_language_it_cannot_write(tmp_path):
    source = tmp_path / "scores.json"
    source.write_text(json.dumps(scores(extra={"tier": 2}), ensure_ascii=False), encoding="utf-8")
    with pytest.raises(SystemExit) as caught:
        main(["--input", str(source), "--output-dir", str(tmp_path), "--lang", "fr"])
    assert caught.value.code == 2


def test_main_exits_nonzero_and_writes_nothing_when_an_axis_is_unscored(tmp_path):
    source = tmp_path / "scores.json"
    source.write_text(json.dumps(scores({"T1": "unknown"}), ensure_ascii=False), encoding="utf-8")
    out_dir = tmp_path / "reports"
    assert main(["--input", str(source), "--output-dir", str(out_dir)]) == 1
    assert not out_dir.exists()


def test_main_exits_two_on_an_unreadable_input(tmp_path):
    missing = tmp_path / "nope.json"
    assert main(["--input", str(missing), "--output-dir", str(tmp_path)]) == 2


# ---------------------------------------------------------------------------
# Escaping: the workload name and the rationales come from customer material
# ---------------------------------------------------------------------------


def test_a_hostile_workload_name_cannot_inject_script_into_the_html(tmp_path):
    out = tmp_path / "resilience-radar.html"
    payload = '</title><script>alert(1)</script>'
    generate_html(scores(extra={"tier": 2, "workload": payload}), str(out))
    html = out.read_text(encoding="utf-8")
    assert "<script" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html


def test_a_hostile_rationale_is_escaped_in_the_score_table(tmp_path):
    out = tmp_path / "resilience-radar.html"
    data = scores(
        {"R1": "no"},
        extra={
            "tier": 2,
            "adjustments": {"R": {"value": -1, "rationale": "<img src=x onerror=alert(1)>"}},
        },
    )
    generate_html(data, str(out))
    html = out.read_text(encoding="utf-8")
    assert "onerror=alert(1)>" not in html
    assert "&lt;img src=x onerror=alert(1)&gt;" in html


def test_an_ampersand_in_the_workload_name_leaves_the_svg_well_formed(tmp_path):
    """A bare `&` or `<` in a text node is what makes an SVG fail to render."""
    out = tmp_path / "resilience-radar.svg"
    generate_svg(scores(extra={"tier": 2, "workload": "A&B <Bank>"}), str(out))
    svg = out.read_text(encoding="utf-8")
    assert "A&amp;B &lt;Bank&gt;" in svg
    assert "A&B" not in svg
    assert "<Bank>" not in svg
