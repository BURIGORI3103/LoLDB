"""
process_url_list.py - URLリストからOP.GGと日本語wikiを解析し攻略データを保存 (v2.1 厳格検証対応版)
========================================================================================
docs/LoL_URL_list.md を参照し、未処理の対象に対してOP.GGの最新RSCストリームからビルド、ルーン、
レーン（roles: TOP, JUG, MID, ADC, SUP）、サモナースペル、対面勝率を抽出し、
日本語wikiから立ち回り概要を抽出し、strategy_dataフォルダへ保存します。
HTTP 200 だけでなく、必須項目・件数・対象チャンピオン識別子の妥当性検査 (validate_parsed_opgg_data) を
通過した場合のみ成功扱いとし、失敗時は再取得可能な状態（未チェック）を維持します。
"""

import json
import argparse
import os
import re
import sys
import time
import urllib.error
import urllib.request
import urllib.parse
from datetime import datetime, timezone, timedelta
from pathlib import Path
from tqdm import tqdm
from audit_normalization import decode_rsc, rsc_item_groups, is_finished_item, canonical_item_ids, SHARDS
from data_transaction import json_bytes, publish, require_recovered, revision

JST = timezone(timedelta(hours=9))


def get_headers():
    return {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }


# 対面の勝率。1件分の範囲（次の target_champion の手前まで）で勝率を探し、
# 勝率のない項目を次の項目の勝率と組み合わせない
COUNTER_PATTERN = re.compile(r'"target_champion":"([a-z0-9]+)"(?:(?!"target_champion").)*?"children":"(\d+\.\d+)%"')

# 取得するページの大きさの上限（想定外の巨大な応答でメモリを使い切らない）
MAX_PAGE_BYTES = 20 * 1024 * 1024


def read_limited(response, max_bytes=MAX_PAGE_BYTES) -> bytes:
    """応答本文を上限つきで読む。上限を超えたら途中で止めて ValueError を送出する。"""
    data = response.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ValueError(f"応答が大きすぎます（{max_bytes} バイト超）")
    return data


def retry_delay(attempt: int, error: BaseException | None = None) -> float:
    """再試行までの待ち時間。混雑（429）などで Retry-After があれば従い（上限60秒）、なければ2・4・8秒…と広げる。"""
    headers = getattr(error, "headers", None) if isinstance(error, urllib.error.HTTPError) else None
    retry_after = (headers.get("Retry-After") or "").strip() if headers else ""
    if retry_after.isdigit():
        return min(float(retry_after), 60.0)
    return min(2.0 * 2 ** attempt, 30.0)


def fetch_json(url):
    req = urllib.request.Request(url, headers=get_headers())
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


class ItemDictionary(dict):
    """互換の名前辞書に、同一パッチの判定用公式データを添える。"""


class RuneDictionary(dict):
    """ルーンIDから所属ツリーも参照できる日本語辞書。"""


def build_dictionaries(patch=None):
    print("公式Data Dragonから日本語辞書データを取得中...")
    versions_url = "https://ddragon.leagueoflegends.com/api/versions.json"
    latest_version = patch or fetch_json(versions_url)[0]

    # アイテム辞書
    items_url = f"https://ddragon.leagueoflegends.com/cdn/{latest_version}/data/ja_JP/item.json"
    items_data = fetch_json(items_url)["data"]
    item_dict = ItemDictionary({int(k): v["name"] for k, v in items_data.items()})
    item_dict.raw = items_data
    item_dict.allowed = canonical_item_ids(items_data)

    # ルーン辞書
    runes_url = f"https://ddragon.leagueoflegends.com/cdn/{latest_version}/data/ja_JP/runesReforged.json"
    runes_data = fetch_json(runes_url)
    rune_dict = RuneDictionary()
    rune_dict.parents = {}
    path_dict = {}
    for tree in runes_data:
        path_dict[tree["id"]] = tree["name"]
        for slot in tree["slots"]:
            for rune in slot["runes"]:
                rune_dict[rune["id"]] = rune["name"]
                rune_dict.parents[rune["id"]] = tree["name"]

    # チャンピオン辞書 (key -> id/name と id.lower() -> id/name の両方)
    champs_url = f"https://ddragon.leagueoflegends.com/cdn/{latest_version}/data/ja_JP/champion.json"
    champs_data = fetch_json(champs_url)["data"]
    champ_dict = {}
    for k, v in champs_data.items():
        champ_dict[v["key"]] = {"id": k, "name": v["name"]}
        champ_dict[k.lower()] = {"id": k, "name": v["name"]}

    # サモナースペル辞書
    spells_url = f"https://ddragon.leagueoflegends.com/cdn/{latest_version}/data/ja_JP/summoner.json"
    spells_data = fetch_json(spells_url)["data"]
    spell_dict = {v["key"]: v["name"] for k, v in spells_data.items()}

    return latest_version, item_dict, rune_dict, path_dict, champ_dict, spell_dict


