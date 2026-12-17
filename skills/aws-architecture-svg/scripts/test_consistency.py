"""Checks that a derived figure keeps its base, that routes stay short, and that text matches."""

import contextlib
import io
from pathlib import Path
import tempfile
import unittest

import audit
import diagram as d
import layout
import render

VIEW = '<svg viewBox="0 0 400 200">{}</svg>'
FRAME = '<rect data-role="group" data-name="VPC" data-box="100 40 200 120"/>'
ICON = '<g data-role="icon" data-name="{n}" data-box="{x} 80 40 40" data-key="{n}"></g>'


def base_svg(arrow_relation="invoke", extra=""):
    return VIEW.format(
        FRAME + ICON.format(n="a", x=130) + ICON.format(n="b", x=230)
        + d.arrow("174,100 226,100", "#8C4FFF", None, flow="main", source="a", target="b",
                  relation=arrow_relation)
        + '<text data-role="label" data-box="120 125 60 10">role a</text>' + extra
    )


class FocusCutTest(unittest.TestCase):
    def test_outline_around_whole_frame_passes(self):
        svg = VIEW.format(FRAME + d.focus("f", [(90, 30, 220, 140)], 400, 170))
        self.assertFalse([e for e in layout.lint(svg) if e.startswith("focus-cut")])

    def test_two_focus_outlines_fail(self):
        svg = VIEW.format(d.focus("f", [(10, 10, 50, 50), (300, 10, 50, 50)], 400, 170))
        self.assertTrue([e for e in layout.lint(svg) if e.startswith("focus-split")])

    def test_outline_slicing_frame_or_icon_fails(self):
        svg = VIEW.format(FRAME + ICON.format(n="a", x=130)
                          + d.focus("f", ["M60,60 H150 V150 H60 Z"], 400, 170))
        errors = [e for e in layout.lint(svg) if e.startswith("focus-cut")]
        self.assertTrue(any("crosses the line of group 'VPC'" in e for e in errors))
        self.assertTrue(any("cuts through icon 'a'" in e for e in errors))


class DetourTest(unittest.TestCase):
    def _errors(self, pts, meta=None):
        svg = VIEW.format(d.arrow(pts, "#8C4FFF", None, meta=meta))
        return [e for e in layout.lint(svg) if e.startswith("detour")]

    def test_short_elbow_passes(self):
        self.assertEqual([], self._errors("20,20 120,20 120,120"))

    def test_three_bends_fail(self):
        self.assertTrue(self._errors("20,20 60,20 60,120 160,120 160,60"))

    def test_long_way_round_fails_unless_declared(self):
        u_turn = "20,100 20,190 60,190 60,100"  # 40 px apart, 220 px of line
        self.assertTrue(any("long to cover" in e for e in self._errors(u_turn)))
        self.assertEqual([], self._errors(u_turn, meta={"route-ok": "1"}))


class SameBaseTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.base = self.dir / "base.svg"
        self.base.write_text(base_svg(), encoding="utf-8")

    def _write(self, name, text):
        path = self.dir / name
        path.write_text(text, encoding="utf-8")
        return path

    def test_reworded_and_dimmed_copy_passes(self):
        focus = base_svg().replace("role a", "point a").replace(
            "</svg>", d.focus("f", [(90, 30, 220, 140)], 400, 170) + "</svg>")
        self.assertEqual([], audit.same_base(self._write("ok.svg", focus), self.base))

    def test_missing_icon_moved_icon_and_reversed_arrow_fail(self):
        no_icon = base_svg().replace(ICON.format(n="b", x=230), "")
        moved = base_svg().replace('data-box="230 80', 'data-box="240 80')
        reversed_ = base_svg().replace('data-source="a" data-target="b"',
                                       'data-source="b" data-target="a"')
        for name, text in (("n.svg", no_icon), ("m.svg", moved), ("r.svg", reversed_)):
            self.assertTrue(audit.same_base(self._write(name, text), self.base), name)

    def test_emitted_manifest_catches_a_lost_arrow(self):
        manifest = self._write("base.toml", audit.emit(self.base))
        self.assertEqual([], audit.evaluate(self.base, manifest))
        lost = base_svg().replace('relation="invoke"', 'relation="other"')
        self.assertTrue(audit.evaluate(self._write("lost.svg", lost), manifest))

    def test_emitted_manifest_survives_hostile_names(self):
        hostile = self._write("h.svg", VIEW.format(
            '<g data-role="icon" data-name="a&quot; = 1&#10;[x]&#10;b\\" data-box="0 0 4 4"></g>'))
        manifest = self._write("h.toml", audit.emit(hostile))
        self.assertEqual([], audit.evaluate(hostile, manifest))

    def test_figure_inside_html_by_index(self):
        page = self._write("page.html", f"<p>x</p>{base_svg()}<p>y</p>{base_svg()}")
        self.assertEqual([], audit.same_base(Path(f"{page}#1"), Path(f"{page}#0")))


