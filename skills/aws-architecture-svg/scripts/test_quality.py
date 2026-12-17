"""Regression tests for declarative quality and semantic audit features."""

from pathlib import Path
import tempfile
import unittest

import audit
import diagram as d
import layout


class DeclarativeLayoutTest(unittest.TestCase):
    def _svg(self, body: str) -> str:
        return f'<svg viewBox="0 0 300 100">{body}</svg>'

    def test_aligned_distributed_centred_symmetric_members_pass(self):
        parent = (
            '<rect data-role="group" data-name="row" data-key="root" '
            'data-box="0 0 300 100"/>'
        )
        items = "".join(
            f'<g data-role="icon" data-name="i{index}" data-box="{x} 40 20 20" '
            f'data-member-of="root" data-align="y:row" data-distribute="x:row"'
            + (' data-symmetry="x:pair"' if index in (0, 2) else '')
            + (' data-centre-in="root"' if index == 1 else '')
            + '/>'
            for index, x in enumerate((40, 140, 240))
        )
        self.assertEqual([], layout.lint(self._svg(parent + items)))

    def test_bad_declarative_constraints_fail(self):
        svg = self._svg(
            '<rect data-role="group" data-name="row" data-key="root" '
            'data-box="0 0 300 100"/>'
            '<g data-role="icon" data-name="a" data-box="20 40 20 20" '
            'data-member-of="root" data-align="y:row" data-distribute="x:row"/>'
            '<g data-role="icon" data-name="b" data-box="120 44 20 20" '
            'data-member-of="root" data-align="y:row" data-distribute="x:row"/>'
            '<g data-role="icon" data-name="c" data-box="260 40 20 20" '
            'data-member-of="missing" data-align="y:row" data-distribute="x:row"/>'
        )
        errors = layout.lint(svg)
        self.assertTrue(any(error.startswith("unknown-parent:") for error in errors))
        self.assertTrue(any(error.startswith("misaligned:") for error in errors))
        self.assertTrue(any(error.startswith("uneven-gap:") for error in errors))

    def test_declared_boundary_only_exempts_named_frame(self):
        allowed = self._svg(
            '<rect data-role="group" data-name="VPC" data-box="50 10 200 80"/>'
            '<g data-role="icon" data-name="IGW" data-box="40 40 20 20" '
            'data-boundary="VPC"/>'
        )
        self.assertEqual([], layout.lint(allowed))
        rejected = allowed.replace('data-name="VPC"', 'data-name="Region"')
        self.assertTrue(any(error.startswith("straddle:") for error in layout.lint(rejected)))


    def test_legend_touching_view_edge_fails(self):
        tight = '<rect data-role="overlay" data-name="Legend" data-box="10 20 100 78"/>'
        roomy = '<rect data-role="overlay" data-name="Legend" data-box="10 20 100 60"/>'
        self.assertTrue(any(e.startswith("view-margin:")
                            for e in layout.lint(self._svg(tight))))
        self.assertEqual([], layout.lint(self._svg(roomy)))

    def test_label_touching_frame_inside_fails(self):
        frame = '<rect data-role="group" data-name="Region" data-box="10 10 200 80"/>'
        tight = '<text data-role="label" data-name="Name" data-box="150 40 58 10">Name</text>'
        roomy = '<text data-role="label" data-name="Name" data-box="140 40 50 10">Name</text>'
        self.assertTrue(any(e.startswith("frame-clearance:")
                            for e in layout.lint(self._svg(frame + tight))))
        self.assertEqual([], layout.lint(self._svg(frame + roomy)))

    def test_step_marker_touching_frame_fails(self):
        frame = '<rect data-role="group" data-name="Region" data-box="50 10 200 80"/>'
        near = '<circle data-role="onarrow" data-box="52 40 16 16"/>'
        clear = '<circle data-role="onarrow" data-box="80 40 16 16"/>'
        self.assertTrue(any(e.startswith("frame-clearance:")
                            for e in layout.lint(self._svg(frame + near))))
        self.assertEqual([], layout.lint(self._svg(frame + clear)))


