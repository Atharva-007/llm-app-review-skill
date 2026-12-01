"""Tests for verify_packages.py: offline by default, names only, mockable fetcher. No real network is used."""
from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path

import _tmp  # noqa: F401

SKILL = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SKILL / "scripts"))
import verify_packages as vp  # noqa: E402


def project(tmp: str) -> Path:
    root = Path(tmp)
    (root / "requirements.txt").write_text("requests==2.0\nfake-ai-sdk==0.1\n", encoding="utf-8")
    (root / "package.json").write_text(json.dumps({"dependencies": {"left-pad": "1.0"}}), encoding="utf-8")
    return root


class VerifyPackagesTests(unittest.TestCase):
    def test_default_is_offline_and_makes_no_request(self):
        calls = []

        def boom(url, timeout=10):
            calls.append(url)
            raise AssertionError("network used without --network")

        with tempfile.TemporaryDirectory() as tmp:
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = vp.main([str(project(tmp)), "--format", "json"], fetch=boom)
        data = json.loads(out.getvalue())
        self.assertEqual(rc, 0)
        self.assertFalse(data["network"])
        self.assertEqual(calls, [])
        self.assertIn({"ecosystem": "pypi", "name": "fake-ai-sdk"}, data["would_query"])

    def test_network_mode_with_mock_registry(self):
        seen = []

        def fake(url, timeout=10):
            seen.append(url)
            if "fake-ai-sdk" in url:
                raise urllib.error.HTTPError(url, 404, "nf", {}, None)
            if "pypi.org" in url:
                return 200, {"releases": {"1.0": [{"upload_time": "2015-02-01T00:00:00"}]}}
            return 200, {"time": {"created": "2014-05-05T00:00:00.000Z"}}

        with tempfile.TemporaryDirectory() as tmp:
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                vp.main([str(project(tmp)), "--network", "--format", "json"], fetch=fake)
        res = {r["name"]: r for r in json.loads(out.getvalue())["results"]}
        self.assertEqual(res["requests"]["result"], "found")
        self.assertIn("2015-02-01", res["requests"]["detail"])
        self.assertEqual(res["fake-ai-sdk"]["result"], "not-found")
        self.assertEqual(res["left-pad"]["result"], "found")
        # only registry hosts and package names appear in requests (no paths or source)
        for u in seen:
            self.assertTrue(u.startswith(("https://pypi.org/pypi/", "https://registry.npmjs.org/", "https://search.maven.org/")), u)
            self.assertNotIn(str(tmp), u)

    def test_lookup_failure_is_unverified_not_invalid(self):
        def down(url, timeout=10):
            raise OSError("no network")
        self.assertEqual(vp.check("pypi", "x", down)["result"], "error")


if __name__ == "__main__":
    unittest.main()