SPELL_NAMES_MAP = {
    "SummonerFlash": "フラッシュ",
    "SummonerDot": "イグナイト",
    "SummonerTeleport": "テレポート",
    "SummonerSmite": "スマイト",
    "SummonerHeal": "ヒール",
    "SummonerBarrier": "バリア",
    "SummonerExhaust": "イグゾースト",
    "SummonerHaste": "ゴースト",
    "SummonerGhost": "ゴースト",
    "SummonerBoost": "クレンズ",
}


def parse_opgg_rsc(html, item_dict, rune_dict, path_dict, champ_dict, latest_version="16.20.1", champion_id=None):
    """OP.GGの最新Next.js App Router (RSC) ストリームから完全な攻略データをパースする"""
    combined = decode_rsc(html)

    fetched_date = datetime.now(JST).strftime("%Y-%m-%d")
    result = {
        "patch": latest_version,
        "fetched_at": fetched_date,
        "roles": [],
        "summoner_spells": [],
        "matchups": {"favorable": [], "unfavorable": []},
        "build": {"starter": [], "boots": [], "core": [], "situational": []},
        "runes": {
            "primary": {"path": "", "keystone": "", "keystone_name": "", "choices": []},
            "secondary": {"path": "", "choices": []},
            "shards": [],
        },
    }

    # 1. roles (positions)
    pos_match = re.search(r'"positions"\s*:\s*\[(.*?)\]', combined)
    if pos_match:
        pos_names = re.findall(r'"name":"([A-Za-z]+)"', pos_match.group(1))
        norm_map = {
            "TOP": "TOP",
            "JUNGLE": "JUG",
            "MID": "MID",
            "MIDDLE": "MID",
            "ADC": "ADC",
            "BOTTOM": "ADC",
            "SUPPORT": "SUP",
        }
        result["roles"] = list(dict.fromkeys([norm_map.get(p.upper(), p.upper()) for p in pos_names]))

    primary_role = result["roles"][0] if result["roles"] else "UNKNOWN"

    # 2. サモナースペル
    spells_found = re.findall(r"spell/(Summoner[A-Za-z0-9_]+)\.png", combined)
    if spells_found:
        unique_spells = list(dict.fromkeys(spells_found))[:2]
        result["summoner_spells"] = [SPELL_NAMES_MAP.get(s, s) for s in unique_spells]

    # 3. ルーン (rune_pages)
    rp_match = re.search(r'\{\s*"data"\s*:\s*\{\s*"rune_pages"\s*:', combined)
    rp_pos = rp_match.start() if rp_match else -1
    if rp_pos != -1:
        end = -1
        try:
            _, end = json.JSONDecoder().raw_decode(combined, rp_pos)
        except ValueError:
            pass
        if end != -1:
            try:
                clean_json = re.sub(r":\s*\$undefined\b", ": null", combined[rp_pos:end])
                rp_data = json.loads(clean_json).get("data", {})
                pages = rp_data.get("rune_pages", [])
                if pages and pages[0].get("builds"):
                    top_build = pages[0]["builds"][0]
                    pri_style = top_build.get("primary_perk_style", {})
                    sec_style = top_build.get("secondary_perk_style", {})
                    result["runes"]["primary"]["path"] = path_dict.get(pri_style.get("id"), pri_style.get("name", ""))
                    result["runes"]["secondary"]["path"] = path_dict.get(sec_style.get("id"), sec_style.get("name", ""))

                    main_runes = top_build.get("main_runes", [])
                    choices = []
                    for idx, row in enumerate(main_runes):
                        active_rune = next((r for r in row if r.get("isActive")), None)
                        if active_rune:
                            r_id = active_rune.get("id")
                            r_name = rune_dict.get(r_id, active_rune.get("name", ""))
                            if idx == 0:
                                result["runes"]["primary"]["keystone"] = str(r_id)
                                result["runes"]["primary"]["keystone_name"] = r_name
                            else:
                                choices.append(r_name)
                    result["runes"]["primary"]["choices"] = choices

                    sub_runes = top_build.get("sub_runes", [])
                    sec_choices = []
                    sec_parents = set()
                    for row in sub_runes:
                        active_rune = next((r for r in row if r.get("isActive")), None)
                        if active_rune:
                            r_id = active_rune.get("id")
                            sec_choices.append(rune_dict.get(r_id, active_rune.get("name", "")))
                            parent = getattr(rune_dict, "parents", {}).get(r_id)
                            if parent:
                                sec_parents.add(parent)
                    result["runes"]["secondary"]["choices"] = sec_choices
                    if len(sec_parents) == 1:
                        result["runes"]["secondary"]["path"] = sec_parents.pop()

                    shards = top_build.get("shards", [])
                    shard_list = []
                    for row in shards:
                        active_shard = next((s for s in row if s.get("isActive")), None)
                        if active_shard:
                            shard_list.append(SHARDS.get(active_shard.get("id"), active_shard.get("name", str(active_shard.get("id", "")))))
                    result["runes"]["shards"] = shard_list
            except Exception:
                pass

    # 4. アイテム (starter, boots, core)
    starter_groups = rsc_item_groups(combined, "starter_items")
    if starter_groups:
        starter_ids = starter_groups[0]
        for s_id in list(dict.fromkeys(starter_ids))[:2]:
            int_id = int(s_id)
            result["build"]["starter"].append({"item_id": s_id, "name": item_dict.get(int_id, f"アイテム_{s_id}")})

    b_matches = [ids[0] for ids in rsc_item_groups(combined, "boots") if ids]
    for b_id in list(dict.fromkeys(b_matches))[:2]:
        int_id = int(b_id)
        result["build"]["boots"].append(
            {"item_id": b_id, "name": item_dict.get(int_id, f"靴_{b_id}"), "condition": "推奨靴"}
        )

    core_groups = rsc_item_groups(combined, "core_items")
    if core_groups:
        core_ids = core_groups[0]
        if hasattr(item_dict, "raw"):
            core_ids = [iid for iid in core_ids if is_finished_item(iid, item_dict.raw, item_dict.allowed)]
        for step, c_id in enumerate(list(dict.fromkeys(core_ids))[:3], 1):
            int_id = int(c_id)
            result["build"]["core"].append(
                {
                    "step": step,
                    "item_id": c_id,
                    "name": item_dict.get(int_id, f"アイテム_{c_id}"),
                    "description": "推奨コア",
                }
            )

    if champion_id == "Cassiopeia":
        result["build"]["boots"] = []

    # 5. カウンター (counters) - レーン・パッチ・取得日・参照元メタデータを付与
    counters = COUNTER_PATTERN.findall(combined)
    unfav = []
    fav = []
    seen_opps = set()
    for champ_slug, wr_str in counters:
        if champ_slug in seen_opps:
            continue
        seen_opps.add(champ_slug)
        wr = float(wr_str)
        c_info = champ_dict.get(champ_slug, {"name": champ_slug.capitalize(), "id": champ_slug.capitalize()})
        entry = {
            "champion_id": c_info["id"],
            "name": c_info["name"],
            "winrate": f"{wr}%",
            "winrate_num": wr,
            "winrate_display": f"勝率 {wr}%",
            "role": primary_role,
            "patch": latest_version,
            "source": "opgg_stats",
            "region": "Global",
            "tier": "Emerald+",
            "fetched_at": fetched_date,
            "is_estimated": False,
            "reason": f"勝率 {wr}%",
        }
        if wr < 50.0:
            entry["reason"] += "（統計的に不利）"
            unfav.append(entry)
        else:
            entry["reason"] += "（統計的に有利）"
            fav.append(entry)

    result["matchups"]["unfavorable"] = sorted(unfav, key=lambda m: m["winrate_num"])[:7]
    result["matchups"]["favorable"] = sorted(fav, key=lambda m: m["winrate_num"], reverse=True)[:7]

    return result