class StyleRuleTest(unittest.TestCase):
    def _svg(self, body: str, pad: str = "40") -> str:
        return f'<svg viewBox="0 0 300 100" data-max-padding="{pad}">{body}</svg>'

    def test_arrow_ending_at_a_dot_is_not_dangling(self):
        import diagram as D

        defs, url = D.marker("t", "a", "#ff0000")
        line = D.arrow("20,50 95,50", "#ff0000", url)

        def dangling(body):
            return any(e.startswith("dangling-arrow:") for e in layout.lint(self._svg(defs + body)))

        self.assertTrue(dangling(line))
        self.assertFalse(dangling(line + D.dot(100, 50, "#ff0000")))
        self.assertFalse(dangling(line + D.cell(90, 30, 60, 40)))

    def test_legend_row_without_a_drawn_line_fails(self):
        import diagram as D

        defs, url = D.marker("u", "a", "#ff0000")
        line = D.arrow("20,50 95,50", "#ff0000", url) + D.dot(100, 50, "#ff0000")
        rows = [("arrow", "#ff0000", "used")]

        def unused(extra_rows, body=line):
            svg = self._svg(defs + body + D.legend(150, 10, None, rows + extra_rows))
            return [e for e in layout.lint(svg) if e.startswith("legend-unused:")]

        self.assertEqual([], unused([]))
        self.assertEqual(1, len(unused([("arrow", "#00aa00", "never drawn")])))
        arc, _, _ = D.arc(20, 80, 95, 80, 10, "#00aa00", url, vertical=False)
        self.assertEqual([], unused([("arrow", "#00aa00", "arc")], line + arc))

    def test_marker_colour_must_match_line(self):
        defs = ('<defs><marker id="m1"><path fill="#000000"/></marker>'
                '<marker id="m2"><path fill="#ff0000"/></marker></defs>')
        line = '<polyline data-role="arrow" data-pts="10,10 60,10" stroke="#ff0000" '
        bad = line + 'marker-end="url(#m1)"/>'
        good = line + 'marker-end="url(#m2)"/>'

        def found(body):
            return any(e.startswith("marker-color:") for e in layout.lint(self._svg(defs + body)))

        self.assertTrue(found(bad))
        self.assertFalse(found(good))

    def test_crossing_and_near_misalignment(self):
        cross = ('<polyline data-role="arrow" data-pts="10,50 200,50"/>'
                 '<polyline data-role="arrow" data-pts="100,10 100,90"/>')
        self.assertTrue(any(e.startswith("arrow-crossing:") for e in layout.lint(self._svg(cross))))
        icons = ('<g data-role="icon" data-name="a" data-box="20 40 20 20"/>'
                 '<g data-role="icon" data-name="b" data-box="200 43 20 20"/>')
        found = [e for e in layout.lint(self._svg(icons)) if e.startswith("near-misaligned:")]
        self.assertTrue(found)

    def test_excess_padding_and_fit_group(self):
        loose = ('<rect data-role="group" data-name="G" data-box="0 0 300 100"/>'
                 '<g data-role="icon" data-name="a" data-box="140 40 20 20"/>')
        self.assertTrue(any(e.startswith("excess-padding:") for e in layout.lint(self._svg(loose))))
        import diagram as d
        body = '<g data-role="icon" data-name="a" data-box="100 100 40 40"/>'
        _, box = d.fit_group("generic", "G", body, pad=10)
        self.assertEqual((90, 64, 60, 86), box)


