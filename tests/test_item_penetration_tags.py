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
        self.assertIn("AR", analyze_stat_tags({"stats_summary": "", "description": "bonus armor"}))


if __name__ == "__main__":
    unittest.main()
