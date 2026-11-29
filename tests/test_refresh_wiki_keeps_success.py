"""refresh_wiki.py：一時的な取得失敗で、前回取得できた wiki 抜粋を消さない（2026-11-29 Antigravity レビュー）。"""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import refresh_wiki  # noqa: E402


class RefreshWikiKeepsSuccessTests(unittest.TestCase):
    def test_failed_fetch_keeps_previous_success_and_exits_nonzero(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            for sub in ("champions_data", "strategy_data", "docs"):
                (base / sub).mkdir()
            (base / "docs/LoL_URL_list.md").write_text("", encoding="utf-8")
            for cid, name in (("Ahri", "アーリ"), ("Annie", "アニー")):
                (base / "champions_data" / f"{cid}.json").write_text(
                    json.dumps({"id": cid, "name": name}, ensure_ascii=False), encoding="utf-8")
            success = {"status": "success", "fetched_at": "2026-11-01T00:00:00+09:00", "sections": {"考察": "x"}}
            (base / "strategy_data/ahri.json").write_text(json.dumps({"wiki_info": success}), encoding="utf-8")
            (base / "strategy_data/annie.json").write_text(json.dumps({}), encoding="utf-8")
            urls = {"ahri": "https://example.invalid/ahri", "annie": "https://example.invalid/annie"}

            def fail(url):
                raise TimeoutError("timed out")

            with (patch.object(refresh_wiki, "BASE", base),
                  patch.object(refresh_wiki, "wiki_url_map", return_value=urls),
                  patch.object(refresh_wiki, "fetch_wiki", side_effect=fail),
                  patch.object(refresh_wiki.time, "sleep"),
                  patch.object(sys, "argv", ["refresh_wiki.py"])):
                with self.assertRaises(SystemExit) as raised:
                    refresh_wiki.run()
            self.assertEqual(raised.exception.code, 1)
            kept = json.loads((base / "strategy_data/ahri.json").read_text(encoding="utf-8"))
            self.assertEqual(kept["wiki_info"], success)
            # 前回の成功がない分は、失敗を成功に見せずに記録する
            fresh = json.loads((base / "strategy_data/annie.json").read_text(encoding="utf-8"))
            self.assertEqual(fresh["wiki_info"]["status"], "failed")
            report = {r["champion_id"]: r for r in json.loads(
                (base / "docs/wiki_refresh_report.json").read_text(encoding="utf-8"))}
            self.assertEqual(report["Ahri"]["status"], "failed")
            self.assertEqual(report["Ahri"]["kept_previous_fetched_at"], success["fetched_at"])


if __name__ == "__main__":
    unittest.main()