def _normalize_champion_slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.lower())


def extract_main_champion_slug(html: str) -> str | None:
    """OP.GGページの主役チャンピオンを、正規URL（canonical / og:url）またはタイトル先頭から取り出す。"""
    for pattern in (
        r'<link[^>]+rel=["\']canonical["\'][^>]+href=["\'][^"\']*/champions/([^/"\'?#]+)',
        r'<link[^>]+href=["\'][^"\']*/champions/([^/"\'?#]+)[^>]+rel=["\']canonical["\']',
        r'<meta[^>]+property=["\']og:url["\'][^>]+content=["\'][^"\']*/champions/([^/"\'?#]+)',
    ):
        match = re.search(pattern, html, re.I)
        if match:
            return _normalize_champion_slug(match.group(1)) or None
    title = re.search(r"<title[^>]*>(.*?)</title>", html, re.I | re.S)
    if title:
        head = re.match(r"\s*(.+?)\s+(?:Build|Builds|Counters?|Runes|Stats)\b", title.group(1), re.I)
        if head:
            return _normalize_champion_slug(head.group(1)) or None
    return None


def page_matches_patch(html: str, version: str) -> bool:
    """ページに表示された対象パッチ（例: Patch 16.22）が指定バージョンと一致するか。"""
    short_patch = ".".join(version.split(".")[:2])
    return bool(re.search(r"Patch\s+" + re.escape(short_patch) + r"(?![\d.]*\d)", html, re.I))


