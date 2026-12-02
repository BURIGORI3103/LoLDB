"""
build_advanced_champion_data.py
===============================
確認済み補完の同期の実行入口。既存の実測・手動補完を保持し、確認済み情報だけを全チャンピオンへ適用する
（処理の本体は audit_normalization.sync_confirmed_evidence）。

以前の版にあった固定コンボ・サモナースペル・スキル順・ロール別ビルドの自動生成は、確認できない情報で
データを上書きするため廃止した（2026-12-02 に使われていないコードを削除）。
"""

from pathlib import Path


def main():
    from audit_normalization import sync_confirmed_evidence
    sync_confirmed_evidence(Path(__file__).resolve().parent)


if __name__ == "__main__":
    main()
