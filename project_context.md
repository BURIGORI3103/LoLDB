---
project: LoLDB
status: active
last_reviewed: 2026-11-18
summary: LoL のチャンピオン・アイテム・対面情報を集約し、スマートフォンでも使えるオフライン対応 PWA を生成するプロジェクト。
---

# LoLDB — Project Context

## 目的と公開先

League of Legends のチャンピオン、アイテム、ロール別ビルド、ルーン、スキル、対面情報を検索・閲覧する PWA です。公開先は GitHub Pages の https://burigori3103.github.io/LoLDB/ です。パッチやデータの鮮度は生成データ側で確認し、この文書の日付だけから最新版と判断しません。

## データと生成フロー

1. `fetch_champions.py` が Data Dragon から基礎データを取得します。
2. `process_url_list.py` が `docs/LoL_URL_list.md` を参照し、攻略情報を収集します。
3. `merge_data.py` / `update_champion_damage_types.py` / `update_champion_attack_types.py` / `update_champion_sustain.py` / `build_advanced_champion_data.py` / `build_comprehensive_matchups.py` が収集データを統合・正規化・補完します。
   - AA通常攻撃タイプは公式の `stats.attackrange` に基づき、近接（Melee: <=250）、遠隔（Ranged: >250）、および特殊可変形態（Jayce, Nidalee, Elise, Gnar, Kayle: HYBRID）を厳密に判定して保持。
   - サステイン能力は公式スキル・パッシブ説明文から体力回復（吸血・リジェネ強化）および自己シールドを厳密解析し `sustain_info` として保持。
   - ダメージ属性（AD/AP/タンク/両型）およびサステイン特性を付与し、UI上のチャンピオン一覧で複合絞り込み（AND条件）をサポート。
   - 旧入口の `sync_all_roles_complete.py` と `migrate_matchups.py` は停止済み。現行の取得・統合の手順を使用する。
   - マッチアップは正規スキーマ（`champion_id`, `name`, `winrate`, `winrate_display`, `reason`, `role`, `patch`, `source`, `is_estimated`）で管理。
   - 実測データ（`opgg_stats`）と推定相性（`synergy_estimate`）を厳格に分離し、ハッシュ値による疑似勝率生成は廃止。
   - 相性解説は `data/matchup_reason_evidence.json` に出典付きで登録し、対面・ロール・有利不利の方向が一致した文献確認済みのものだけを表示する。未確認の対面カードには解説を出さず、勝率を保持する。文献上の相性説明と現在パッチの勝率の因果関係は区別する。
4. `build_pwa.py` が単一 HTML、マニフェスト、Service Worker を生成します。

詳細なデータスキーマは `docs/LoL_Database_Specification.md`、攻略情報の参照先は `docs/LoL_URL_list.md` を確認してください。収集元の構造や記載内容は変わるため、スクレイピング結果を検証せずに正しい最新情報とみなしません。

- `refresh_wiki.py` は公式取得済みチャンピオン一覧から日本語名と参照URLを再生成し、現行の `www.loljp-wiki.jp/wiki/?Champion/<英語ID>` から「考察」「相性・対策」の短い抜粋を再取得します。
- wikiの取得結果は `strategy_data` の `wiki_info` と `docs/wiki_refresh_report.json` に、出典URL・取得日時・成否を付けて保存します。wikiのパッチ対応は未検証であり、OP.GGの取得チェックとは別に管理します。失敗時は本文を生成して成功扱いにしません。
- OP.GGの正式slugはウーコンが `monkeyking`、レナータが `renata`。`process_url_list.py --refresh --reuse-wiki` で全件を再取得し、ページ表示のパッチを検証します。`refresh_role_stats.py` が実運用ロールごとのページから統計を取得し、表示ロールとパッチを検証して `role_data` へ保存します。保存は対面更新（`refresh_matchup_stats.py`）と同じ更新ロックの中で一括反映し、両方とも読み込んだ攻略JSONが取得中に変わっていれば保存せずに止まります（古い内容での上書きを防ぐため。最初から実行し直します）。OP.GG からの取得は応答の大きさを20MBまでに制限し、再試行の間隔は2・4秒と広げ、混雑（429）などで `Retry-After` があれば従います（上限60秒）。対面の勝率は1件分の範囲で読み、勝率のない項目を次の項目の勝率と組み合わせません。勝率0%も有効な値として扱います。外部ライブラリは `requirements.txt` で CI と同じ版に固定します。
- `merge_data.py` はパッチ・ロール別の取得が未完了なら停止し、検証済みデータで統計を置換します。コンボ・スキル順などの既存補完を保持し、ダメージ属性・AAタイプ・サステインと対面マトリクスを後段で再計算します。`sync_all_roles_complete.py` の固定相性・固定ビルドによる補完はパッチ更新フローでは実行しません。
- `apply_matchup_reasons.py` は文献確認済み解説をマスター・個別JSON・対面マトリクスへ同期する。基礎特性から推測した説明は相性理由として採用しない。確認済み解説のない対面カードは、勝率のみを表示する。
- `collect_wiki_matchups.py --refresh` は全173体のwiki相性欄を取得し、CSSで折りたたまれた本文も対象画像群・有利不利・敵味方・説明文に分けて `data/wiki_matchups.json` へ集計する。保存済みHTMLからの再集計は引数なし。本文中の補足参照や例外を対象画像群へ追加しない。結果と取得不可・抽出項目なしのページは `docs/wiki_matchup_collection_report.json` に記録する。
- アプリの「wiki掲載の敵・味方との相性」は自動抽出した掲載文として独立表示する。ロール・現在パッチの検証済み統計ではなく、OP.GGの勝率・有利不利判定へ自動転用しない。

