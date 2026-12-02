"""2026-12-02 Antigravity 全体レビュー（LoLDB #14・#16）の回帰試験。"""
import io
import json
import subprocess
import sys
from contextlib import redirect_stderr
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
    """#14 公開ページと履歴 JSON に個人名・ローカルのパスを載せない。

    非公開の語そのものは公開リポジトリに書かず、Git 管理外の private_terms.txt から読む。
    ここでは架空の語で規則を確かめる。
    """

    TERMS = [("山田", "利用者"), ("yamada99", "user")]

    def test_private_terms_and_local_paths_are_replaced(self):
        terms = self.TERMS
        self.assertEqual(changelog.public_text("山田くんの対面リストを反映", terms), "利用者の対面リストを反映")
        self.assertEqual(
            changelog.public_text("配布用ZIPをプロジェクト直下（c:\\Project\\LoLDB\\）に統一"),
            "配布用ZIPをプロジェクト直下に統一",
        )
        self.assertEqual(
            changelog.public_text("C:\\Project は Google ドライブの同期対象で"),
            "作業フォルダはクラウドストレージの同期対象で",
        )
        self.assertEqual(changelog.public_text("C:\\Users\\yamada99\\Desktop へ出力", terms), "ユーザーフォルダ へ出力")
        self.assertEqual(changelog.find_private_markers(
            changelog.public_text("山田さん C:\\Project\\LoLDB\\docs Yamada99", terms), terms), [])

    def test_terms_file_format(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            self.assertIsNone(changelog.load_private_terms(base))
            (base / changelog.PRIVATE_TERMS_NAME).write_text(
                "# 注釈\n山田\n\nyamada99 = user\n", encoding="utf-8")
            self.assertEqual(changelog.load_private_terms(base), [("yamada99", "user"), ("山田", "利用者")])

    def test_changelog_from_xo_history_is_published_without_private_text(self):
        history = (
            "### 📅 2026-12-01 | 📢 アップデート (v9.9.9)\n"
            "# アップデート（2026年12月1日 - v9.9.9 / 山田くんの依頼）\n"
            "## 概要\n"
            "- C:\\Project\\LoLDB\\docs の資料を 山田くん の指定どおり更新\n"
        )
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            (base / "data").mkdir()
            (base / changelog.PRIVATE_TERMS_NAME).write_text("山田\n", encoding="utf-8")
            # 以前の版で保存された履歴 JSON に残っていても、書き出す時に置き換える
            (base / "data/changelog_history.json").write_text(json.dumps([
                {"version": "v9.9.8", "date": "2026-11-30", "items": ["山田くんの対面リストを反映"]},
            ], ensure_ascii=False), encoding="utf-8")
            version, rendered, history_json = changelog.prepare_changelog(base, xo_history_text=history)
        self.assertEqual(version, "v9.9.9")
        for text in (rendered, history_json):
            self.assertEqual(changelog.find_private_markers(text, [("山田", "利用者")]), [])
        self.assertIn("利用者の対面リストを反映", history_json)

    def test_build_stops_before_writing_private_text(self):
        with self.assertRaisesRegex(ValueError, "非公開の語"):
            changelog.require_public("<!-- 山田くん -->", "index.html", self.TERMS)
        with self.assertRaisesRegex(ValueError, "ローカルのパス"):
            changelog.require_public('{"a": "C:\\\\Project\\\\LoLDB"}', "data/changelog_history.json")
        with self.assertRaisesRegex(ValueError, "非公開の語"):
            changelog.require_public("C:/Users/yamada99/Desktop", "index.html", self.TERMS)
        # 語の一覧がなくても、ローカルのパスは検査する
        changelog.require_public("<!-- 山田くん -->", "index.html")

    def test_tracked_files_have_no_private_terms(self):
        """公開リポジトリの追跡ファイルに、private_terms.txt の語が含まれていない。"""
        terms = changelog.load_private_terms(ROOT)
        if not terms:
            self.skipTest("private_terms.txt がない環境では確認しない")
        listed = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True)
        found = []
        for name in listed.stdout.decode("utf-8").split("\0"):
            path = ROOT / name
            if not name or not path.is_file():
                continue
            text = path.read_bytes().decode("utf-8", errors="ignore").lower()
            if any(term.lower() in text for term, _replacement in terms):
                found.append(name)
        # 語そのものはメッセージに出さない
        self.assertEqual(found, [], "非公開の語を含む追跡ファイルがあります")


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



class PendingXoInstallTests(unittest.TestCase):
    """#18 XO の配布が中断中なら、ドライブ名の大文字小文字が違っても通常ビルドを止める。壊れた再開用データも読み飛ばさない。"""

    def setUp(self):
        import build_pwa
        self.build_pwa = build_pwa
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.base = self.root / "LoLDB"
        self.base.mkdir()
        self.state = self.root / "XObsidian/System_Inbox/.add_update/LoLDB/pending/state.json"
        self.state.parent.mkdir(parents=True)

    def test_directory_with_different_drive_case_still_blocks(self):
        directory = str(self.base)
        other_case = directory[0].swapcase() + directory[1:]
        self.state.write_text(json.dumps({"directory": other_case, "next": "install"}), encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError, "--resume"):
            self.build_pwa._require_no_pending_xo_install(self.base)

    def test_damaged_state_is_reported_instead_of_ignored(self):
        self.state.write_text("{壊れた", encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError, "読めません"):
            self.build_pwa._require_no_pending_xo_install(self.base)

    def test_finished_or_other_directory_does_not_block(self):
        for state in ({"directory": str(self.base), "next": "record"},
                      {"directory": str(self.root / "Other"), "next": "install"}):
            self.state.write_text(json.dumps(state), encoding="utf-8")
            self.build_pwa._require_no_pending_xo_install(self.base)