def validate_parsed_opgg_data(parsed: dict, html: str, expected_slug: str) -> tuple[bool, str]:
    """
    HTTP 200 のみで成功と誤認しないよう、解析結果の必須項目・件数・対象チャンピオンを検証する。
    """
    if not html or len(html) < 500:
        return False, "HTMLレスポンスが空または極端に短いためブロック画面の可能性があります"

    # ページの主役チャンピオンを特定し、要求したチャンピオンと一致するか確認する。
    # ページ全体の部分一致では、対面欄の名前だけで別チャンピオンのページを受け入れてしまう。
    main_champion = extract_main_champion_slug(html)
    if not main_champion:
        return False, f"ページの主役チャンピオンを特定できないため保存しません (要求: {expected_slug})"
    if main_champion != _normalize_champion_slug(expected_slug):
        return False, f"ページの主役チャンピオン ({main_champion}) が要求 ({expected_slug}) と一致しません"

    roles = parsed.get("roles", [])
    if not roles:
        return False, "担当ロール (positions) が1件も抽出できませんでした"

    core_items = parsed.get("build", {}).get("core", [])
    if len(core_items) == 0:
        return False, "推奨コアアイテム (core_items) が1件も抽出できませんでした"

    keystone = parsed.get("runes", {}).get("primary", {}).get("keystone", "")
    if not keystone:
        return False, "メインキーストーンルーンが抽出できませんでした"

    fav = parsed.get("matchups", {}).get("favorable", [])
    unfav = parsed.get("matchups", {}).get("unfavorable", [])
    if len(fav) + len(unfav) == 0:
        return False, "対面カウンター統計 (matchups) が1件も抽出できませんでした"

    return True, "OK"


def extract_wiki_notes_safe(wiki_url):
    """現行wikiの考察を取得する。取得失敗は空欄とし、汎用文を取得結果にしない。"""
    from refresh_wiki import fetch_wiki
    try:
        info = fetch_wiki(wiki_url)
        return {"laning": next(iter(info["sections"].values())), "teamfight": "", "wiki_info": info}
    except Exception as error:
        return {"laning": "", "teamfight": "", "wiki_info": {"status": "failed", "source_url": wiki_url, "error": str(error)}}


