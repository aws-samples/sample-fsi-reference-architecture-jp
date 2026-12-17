"""render.py: in-process engines, engine-diff and text measurement (need the png extra)."""

import tempfile
import unittest
from pathlib import Path

import render

SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 240 80" width="240" height="80">'
    '<rect x="10" y="10" width="220" height="60" fill="none" stroke="#232f3e" stroke-width="2"/>'
    "{extra}</svg>"
)
LABEL = (
    '<text x="120" y="48" font-family="Helvetica" font-size="20" text-anchor="middle">'
    "Amazon S3</text>"
)

HAVE_BOTH = bool(render._cairosvg() and render._pyvips())


class RegionsTest(unittest.TestCase):
    def test_touching_cells_merge_into_one_box(self):
        boxes = render._regions([(0, 0), (7, 0), (14, 0), (100, 100)], 7.5)
        self.assertEqual(["0,0 22x8", "100,100 8x8"], boxes)


@unittest.skipUnless(HAVE_BOTH, "png extra (cairosvg + pyvips-binary) not installed")
class EnginesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def _png(self, engine: str, svg: str) -> Path:
        png = self.tmp / f"{engine}.png"
        self.assertTrue(render.ENGINES[engine](svg, png, 1.0))
        return png

    def test_both_engines_draw_the_same_figure_alike(self):
        svg = SVG.format(extra=LABEL)
        cells = render.engine_diff(self._png("cairo", svg), self._png("librsvg", svg), 1.0)
        self.assertEqual([], cells)

    def test_an_element_missing_in_one_image_is_reported_where_it_is(self):
        a = self._png("cairo", SVG.format(extra=LABEL))
        b = self._png("librsvg", SVG.format(extra=""))
        cells = render.engine_diff(a, b, 1.0)
        self.assertTrue(cells)
        self.assertTrue(all(60 <= x <= 180 and 24 <= y <= 60 for x, y in cells), cells)

    def test_external_files_are_not_read(self):
        secret = self.tmp / "outside.svg"
        secret.write_text(SVG.format(extra='<rect width="240" height="80" fill="#000"/>'))
        svg = SVG.format(extra=f'<image href="{secret.as_uri()}" width="240" height="80"/>')
        blank = self._png("librsvg", SVG.format(extra=""))
        for engine, draw in render.ENGINES.items():
            png = self.tmp / f"external-{engine}.png"
            try:
                drawn = draw(svg, png, 1.0)
            except Exception:  # noqa: BLE001  refusing the whole figure is also acceptable
                drawn = False
            if drawn:  # drawn, but the outside file must not appear in it
                self.assertEqual([], render.engine_diff(png, blank, 1.0), engine)

    def test_measure_uses_the_wider_engine_and_escapes_markup(self):
        items = [("Amazon S3", 13, False), ("Amazon S3", 13, True), ("a < b & c", 13, False)]
        cairo = render._cairo_widths("Helvetica", items)
        pango = render._pango_widths("Helvetica", items)
        widths = render.measure_texts("Helvetica, Arial, sans-serif", items)
        self.assertEqual([max(p) for p in zip(cairo, pango)], widths)
        self.assertGreater(widths[1], widths[0])
        self.assertGreater(widths[2], 0)
        self.assertIn("Cairo and Pango", render.MEASURE["how"])


if __name__ == "__main__":
    unittest.main()