class NamingConsistencyTest(unittest.TestCase):
    def _node(self, name, x, y, lx, ly):
        return (f'<g data-role="icon" data-name="{name}" data-box="{x} {y} 40 40"></g>'
                f'<text data-role="label" data-name="{name}" data-box="{lx} {ly} 40 10">'
                f'{name}</text>')

    def _errors(self, body, prefix):
        return [e for e in layout.lint(VIEW.format(body)) if e.startswith(prefix)]

    def test_names_on_four_sides_fail(self):
        body = (self._node("a", 20, 20, 20, 64) + self._node("b", 120, 40, 120, 26)
                + self._node("c", 220, 40, 264, 55) + self._node("d", 320, 120, 276, 135))
        self.assertTrue(self._errors(body, "label-side-mixed"))

    def test_names_below_pass(self):
        body = self._node("a", 20, 20, 20, 64) + self._node("b", 120, 20, 120, 64)
        self.assertEqual([], self._errors(body, "label-side-mixed"))

    def test_line_label_repeating_role_fails(self):
        role = '<text data-role="label" data-box="20 76 40 9">入力データ</text>'
        cap = ('<text data-role="onarrow" data-name="入力データ" data-box="120 30 40 9">'
               '入力データ</text>')
        self.assertTrue(self._errors(role + cap, "caption-repeats-role"))


class LegendWidthTest(unittest.TestCase):
    def test_legend_sized_to_text_passes_and_wide_one_fails(self):
        rows = [("arrow", "#5B6470", "flow")]
        fitted = d.legend(10, 10, None, rows, title="Legend")
        wide = d.legend(10, 10, 300, rows, title="Legend")
        lint = lambda s: [e for e in layout.lint(VIEW.format(s)) if e.startswith("legend-wide")]  # noqa: E731
        self.assertEqual([], lint(fitted))
        self.assertTrue(lint(wide))


class ExemptionTest(unittest.TestCase):
    def _errors(self, body, prefix):
        return [e for e in layout.lint(VIEW.format(body)) if e.startswith(prefix)]

    def test_made_up_exemption_fails(self):
        icon = '<g data-role="icon" data-name="a" data-box="20 20 40 40" data-overlap-ok="1"></g>'
        self.assertTrue(self._errors(icon, "unknown-exemption"))

    def test_fact_exemption_needs_a_reason(self):
        bare = '<g data-role="icon" data-name="a" data-box="20 20 40 40" data-dead-end-ok="1"></g>'
        why = bare.replace('data-dead-end-ok="1"',
                           'data-dead-end-ok="responses are out of scope of this figure"')
        self.assertTrue(self._errors(bare, "exemption-no-reason"))
        self.assertEqual([], self._errors(why, "exemption-no-reason"))

    def test_more_than_three_exemptions_fail(self):
        arrows = "".join(d.arrow(f"20,{y} 300,{y}", "#5B6470", None, meta={"route-ok": "1"})
                         for y in (20, 60, 100, 140))
        self.assertTrue(self._errors(arrows, "exemption-overuse"))
        self.assertEqual([], self._errors(arrows.split("/>")[0] + "/>", "exemption-overuse"))

    def test_render_refuses_figures_inside_the_skill_folder(self):
        inside = Path(render.__file__).resolve().parent / "tmp_figure_test.svg"
        inside.write_text(VIEW.format(""), encoding="utf-8")
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(1, render.main([str(inside), "--no-png"]))
        finally:
            inside.unlink()

    def test_render_lists_exemptions_as_warnings(self):
        _, warnings = render.check(VIEW.format(d.arrow("20,20 300,20", "#5B6470", None,
                                                       meta={"route-ok": "1"})))
        self.assertTrue(any(w.startswith("exemption route-ok") for w in warnings))


class LegendDistanceTest(unittest.TestCase):
    def test_legend_far_below_the_drawing_fails(self):
        cloud = '<rect data-role="group" data-name="AWS Cloud" data-box="10 10 300 60"/>'
        icon = '<g data-role="icon" data-name="a" data-box="40 20 40 40"></g>'
        far = d.legend(10, 200, None, [("arrow", "#5B6470", "flow")], title="Legend")
        near = d.legend(10, 90, None, [("arrow", "#5B6470", "flow")], title="Legend")
        lint = lambda s: [e for e in layout.lint(  # noqa: E731
            '<svg viewBox="0 0 400 260">' + s + "</svg>") if e.startswith("legend-far")]
        self.assertTrue(lint(cloud + icon + far))
        self.assertEqual([], lint(cloud + icon + near))