class WikiAndAuditGuardTests(unittest.TestCase):
    """#19 参照URLの欠けた1体で集計が例外終了しない。監査補正はページの主役で本人のページか確かめる。"""

    def test_missing_wiki_url_is_reported_as_failure_without_saving(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            for sub in ("merged_data", "data", "docs", "cache"):
                (base / sub).mkdir()
            master = base / "merged_data/all_champions.json"
            master.write_text(json.dumps({"Lux": {"name": "ラックス"}}, ensure_ascii=False), encoding="utf-8")
            before = master.read_bytes()
            errors = io.StringIO()
            with patch.object(collect_wiki_matchups, "BASE", base), \
                    patch.object(collect_wiki_matchups, "CACHE", base / "cache"), \
                    patch.object(sys, "argv", ["collect"]), redirect_stderr(errors):
                with self.assertRaises(SystemExit) as raised:
                    collect_wiki_matchups.main()
            self.assertEqual(raised.exception.code, 1)
            self.assertIn("refresh_wiki.py", errors.getvalue())
            self.assertEqual(master.read_bytes(), before)

    def test_build_page_of_another_champion_is_rejected(self):
        import repair_audit_data
        heading = "<h1>Garen Build for Top, Patch 16.23</h1>"
        own = (f'<link rel="canonical" href="https://op.gg/lol/champions/garen/build/top">{heading}'
               '<img src="/champion/Darius.png">')
        repair_audit_data.verify_build_page(own, "Garen", "garen", "TOP", "16.23")
        # 対面欄に Garen のアイコンがあるだけの Darius のページ
        other = (f'<link rel="canonical" href="https://op.gg/lol/champions/darius/build/top">{heading}'
                 '<img src="/champion/Garen.png">')
        with self.assertRaisesRegex(ValueError, "チャンピオンの照合失敗"):
            repair_audit_data.verify_build_page(other, "Garen", "garen", "TOP", "16.23")
        with self.assertRaisesRegex(ValueError, "ロール・パッチ"):
            repair_audit_data.verify_build_page(own, "Garen", "garen", "TOP", "16.22")



class ScraperGuardTests(unittest.TestCase):
    """#46 OP.GG 取得の上限・再試行間隔・対面の組み合わせ・勝率 0%・空ロール。"""

    def test_response_size_is_limited(self):
        import process_url_list
        small = io.BytesIO(b"x" * 10)
        self.assertEqual(process_url_list.read_limited(small, max_bytes=10), b"x" * 10)
        with self.assertRaisesRegex(ValueError, "大きすぎ"):
            process_url_list.read_limited(io.BytesIO(b"x" * 11), max_bytes=10)

    def test_retry_waits_longer_and_respects_retry_after(self):
        import urllib.error
        from email.message import Message
        import process_url_list
        self.assertEqual([process_url_list.retry_delay(n) for n in range(3)], [2.0, 4.0, 8.0])
        headers = Message()
        headers["Retry-After"] = "120"
        busy = urllib.error.HTTPError("https://op.gg/", 429, "Too Many Requests", headers, None)
        self.assertEqual(process_url_list.retry_delay(0, busy), 60.0)
        headers.replace_header("Retry-After", "5")
        self.assertEqual(process_url_list.retry_delay(0, busy), 5.0)

    def test_counter_without_winrate_is_not_paired_with_the_next_one(self):
        import process_url_list
        combined = ('"target_champion":"garen","x":1 '
                    '"target_champion":"darius","children":"48.5%" '
                    '"target_champion":"teemo","children":"52.0%"')
        self.assertEqual(process_url_list.COUNTER_PATTERN.findall(combined), [("darius", "48.5"), ("teemo", "52.0")])

    def test_zero_percent_winrate_is_kept(self):
        import build_comprehensive_matchups as matchups
        me = {"id": "Garen", "patch": "16.23.1", "roles": ["TOP"], "matchups": {
            "favorable": [{"champion_id": "Teemo", "winrate_num": 55.0, "role": "TOP"}],
            "unfavorable": [{"champion_id": "Teemo", "winrate_num": 0.0, "role": "TOP"}],
        }}
        with patch.object(matchups, "_is_current_measurement", return_value=True), \
                patch.object(matchups, "_enrich_measured_entry", side_effect=lambda entry, adv, *_: (entry, adv)):
            entry, advantage = matchups.calculate_matchup(me, {"id": "Teemo", "name": "ティーモ"}, target_role="TOP")
        self.assertEqual((entry["winrate_num"], advantage), (0.0, "unfav"))

    def test_empty_roles_stop_with_a_clear_message(self):
        import test_patch_merge
        from merge_data import merge_record
        base, strategy = test_patch_merge.MergeTests().inputs()
        strategy["roles"] = []
        with self.assertRaisesRegex(ValueError, "担当ロールがありません"):
            merge_record(base, strategy, {})


if __name__ == "__main__":
    unittest.main()
