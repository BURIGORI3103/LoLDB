import json
import re
from pathlib import Path
from tqdm import tqdm

from data_transaction import json_bytes, publish, require_recovered, revision

BASE_DIR = Path(__file__).resolve().parent
ITEMS_JSON = BASE_DIR / "merged_data" / "all_items.json"

STARTUP_IDS = {
    "1055", "1056", "1054", "1082", "3070", "1083",  # ドラン系, ダークシール, 涙, カル
    "1101", "1102", "1103",                            # スコーチクロウ, ガストウォーカー, モスストンパー
    "3865", "3866", "3867", "3869", "3870", "3871", "3876", "3877", # ワールドアトラス系列
    "2003", "2031", "2033", "2055", "3340", "3364", "3363" # ポーション, ワード, レンズ
}

# ステータス一覧（stats_summary）の項目名とタグの対応。説明文の部分一致は使わない
SUMMARY_TAGS = {
    "攻撃力": "AD", "魔力": "AP", "攻撃速度": "AS", "物理防御": "AR", "魔法防御": "MR", "体力": "HP",
    "スキルヘイスト": "AH", "クリティカル率": "CRIT", "移動速度": "MS", "脅威": "LETHALITY",
    "物理防御貫通": "LETHALITY", "魔法防御貫通": "MAGICPEN", "ライフ スティール": "VAMP",
    "ライフスティール": "VAMP", "オムニヴァンプ": "VAMP", "マナ": "MANA", "基本マナ自動回復": "MANA",
    "基本体力自動回復": "HPREGEN",
}
STAT_TAGS = {
    "FlatPhysicalDamageMod": "AD", "FlatMagicDamageMod": "AP", "PercentAttackSpeedMod": "AS",
    "FlatArmorMod": "AR", "FlatSpellBlockMod": "MR", "FlatHPPoolMod": "HP", "FlatCritChanceMod": "CRIT",
    "FlatMovementSpeedMod": "MS", "PercentMovementSpeedMod": "MS", "FlatMPPoolMod": "MANA",
    "FlatHPRegenMod": "HPREGEN",
}
ENTRY = re.compile(r"^(.+?)\s*[+＋]\s*[0-9]")


def analyze_stat_tags(item):
    """アイテムの stats と、ステータス一覧（stats_list、なければ stats_summary）の項目名からタグを付ける。

    説明文の部分一致は使わない（「クールダウン」「移動速度低下」などで誤って付くため）。
    パッシブ効果だけで得られる値は対象外。stats_summary は先頭3項目だけの表示用要約なので、
    stats_list があればそちらの全項目を見る（4項目目以降のスキルヘイストなどを落とさないため）。
    """
    stats = item.get("stats", {}) or {}
    tags = {tag for key, tag in STAT_TAGS.items() if (stats.get(key) or 0) > 0}
    for part in item.get("stats_list") or (item.get("stats_summary", "") or "").split("|"):
        match = ENTRY.match(part.strip())
        if match and match.group(1) in SUMMARY_TAGS:
            tags.add(SUMMARY_TAGS[match.group(1)])
    return sorted(tags)


def main():
    items_path = ITEMS_JSON.resolve()
    root = items_path.parent.parent
    require_recovered(root)
    print("アイテムデータ読み込み中...")
    # 読み込み後に別の更新がアイテム図鑑を書き換えたら、古い内容で上書きせずに止める
    base_revision = revision(items_path)
    with open(items_path, "r", encoding="utf-8") as f:
        items = json.load(f)

    print(f"全 {len(items)} アイテムのカテゴリとステータスタグを精査・拡張中...")
    for iid, it in tqdm(items.items(), desc="アイテム拡張"):
        cats = it.get("categories", [])
        if not isinstance(cats, list):
            cats = [cats] if cats else []

        # スタートアップ判定
        if iid in STARTUP_IDS or "初期" in it.get("plaintext", "") or "ドラン" in it.get("name", ""):
            if "STARTUP" not in cats:
                cats.append("STARTUP")

        it["categories"] = cats

        # ステータスタグ解析
        it["stat_tags"] = analyze_stat_tags(it)

    publish(root, [(items_path, json_bytes(items))], expected=(items_path, base_revision))

    print(f"[SUCCESS] アイテムデータを拡張しました: {ITEMS_JSON}")

if __name__ == "__main__":
    main()