class OrphanAndLegendFrameTest(unittest.TestCase):
    def _icon(self, name, x, y=80):
        return f'<g data-role="icon" data-name="{name}" data-box="{x} {y} 40 40"></g>'

    def _errors(self, body, prefix):
        return [e for e in layout.lint(VIEW.format(body)) if e.startswith(prefix)]

    def test_unconnected_resources_fail_but_a_support_box_passes(self):
        flow = self._icon("a", 20) + self._icon("b", 120) + d.arrow("64,100 116,100", "#5B6470",
                                                                     "url(#m)")
        lonely = self._icon("c", 220) + self._icon("d", 320)
        self.assertTrue(self._errors(flow + lonely, "orphan-icon"))
        box = '<rect data-role="group" data-name="Monitoring" data-box="210 70 160 60"/>'
        self.assertEqual([], self._errors(flow + box + lonely, "orphan-icon"))

    def test_legend_inside_a_frame_fails(self):
        frame = '<rect data-role="group" data-name="Region" data-box="5 5 390 190"/>'
        legend = d.legend(20, 100, None, [("arrow", "#5B6470", "flow")], title="Legend")
        self.assertTrue(self._errors(frame + legend, "legend-in-frame"))


class EdgeAndNoteTest(unittest.TestCase):
    def test_frame_touching_the_canvas_edge_fails(self):
        frame = '<rect data-role="group" data-name="AWS Cloud" data-box="20 20 380 100"/>'
        self.assertTrue([e for e in layout.lint(VIEW.format(frame)) if "touches the edge" in e])

    def test_lone_note_much_wider_than_text_fails_but_note_grid_passes(self):
        lone = d.note_box(10, 10, 300, ["short note"], "#5B6470", "#FFFFFF")
        grid = "".join(d.note_box(10 + 120 * k, 120, 110, ["ab"], "#5B6470", "#FFFFFF")
                       for k in range(3))
        lint = lambda s: [e for e in layout.lint(VIEW.format(s))  # noqa: E731
                          if e.startswith("legend-wide")]
        self.assertTrue(lint(lone))
        self.assertEqual([], lint(grid))


class FreeTextTest(unittest.TestCase):
    def test_cell_text_wider_than_cell_fails(self):
        cell = d.cell(10, 10, 80, 30)
        long = '<text x="16" y="28" font-size="9">a sentence far too long for this cell</text>'
        short = '<text x="16" y="28" font-size="9">short</text>'
        lint = lambda s: [e for e in layout.lint(VIEW.format(s))  # noqa: E731
                          if e.startswith(("cell-overflow", "text-out-of-view"))]
        self.assertTrue(lint(cell + long))
        self.assertEqual([], lint(cell + short))

    def test_text_past_the_right_edge_fails(self):
        far = '<text x="380" y="50" font-size="9">this runs off the canvas</text>'
        self.assertTrue([e for e in layout.lint(VIEW.format(far))
                         if e.startswith("text-out-of-view")])


class RequiredLinkTest(unittest.TestCase):
    """Links judged by the names the arrow touches, not by data-source/target the author typed."""

    def test_links_by_name(self):
        tmp = Path(tempfile.mkdtemp())
        icons = ('<g data-role="icon" data-name="Application Load Balancer" data-box="20 80 40 40"'
                 ' data-icon="resource:Application Load Balancer"></g>'
                 '<g data-role="icon" data-name="コンテナ" data-box="200 80 40 40"'
                 ' data-icon="service:Amazon Elastic Container Service"></g>')
        arrow = d.arrow("64,100 196,100", "#5B6470", "url(#m)", source="x", target="y")
        manifest = tmp / "m.toml"
        manifest.write_text('[[required_links]]\nfrom = "Application Load Balancer"\n'
                            'to = "Amazon Elastic Container Service"\n', encoding="utf-8")
        good, bad = tmp / "g.svg", tmp / "b.svg"
        good.write_text(VIEW.format(icons + arrow), encoding="utf-8")
        bad.write_text(VIEW.format(icons), encoding="utf-8")
        self.assertEqual([], audit.evaluate(good, manifest))
        self.assertTrue(any("required_links" in p for p in audit.evaluate(bad, manifest)))