## 生成物と運用上の制約

- ピック早見表は、ガレンを優先する3体の手動登録候補を検索・絞り込みできる。パッチ26.21を基準にした暫定判断であり、全対面を網羅した統計や勝率の保証ではない。追加候補は対面の特性とチーム構成、プレイヤーの習熟度を踏まえて検討する。
- `index.html` と `dist/index.html` は生成物です。UI の変更は可能な限り生成元の `build_pwa.py` に反映し、ビルド後に出力を確認します。
- `build_pwa.py` の再ビルド時は、`merged_data/all_champions.json` および個別JSONが正本として同一同期されていることを保証します。`all_champions.json`・`all_items.json` のどちらかが欠損・破損・空の場合、またはチャンピオンとアイテムの完全パッチが欠落・混在する場合は、既存の配布物を変更せずに非0で終了します。
- OP.GG取得結果は、ページの正規URL（canonical）またはタイトル先頭から主役チャンピオンを特定し、要求したチャンピオンと一致しないページや主役を特定できないページは保存しません。表示パッチが一致しないページも拒否します。`process_url_list.py --patch` は OP.GG が現行パッチしか返さないため、現行と異なるパッチの指定は通信前に中止します。
- アプリ上部のバージョンバッジ（`#patchBadge`）およびアップデート履歴モーダル（`#changelogModal`）は、`build_pwa.py` 実行時に `UPDATE.md`、`XObsidian/Topics/LoLDB/Update_History.md`、`data/changelog_history.json` から生成されます。
- `add_update.py` からは `build_pwa.py --stage-update <空ディレクトリ> --update-file <更新文> --expected-version <版>` で隔離ビルドします。更新処理は、指定版を確認した成果物一覧 `publication.json` と入力の内容ハッシュ `publication_inputs.json` を受け取って実ディレクトリに反映します。隔離ビルドの ZIP は、既定のアイコンと生成物を収録します。
- 通常ビルドは正本の読み込みから配置完了までデータ更新・XO 配布と同じロックを使います。ルートと dist の配布物、履歴 JSON、ZIP をまとめて仮生成し、置換途中に失敗したときは旧版へ戻します。プロセスが中断し復旧記録が残った場合は `python merge_data.py --recover` で復元します。XO の配置・コミット・プッシュが中断中の場合は `add_update.py --project LoLDB --resume` で先に再開します。
- 公開ページ（`index.html`）と履歴 JSON（`data/changelog_history.json`）には、個人名やローカルのパス（`C:\Project`・`C:\Users` 配下）、クラウドストレージの同期構成を載せません。履歴の元（XO の `Update_History.md`・`UPDATE.md`・保存済み JSON）に書かれていても、ビルド時に公開用の文言へ置き換え（個人名は「利用者」）、置き換え後も残っていれば配布物を書き込む前に止めます。個人名などの語そのものは公開リポジトリに書かず、Git 管理外の `private_terms.txt`（1行に1語、`語=置き換え先`）に置きます。隔離ビルドにもこのファイルを渡します。ファイルがない環境ではローカルのパスだけを検査し、その旨を表示します。テスト（`tests/test_review_20261202.py`）は、このファイルの語が追跡ファイルに含まれていないことも確かめます。
- 2026-12-02 以前のコミットには `private_terms.txt` の語が残っています（Git 履歴だけで、今のファイルと配布物には含まれません）。履歴は書き換えずに受け入れます（2026-12-10 決定）。
- Service Worker のキャッシュ名（`CORE_CACHE`）は `loldb-core-{latest_version}-{html_hash}` としてビルド時に自動算出され、更新時のキャッシュ残留を防止します。
- 旧URL（Netlify等）からの移転案内用パッケージとして `dist_old_url_migration/` および `LoLDB_old_url_migration.zip` を管理し、旧URLアクセス者を新URLへ自動誘導します。
- 配布用ZIP（`LoLDB_dist.zip` 等）はプロジェクト直下（`c:\Project\LoLDB\`）のみで生成・管理し、デスクトップへの自動出力は行いません。
- GitHub Pages への反映はリポジトリへのプッシュ後です。公開操作とローカル編集を区別します。

## 主な参照ファイル

- `README.md`: 利用者向け公開説明と PWA の導入手順
- `docs/LoL_Database_Specification.md`: データスキーマ
- `fetch_champions.py`、`process_url_list.py`、`merge_data.py`: データ収集・統合
- `build_pwa.py`、`sw.js`、`manifest.json`: アプリ生成とオフライン動作
- `manifest.json` のアイコンは実寸どおりに宣言する（`icon.png` 128×128、`icon-512.png` 512×512）。画面は拡大縮小を禁止しない。
- アイテムのステータスタグ（`enhance_items_data.py`）は、公式の `stats` とステータス一覧（`stats_list` の全項目。ない場合は `stats_summary`。どちらも「名前 +値」）の項目名だけから付ける。`stats_summary` は先頭3項目だけの表示用要約なので、タグの根拠にしない。説明文の部分一致では付けない（パッシブ効果だけで得られる値は対象外）。
- `build_advanced_champion_data.py` と `enrich_role_builds.py` は確認済み補完の同期だけを行う（本体は `audit_normalization.sync_confirmed_evidence`。アイテム図鑑と補完は1回だけ読む）。アイテム図鑑（`all_items.json`）がない・空のとき、ビルドのスタート・靴・状況アイテムに図鑑にない ID があるとき、同期で図鑑とチャンピオンのパッチが一致しないときは、欄を黙って削らずに停止する（先に `generate_all_items.py` を実行する）。
- `UPDATE.md`: 直近の変更要約
- `XObsidian/Topics/LoLDB/Update_History.md`: 変更履歴

## ピックと対面表示の現行仕様

- ピック早見表はモルデカイザーへの後出しをガレン、イラオイとケイルへの後出しをモルデカイザーとする。手動の選択方針であり、OP.GG統計とは独立して管理する。
- 対面シミュレーターは実測勝率の不足が多いため廃止し、ナビゲーション・画面・専用ピッカー・分析処理を削除した。チャンピオン詳細のOP.GG統計とwiki掲載相性は継続する。
- `refresh_matchup_stats.py` は既存データのパッチを明示指定したOP.GG対面専用ページを取得し、対象チャンピオン・ロール・パッチを照合する。有利は勝率の高い順、不利は低い順に各最大7体を保存し、試合数・出典URL・取得日時を保持する。50%未満を不利、50%以上を有利とする。母数不足や有利側・不利側の件数不足は推定で補わない。
- 対面の更新は `python refresh_matchup_stats.py`、`python build_comprehensive_matchups.py`、`python apply_matchup_reasons.py`、`python build_pwa.py` の順に実行する。対面以外のビルドや手動補完を保持する。途中再開用の `--reuse-cache` は取得済みHTMLを明示的に再利用する場合のみ指定する。取得結果は `docs/matchup_refresh_report.json` に保存する。

## 監査修正後のデータと描画

- `audit_normalization.py` を共通処理とし、ルーン所属、スキル説明、見出し、ビルドID参照を整合させる。`repair_audit_data.py --patch 16.21.1` はビルドとルーンだけを取得し、全件検証後に保存する。既存の対面統計は変更しない。
- カシオペアは靴を表示しない。コアは素材と変身・専用強化を区別して完成品を抽出し、不足を推測で補わない。図鑑は通常SR用225件。正当な専用品の同名はIDと専用条件で区別する。
- `data/role_guidance_evidence.json` で出典・参照パッチ・確認日を管理する。Lux ADC・Sion MID・Tristana MIDは追加調査済み。文章のパッチ対応未検証、取得表の掲載範囲Lv1〜15を明示する。
- `build_advanced_champion_data.py` と `enrich_role_builds.py` の実行入口は既存データを保持し、確認済み補完だけを同期する。`merge_data.py` も同一パッチの新しい対面取得結果と攻略補完を保持する。
- 公式入力が空・欠落・不正・混在パッチの場合や、能力値・パッシブ・QWERを欠く場合は、統合済みJSONの置換前に停止する。既存マスターを最後に置換する。 統合・対面取得・対面マトリクス・出典補完・監査補正に加え、公式基礎データ取得（`fetch_champions.py`）・アイテム生成と拡張（`generate_all_items.py`・`enhance_items_data.py`）・攻略情報の取得（`process_url_list.py`）・wiki再取得（`refresh_wiki.py`）・wiki相性欄の集計（`collect_wiki_matchups.py`）・確認済み補完の同期（`build_advanced_champion_data.py`・`enrich_role_builds.py`）も、更新前のファイルを退避して一括で置き換え、読み込んだマスター・攻略JSON・URLリストが処理中に変わっていれば保存せずに止める。`process_url_list.py` は1体ごとに攻略JSONと `docs/LoL_URL_list.md` のチェックを同じ更新で反映し、途中で止めてもチェック済みの分から再開できる。URLリストはプロジェクト内の `docs` だけを使う。中断中は生成と検証を停止し、--recover で旧版を復元する（`merge_data.py` の通常の統合も、中断した更新を確認なしに復元せず止まる）。`merge_data.py`・`fetch_champions.py`・`generate_all_items.py` は実行したフォルダではなくスクリプトのあるプロジェクト直下を基準にし、`--recover` も親フォルダなどから実行して空振りしない。XO の配布が中断中かの確認は、配置先をパスとして比べ（ドライブ名の大文字小文字の違いで素通りしない）、再開用データが壊れていれば読み飛ばさずに止める。wiki相性欄の集計は、参照URLの欠けたチャンピオンを取得失敗として報告し（何も保存しない）、監査補正（`repair_audit_data.py`）はページの正規URL・タイトルから読んだ主役で本人のページか確かめ、読み込んだ攻略JSON・公式データが処理中に変わっていれば保存せずに止める。
- UI生成元は `build_pwa.py`、その内部モジュール `pwa_builder/`（`changelog.py`, `sources.py`, `rendering.py`, `packager.py`）、およびテンプレート `pwa_templates/`（`index.html.tmpl`, `styles.css`, `app.js`）と埋め込み用 `ui_helpers.js`。単一パス置換により単一HTMLとして出力し、配布HTMLだけで重複を減らし、パッシブと通常スキルを両方保持する。未使用の分割チャンピオン・アイテムJSONは生成・配布しない。
- テキストとURLを文脈別に検証する。モーダルの履歴で対象とロールを復元し、最上位だけを操作可能にする。ピック検索は公式名・通称・英語ID・ひらがなに対応する。両用フィルターは5体を対象とする。
- `node tests/test_ui_behavior.cjs` を回帰検証へ追加する。画像先読みは省データ設定・低速回線・オフラインでは停止する。

## 画面構成（2026-12-10 全面改修）

- 主な用途はチャンピオン選択中にスマホで見ること。速さを優先し、画面切り替えはスマホでは下端、PC幅（760px以上）では上部に置く。
- 一覧は4列（480px以上で5列、PCは幅に応じて増える）の顔画像と名前・ロール。主なダメージの種類は顔画像下端の色帯（AD橙・AP紫・タンク青）で示す。通常攻撃・ダメージ・特性の絞り込みは「条件」ボタンで開閉する。最近開いたチャンピオン（最大8体）はこの端末の localStorage（`loldb.recentChampions`）に保存して一覧の上に出す。検索で1体に絞れたら Enter で開く。
- 詳細は「ビルド／対面／スキル／立ち回り／wiki」のタブ。最初はビルド（ルーン→サモナースペル→スキルの上げ順→アイテムの順）で、最後に選んだタブは開き直しても保つ。全タブを開いた時点で描画し、表示だけを切り替える。
- アイテム図鑑は行の一覧。ステータスの絞り込みは「ステータス」ボタンで開閉する。ピック早見表は相手と出すチャンピオンの顔画像つきの行。
- 色は夜の青灰を地に、選択中の印をゴールド、意味のある色（AD/AP/タンク、ルーンの系統、有利・不利）だけを足す。文字は UD ゴシック系、数字とキーは細身の字形（Bahnschrift 等）で、外部フォントは読み込まない（オフラインで同じ表示）。

## HTMLキャッシュの内容検証

- `service_worker_template.js` を生成元とし、インストール時はHTTPキャッシュを再利用せず、HTML本文のSHA-256がビルド時の値と一致した場合だけキャッシュとSWを切り替える。
- オンラインで別ビルドのHTMLを受け取っても、現在の検証済みオフラインキャッシュを上書きしない。オフライン時は現在のコアキャッシュだけを参照する。
- 保存済みのHTMLがあるときは、ページ取得と検証が4秒以内に終わらなければ保存済みの版を表示し、取得と検証は裏で続ける（電波が弱い場所で白い画面のまま待たせない）。保存済みの版がない初回は取得を待つ。
- `node tests/test_service_worker.cjs` で旧HTMLの混入拒否、切替順序、切断後の復帰、他アプリのキャッシュ保護を検証する。
