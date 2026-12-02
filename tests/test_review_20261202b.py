"""2026-12-02 全体レビュー #45・#53（LoLDB）の回帰テスト。合成データだけを使う。"""
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import audit_normalization  # noqa: E402
from pwa_builder import packager  # noqa: E402


class ManifestIconTests(unittest.TestCase):
    def test_declared_sizes_match_the_files(self):
        from PIL import Image
        manifest = json.loads(packager._MANIFEST_CONTENT)
        for icon in manifest["icons"]:
            with self.subTest(icon=icon["src"]), Image.open(ROOT / icon["src"]) as image:
                width, height = (int(value) for value in icon["sizes"].split("x"))
                self.assertEqual(image.size, (width, height))
        self.assertIn("512x512", [icon["sizes"] for icon in manifest["icons"]])


class EvidenceLoadedOnceTests(unittest.TestCase):
    def test_sync_reads_items_and_evidence_once(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            (base / "merged_data").mkdir()
            champions = {name: {"id": name} for name in ("Synthetic1", "Synthetic2", "Synthetic3")}
            (base / "merged_data/all_champions.json").write_text(json.dumps(champions), encoding="utf-8")
            with (patch.object(audit_normalization, "load_normalization_inputs", return_value=({}, [])) as load,
                  patch.object(audit_normalization, "normalize_champion", side_effect=lambda champ, items, evidence: champ),
                  patch("data_transaction.require_recovered"), patch("data_transaction.publish") as publish,
                  patch("builtins.print")):
                audit_normalization.sync_confirmed_evidence(base)
        load.assert_called_once_with(base)
        self.assertEqual(len(publish.call_args.args[1]), 4)   # 個別3件とマスター

    def test_entry_points_use_the_shared_sync(self):
        for name in ("build_advanced_champion_data", "enrich_role_builds"):
            module = __import__(name)
            with self.subTest(name=name), patch.object(audit_normalization, "sync_confirmed_evidence") as sync:
                module.main()
            sync.assert_called_once_with(ROOT)


class PageMarkupTests(unittest.TestCase):
    def test_zoom_is_allowed(self):
        template = (ROOT / "pwa_templates/index.html.tmpl").read_text(encoding="utf-8")
        viewport = re.search(r'<meta name="viewport" content="([^"]*)"', template).group(1)
        self.assertNotIn("user-scalable=no", viewport)
        self.assertNotIn("maximum-scale", viewport)

    def test_css_variables_are_defined(self):
        css = (ROOT / "pwa_templates/styles.css").read_text(encoding="utf-8")
        defined = set(re.findall(r"(--[\w-]+)\s*:", css))
        used = set(re.findall(r"var\((--[\w-]+)", css))
        self.assertEqual(used - defined, set())

    def test_image_urls_are_not_escaped_before_validation(self):
        app = (ROOT / "pwa_templates/app.js").read_text(encoding="utf-8")
        self.assertNotRegex(app, r"/img/(champion|item)/\$\{escapeHtml\(")


if __name__ == "__main__":
    unittest.main()