class DocTextTest(unittest.TestCase):
    PAGE = ('<figure data-fig="1">' + VIEW.format(
        '<polyline stroke="#8C4FFF" data-role="arrow" data-pts="20,40 180,40"/>'
        '<polyline stroke="#5B6470" data-role="arrow" data-pts="20,180 180,180"/>'
        '<text data-role="label">認証・認可</text>') + "<figcaption>図1 構成</figcaption></figure>"
        '<div class="box"><h4>図1と各ご質問の対応</h4><ul><li>{}</li></ul></div>')

    def _run(self, text):
        return render.doc_rules(self.PAGE.format(text))

    def test_matching_colour_and_position_pass(self):
        n, problems, _ = self._run("Q1（紫）と Q2（左下・灰色）、「認証・認可」")
        self.assertEqual((1, []), (n, problems))

    def test_colour_not_drawn_fails(self):
        _, problems, _ = self._run("Q2（ピンク）")
        self.assertTrue(any(p.startswith("doc-colour") for p in problems))

    def test_colour_at_wrong_position_fails_and_unknown_name_warns(self):
        _, problems, warnings = self._run("Q2（右下・紫）、「Agent Space」")
        self.assertTrue(any(p.startswith("doc-position") for p in problems))
        self.assertTrue(any(w.startswith("doc-name") for w in warnings))

    def test_hue_family(self):
        self.assertEqual(
            ["pink", "purple", "green", "grey", None],
            [render.hue_family(c) for c in ("#E7157B", "#8C4FFF", "#01A88D", "#5B6470", "#FFFFFF")],
        )


class ScopeRuleTest(unittest.TestCase):
    REGION = '<rect data-role="group" data-name="東京リージョン" data-box="100 20 280 160"/>'

    def _icon(self, official, x):
        return (f'<g data-role="icon" data-name="x{x}" data-box="{x} 80 40 40" '
                f'data-icon="service:{official}"></g>')

    def _errors(self, body, prefix):
        return [e for e in layout.lint(VIEW.format(body)) if e.startswith(prefix)]

    def test_global_service_inside_region_fails(self):
        body = self.REGION + self._icon("Amazon CloudFront", 150)
        self.assertTrue(self._errors(body, "global-in-region"))

    def test_global_service_outside_and_regional_inside_pass(self):
        body = self.REGION + self._icon("Amazon CloudFront", 20) + self._icon("AWS Lambda", 150)
        self.assertEqual([], self._errors(body, "global-in-region"))

    def test_aws_service_on_premises_fails_but_agent_passes(self):
        onprem = '<rect data-role="group" data-name="On-premises" data-box="100 20 280 160"/>'
        self.assertTrue(self._errors(onprem + self._icon("Amazon EMR", 150), "aws-on-premises"))
        self.assertEqual([], self._errors(onprem + self._icon("AWS Storage Gateway", 150),
                                          "aws-on-premises"))

    def test_aws_service_outside_cloud_fails(self):
        cloud = '<rect data-role="group" data-name="AWS Cloud" data-box="100 20 280 160"/>'
        self.assertTrue(self._errors(cloud + self._icon("AWS Lambda", 20), "aws-outside-cloud"))
        self.assertEqual([], self._errors(cloud + self._icon("AWS Lambda", 150),
                                          "aws-outside-cloud"))

    def test_managed_service_in_subnet_fails_but_lambda_passes(self):
        subnet = '<rect data-role="group" data-name="Private subnet" data-box="100 20 280 160"/>'
        self.assertTrue(self._errors(subnet + self._icon("Amazon API Gateway", 150),
                                     "managed-in-subnet"))
        self.assertEqual([], self._errors(subnet + self._icon("AWS Lambda", 150),
                                          "managed-in-subnet"))

    def test_step_number_twice_and_step_off_its_line_fail(self):
        line = d.arrow("20,50 380,50", "#5B6470", None)
        twice = line + d.step(100, 50, 1) + d.step(200, 50, 1)
        self.assertTrue(self._errors(twice, "step-duplicate"))
        beside = line + d.step(100, 80, 1)
        self.assertTrue(self._errors(beside, "label-far"))
        self.assertEqual([], self._errors(line + d.step(100, 50, 1), "label-far"))

    def test_short_service_name_fails(self):
        short = ('<g data-role="icon" data-name="Lambda" data-box="150 80 40 40" '
                 'data-icon="service:AWS Lambda"></g>')
        self.assertTrue(self._errors(short, "short-name"))
        full = short.replace('data-name="Lambda"', 'data-name="AWS Lambda"')
        ja = short.replace('data-name="Lambda"', 'data-name="注文処理"')
        self.assertEqual([], self._errors(full + ja.replace("150 80", "250 80"), "short-name"))

    def test_empty_subnet_frame_fails(self):
        empty = '<rect data-role="group" data-name="ALB subnet" data-box="100 20 280 160"/>'
        self.assertTrue(self._errors(empty, "empty-frame"))
        self.assertEqual([], self._errors(empty + self._icon("AWS Lambda", 150), "empty-frame"))

    def test_load_balancer_that_forwards_nothing_fails(self):
        alb = self._icon("Application Load Balancer", 150)
        into = d.arrow("20,100 146,100", "#5B6470", "url(#m)")
        onward = d.arrow("194,100 300,100", "#5B6470", "url(#m)")
        self.assertTrue(self._errors(alb + into, "dead-end"))
        self.assertEqual([], self._errors(alb + into + onward, "dead-end"))

    def test_third_party_with_aws_icon_fails(self):
        redis = ('<g data-role="icon" data-name="Redis Enterprise Cloud" data-box="150 80 40 40" '
                 'data-icon="resource:Amazon ElastiCache ElastiCache for Redis"></g>')
        self.assertTrue(self._errors(redis, "vendor-icon"))

    def test_icon_records_official_name(self):
        self.assertIn('data-icon="service:Amazon CloudFront"', d.icon("Amazon CloudFront", 0, 0))

    def test_skipped_step_number_fails(self):
        body = d.step(50, 50, 1) + d.step(150, 50, 3)
        self.assertTrue(self._errors(body, "step-sequence"))
        self.assertEqual([], self._errors(d.step(50, 50, 1) + d.step(150, 50, 2), "step-sequence"))

    def test_small_step_between_two_icons_fails(self):
        icons = ('<g data-role="icon" data-name="a" data-box="20 40 40 40"></g>'
                 '<g data-role="icon" data-name="b" data-box="20 140 40 40"></g>')
        # down 20, across 0 -> a 20 px S-step between icons that could share a column
        s_route = d.arrow("40,84 40,110 60,110 60,136", "#8C4FFF", None)
        self.assertTrue(self._errors(icons.replace('20 140', '40 140') + s_route, "jog"))


