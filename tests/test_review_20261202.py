"""2026-12-02 Antigravity 全体レビュー（LoLDB #14・#16）の回帰試験。"""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import collect_wiki_matchups  # noqa: E402
import data_transaction  # noqa: E402
import enhance_items_data  # noqa: E402
from pwa_builder import changelog  # noqa: E402


class PublicTextTests(unittest.TestCase):
    """#14 公開ページと履歴 JSON に個人名・ローカルのパスを載せない。"""

    def test_personal_name_and_local_paths_are_replaced(self):
        self.assertEqual(changelog.public_text("濱田くんの対面リストを反映"), "利用者の対面リストを反映")
        self.assertEqual(
            changelog.public_text("配布用ZIPをプロジェクト直下（c:\\Project\\LoLDB\\）に統一"),
            "配布用ZIPをプロジェクト直下に統一",
        )
        self.assertEqual(
            changelog.public_text("C:\\Project は Google ドライブの同期対象で"),
            "作業フォルダはクラウドストレージの同期対象で",
        )
        self.assertEqual(changelog.public_text("C:\\Users\\someone\\Desktop へ出力"), "ユーザーフォルダ へ出力")
        self.assertEqual(changelog.find_private_markers(changelog.public_text("濱田さん C:\\Project\\LoLDB\\docs")), [])

    def test_changelog_from_xo_history_is_published_without_private_text(self):
        history = (
            "### 📅 2026-12-01 | 📢 アップデート (v9.9.9)\n"
            "# アップデート（2026年12月1日 - v9.9.9 / 濱田くんの依頼）\n"
            "## 概要\n"
            "- C:\\Project\\LoLDB\\docs の資料を 濱田くん の指定どおり更新\n"
        )
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            (base / "data").mkdir()
            # 以前の版で保存された履歴 JSON に残っていても、書き出す時に置き換える
            (base / "data/changelog_history.json").write_text(json.dumps([
                {"version": "v9.9.8", "date": "2026-11-30", "items": ["濱田くんの対面リストを反映"]},
            ], ensure_ascii=False), encoding="utf-8")
            version, rendered, history_json = changelog.prepare_changelog(base, xo_history_text=history)
        self.assertEqual(version, "v9.9.9")
        for text in (rendered, history_json):
            self.assertEqual(changelog.find_private_markers(text), [])
        self.assertIn("利用者の対面リストを反映", history_json)

    def test_build_stops_before_writing_private_text(self):
        with self.assertRaisesRegex(ValueError, "個人名"):
            changelog.require_public("<!-- 濱田くん -->", "index.html")
        with self.assertRaisesRegex(ValueError, "ローカルのパス"):
            changelog.require_public('{"a": "C:\\\\Project\\\\LoLDB"}', "data/changelog_history.json")
        with self.assertRaisesRegex(ValueError, "ユーザー名"):
            changelog.require_public("C:/Users/gorir/Desktop", "index.html")

    def test_template_and_tracked_scripts_have_no_private_text(self):
        for relative in ("pwa_templates/index.html.tmpl", "build_migration_package.py",
                         "process_url_list.py", "pwa_builder/changelog.py"):
            text = (ROOT / relative).read_text(encoding="utf-8")
            if relative == "pwa_builder/changelog.py":
                # 置き換え規則そのものは除く
                text = text.split("_PUBLIC_REPLACEMENTS", 1)[0]
            self.assertNotIn("濱田", text, relative)
            self.assertNotIn("gorir", text, relative)


class TransactionalWriteTests(unittest.TestCase):
    """#16 データを書き換えるスクリプトも、一括反映と読込後の変更検出を使う。"""

    def test_url_list_markdown_can_be_published_with_strategy_json(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            (root / "docs").mkdir()
            (root / "strategy_data").mkdir()
            md = root / "docs/LoL_URL_list.md"
            md.write_text("- [ ] アーリ (ahri)\n", encoding="utf-8")
            data_transaction.publish(root, [
                (root / "strategy_data/ahri.json", b"{}"),
                (md, "- [x] アーリ (ahri)\n".encode("utf-8")),
            ], expected=(md, data_transaction.revision(md)))
            self.assertEqual(md.read_text(encoding="utf-8"), "- [x] アーリ (ahri)\n")
            self.assertFalse((root / data_transaction.JOURNAL_NAME).exists())
            # Markdown を受け付けるのは docs の直下だけ
            (root / "merged_data").mkdir()
            with self.assertRaisesRegex(ValueError, "JSONパスが不正"):
                data_transaction.publish(root, [(root / "merged_data/notes.md", b"x")])

    def test_item_enrichment_stops_when_catalog_changed_after_reading(self):
        with tempfile.TemporaryDirectory() as folder:
            merged = Path(folder) / "merged_data"
            merged.mkdir()
            path = merged / "all_items.json"
            path.write_text(json.dumps({"1055": {"categories": ["AD"]}}), encoding="utf-8")
            concurrent = b'{"changed": {"categories": []}}'

            def change_during_analysis(item):
                path.write_bytes(concurrent)
                return []

            with patch.object(enhance_items_data, "ITEMS_JSON", path), \
                    patch.object(enhance_items_data, "analyze_stat_tags", side_effect=change_during_analysis):
                with self.assertRaisesRegex(RuntimeError, "処理開始後に"):
                    enhance_items_data.main()
            # 別の更新の内容を古い内容で上書きしない
            self.assertEqual(path.read_bytes(), concurrent)

    def test_wiki_matchups_are_published_together_and_detect_concurrent_master_update(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            for sub in ("merged_data", "data", "docs", "cache"):
                (base / sub).mkdir()
            champion = {"name": "ラックス", "wiki_info": {"source_url": "https://example.invalid/lux"}}
            master = base / "merged_data/all_champions.json"
            master.write_text(json.dumps({"Lux": champion}, ensure_ascii=False), encoding="utf-8")
            (base / "cache/Lux.html").write_text("<html><body></body></html>", encoding="utf-8")
            with patch.object(collect_wiki_matchups, "BASE", base), \
                    patch.object(collect_wiki_matchups, "CACHE", base / "cache"), \
                    patch.object(sys, "argv", ["collect"]):
                collect_wiki_matchups.main()
                saved = json.loads(master.read_text(encoding="utf-8"))
                self.assertEqual(saved["Lux"]["wiki_matchups"]["status"], "no_structured_entries")
                self.assertTrue((base / "merged_data/Lux.json").exists())
                self.assertTrue((base / "docs/wiki_matchup_collection_report.json").exists())
                self.assertFalse((base / data_transaction.JOURNAL_NAME).exists())

                # 集計中に別の更新がマスターを書き換えたら、保存せずに止める
                concurrent = json.dumps({"Lux": champion, "Ahri": {"name": "アーリ"}}, ensure_ascii=False).encode("utf-8")
                original_parse = collect_wiki_matchups.parse_matchups

                def change_master(html, names):
                    master.write_bytes(concurrent)
                    return original_parse(html, names)

                with patch.object(collect_wiki_matchups, "parse_matchups", side_effect=change_master):
                    with self.assertRaisesRegex(RuntimeError, "処理開始後に"):
                        collect_wiki_matchups.main()
                self.assertEqual(master.read_bytes(), concurrent)


if __name__ == "__main__":
    unittest.main()