class DiagramMetadataTest(unittest.TestCase):
    def test_typed_relation_is_written(self):
        result = d.arrow(
            "0,0 10,0",
            "#000",
            None,
            flow="request",
            source="client",
            target="api",
            relation="invoke",
        )
        self.assertIn('data-flow="request"', result)
        self.assertIn('data-source="client"', result)
        self.assertIn('data-target="api"', result)
        self.assertIn('data-relation="invoke"', result)

    def test_grid_positions_and_repeat(self):
        positions = d.grid_positions(10, 20, 5, 3, 40, 30, 5, 7)
        self.assertEqual([(10, 20), (55, 20), (100, 20), (10, 57), (55, 57)], positions)
        rendered = d.repeat(
            lambda i, x, y: f"{i}:{x},{y};",
            positions[:2],
        )
        self.assertEqual("0:10,20;1:55,20;", rendered)


class AuditManifestTest(unittest.TestCase):
    def test_required_and_forbidden_relations(self):
        svg = (
            '<svg viewBox="0 0 100 100">'
            '<g data-role="icon" data-key="client" data-name="Client" data-box="0 0 10 10"/>'
            '<g data-role="icon" data-key="api" data-name="API" data-box="20 0 10 10"/>'
            '<polyline data-role="arrow" data-pts="10,5 20,5" '
            'data-flow="request" data-source="client" data-target="api" '
            'data-relation="invoke"/>'
            '</svg>'
        )
        manifest = (
            '[counts]\n'
            '"role.icon" = 2\n'
            '"flow.request" = 1\n'
            '"key.client" = 1\n'
            '[[required_relations]]\n'
            'source = "client"\n'
            'target = "api"\n'
            'relation = "invoke"\n'
            '[[forbidden_relations]]\n'
            'source = "api"\n'
            'target = "client"\n'
            'relation = "invoke"\n'
        )
        with tempfile.TemporaryDirectory() as tmp:
            svg_path = Path(tmp) / "figure.svg"
            manifest_path = Path(tmp) / "audit.toml"
            svg_path.write_text(svg, encoding="utf-8")
            manifest_path.write_text(manifest, encoding="utf-8")
            self.assertEqual([], audit.evaluate(svg_path, manifest_path))
            changed = svg.replace('data-target="api"', 'data-target="other"')
            svg_path.write_text(changed, encoding="utf-8")
            self.assertTrue(audit.evaluate(svg_path, manifest_path))