class LabelCrowdingTest(unittest.TestCase):
    def _labels(self, gap):
        a = '<text data-role="label" data-box="20 50 60 10">AWS Lambda</text>'
        b = f'<text data-role="label" data-box="{80 + gap} 50 80 10">Amazon DynamoDB</text>'
        return [e for e in layout.lint(VIEW.format(a + b)) if e.startswith("label-crowding")]

    def test_names_touching_or_slightly_overlapping_fail(self):
        self.assertTrue(self._labels(4))
        self.assertTrue(self._labels(-2))  # 2 px overlap hides inside overlap's 1 px tolerance

    def test_names_with_a_word_gap_pass(self):
        self.assertEqual([], self._labels(14))


class SpanAndLabelTest(unittest.TestCase):
    TWINS = ('<rect data-role="group" data-name="ALB subnet" data-box="20 40 160 80"/>'
             '<rect data-role="group" data-name="ALB subnet" data-box="200 40 160 80"/>')

    def _errors(self, body, prefix):
        return [e for e in layout.lint(VIEW.format(body)) if e.startswith(prefix)]

    def _span(self, x, w):
        return (f'<rect data-role="span" data-name="ALB" data-box="{x} 60 {w} 40"/>'
                '<g data-role="span-icon" data-name="ALB" '
                f'data-box="{x + w / 2 - 10} 70 20 20"></g>')

    def test_span_centred_on_the_boundary_passes(self):
        self.assertEqual([], self._errors(self.TWINS + self._span(100, 180), "span-uneven"))

    def test_span_lopsided_fails(self):
        self.assertTrue(self._errors(self.TWINS + self._span(30, 230), "span-uneven"))

    def test_arrow_into_span_away_from_icon_fails(self):
        body = self._span(100, 180) + d.arrow("120,10 120,58", "#5B6470", "url(#m)")
        self.assertTrue(self._errors(body, "span-edge"))
        on_axis = self._span(100, 180) + d.arrow("190,10 190,58", "#5B6470", "url(#m)")
        self.assertEqual([], self._errors(on_axis, "span-edge"))

    def test_line_label_far_from_its_line_fails(self):
        line = d.arrow("20,150 300,150", "#5B6470", None)
        near = '<text data-role="onarrow" data-box="100 136 40 9">VIF</text>'
        far = '<text data-role="onarrow" data-box="100 90 40 9">VIF</text>'
        self.assertEqual([], self._errors(line + near, "label-far"))
        self.assertTrue(self._errors(line + far, "label-far"))


if __name__ == "__main__":
    unittest.main()
