"""Regression tests for geometry rules that do not require the AWS icon package."""

import tempfile
import unittest
from pathlib import Path

import layout


class LayoutLintTest(unittest.TestCase):
    def _svg(self, body: str) -> str:
        return f'<svg viewBox="0 0 400 300">{body}</svg>'

    def test_transparent_span_below_heading_passes(self):
        svg = self._svg(
            '<text data-role="group-label" data-box="20 20 40 10">AZ a</text>'
            '<rect fill="none" data-role="span" data-name="ALB" '
            'data-box="20 40 300 80"/>'
        )
        self.assertEqual([], layout.lint(svg))

    def test_span_covering_group_heading_fails(self):
        svg = self._svg(
            '<text data-role="group-label" data-box="20 20 40 10">AZ a</text>'
            '<rect fill="none" data-role="span" data-name="ALB" '
            'data-box="20 15 300 80"/>'
        )
        self.assertTrue(
            any(e.startswith("span-label-overlap:") for e in layout.lint(svg))
        )

    def test_opaque_span_fails(self):
        svg = self._svg(
            '<rect fill="#ffffff" data-role="span" data-name="ALB" '
            'data-box="20 40 300 80"/>'
        )
        self.assertTrue(any(e.startswith("opaque-span:") for e in layout.lint(svg)))

    def test_shared_and_zero_length_arrow_segments_fail(self):
        svg = self._svg(
            '<polyline data-role="arrow" data-pts="10,10 80,10 80,10"/>'
            '<polyline data-role="arrow" data-pts="40,10 120,10"/>'
        )
        errors = layout.lint(svg)
        self.assertTrue(any(e.startswith("zero-segment:") for e in errors))
        self.assertTrue(any(e.startswith("arrow-overlap:") for e in errors))


class EdgeDirectionTest(unittest.TestCase):
    def test_matching_edge_directions_pass(self):
        import diagram as d

        result = d.connect(
            d.edge(20, 20, side="right"),
            d.edge(100, 80, side="top"),
            "#000",
            None,
            path="hv",
        )
        self.assertIn("polyline", result)

    def test_wrong_destination_direction_fails(self):
        import diagram as d

        with self.assertRaisesRegex(ValueError, "destination entry"):
            d.connect(
                d.edge(20, 20, side="bottom"),
                d.edge(100, 80, side="top"),
                "#000",
                None,
                path="vh",
            )

    def test_auto_route_uses_edge_axes(self):
        import diagram as d

        points = d.route(
            d.edge(20, 20, side="right"),
            d.edge(100, 80, side="top"),
        )
        self.assertEqual("44,20 100,20 100,56", points)


class IconContentTest(unittest.TestCase):
    def test_icon_without_drawable_element_fails(self):
        import icons

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "empty.svg"
            path.write_text(
                '<svg viewBox="0 0 40 40"><title>empty</title></svg>',
                encoding="utf-8",
            )
            icons._parts.cache_clear()
            with self.assertRaisesRegex(ValueError, "no drawable vector element"):
                icons._parts(path)


if __name__ == "__main__":
    unittest.main()
