"""貫通は防御の上昇として数えない（2026-11-29 Antigravity レビュー）。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from enhance_items_data import analyze_stat_tags  # noqa: E402
from generate_all_items import determine_categories  # noqa: E402


class PenetrationIsNotDefenseTests(unittest.TestCase):
    def test_penetration_items_are_not_tank_or_armor(self):
        self.assertNotIn("TANK", determine_categories("x", "", ["攻撃力 +35", "物理防御貫通 +30%"], [], {}))
        self.assertNotIn("TANK", determine_categories("x", "", ["魔力 +95", "魔法防御貫通 +40%"], [], {}))
        tags = analyze_stat_tags({"stats_summary": "攻撃力 +20 | 物理防御貫通 +18%", "description": "armor penetration"})
        self.assertNotIn("AR", tags)
        self.assertIn("LETHALITY", tags)

    def test_real_defense_is_still_counted(self):
        self.assertIn("TANK", determine_categories("x", "", ["体力 +400", "物理防御 +40"], [], {}))
        self.assertIn("TANK", determine_categories("x", "", ["魔法防御 +50"], [], {}))
        self.assertIn("AR", analyze_stat_tags({"stats_summary": "物理防御 +40", "description": ""}))
        self.assertIn("AR", analyze_stat_tags({"stats_summary": "", "stats": {"FlatArmorMod": 30}}))


class TagsComeFromStatsOnlyTests(unittest.TestCase):
    """2026-12-02 全体レビュー #45：説明文の部分一致でタグを付けない。"""

    def test_description_words_do_not_add_tags(self):
        item = {"stats_summary": "体力 +350 | 物理防御 +75",
                "description": "クールダウン 移動速度を低下させる クリティカルダメージを軽減 attack damage"}
        self.assertEqual(analyze_stat_tags(item), ["AR", "HP"])

    def test_summary_entries_are_read_exactly(self):
        item = {"stats_summary": "攻撃力 +50 | 魔法防御 +35 | ライフ スティール +10% | スキルヘイスト +15"}
        self.assertEqual(analyze_stat_tags(item), ["AD", "AH", "MR", "VAMP"])
        self.assertEqual(analyze_stat_tags({"stats_summary": "魔法防御貫通 +12 | 移動速度 +45"}), ["MAGICPEN", "MS"])

    def test_entries_after_the_third_are_tagged(self):
        # stats_summary は先頭3項目だけの要約。4項目目以降（トリニティ フォースのスキルヘイストなど）も stats_list から付ける
        item = {"stats": {"FlatPhysicalDamageMod": 36, "PercentAttackSpeedMod": 0.3, "FlatHPPoolMod": 333},
                "stats_list": ["攻撃力 +36", "攻撃速度 +30%", "体力 +333", "スキルヘイスト +15", "基本体力自動回復 +100%"],
                "stats_summary": "攻撃力 +36 | 攻撃速度 +30% | 体力 +333"}
        self.assertEqual(analyze_stat_tags(item), ["AD", "AH", "AS", "HP", "HPREGEN"])

    def test_catalog_tags_cover_every_listed_stat(self):
        import json
        catalog = json.loads((Path(__file__).resolve().parents[1] / "merged_data/all_items.json").read_text(encoding="utf-8"))
        for iid, item in catalog.items():
            with self.subTest(item=iid):
                self.assertEqual(item.get("stat_tags"), analyze_stat_tags(item))


if __name__ == "__main__":
    unittest.main()