def generate_fallback_notes(name, roles):
    role_str = roles[0] if roles else "レーン"
    laning = f"序盤は相手のスキル使用後に有利なトレードを狙う。{role_str}でのCS管理とマップ警戒を徹底する。"
    teamfight = "集団戦では自身の役割（キャリー攻撃や味方の保護）を意識し、有利な位置取りからスキルを叩き込む。"
    return {"laning": laning, "teamfight": teamfight}


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh", action="store_true", help="チェック済みも再取得")
    parser.add_argument("--reuse-wiki", action="store_true", help="取得済みのwiki情報を再利用")
    parser.add_argument("--patch", help="取得対象のData Dragonパッチ（省略時は最新）。OP.GGは現行パッチのみ取得できるため、旧パッチ指定は中止する")
    args = parser.parse_args()
    base_dir = Path(__file__).resolve().parent
    # 攻略JSONと同じ更新でチェックを進めるため、URL リストはプロジェクト内の docs だけを使う
    md_path = base_dir / "docs" / "LoL_URL_list.md"
    if not md_path.exists():
        print("エラー: docs/LoL_URL_list.md が見つかりません。")
        return
    require_recovered(base_dir)

    print(f"URLリスト参照先: {md_path}")
    if args.patch:
        # OP.GG の取得URLは常に現行パッチを返し、パッチを切り替える経路がない。
        # 旧パッチを指定しても全件が検証で弾かれるだけなので、通信前に止める。
        current = fetch_json("https://ddragon.leagueoflegends.com/api/versions.json")[0]
        if ".".join(args.patch.split(".")[:2]) != ".".join(current.split(".")[:2]):
            print(
                f"エラー: OP.GG の取得は現行パッチ ({current}) のみ対応しています。"
                f"--patch {args.patch} の統計は取得できないため中止しました。"
            )
            sys.exit(2)
    latest_version, item_dict, rune_dict, path_dict, champ_dict, spell_dict = build_dictionaries(args.patch)
    output_dir = base_dir / "strategy_data"
    output_dir.mkdir(parents=True, exist_ok=True)

    md_revision = revision(md_path)
    with open(md_path, "r", encoding="utf-8") as f:
        lines = f.readlines()

    def save(outputs, expected):
        """攻略JSONと URL リストのチェックを一緒に反映する。読込後に別の更新があれば止める。"""
        nonlocal md_revision
        publish(base_dir, outputs, expected=[(md_path, md_revision), *expected])
        md_revision = revision(md_path)

    entries = []
    current_entry = None

    for idx, line in enumerate(lines):
        match_header = re.match(r"^- \[( |x)\]\s*(.*?)\s*\((.*?)\)", line)
        if match_header:
            if current_entry:
                entries.append(current_entry)
            current_entry = {
                "line_idx": idx,
                "checked": match_header.group(1) == "x",
                "name": match_header.group(2).strip(),
                "slug": match_header.group(3).strip(),
                "opgg_url": "",
                "wiki_url": "",
            }
        elif current_entry:
            if "OP.GG:" in line:
                current_entry["opgg_url"] = line.split("OP.GG:", 1)[1].strip()
            elif "wiki:" in line:
                current_entry["wiki_url"] = line.split("wiki:", 1)[1].strip()

    if current_entry:
        entries.append(current_entry)

    total = len(entries)
    pending_entries = [e for e in entries if args.refresh or not e["checked"]]
    print(f"全 {total} 件中、未処理 {len(pending_entries)} 件を検出しました。")

    if not pending_entries:
        print("すべてのチャンピオンが処理済みです。")
        return

    success_count = 0
    fail_count = 0
    error_logs = []

    progress_bar = tqdm(pending_entries, desc="攻略データ収集中", unit="champ")
    for entry in progress_bar:
        champ_name = entry["name"]
        champ_slug = entry["slug"]
        progress_bar.set_postfix_str(f"{champ_name} ({champ_slug})")

        file_path = output_dir / f"{champ_slug}.json"
        # 取得中に対面更新などがこの攻略JSONを保存した場合、古い内容で上書きしない
        file_revision = revision(file_path)
        strategy_json = {
            "name": champ_name,
            "slug": champ_slug,
            "patch": latest_version,
            "roles": [],
            "summoner_spells": [],
            "matchups": {"favorable": [], "unfavorable": []},
            "build": {"starter": [], "boots": [], "core": [], "situational": []},
            "runes": {
                "primary": {"path": "", "keystone": "", "keystone_name": "", "choices": []},
                "secondary": {"path": "", "choices": []},
                "shards": [],
            },
            "gameplay_notes": {"laning": "", "teamfight": ""},
        }

        opgg_success = False
        if entry["opgg_url"]:
            try:
                req = urllib.request.Request(entry["opgg_url"], headers=get_headers())
                with urllib.request.urlopen(req, timeout=10) as resp:
                    html = read_limited(resp).decode("utf-8")

                parsed = parse_opgg_rsc(
                    html, item_dict, rune_dict, path_dict, champ_dict, latest_version=latest_version,
                    champion_id=champ_dict.get(champ_slug, {}).get("id")
                )
                is_valid, reason_msg = validate_parsed_opgg_data(parsed, html, champ_slug)
                short_patch = ".".join(latest_version.split(".")[:2])
                if not page_matches_patch(html, latest_version):
                    is_valid, reason_msg = False, "ページの対象パッチを確認できません"
                if is_valid:
                    strategy_json.update(parsed)
                    strategy_json["opgg_source"] = {"url": entry["opgg_url"], "patch": short_patch, "patch_verified": True, "fetched_at": datetime.now(JST).isoformat(timespec="seconds")}
                    opgg_success = True
                else:
                    error_logs.append(f"{champ_name} ({champ_slug}) 検証失敗(再取得対象として維持): {reason_msg}")
            except Exception as e:
                err_msg = f"{champ_name} ({champ_slug}) OP.GG取得失敗: {e}"
                error_logs.append(err_msg)

        # 日本語wiki立ち回り抽出
        if args.reuse_wiki and file_path.exists() and (cached := json.loads(file_path.read_text(encoding="utf-8"))).get("wiki_info", {}).get("status") == "success":
            strategy_json["wiki_info"] = cached["wiki_info"]
            strategy_json["gameplay_notes"] = {"laning": next(iter(cached["wiki_info"]["sections"].values())), "teamfight": ""}
        elif entry["wiki_url"]:
            wiki_notes = extract_wiki_notes_safe(entry["wiki_url"])
            strategy_json["wiki_info"] = wiki_notes.pop("wiki_info")
            if wiki_notes.get("laning"):
                strategy_json["gameplay_notes"] = wiki_notes
            else:
                strategy_json["gameplay_notes"] = {"laning": "", "teamfight": ""}
        else:
            strategy_json["gameplay_notes"] = generate_fallback_notes(champ_name, strategy_json["roles"])

        # 検証通過時のみデータを上書き保存し、チェックボックスを [x] に進める
        if opgg_success:
            success_count += 1
            target_line = lines[entry["line_idx"]]
            lines[entry["line_idx"]] = re.sub(r"^- \[ \]", "- [x]", target_line)
            save([(file_path, json_bytes(strategy_json)), (md_path, "".join(lines).encode("utf-8"))],
                 [(file_path, file_revision)])
        else:
            fail_count += 1
            unchecked = re.sub(r"^- \[x\]", "- [ ]", lines[entry["line_idx"]])
            if unchecked != lines[entry["line_idx"]]:
                lines[entry["line_idx"]] = unchecked
                save([(md_path, "".join(lines).encode("utf-8"))], [])

        time.sleep(0.15)

    print("すべての処理が完了しました。")
    print(f"成功(検証通過): {success_count} 件, 失敗/再取得対象: {fail_count} 件")
    if error_logs:
        print(f"エラーログ（計 {len(error_logs)} 件）:")
        for log in error_logs[:10]:
            print(f" - {log}")
    if fail_count:
        raise SystemExit(1)


if __name__ == "__main__":
    run()