class ArrowEndRuleTest(unittest.TestCase):
    """Faults found only by eye in round 3, now caught by lint."""

    M = '<defs><marker id="h"><path fill="#111"/></marker></defs>'
    ICON = '<g data-role="icon" data-box="{} {} 40 40" data-name="{}"></g>'

    def svg(self, body):
        return f'<svg viewBox="0 0 400 300">{self.M}{body}</svg>'

    def arrow(self, pts):
        return (f'<polyline data-role="arrow" stroke="#111" marker-end="url(#h)" '
                f'data-pts="{pts}"/>')

    def rules(self, body):
        return {e.split(":")[0] for e in layout.lint(self.svg(body))}

    def test_head_under_later_opaque_shape(self):
        card = '<rect data-role="card" fill="#fff" data-box="150 10 100 80"/>'
        self.assertIn("hidden-arrow", self.rules(self.ICON.format(20, 20, "a")
                                                 + self.arrow("60,40 200,40") + card))
        self.assertNotIn("hidden-arrow", self.rules(card + self.ICON.format(20, 20, "a")
                                                    + self.arrow("60,40 200,40")))

    def test_head_pointing_at_nothing(self):
        a = self.ICON.format(20, 20, "a")
        self.assertIn("dangling-arrow", self.rules(a + self.arrow("60,40 200,40")))
        self.assertNotIn("dangling-arrow", self.rules(
            a + self.ICON.format(200, 20, "b") + self.arrow("60,40 200,40")))

    def test_small_step_is_a_jog(self):
        ends = self.ICON.format(20, 20, "a") + self.ICON.format(300, 30, "b")
        self.assertIn("jog", self.rules(ends + self.arrow("60,40 180,40 180,50 300,50")))
        self.assertNotIn("jog", self.rules(ends + self.arrow("60,40 180,40 180,140 300,140")))

    def test_arrow_along_frame_edge(self):
        g = '<rect data-role="group" fill="none" data-box="100 50 200 100" data-name="g"/>'
        ends = self.ICON.format(20, 130, "a") + self.ICON.format(320, 130, "b")
        self.assertIn("on-frame", self.rules(g + ends + self.arrow("60,150 320,150")))
        self.assertNotIn("on-frame", self.rules(g + ends + self.arrow("60,165 320,165")))

    def test_declared_alignment_gap_is_allowed(self):
        def frame(meta=""):
            return (f'<svg viewBox="0 0 400 400" data-max-padding="40">'
                    f'<rect data-role="group" fill="none" data-box="10 10 200 300" '
                    f'data-name="g"{meta}/>' + self.ICON.format(90, 200, "a") + '</svg>')
        top = [e for e in layout.lint(frame()) if "empty top" in e]
        self.assertTrue(top)
        self.assertFalse([e for e in layout.lint(frame(' data-pad-ok="top"'))
                          if "empty top" in e])

    def test_arrow_style_needs_a_legend_entry(self):
        ends = self.ICON.format(20, 20, "a") + self.ICON.format(200, 20, "b")
        legend = '<line stroke="#111" data-role="legend-sample"/>'
        dashed = ('<polyline data-role="arrow" stroke="#111" stroke-dasharray="4 3" '
                  'marker-end="url(#h)" data-pts="60,40 200,40"/>')
        self.assertIn("legend-missing", self.rules(ends + legend + dashed))
        self.assertNotIn("legend-missing", self.rules(ends + legend + self.arrow("60,40 200,40")))

    def test_numbered_list_in_text_needs_circles(self):
        listed = '<text x="10" y="20">1 Capacity  2 Approval  3 Routing</text>'
        plain = '<text x="10" y="20">Maximum resiliency: 4 connections</text>'
        self.assertIn("bare-number", self.rules(listed))
        self.assertNotIn("bare-number", self.rules(plain))

    def test_neighbour_gap_follows_padding(self):
        def row(x2, between=""):
            return ('<svg viewBox="0 0 600 200" data-max-padding="40" data-max-gap="80">'
                    + self.ICON.format(20, 80, "a") + self.ICON.format(x2, 80, "b")
                    + between + '</svg>')

        def gaps(svg):
            return [e for e in layout.lint(svg) if e.startswith("excess-gap")]
        self.assertTrue(gaps(row(200)))           # 140 px clear space
        self.assertFalse(gaps(row(120)))          # 60 px
        pill = '<rect data-role="onarrow" data-box="80 92 70 16"/>'
        self.assertFalse(gaps(row(200, pill)))    # the pill uses the space

    def test_step_key_fits_its_text(self):
        import diagram
        body, w, _ = diagram.step_key(0, 0, ("short", "a much longer step text"), cols=2)
        longest = diagram.text_width("a much longer step text", 9)
        self.assertLess(w, 2 * 20 + diagram.text_width("short", 9) + longest + 2 * 14 + 24 + 1)
        svg = f'<svg viewBox="0 0 {w + 20:g} 200" data-max-padding="40">{body}</svg>'
        self.assertFalse([e for e in layout.lint(svg) if "excess-padding" in e])

    def test_text_width_by_character_class(self):
        import diagram
        self.assertLess(diagram.text_width("iiii", 10), diagram.text_width("MMMM", 10))
        self.assertGreater(diagram.text_width("Bold", 10, True), diagram.text_width("Bold", 10))

    def test_unlinked_row_is_evenly_spaced(self):
        frame = '<rect data-role="group" data-box="0 0 600 120" data-name="ops"/>'

        def row(*xs):
            icons = "".join(self.ICON.format(x, 40, f"n{i}") for i, x in enumerate(xs))
            return f'<svg viewBox="0 0 600 120" data-max-padding="400">{frame}{icons}</svg>'

        def hits(svg):
            return [e for e in layout.lint(svg) if e.startswith("uneven-row")]
        self.assertTrue(hits(row(40, 180, 330, 430)))    # pitch 140 / 150 / 100
        self.assertFalse(hits(row(40, 175, 310, 445)))   # even pitch 135

    def test_uncommon_glyph_and_heading_clearance(self):
        def hits(body, rule):
            svg = f'<svg viewBox="0 0 400 300" data-max-padding="400">{body}</svg>'
            return [e for e in layout.lint(svg) if e.startswith(rule)]
        self.assertTrue(hits('<text x="5" y="20">⋮</text>', "unsupported-glyph"))
        self.assertFalse(hits('<text x="5" y="20">A → B … C — D</text>', "unsupported-glyph"))
        outer = ('<rect data-role="group" data-box="10 10 300 200" data-name="cloud"/>'
                 '<text data-role="group-label" data-box="40 16 60 10">AWS Cloud</text>')
        self.assertTrue(hits(outer + '<rect data-role="group" data-box="20 24 280 180"/>',
                             "heading-clearance"))
        self.assertFalse(hits(outer + '<rect data-role="group" data-box="20 40 280 160"/>',
                              "heading-clearance"))

    def test_leaf_frame_and_span_containment(self):
        import diagram

        def lint(body):
            return layout.lint(f'<svg viewBox="0 0 600 300" data-max-padding="400">{body}</svg>')
        leaf = ('<rect data-role="group" data-box="40 40 110 40" data-name="Order"/>'
                '<text data-role="group-label" data-box="72 46 30 10">Order</text>')
        self.assertTrue([e for e in lint(leaf) if e.startswith("empty-frame")])
        ns = diagram.span_frame(20, 20, 300, 120, "Tenant 1 namespace")
        pod = ('<rect data-role="group" data-box="40 50 200 70" data-name="Pods"/>'
               '<text data-role="group-label" data-box="72 56 30 10">Pods</text>'
               + self.ICON.format(60, 72, "fn"))
        found = [e for e in lint(ns + pod) if e.startswith(("empty-frame", "span-label-overlap"))]
        self.assertFalse(found)

    def test_step_key_matches_the_figure(self):
        import diagram
        key_svg, _, _ = diagram.step_key(0, 200, ("one", "two"), cols=2)

        def hits(figure_steps):
            body = "".join(diagram.step(40 + 30 * n, 40, n) for n in figure_steps) + key_svg
            svg = f'<svg viewBox="0 0 400 300" data-max-padding="400">{body}</svg>'
            return [e for e in layout.lint(svg) if e.startswith("step-mismatch")]
        self.assertFalse(hits((1, 2)))
        self.assertTrue(hits((1,)))

    def test_arrow_end_clear_of_label_and_flowchart_shapes(self):
        import diagram

        def hits(y0):
            body = ('<text data-role="label" data-box="80 100 80 9">Rocket Software</text>'
                    f'<path data-role="arrow" data-pts="120,{y0} 120,200"/>')
            svg = f'<svg viewBox="0 0 300 300" data-max-padding="400">{body}</svg>'
            return [e for e in layout.lint(svg) if e.startswith("end-clearance")]
        self.assertTrue(hits(108))
        self.assertFalse(hits(114))
        self.assertIn('rx="12"', diagram.terminal(100, 100, "Start"))
        self.assertIn("<polygon", diagram.decision(100, 100, "Done?"))

    def test_step_clear_of_stacked_frame_edges(self):
        import diagram
        back = diagram.frame_stack("generic", 40, 100, 200, 100, ["Back", "Front"])

        def hits(x):
            svg = (f'<svg viewBox="0 0 400 300" data-max-padding="400">{back}'
                   f'{diagram.step(x, 150, 1)}</svg>')
            return [e for e in layout.lint(svg) if e.startswith("stack-clearance")]
        self.assertTrue(hits(256))    # on the back frame's right edge (40 + 16 + 200)
        self.assertFalse(hits(290))   # clear of it

    def test_double_headed_arrow_needs_room(self):
        def hits(y1):
            body = (f'<path data-role="arrow" data-pts="100,100 100,{y1}" '
                    'marker-start="url(#h)" marker-end="url(#h)"/>')
            svg = f'<svg viewBox="0 0 300 300" data-max-padding="400">{self.M}{body}</svg>'
            return [e for e in layout.lint(svg) if e.startswith("short-arrow")]
        self.assertTrue(hits(120))
        self.assertFalse(hits(160))

    def test_caption_must_not_touch_a_step(self):
        def svg(cy):
            return ('<svg viewBox="0 0 300 100">'
                    '<circle data-role="onarrow" data-box="91.6 41.6 16.8 16.8"/>'
                    f'<text data-role="onarrow" data-box="90 {cy} 20 8.6">poll</text></svg>')

        def hits(s):
            return [e for e in layout.lint(s) if e.startswith("onarrow-overlap")]
        self.assertTrue(hits(svg(33.1)))     # caption bottom meets the circle top
        self.assertFalse(hits(svg(28)))      # 5 px apart

    def test_outline_must_be_concentric(self):
        g = '<rect data-role="group" fill="none" data-box="100 100 100 100" data-name="g"/>'
        bad = '<rect data-role="focus" fill="none" data-box="95 95 115 110"/>'
        good = '<rect data-role="focus" fill="none" data-box="95 95 110 110"/>'
        self.assertIn("off-concentric", self.rules(g + bad))
        self.assertNotIn("off-concentric", self.rules(g + good))


