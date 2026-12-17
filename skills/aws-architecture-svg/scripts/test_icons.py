"""Tests for where the skill keeps its files and how it fetches the Asset Package.

No network and no real Asset Package: a tiny zip stands in for the release.
"""

import hashlib
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import icons

SVG = b'<svg viewBox="0 0 32 32"><rect width="32" height="32"/></svg>'
EC2 = "Architecture-Service-Icons_01012099/Arch_Compute/32/Arch_Amazon-EC2_32.svg"


class PackageLocationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        env = {
            "XDG_CONFIG_HOME": str(self.tmp / "config"),
            "XDG_CACHE_HOME": str(self.tmp / "cache"),
        }
        self.env = mock.patch.dict(os.environ, env)
        self.env.start()
        os.environ.pop("AWS_ICON_PACKAGE", None)
        icons.index.cache_clear()
        self.addCleanup(self.env.stop)
        self.addCleanup(icons.index.cache_clear)

    def _zip(self, names: dict[str, bytes]) -> Path:
        zp = self.tmp / "pkg.zip"
        with zipfile.ZipFile(zp, "w") as z:
            for n, data in names.items():
                z.writestr(n, data)
        return zp

    def _pin(self, zp: Path):
        digest = hashlib.sha256(zp.read_bytes()).hexdigest()
        pin = {"version": "01012099", "url": "https://example.invalid/p.zip", "sha256": digest}
        return mock.patch.object(icons, "pinned", return_value=pin)

    def test_dirs_follow_xdg_and_skill_name(self):
        self.assertEqual(self.tmp / "config/fsi-ra/aws-architecture-svg", icons.config_dir())
        self.assertEqual(self.tmp / "cache/fsi-ra/aws-architecture-svg", icons.cache_dir())

    def test_missing_package_tells_how_to_fetch(self):
        with self.assertRaises(FileNotFoundError) as cm:
            icons.asset_package()
        self.assertIn("icons.py fetch", str(cm.exception))

    def test_fetch_from_zip_extracts_only_svgs_into_cache(self):
        zp = self._zip({
            EC2: SVG,
            EC2.replace(".svg", ".png"): b"png",
            "__MACOSX/._x.svg": b"junk",
            "Architecture-Service-Icons_01012099/.DS_Store": b"",
        })
        with self._pin(zp):
            root = icons.fetch(zp)
            self.assertEqual(icons.cache_dir() / "asset-package/01012099", root)
            self.assertEqual(root, icons.asset_package())
            files = sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())
            self.assertEqual([EC2], files)
            self.assertEqual("Amazon EC2", icons.resolve("service:Amazon EC2").name)

    def test_digest_mismatch_is_refused_and_keeps_nothing(self):
        zp = self._zip({EC2: SVG})
        with self._pin(zp):
            other = self._zip({EC2: SVG + b" "})
            with self.assertRaises(ValueError):
                icons.fetch(other)
            self.assertFalse((icons.cache_dir() / "asset-package/01012099").exists())

    def test_path_traversal_in_zip_is_refused(self):
        zp = self._zip({"../evil.svg": SVG})
        with self._pin(zp), self.assertRaises(ValueError):
            icons.fetch(zp)
        self.assertFalse((self.tmp / "cache/fsi-ra/evil.svg").exists())

    def test_environment_variable_overrides_cache(self):
        own = self.tmp / "own"
        own.mkdir()
        with mock.patch.dict(os.environ, {"AWS_ICON_PACKAGE": str(own)}):
            self.assertEqual(own, icons.asset_package())

    def test_download_retries_transient_errors_only(self):
        import urllib.error

        calls = []

        def flaky(url, timeout):
            calls.append(url)
            raise urllib.error.URLError("temporary")

        with mock.patch("urllib.request.urlopen", flaky), mock.patch("time.sleep"):
            with self.assertRaises(urllib.error.URLError):
                icons._download("https://example.invalid/p.zip", self.tmp / "x.zip")
        self.assertEqual(3, len(calls))

        def gone(url, timeout):
            calls.append(url)
            raise urllib.error.HTTPError(url, 404, "not found", None, None)

        calls.clear()
        with mock.patch("urllib.request.urlopen", gone), mock.patch("time.sleep"):
            with self.assertRaises(urllib.error.HTTPError):
                icons._download("https://example.invalid/p.zip", self.tmp / "x.zip")
        self.assertEqual(1, len(calls))

    def test_non_https_download_is_refused(self):
        with self.assertRaises(ValueError):
            icons._download("http://example.invalid/p.zip", self.tmp / "x.zip")


if __name__ == "__main__":
    unittest.main()
