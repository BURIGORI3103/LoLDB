"""2026-12-02 全体レビュー #45・#53（LoLDB）の回帰テスト。合成データだけを使う。"""
import json
import re
import struct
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
        # CI の依存に Pillow はないため、PNG の IHDR から幅と高さを直接読む
        manifest = json.loads(packager._MANIFEST_CONTENT)
        for icon in manifest["icons"]:
            with self.subTest(icon=icon["src"]):
                header = (ROOT / icon["src"]).read_bytes()[:24]
                self.assertEqual((header[:8], header[12:16]), (b"\x89PNG\r\n\x1a\n", b"IHDR"))
                width, height = (int(value) for value in icon["sizes"].split("x"))
                self.assertEqual(struct.unpack(">II", header[16:24]), (width, height))
        self.assertIn("512x512", [icon["sizes"] for icon in manifest["icons"]])


class EvidenceLoadedOnceTests(unittest.TestCase):
    def test_sync_reads_items_and_evidence_once(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            (base / "merged_data").mkdir()
            champions = {name: {"id": name, "patch": "16.23.1"} for name in ("Synthetic1", "Synthetic2", "Synthetic3")}
            (base / "merged_data/all_champions.json").write_text(json.dumps(champions), encoding="utf-8")
            with (patch.object(audit_normalization, "load_normalization_inputs", return_value=({"1001": {"patch": "16.23.1"}}, [])) as load,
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


class NormalizationInputGuardTests(unittest.TestCase):
    """アイテム図鑑がない・古いときに、スタート・靴・状況アイテムを黙って消さない。"""

    def champion(self, item_id="1001"):
        return {"id": "Synthetic", "patch": "16.23.1", "roles": ["TOP"], "role_data": {"TOP": {"build_patterns": [
            {"core_items": [], "starter_items": [{"item_id": item_id}], "boots_items": [], "situational_items": []}]}}}

    def test_missing_or_empty_catalog_stops(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            with self.assertRaisesRegex(ValueError, "アイテム図鑑がありません"):
                audit_normalization.load_normalization_inputs(base)
            (base / "merged_data").mkdir()
            (base / "merged_data/all_items.json").write_text("{}", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "空または形式不正"):
                audit_normalization.load_normalization_inputs(base)

    def test_unknown_item_id_stops_instead_of_being_dropped(self):
        items = {"1001": {"name": "ブーツ", "patch": "16.23.1"}}
        result = audit_normalization.normalize_champion(self.champion(), items)
        self.assertEqual(result["role_data"]["TOP"]["build_patterns"][0]["starter_items"], [{"item_id": "1001", "name": "ブーツ"}])
        with self.assertRaisesRegex(ValueError, "9999"):
            audit_normalization.normalize_champion(self.champion("9999"), items)

    def test_sync_stops_when_catalog_patch_differs(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            (base / "merged_data").mkdir()
            (base / "merged_data/all_champions.json").write_text(json.dumps({"Synthetic": self.champion()}), encoding="utf-8")
            (base / "merged_data/all_items.json").write_text(json.dumps({"1001": {"name": "ブーツ", "patch": "16.22.1"}}), encoding="utf-8")
            with (patch("data_transaction.require_recovered"), patch("data_transaction.publish") as publish,
                  self.assertRaisesRegex(ValueError, "パッチ")):
                audit_normalization.sync_confirmed_evidence(base)
        publish.assert_not_called()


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