class TitleAndLanguageTest(unittest.TestCase):
    """The figure title is opt-in, and fixed words follow the figure's language."""

    def test_title_not_drawn_by_default(self):
        out = d.svg("要点", "", 100, 50)
        self.assertNotIn("<text", out)
        self.assertIn('aria-label="要点"', out)
        self.assertNotIn("data-title-band", out)
        drawn = d.svg("要点", "", 100, 50, show_title=True)
        self.assertIn(">要点</text>", drawn)
        self.assertIn('data-title-band="1"', drawn)

    def test_fixed_words_follow_language(self):
        ja, _, _ = d.step_key(0, 0, ("受付", "保存"), cols=2)
        en, _, _ = d.step_key(0, 0, ("accept", "store"), cols=2)
        self.assertIn("処理の流れ", ja)
        self.assertNotIn("How it works", ja)
        self.assertIn("How it works", en)
        self.assertIn(">凡例<", d.legend(0, 0, None, [("arrow", "#111", "リクエスト")]))
        self.assertIn(">Legend<", d.legend(0, 0, None, [("arrow", "#111", "request")]))
        tl = d.timeline("停止枠", [(0, 100, "当日", "#fff", "#111")],
                        [("方式A", [(0, 0, 100, "切り替え", "#111", True)])], ["作業"],
                        width=200, boundaries=(50,), legend_items=(("#111", "お客様"),))
        self.assertNotIn("Dashed", tl)
        self.assertNotIn("Outage", tl)
        self.assertNotIn(">停止枠<", tl)  # title is not drawn by default

    def test_english_fixed_word_in_japanese_figure_is_flagged(self):
        def rules(body):
            svg = f'<svg viewBox="0 0 400 300">{body}</svg>'
            return {e.split(":")[0] for e in layout.lint(svg)}
        self.assertIn("english-fixed-word",
                      rules('<text>How it works</text><text>受付</text>'))
        self.assertNotIn("english-fixed-word",
                         rules('<text>How it works</text><text>accept</text>'))

    def test_margin_ignores_title_band_without_title(self):
        body = '<rect data-role="group" fill="none" data-box="10 50 100 100" data-name="g"/>'
        plain = f'<svg viewBox="0 0 120 160" data-max-padding="40">{body}</svg>'
        titled = plain.replace("<svg ", '<svg data-title-band="1" ')
        self.assertTrue(any("excess-margin" in e and "top" in e for e in layout.lint(plain)))
        self.assertFalse(any("excess-margin" in e and "top" in e for e in layout.lint(titled)))

if __name__ == "__main__":
    unittest.main()
