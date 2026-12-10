    // 安全なテキスト描画用HTMLエスケープ
    function escapeHtml(str) {
      if (str === null || str === undefined) return "";
      return String(str)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#039;");
    }

    // ビルド時一元管理パッチ番号
    const DEFAULT_PATCH = __DEFAULT_PATCH_JSON__;

    // インライン内包されたマスターデータ (<script>安全エスケープ済)
    const CHAMPIONS = __CHAMPIONS_JSON__;
    const ITEMS = __ITEMS_JSON__;

    __UI_HELPERS__

    let currentRole = "ALL";
    let searchKeyword = "";
    let currentAttackFilter = "ALL";
    let currentDamageFilter = "ALL";
    const currentTraitFilters = new Set();
    let lastMatchedIds = [];
    // 詳細で最後に開いたタブ。チャンピオン選択中はビルドを続けて見ることが多いので、開き直しても保つ
    let currentDetailTab = "build";

    const gridEl = document.getElementById("champGrid");
    const countStatusEl = document.getElementById("countStatus");
    const searchInput = document.getElementById("searchInput");
    const modalEl = document.getElementById("detailModal");
    const modalCloseBtn = document.getElementById("modalCloseBtn");
    const modalNameEl = document.getElementById("modalChampName");
    const modalTitleEl = document.getElementById("modalChampTitle");
    const modalTagsEl = document.getElementById("modalChampTags");
    const modalImgEl = document.getElementById("modalChampImg");
    const modalBodyEl = document.getElementById("modalBody");

    const ROLE_LABELS = { TOP: "TOP", JUG: "JG", MID: "MID", ADC: "ADC", SUP: "SUP" };
    const roleLabel = role => ROLE_LABELS[role] || role;

    const RUNE_PATH_CLASSES = { "栄華": "path-precision", "覇道": "path-domination", "魔道": "path-sorcery", "不滅": "path-resolve", "天啓": "path-inspiration" };

    const SPELL_IMG_MAP = {
      "フラッシュ": "SummonerFlash.png",
      "イグナイト": "SummonerDot.png",
      "テレポート": "SummonerTeleport.png",
      "スマイト": "SummonerSmite.png",
      "ヒール": "SummonerHeal.png",
      "バリア": "SummonerBarrier.png",
      "イグゾースト": "SummonerExhaust.png",
      "ゴースト": "SummonerHaste.png",
      "クレンズ": "SummonerBoost.png"
    };

    function championImageUrl(champ) {
      const patch = champ?.patch || DEFAULT_PATCH;
      return safeImageUrl(`https://ddragon.leagueoflegends.com/cdn/${patch}/img/champion/${champ?.id}.png`);
    }

    function attackInfo(champ) {
      const att = champ.attack_type || {};
      const range = champ.stats?.attackrange || 175;
      const type = att.type || (range <= 250 ? "MELEE" : "RANGED");
      const label = type === "HYBRID" ? "攻撃方法を切り替え" : type === "RANGED" ? "遠隔" : "近接";
      return { type, range, label };
    }

    // ひらがな・カタカナ相互変換 & 柔軟検索ユーティリティ (全検索窓で共通利用)
    function toHiragana(str) {
      if (!str) return "";
      return str.replace(/[ァ-ヶ]/g, match => String.fromCharCode(match.charCodeAt(0) - 0x60));
    }

    function toKatakana(str) {
      if (!str) return "";
      return str.replace(/[ぁ-ゖ]/g, match => String.fromCharCode(match.charCodeAt(0) + 0x60));
    }

    function matchSearch(text, query) {
      if (!query) return true;
      if (!text) return false;
      const t = String(text).normalize("NFKC").toLowerCase();
      const q = String(query).normalize("NFKC").toLowerCase();
      if (t.includes(q)) return true;
      if (toHiragana(t).includes(toHiragana(q))) return true;
      if (toKatakana(t).includes(toKatakana(q))) return true;
      return false;
    }

    function setPressed(buttons, activeButton) {
      buttons.forEach(b => {
        b.classList.toggle("active", b === activeButton);
        b.setAttribute("aria-pressed", String(b === activeButton));
      });
    }

    // ==========================================
    // チャンピオン一覧
    // ==========================================
    function championMatches(champ, query) {
      if (currentRole !== "ALL" && !(champ.roles || []).includes(currentRole)) return false;

      if (currentAttackFilter !== "ALL") {
        const attType = champ.attack_type?.type || (champ.stats?.attackrange <= 250 ? "MELEE" : "RANGED");
        if (currentAttackFilter === "MELEE" && attType !== "MELEE" && attType !== "HYBRID") return false;
        if (currentAttackFilter === "RANGED" && attType !== "RANGED" && attType !== "HYBRID") return false;
        if (currentAttackFilter === "HYBRID" && attType !== "HYBRID") return false;
      }

      if (currentDamageFilter !== "ALL") {
        const pType = champ.damage_profile?.primary_type || "AD";
        if (currentDamageFilter === "AD" && pType !== "AD" && pType !== "HYBRID") return false;
        if (currentDamageFilter === "AP" && pType !== "AP" && pType !== "HYBRID") return false;
        if (currentDamageFilter === "TANK" && pType !== "TANK") return false;
      }

      if (currentTraitFilters.has("SUSTAIN") && !champ.sustain_info?.has_sustain) return false;
      if (currentTraitFilters.has("DUAL") && !champ.damage_profile?.has_dual_build) return false;

      if (query && !(matchSearch(champ.name, query) || matchSearch(champ.id, query) || matchSearch(champ.title, query))) return false;
      return true;
    }

    function renderList() {
      gridEl.innerHTML = "";
      const query = searchKeyword.trim();
      const matchedChamps = Object.values(CHAMPIONS).filter(champ => championMatches(champ, query));
      lastMatchedIds = matchedChamps.map(champ => champ.id);

      matchedChamps.forEach(champ => {
        const card = document.createElement("div");
        card.className = "champ-card";
        card.tabIndex = 0;
        card.setAttribute("role", "button");
        card.setAttribute("aria-label", `${champ.name}の詳細を開く`);
        card.onkeydown = event => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); openDetail(champ.id); } };
        card.onclick = () => openDetail(champ.id);

        const rolesText = (champ.roles || []).map(r => escapeHtml(roleLabel(r))).join(" ");
        const dp = champ.damage_profile || {};
        const strip = dp.badge_text ? `<span class="dmg-strip ${safeBadgeClass(dp.badge_class)}" title="${escapeHtml(dp.label || dp.badge_text)}"></span>` : "";

        card.innerHTML = `
          <div class="champ-card-img-wrap">
            <img class="champ-card-img" src="${championImageUrl(champ)}" alt="" loading="lazy" onerror="this.style.display='none'; this.nextElementSibling.style.display='flex';">
            <div class="champ-card-img-placeholder" style="display:none;">${escapeHtml(String(champ.name || "").charAt(0))}</div>
            ${strip}
          </div>
          <div class="champ-name">${escapeHtml(champ.name)}</div>
          <div class="champ-roles">${rolesText}</div>
        `;
        gridEl.appendChild(card);
      });

      if (!matchedChamps.length) {
        const empty = document.createElement("div");
        empty.className = "empty-state";
        empty.textContent = "条件に合うチャンピオンがいません。名前の一部だけで探すか、条件を解除してください。";
        gridEl.appendChild(empty);
      }

      countStatusEl.textContent = `表示中: ${matchedChamps.length} 体 / 全 ${Object.keys(CHAMPIONS).length} 体`;
    }

    // ==========================================
    // 最近見たチャンピオン（この端末だけに保存）
    // ==========================================
    const RECENT_KEY = "loldb.recentChampions";
    const recentStripEl = document.getElementById("recentStrip");
    const recentListEl = document.getElementById("recentList");

    function loadRecents() {
      try {
        const saved = JSON.parse(localStorage.getItem(RECENT_KEY) || "[]");
        return Array.isArray(saved) ? saved.filter(id => typeof id === "string" && CHAMPIONS[id]).slice(0, 8) : [];
      } catch { return []; }
    }

    function pushRecent(champId) {
      const next = [champId, ...loadRecents().filter(id => id !== champId)].slice(0, 8);
      try { localStorage.setItem(RECENT_KEY, JSON.stringify(next)); } catch { /* 保存できない環境では記録しない */ }
      renderRecents();
    }

    function renderRecents() {
      if (!recentStripEl || !recentListEl) return;
      const recents = loadRecents();
      recentStripEl.hidden = recents.length === 0;
      recentListEl.replaceChildren();
      recents.forEach(id => {
        const champ = CHAMPIONS[id];
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "recent-btn";
        btn.title = champ.name;
        btn.setAttribute("aria-label", `${champ.name}の詳細を開く`);
        btn.onclick = () => openDetail(id);
        const img = document.createElement("img");
        img.src = championImageUrl(champ);
        img.alt = "";
        btn.append(img);
        recentListEl.append(btn);
      });
    }

    // ==========================================
    // チャンピオン詳細
    // ==========================================
    const DETAIL_TABS = [
      ["build", "ビルド"],
      ["matchups", "対面"],
      ["skills", "スキル"],
      ["play", "立ち回り"],
      ["wiki", "wiki"]
    ];

    function parseSkillOrder(text) {
      const keys = String(text || "").split(/[>＞→➔,、\s]+/).map(s => s.trim().toUpperCase()).filter(Boolean);
      return keys.length >= 2 && keys.every(k => ["Q", "W", "E"].includes(k)) ? keys : null;
    }

    function openDetail(champId, activeRole = null) {
      const c = CHAMPIONS[champId];
      if (!c) return;

      const patch = c.patch || DEFAULT_PATCH;
      const currentSelectedRole = activeRole || (c.roles && c.roles.length > 0 ? c.roles[0] : "TOP");
      const roleSpecificData = getRoleData(c, currentSelectedRole);
      const currentSpells = roleSpecificData.spells || c.summoner_spells || [];

      // ---------- 見出し ----------
      modalNameEl.textContent = c.name;
      modalTitleEl.textContent = `${c.title || ""}（${c.id}）`;
      if (modalImgEl) {
        modalImgEl.src = championImageUrl(c);
        modalImgEl.alt = "";
      }
      const dp = c.damage_profile || {};
      const att = attackInfo(c);
      const sustainInfo = c.sustain_info || {};
      const tagClass = { "badge-ad": "tag-ad", "badge-ap": "tag-ap", "badge-tank": "tag-tank", "badge-hybrid": "tag-hybrid" }[safeBadgeClass(dp.badge_class)];
      const sustainLabel = sustainInfo.has_sustain ? (sustainInfo.type === "BOTH" ? "回復とシールド" : sustainInfo.type === "SHIELD" ? "シールド" : "回復") : "";
      modalTagsEl.innerHTML = [
        dp.badge_text ? `<span class="${tagClass}">${escapeHtml(dp.label || dp.badge_text)}</span>` : "",
        `<span>${escapeHtml(att.label)} 射程${escapeHtml(att.range)}</span>`,
        sustainLabel ? `<span>${escapeHtml(sustainLabel)}あり</span>` : ""
      ].join("");

      // ---------- ロールとタブ ----------
      const roleTabsHtml = (c.roles && c.roles.length > 1) ? `
        <div class="modal-role-tabs" role="group" aria-label="ロールを切り替える">
          ${c.roles.map(r => `<button type="button" class="modal-role-btn ${r === currentSelectedRole ? "active" : ""}" data-modal-role="${escapeHtml(r)}" aria-pressed="${r === currentSelectedRole}">${escapeHtml(roleLabel(r))}</button>`).join("")}
        </div>` : "";
      const tabsHtml = `
        <div class="detail-tabs" role="tablist" aria-label="表示する情報">
          ${DETAIL_TABS.map(([key, label]) => `<button type="button" class="detail-tab" role="tab" id="detailTab-${key}" data-panel="${key}" aria-controls="detailPanel-${key}" aria-selected="${key === currentDetailTab}" tabindex="${key === currentDetailTab ? 0 : -1}">${label}</button>`).join("")}
        </div>`;

      // ---------- ビルド：ルーン ----------
      const r = roleSpecificData.runes || c.runes || {};
      const runeTree = (tree, isPrimary) => {
        if (!tree) return `<div class="rune-tree"><div class="rune-path">未取得</div></div>`;
        const pathClass = RUNE_PATH_CLASSES[tree.path] || "";
        return `
          <div class="rune-tree ${pathClass}">
            <div class="rune-path">${escapeHtml(tree.path || "未取得")}</div>
            ${isPrimary ? `<div class="keystone">${escapeHtml(tree.keystone_name || "未取得")}</div>` : ""}
            <ul class="rune-choices">${(tree.choices || []).map(choice => `<li>${escapeHtml(choice)}</li>`).join("")}</ul>
          </div>`;
      };
      const runesHtml = `
        <div class="rune-trees">${runeTree(r.primary, true)}${runeTree(r.secondary, false)}</div>
        ${(r.shards || []).length ? `<div class="rune-shards">${r.shards.map(s => `<span>${escapeHtml(s)}</span>`).join("")}</div>` : ""}`;

      // ---------- ビルド：サモナースペル ----------
      const spellSets = roleSpecificData.spell_sets || c.spell_sets || [{ name: "", spells: currentSpells }];
      const spellsHtml = `
        <div class="spells-row">
          ${spellSets.map(ss => `
            <div class="spell-set">
              ${spellSets.length > 1 ? `<span class="spell-set-name">${escapeHtml(ss.name)}</span>` : ""}
              ${(ss.spells || []).map(s => {
                const sImg = SPELL_IMG_MAP[s] || "";
                const sUrl = `https://ddragon.leagueoflegends.com/cdn/${patch}/img/spell/${sImg}`;
                return `<span class="spell-pill"><img class="spell-img" src="${safeImageUrl(sUrl)}" alt="" onerror="this.style.display='none';"><span>${escapeHtml(s)}</span></span>`;
              }).join("")}
            </div>`).join("")}
        </div>`;

      // ---------- ビルド：スキルの上げ順 ----------
      const skillOrder = roleSpecificData.skill_order || "未取得";
      const orderKeys = parseSkillOrder(skillOrder);
      const keySep = `<svg class="key-sep" viewBox="0 0 24 24" aria-hidden="true"><path d="m9 6 6 6-6 6"/></svg>`;
      const skillOrderHtml = orderKeys
        ? `<div class="skill-order-keys" aria-label="スキルの上げ順 ${escapeHtml(orderKeys.join("、"))}">${orderKeys.map((k, i) => `<span class="keycap ${i === 0 ? "first" : ""}">${k}</span>`).join(keySep)}</div>`
        : `<div class="skill-order-text">${escapeHtml(skillOrder)}</div>`;

      const skillMatrix = roleSpecificData.skill_matrix || {};
      const matrixRows = ["Q", "W", "E", "R"].map(slot => {
        const points = skillMatrix[slot] || [];
        let cells = "";
        for (let lv = 1; lv <= 18; lv++) {
          const isActive = points.includes(lv);
          cells += `<td class="${isActive ? "skill-point-active" : ""}">${isActive ? slot : ""}</td>`;
        }
        return `<tr class="row-${slot}"><td class="sticky-col">${slot}</td>${cells}</tr>`;
      }).join("");
      const hasMatrix = Object.values(skillMatrix).flat().length > 0;
      const skillMatrixHtml = hasMatrix ? `
        ${roleSpecificData.guidance_sources?.skill_matrix && Object.values(skillMatrix).flat().length < 18 ? '<div class="guidance-source">取得元の掲載はLv1〜15。未取得レベルは空欄です。</div>' : ""}
        <div class="skill-matrix-scroll">
          <table class="skill-matrix-table">
            <thead><tr><th class="sticky-col">Lv</th>${Array.from({length: 18}, (_, i) => `<th>${i + 1}</th>`).join("")}</tr></thead>
            <tbody>${matrixRows}</tbody>
          </table>
        </div>` : "";

      // ---------- ビルド：アイテム（複数パターン） ----------
      const buildPatterns = roleSpecificData.build_patterns || c.build_patterns || [];
      function renderBuildPatternInner(bp) {
        const core = renderItemPills(bp.core_items, patch, true);
        const starter = renderItemPills(bp.starter_items, patch);
        const boots = renderItemPills(bp.boots_items, patch);
        const situational = renderItemPills(bp.situational_items, patch);
        const bootsRow = boots
          ? `<div class="build-group"><div class="build-group-title">靴</div><div class="item-tags">${boots}</div></div>`
          : c.id === "Cassiopeia" ? `<div class="build-group"><div class="build-group-title">靴</div><div class="build-note">靴：パッシブにより購入不可</div></div>` : "";
        return `${bp.desc ? `<div class="build-pat-desc">${escapeHtml(bp.desc)}</div>` : ""}
          <div class="build-group"><div class="build-group-title">最初</div><div class="item-tags">${starter || '<span class="build-note">取得データなし</span>'}</div></div>
          ${bootsRow}
          <div class="build-group"><div class="build-group-title">コア</div><div class="item-tags core-tags">${core || '<span class="build-note">取得データなし</span>'}</div></div>
          ${situational ? `<div class="build-group"><div class="build-group-title">状況で</div><div class="item-tags">${situational}</div></div>` : ""}`;
      }
      const buildHtml = buildPatterns.length ? `
        ${buildPatterns.length > 1 ? `<div class="build-pat-tabs" role="group" aria-label="ビルドを切り替える">${buildPatterns.map((bp, idx) => `<button type="button" class="build-pat-btn ${idx === 0 ? "active" : ""}" data-build-idx="${idx}" aria-pressed="${idx === 0}">${escapeHtml(bp.name)}</button>`).join("")}</div>` : ""}
        <div id="buildPatternContent">${renderBuildPatternInner(buildPatterns[0])}</div>` : `<div class="muted-note">このロールのビルドは未取得です。</div>`;

      // ---------- 対面 ----------
      const curMatchups = roleSpecificData.matchups || c.matchups || {};
      function winrateNumber(m) {
        if (typeof m.winrate_num === "number") return m.winrate_num;
        const found = String(m.winrate || m.winrate_display || m.reason || "").match(/(\d+(?:\.\d+)?)%/);
        return found ? Number(found[1]) : null;
      }
      function renderMatchupCard(m, isFav) {
        const oppImg = safeImageUrl(`https://ddragon.leagueoflegends.com/cdn/${patch}/img/champion/${m.champion_id}.png`);
        const oppName = escapeHtml(m.name || m.champion_id);
        const wr = winrateNumber(m);
        const wrHtml = wr === null ? `<span class="matchup-wr">${isFav ? "有利" : "不利"}</span>` : `<span class="matchup-wr">${escapeHtml(wr.toFixed(1))}<small>%</small></span>`;
        const barWidth = wr === null ? 0 : Math.min(Math.abs(wr - 50) / 10, 1) * 50;

        // 出典・対面・レーン・方向が一致する文献確認済み解説だけを表示する。
        const evidence = m.reason_evidence;
        const hasConfirmedReason = evidence?.confirmation === "source_confirmed"
          && evidence.champion_id === c.id && evidence.opponent_id === m.champion_id
          && evidence.role === currentSelectedRole
          && evidence.advantage === (isFav ? "favorable" : "unfavorable")
          && evidence.source_url?.startsWith("https://");
        const reasonHtml = hasConfirmedReason ? `<div class="matchup-reason">${escapeHtml(evidence.reason)}（<a href="${safeExternalUrl(evidence.source_url)}" target="_blank" rel="noopener noreferrer">出典</a>、参照元 Patch ${escapeHtml(evidence.source_patch || "未確認")}。現在の勝率との因果関係は未検証）</div>` : "";
        const gamesHtml = m.games ? `<span class="matchup-games">${Number(m.games).toLocaleString("ja-JP")}試合${m.source_url?.startsWith("https://www.op.gg/") ? ` <a href="${safeExternalUrl(m.source_url)}" target="_blank" rel="noopener noreferrer">OP.GG</a>` : ""}</span>` : "";

        return `
          <div class="matchup-item ${isFav ? "fav" : "unfav"}">
            <div class="matchup-row">
              <img class="matchup-champ-img" src="${oppImg}" alt="" onerror="this.style.visibility='hidden';">
              <div><span class="matchup-champ-name">${oppName}</span>${gamesHtml}</div>
              ${wrHtml}
            </div>
            <div class="wr-bar" aria-hidden="true"><span style="width:${barWidth.toFixed(1)}%"></span></div>
            ${reasonHtml}
          </div>`;
      }
      const favList = curMatchups.favorable || [];
      const unfavList = curMatchups.unfavorable || [];
      const sample = favList[0] || unfavList[0];
      const matchupMeta = sample ? `OP.GG の ${escapeHtml(sample.role || currentSelectedRole)} 対面勝率（${escapeHtml(sample.tier || "ランク")}、Patch ${escapeHtml(sample.patch || patch)}）` : "";
      const matchupsHtml = `
        ${matchupMeta ? `<p class="matchup-meta">${matchupMeta}</p>` : ""}
        <div class="matchup-cols">
          <div>
            <h3 class="matchup-col-title fav">勝ちやすい相手</h3>
            <div class="matchup-list">${favList.length ? favList.map(m => renderMatchupCard(m, true)).join("") : '<div class="muted-note">統計データなし</div>'}</div>
          </div>
          <div>
            <h3 class="matchup-col-title unfav">負けやすい相手</h3>
            <div class="matchup-list">${unfavList.length ? unfavList.map(m => renderMatchupCard(m, false)).join("") : '<div class="muted-note">統計データなし</div>'}</div>
          </div>
        </div>`;

      // ---------- スキル ----------
      let skillsHtml = "";
      (c.abilities || []).forEach(a => {
        const pImg = a.image ? `https://ddragon.leagueoflegends.com/cdn/${patch}/img/passive/${a.image}` : "";
        skillsHtml += `
          <div class="skill-card">
            <div class="skill-icon-wrap"><img class="skill-img" src="${safeImageUrl(pImg)}" alt="" onerror="this.style.visibility='hidden';"><span class="skill-slot-badge">P</span></div>
            <div><div class="skill-name">${escapeHtml(a.name)}</div><div class="skill-desc">${escapeHtml(a.description || "")}</div></div>
          </div>`;
      });
      (c.spells || []).forEach(s => {
        const spImg = s.image ? `https://ddragon.leagueoflegends.com/cdn/${patch}/img/spell/${s.image}` : "";
        skillsHtml += `
          <div class="skill-card">
            <div class="skill-icon-wrap"><img class="skill-img" src="${safeImageUrl(spImg)}" alt="" onerror="this.style.visibility='hidden';"><span class="skill-slot-badge">${escapeHtml(s.slot)}</span></div>
            <div>
              <div class="skill-name">${escapeHtml(s.name)}</div>
              <div class="skill-meta">CD ${escapeHtml(s.cooldown || "なし")}　コスト ${escapeHtml(s.cost || "0")}</div>
              <div class="skill-desc">${escapeHtml(s.description || "")}</div>
            </div>
          </div>`;
      });

      // ---------- 立ち回り ----------
      const gn = roleSpecificData.gameplay_notes || c.gameplay_notes || {};
      const combos = roleSpecificData.combos || [];
      const combosHtml = combos.map(cb => `
        <div class="combo-card">
          <div class="combo-name">${escapeHtml(cb.name)}</div>
          <div class="combo-recipe">${escapeHtml(cb.recipe)}</div>
          <div class="combo-desc">${escapeHtml(cb.desc)}</div>
        </div>`).join("");
      const ov = c.overview || {};
      const strengthsList = ov.strengths?.length ? ov.strengths : ["確認済みデータなし"];
      const weaknessesList = ov.weaknesses?.length ? ov.weaknesses : ["確認済みデータなし"];
      const sustainReason = sustainInfo.summary || sustainInfo.reason || "固有の体力回復またはシールド能力を持ちます。";
      const playHtml = `
        <section class="sheet-section">
          <h3 class="sheet-heading">${escapeHtml(roleLabel(currentSelectedRole))}での立ち回り</h3>
          ${roleSpecificData.role_note ? `<p class="prose">${escapeHtml(roleSpecificData.role_note)}</p>` : ""}
          ${guidanceSourcesHtml(roleSpecificData)}
          <p class="prose"><span class="prose-label">序盤・レーン戦</span>${escapeHtml(gn.laning || "ロール専用の確認済みデータは未取得です。")}</p>
          <p class="prose"><span class="prose-label">中盤以降・集団戦</span>${escapeHtml(gn.teamfight || "ロール専用の確認済みデータは未取得です。")}</p>
          ${gn.key_tips ? `<p class="tip-box" style="margin-top:10px;">${escapeHtml(gn.key_tips)}</p>` : ""}
        </section>
        <section class="sheet-section">
          <h3 class="sheet-heading">コンボ</h3>
          ${combosHtml || '<div class="muted-note">確認済みのロール専用コンボは未取得です。</div>'}
        </section>
        ${sustainInfo.has_sustain || dp.has_dual_build ? `
        <section class="sheet-section">
          <h3 class="sheet-heading">相手にしたときの注意</h3>
          ${sustainInfo.has_sustain ? `<p class="warn-box">${escapeHtml(sustainReason)} 重傷効果のあるアイテムが有効です。</p>` : ""}
          ${dp.counter_defense ? `<p class="prose" style="margin-top:8px;">防具の目安：${escapeHtml(dp.counter_defense)}</p>` : ""}
          ${dp.has_dual_build ? `<p class="prose" style="margin-top:8px;"><span class="prose-label">AD/AP両方のビルドあり</span>${escapeHtml(dp.dual_build_desc)}</p>` : ""}
        </section>` : ""}
        <section class="sheet-section">
          <h3 class="sheet-heading">特徴</h3>
          <p class="prose">${escapeHtml(ov.summary || "確認済みデータなし")}</p>
          ${safeExternalUrl(ov.source_url) ? `<div class="guidance-source"><a href="${safeExternalUrl(ov.source_url)}" target="_blank" rel="noopener noreferrer">概要の出典</a>（パッチ対応は未検証）</div>` : ""}
          <div class="pros-cons-grid">
            <div><div class="pros-cons-title pros-title">強み</div><ul class="pros-cons-ul">${strengthsList.map(s => `<li>${escapeHtml(s)}</li>`).join("")}</ul></div>
            <div><div class="pros-cons-title cons-title">弱み</div><ul class="pros-cons-ul">${weaknessesList.map(w => `<li>${escapeHtml(w)}</li>`).join("")}</ul></div>
          </div>
        </section>`;

      // ---------- wiki ----------
      const wikiGroups = (c.wiki_matchups?.groups || []).map(g => {
        const relation = g.relation === "ally" ? "味方" : "敵";
        const adv = g.advantage === "favorable" ? "favorable" : "unfavorable";
        const advLabel = adv === "favorable" ? "有利・相性良好" : "不利・相性不良";
        const names = (g.champion_ids || []).map(id => escapeHtml(CHAMPIONS[id]?.name || id)).join("、");
        return `<details class="wiki-group"><summary><span class="rel ${adv}">${relation}：${advLabel}</span>${escapeHtml(g.label || "対象チャンピオン")}（${names}）</summary><p>${escapeHtml(g.text)}</p></details>`;
      }).join("");
      const wikiHtml = `
        <section class="sheet-section">
          <h3 class="sheet-heading">wiki掲載の敵・味方との相性</h3>
          <p class="guidance-source">掲載文を自動で抜き出したもの（折りたたみ内を含む）。ロールと現在のパッチは指定されておらず、対面タブの勝率とは別の資料です。</p>
          ${wikiGroups || '<div class="muted-note">構造化して取得できた相性項目はありません。</div>'}
          ${c.wiki_matchups?.source_url?.startsWith("https://www.loljp-wiki.jp/") ? `<p class="guidance-source"><a href="${safeExternalUrl(c.wiki_matchups.source_url)}" target="_blank" rel="noopener noreferrer">出典の相性・対策欄を開く</a></p>` : ""}
        </section>
        <section class="sheet-section">
          <h3 class="sheet-heading">wikiの考察・対策</h3>
          ${Object.entries(c.wiki_info?.sections || {}).map(([heading, text]) => `<div class="wiki-section"><strong>${escapeHtml(heading)}</strong>${escapeHtml(text)}</div>`).join("") || '<div class="muted-note">取得できた記述はありません。</div>'}
          <p class="guidance-source">取得日 ${escapeHtml((c.wiki_info?.fetched_at || "").slice(0, 10))}（パッチ対応は未検証）${c.wiki_info?.source_url?.startsWith("https://www.loljp-wiki.jp/") ? `　<a href="${safeExternalUrl(c.wiki_info.source_url)}" target="_blank" rel="noopener noreferrer">出典：LoLJPWiki</a>` : ""}</p>
        </section>`;

      const panels = {
        build: `
          <section class="sheet-section"><h3 class="sheet-heading">ルーン</h3>${runesHtml}</section>
          <section class="sheet-section"><h3 class="sheet-heading">サモナースペル</h3>${spellsHtml}</section>
          <section class="sheet-section"><h3 class="sheet-heading">スキルの上げ順</h3>${skillOrderHtml}${skillMatrixHtml}</section>
          <section class="sheet-section"><h3 class="sheet-heading">アイテム</h3>${buildHtml}</section>`,
        matchups: matchupsHtml,
        skills: `<section class="sheet-section">${skillsHtml || '<div class="muted-note">スキル情報は未取得です。</div>'}</section>`,
        play: playHtml,
        wiki: wikiHtml
      };

      modalBodyEl.innerHTML = `
        <div class="detail-nav">${roleTabsHtml}${tabsHtml}</div>
        ${DETAIL_TABS.map(([key]) => `<div class="detail-panel" role="tabpanel" id="detailPanel-${key}" aria-labelledby="detailTab-${key}" ${key === currentDetailTab ? "" : "hidden"}>${panels[key]}</div>`).join("")}
      `;

      // ロールの切り替え
      modalBodyEl.querySelectorAll(".modal-role-btn").forEach(btn => {
        btn.onclick = e => {
          e.stopPropagation();
          openDetail(champId, btn.getAttribute("data-modal-role"));
        };
      });

      // 情報タブの切り替え（左右キーでも移動）
      const tabButtons = modalBodyEl.querySelectorAll(".detail-tab");
      function selectDetailTab(key, focus = false) {
        currentDetailTab = key;
        tabButtons.forEach(t => {
          const selected = t.getAttribute("data-panel") === key;
          t.setAttribute("aria-selected", String(selected));
          t.tabIndex = selected ? 0 : -1;
          if (selected && focus) t.focus();
        });
        modalBodyEl.querySelectorAll(".detail-panel").forEach(p => { p.hidden = p.id !== `detailPanel-${key}`; });
        modalBodyEl.scrollTop = 0;
      }
      tabButtons.forEach((tab, index) => {
        tab.onclick = e => { e.stopPropagation(); selectDetailTab(tab.getAttribute("data-panel")); };
        tab.onkeydown = e => {
          if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
          e.preventDefault();
          const next = (index + (e.key === "ArrowRight" ? 1 : -1) + DETAIL_TABS.length) % DETAIL_TABS.length;
          selectDetailTab(DETAIL_TABS[next][0], true);
        };
      });

      // ビルドパターンの切り替え
      modalBodyEl.querySelectorAll(".build-pat-btn").forEach(btn => {
        btn.onclick = e => {
          e.stopPropagation();
          setPressed(modalBodyEl.querySelectorAll(".build-pat-btn"), btn);
          const bp = buildPatterns[parseInt(btn.getAttribute("data-build-idx"), 10)];
          const contentBox = document.getElementById("buildPatternContent");
          if (contentBox && bp) {
            contentBox.innerHTML = renderBuildPatternInner(bp);
            bindClickableItems(contentBox);
          }
        };
      });

      // アイテムを押すとアイテム詳細を重ねて開く
      function bindClickableItems(parentEl) {
        parentEl.querySelectorAll(".clickable-item").forEach(el => {
          el.onclick = e => {
            e.stopPropagation();
            const itemId = el.getAttribute("data-item-id");
            if (itemId && ITEMS[itemId]) openItemDetail(itemId);
          };
        });
      }
      bindClickableItems(modalBodyEl);

      modalEl.classList.add("open");
      const mContent = modalEl.querySelector(".modal-content");
      if (mContent) mContent.scrollTop = 0;
      modalBodyEl.scrollTop = 0;

      recordModal({modal: 'champion_detail', champId, role: currentSelectedRole});
      pushRecent(champId);
    }
    modalCloseBtn.onclick = closeTopModal;
    modalEl.onclick = event => { if (event.target === modalEl) closeTopModal(); };

    // ==========================================
    // 更新履歴
    // ==========================================
    const changelogModalEl = document.getElementById("changelogModal");
    const changelogCloseBtn = document.getElementById("changelogCloseBtn");
    const patchBadgeEl = document.getElementById("patchBadge");

    function openChangelogModal() {
      changelogModalEl.classList.add("open");
      const cBody = changelogModalEl.querySelector(".modal-body");
      if (cBody) cBody.scrollTop = 0;
      recordModal({modal: 'changelog'});
    }
    if (patchBadgeEl) patchBadgeEl.onclick = openChangelogModal;
    changelogCloseBtn.onclick = closeTopModal;
    changelogModalEl.onclick = event => { if (event.target === changelogModalEl) closeTopModal(); };

    // ==========================================
    // アイテム詳細
    // ==========================================
    const itemDetailModalEl = document.getElementById("itemDetailModal");
    const itemDetailCloseBtn = document.getElementById("itemDetailCloseBtn");
    const itemDetailIcon = document.getElementById("itemDetailIcon");
    const itemDetailName = document.getElementById("itemDetailName");
    const itemDetailPrices = document.getElementById("itemDetailPrices");
    const itemDetailStatsSec = document.getElementById("itemDetailStatsSec");
    const itemDetailStatsText = document.getElementById("itemDetailStatsText");
    const itemDetailDescText = document.getElementById("itemDetailDescText");
    const itemDetailRecipeSec = document.getElementById("itemDetailRecipeSec");
    const itemRecipeFromBox = document.getElementById("itemRecipeFromBox");
    const itemRecipeFromList = document.getElementById("itemRecipeFromList");
    const itemRecipeIntoBox = document.getElementById("itemRecipeIntoBox");
    const itemRecipeIntoList = document.getElementById("itemRecipeIntoList");

    const STAT_LABELS = {
      FlatPhysicalDamageMod: ["攻撃力", false], FlatMagicDamageMod: ["魔力", false], FlatHPPoolMod: ["体力", false],
      FlatArmorMod: ["物理防御", false], FlatSpellBlockMod: ["魔法防御", false], PercentAttackSpeedMod: ["攻撃速度", true],
      FlatMovementSpeedMod: ["移動速度", false], PercentMovementSpeedMod: ["移動速度", true], FlatCritChanceMod: ["クリティカル率", true],
      FlatMPPoolMod: ["マナ", false], PercentLifeStealMod: ["ライフスティール", true], PercentOmnivampMod: ["オムニヴァンプ", true],
      PercentTenacityMod: ["行動妨害耐性", true]
    };

    function recipeCardHtml(id, patch) {
      const recipeItem = ITEMS[id];
      const name = recipeItem ? recipeItem.name : `ID:${id}`;
      const price = recipeItem ? `${recipeItem.gold?.total || 0} G` : "無料";
      const img = safeImageUrl(`https://ddragon.leagueoflegends.com/cdn/${patch}/img/item/${id}.png`);
      const stats = recipeItem?.stats_summary ? `<span class="recipe-item-stats">${escapeHtml(recipeItem.stats_summary)}</span>` : "";
      return `
        <button type="button" class="recipe-item-card" data-recipe-id="${escapeHtml(id)}" title="${escapeHtml(name)} の詳細を表示">
          <img src="${img}" alt="" onerror="this.src='icon.png';">
          <span class="recipe-item-info">
            <span class="recipe-item-name">${escapeHtml(name)}</span>
            <span class="recipe-item-price">${escapeHtml(price)}</span>
            ${stats}
          </span>
        </button>`;
    }

    function openItemDetail(itemId) {
      const item = ITEMS[itemId];
      if (!item) return;

      const patch = DEFAULT_PATCH;
      itemDetailIcon.src = safeImageUrl(`https://ddragon.leagueoflegends.com/cdn/${patch}/img/item/${item.id}.png`);
      itemDetailIcon.style.display = "block";
      itemDetailName.textContent = item.display_name || item.name;

      const totalGold = item.gold?.total || 0;
      const sellGold = item.gold?.sell || 0;
      itemDetailPrices.innerHTML = `${totalGold ? `${escapeHtml(totalGold)} G` : "無料"}<small>売却 ${escapeHtml(sellGold)} G</small>`;

      // ステータス
      const statsList = item.stats_list || [];
      if (statsList.length > 0) {
        itemDetailStatsSec.style.display = "block";
        itemDetailStatsText.innerHTML = statsList.map(st => `<span class="stat-badge">${escapeHtml(st)}</span>`).join("");
      } else {
        const statEntries = Object.entries(item.stats || {});
        if (statEntries.length > 0) {
          itemDetailStatsSec.style.display = "block";
          itemDetailStatsText.innerHTML = statEntries.map(([k, v]) => {
            const [label, percent] = STAT_LABELS[k] || [k, false];
            const value = percent ? `+${Math.round(v * 100)}%` : (typeof v === "number" && v > 0 ? `+${v}` : v);
            return `<span class="stat-badge">${escapeHtml(label)} ${escapeHtml(value)}</span>`;
          }).join("");
        } else {
          itemDetailStatsSec.style.display = "none";
        }
      }

      // 効果の説明（公式のマークアップを改行に置き換えてから文字として描画する）
      const cleanDesc = (item.description || item.plaintext || "効果情報なし")
        .replace(/<br\s*\/?>/gi, "\n")
        .replace(/<\/p>/gi, "\n")
        .replace(/<li>/gi, "• ")
        .replace(/<\/li>/gi, "\n")
        .replace(/<[^>]+>/g, "")
        .trim();
      itemDetailDescText.textContent = cleanDesc;

      // 素材と完成先
      const fromIds = item.from || [];
      const intoIds = item.into || [];
      itemRecipeFromBox.style.display = fromIds.length ? "block" : "none";
      itemRecipeFromList.innerHTML = fromIds.map(id => recipeCardHtml(id, patch)).join("");
      itemRecipeIntoBox.style.display = intoIds.length ? "block" : "none";
      itemRecipeIntoList.innerHTML = intoIds.map(id => recipeCardHtml(id, patch)).join("");
      itemDetailRecipeSec.style.display = fromIds.length || intoIds.length ? "block" : "none";

      itemDetailModalEl.querySelectorAll(".recipe-item-card").forEach(card => {
        card.onclick = e => {
          e.stopPropagation();
          const nextId = card.getAttribute("data-recipe-id");
          if (nextId) openItemDetail(nextId);
        };
      });

      itemDetailModalEl.classList.add("open");
      const iBody = itemDetailModalEl.querySelector(".modal-body");
      if (iBody) iBody.scrollTop = 0;

      recordModal({modal: 'item_detail', itemId: String(itemId)});
    }
    itemDetailCloseBtn.onclick = closeTopModal;
    itemDetailModalEl.onclick = event => { if (event.target === itemDetailModalEl) closeTopModal(); };

    // ==========================================
    // アイテム図鑑の一覧・検索・並べ替え
    // ==========================================
    const itemsGridEl = document.getElementById("itemsGrid");
    const itemCountStatusEl = document.getElementById("itemCountStatus");
    const itemSearchInput = document.getElementById("itemSearchInput");
    const itemSortSelect = document.getElementById("itemSortSelect");
    let currentItemCat = "ALL";
    let itemSearchKeyword = "";
    let currentItemSort = "price_desc";

    function renderItemsList() {
      if (!itemsGridEl) return;
      itemsGridEl.innerHTML = "";
      const query = itemSearchKeyword.trim();
      let itemsList = Object.values(ITEMS);

      if (currentItemCat !== "ALL") {
        itemsList = itemsList.filter(item => Array.isArray(item.categories)
          ? item.categories.includes(currentItemCat)
          : item.category === currentItemCat);
      }

      // ステータスは選んだものをすべて持つアイテムだけ（AND 条件）
      const selectedStats = Array.from(document.querySelectorAll(".stat-filter-chk:checked")).map(cb => cb.value);
      const activeStatBadge = document.getElementById("activeStatBadge");
      if (activeStatBadge) {
        activeStatBadge.textContent = String(selectedStats.length);
        activeStatBadge.hidden = selectedStats.length === 0;
      }
      if (selectedStats.length > 0) {
        itemsList = itemsList.filter(item => selectedStats.every(tag => (item.stat_tags || []).includes(tag)));
      }

      if (query) {
        itemsList = itemsList.filter(item => matchSearch(item.name, query) || matchSearch(item.colloq, query)
          || matchSearch(item.plaintext, query) || matchSearch(item.stats_summary, query) || matchSearch(item.description, query));
      }

      itemsList.sort((a, b) => {
        if (currentItemSort === "price_desc") return (b.gold?.total || 0) - (a.gold?.total || 0);
        if (currentItemSort === "price_asc") return (a.gold?.total || 0) - (b.gold?.total || 0);
        if (currentItemSort === "name_asc") return (a.name || "").localeCompare(b.name || "", "ja");
        return 0;
      });

      itemsList.forEach(item => {
        const card = document.createElement("div");
        card.className = "item-grid-card";
        card.tabIndex = 0;
        card.setAttribute("role", "button");
        card.onkeydown = event => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); openItemDetail(item.id); } };
        card.onclick = () => openItemDetail(item.id);

        const imgUrl = safeImageUrl(`https://ddragon.leagueoflegends.com/cdn/${DEFAULT_PATCH}/img/item/${item.id}.png`);
        const name = item.display_name || item.name;
        const price = item.gold?.total ? `${escapeHtml(item.gold.total)}<small>G</small>` : "無料";
        card.innerHTML = `
          <img class="item-card-icon" src="${imgUrl}" alt="" loading="lazy" onerror="this.src='icon.png';">
          <div class="item-card-name">${escapeHtml(name)}</div>
          <div class="item-card-stats">${escapeHtml(item.stats_summary || item.plaintext || "")}</div>
          <div class="item-card-price">${price}</div>
        `;
        itemsGridEl.appendChild(card);
      });

      if (!itemsList.length) {
        const empty = document.createElement("div");
        empty.className = "empty-state";
        empty.textContent = "条件に合うアイテムがありません。種類やステータスの指定を減らしてください。";
        itemsGridEl.appendChild(empty);
      }

      if (itemCountStatusEl) {
        itemCountStatusEl.textContent = `表示中: ${itemsList.length} 個 / 全 ${Object.keys(ITEMS).length} 個`;
      }
    }

    if (itemSearchInput) {
      itemSearchInput.addEventListener("input", e => { itemSearchKeyword = e.target.value; renderItemsList(); });
    }
    if (itemSortSelect) {
      itemSortSelect.addEventListener("change", e => { currentItemSort = e.target.value; renderItemsList(); });
    }
    const itemCatButtons = document.querySelectorAll(".item-cat-btn");
    itemCatButtons.forEach(btn => {
      btn.addEventListener("click", () => {
        setPressed(itemCatButtons, btn);
        currentItemCat = btn.getAttribute("data-cat");
        renderItemsList();
      });
    });
    document.querySelectorAll(".stat-filter-chk").forEach(chk => chk.addEventListener("change", renderItemsList));
    const clearStatFiltersBtn = document.getElementById("clearStatFiltersBtn");
    if (clearStatFiltersBtn) {
      clearStatFiltersBtn.onclick = () => {
        document.querySelectorAll(".stat-filter-chk").forEach(chk => { chk.checked = false; });
        renderItemsList();
      };
    }

    // 「条件」「ステータス」ボタンで絞り込み欄を開閉する
    function bindPanelToggle(buttonId, panelId) {
      const button = document.getElementById(buttonId);
      const panel = document.getElementById(panelId);
      if (!button || !panel) return;
      button.onclick = () => {
        const open = panel.hidden;
        panel.hidden = !open;
        button.setAttribute("aria-expanded", String(open));
      };
    }
    bindPanelToggle("champFilterToggle", "champFilterBar");
    bindPanelToggle("itemStatToggle", "itemStatsSidebar");

    // ==========================================
    // ピック早見表
    // ==========================================
    const viewChampsEl = document.getElementById("viewChampions");
    const viewItemsEl = document.getElementById("viewItems");
    const viewPicksEl = document.getElementById("viewPicks");

    // ユーザー提供のガレン対面表と、暫定の補足候補。勝率統計ではない。
    const pickRows = [["Akali", "Garen", "耐えて短期トレード", ["アカリ"]], ["Aatrox", "Garen", "Qの外側を避ける", ["アトロックス"]], ["Ambessa", "Garen", "ダッシュ後を狙う", ["アンベッサ"]], ["Illaoi", "Mordekaiser", "Eを避け、触手の位置を意識して戦う", ["イラオイ"]], ["Vladimir", "Garen", "序盤に圧力", ["ウラジミール"]], ["Olaf", "Garen", "R中の長期戦を避ける", ["オラフ"]], ["Cassiopeia", "Garen", "接近が難しいので慎重に", ["カシオペア"]], ["Galio", "Garen", "AP耐久型に物理ダメージ", ["ガリオ"]], ["Gangplank", "Garen", "樽の処理が重要", ["ガングプランク"]], ["Kled", "Garen", "乗馬中の長期戦を避ける", ["クレッド"]], ["Gwen", "Garen", "Q中央を回避", ["グウェン"]], ["Gragas", "Garen", "回復と妨害に注意", ["グラガス"]], ["Kayle", "Mordekaiser", "序盤に主導権。射程とRに注意", ["ケイル"]], ["Kennen", "Garen", "無理な接近を避ける", ["ケネン"]], ["KogMaw", "Garen", "珍しいTOP、序盤に圧力", ["コグ＝マウ"]], ["Zaahen", "Garen", "長期戦を避ける", ["ザーヘン"]], ["Singed", "Garen", "追いかけすぎない", ["シンジド"]], ["Swain", "Garen", "長期戦を避ける", ["スウェイン"]], ["Darius", "Garen", "不利ならBANを検討", ["ダリウス"]], ["Trundle", "Garen", "長い殴り合いを避ける", ["トランドル"]], ["Neeko", "Garen", "分身とEに注意", ["ニーコ"]], ["Heimerdinger", "Garen", "タレットに無理に突っ込まない", ["ヘイマーディンガー"]], ["Volibear", "Garen", "2回目のWを受けない", ["ボリベア"]], ["Rumble", "Garen", "長い炎上トレードを避ける", ["ランブル"]], ["Riven", "Garen", "短期トレードで対応", ["リヴェン"]], ["Lissandra", "Garen", "無理なダイブをしない", ["リサンドラ"]], ["Lillia", "Garen", "移動速度と継続ダメージに注意", ["リリア"]], ["Warwick", "Garen", "低HP時の回復に注意", ["ワーウィック"]], ["Malphite", "Mordekaiser", "対タンク枠。孤立Qを狙う", ["マルファイト"]], ["Ornn", "Mordekaiser", "タンク対策。鍛冶神の呼び声に注意", ["オーン"]], ["Sion", "Mordekaiser", "継続魔法ダメージ。Qの範囲から出る", ["サイオン"]], ["Chogath", "Mordekaiser", "タンク対策。QとRに注意", ["チョ＝ガス"]], ["TahmKench", "Mordekaiser", "長期戦と割合ダメージを意識", ["タム・ケンチ"]], ["Udyr", "Mordekaiser", "継続戦闘を意識", ["ウディア"]], ["KSante", "Mordekaiser", "AP継続ダメージを活用", ["カ・サンテ"]], ["Garen", "Mordekaiser", "長期戦で優位を狙う", ["ガレン"]], ["Shen", "Mordekaiser", "Rで相手のRによる離脱を妨害", ["シェン"]], ["Sett", "Mordekaiser", "W中央を回避", ["セト"]], ["Teemo", "Mordekaiser", "Qのブラインドを受けてもスキルで戦える", ["ティーモ"]], ["DrMundo", "Mordekaiser", "パッシブによる行動妨害への耐性に注意", ["ドクター・ムンド"]], ["Nasus", "Mordekaiser", "序盤にスタックを妨害", ["ナサス"]], ["Poppy", "Mordekaiser", "AP継続ダメージを活用", ["ポッピー"]], ["Yorick", "Mordekaiser", "メイデンとグールの処理に注意", ["ヨリック"]], ["Tryndamere", "Malphite", "通常攻撃対策。R中の殴り合いを避ける", ["トリンダメア"]], ["Yasuo", "Malphite", "対AD通常攻撃。Eの攻撃速度低下を活用", ["ヤスオ"]], ["Yone", "Malphite", "通常攻撃主体への候補。魔法ダメージとEの戻り位置に注意", ["ヨネ"]], ["Quinn", "Malphite", "対ADレンジ。R習得後に反撃", ["クイン"]], ["Vayne", "Malphite", "対ADレンジ。Wの確定ダメージに注意", ["ヴェイン"]], ["Jayce", "Malphite", "対ADレンジ。遠隔攻撃を受けすぎない", ["ジェイス"]], ["Urgot", "Malphite", "Eで攻撃速度を下げる", ["アーゴット"]], ["Ashe", "Malphite", "対ADレンジ", ["アッシュ"]], ["Jax", "Malphite", "Eの攻撃速度低下を活用。魔法ダメージに注意", ["ジャックス"]], ["Irelia", "Malphite", "攻撃速度低下を活用", ["イレリア"]], ["MonkeyKing", "Malphite", "物理ダメージ対策", ["ウーコン"]], ["Camille", "Malphite", "対ADだが確定ダメージに注意", ["カミール"]], ["JarvanIV", "Malphite", "対AD。防御低下に注意", ["ジャーヴァンIV"]], ["Gnar", "Malphite", "対ADレンジ。メガナーに注意", ["ナー"]], ["Nocturne", "Malphite", "対AD。スペルシールドに注意", ["ノクターン"]], ["Pantheon", "Malphite", "対AD。序盤は慎重に", ["パンテオン"]], ["Fiora", "Malphite", "Wと確定ダメージに注意", ["フィオラ"]], ["Briar", "Malphite", "通常攻撃主体。回復に注意", ["ブライアー"]], ["Renekton", "Malphite", "序盤のバーストを耐える", ["レネクトン"]], ["RekSai", "Malphite", "対AD。確定ダメージに注意", ["レク＝サイ"]], ["Mordekaiser", "Garen", "使い慣れたガレンで対応。長期戦を避け、短期トレードを意識", ["モルデカイザー"]]];
    let pickFilter = "すべて";
    const PICK_CHOICE_CLASSES = { "ガレン": "garen", "モルデカイザー": "mordekaiser", "マルファイト": "malphite" };

    function pickPortrait(champ) {
      const img = document.createElement("img");
      img.src = championImageUrl(champ);
      img.alt = "";
      img.loading = "lazy";
      return img;
    }

    function renderPickGuide() {
      const query = document.getElementById("pickSearch").value.trim().toLocaleLowerCase();
      const normalizedQuery = query === "アックス" ? "ジャックス" : query;
      // チャンピオンのデータが欠けた行（ID の変更など）は表示しない。1行の欠けで画面全体の描画を止めない
      const rows = pickRows.filter(row => CHAMPIONS[row[0]] && CHAMPIONS[row[1]]
        && (pickFilter === "すべて" || CHAMPIONS[row[1]].name === pickFilter)
        && [CHAMPIONS[row[0]].name, row[0], ...(Array.isArray(row[3]) ? row[3] : [])].some(name => matchSearch(name, normalizedQuery)))
        .sort((a, b) => CHAMPIONS[a[0]].name.localeCompare(CHAMPIONS[b[0]].name, "ja"));
      document.getElementById("pickCount").textContent = rows.length + "対面を表示";
      const list = document.getElementById("pickList");
      list.replaceChildren();
      if (!rows.length) {
        const empty = document.createElement("p");
        empty.className = "pick-empty";
        empty.textContent = "該当する対面はありません。未掲載の対面はガレンを基準に検討してください。";
        list.append(empty);
        return;
      }
      rows.forEach(row => {
        const enemy = CHAMPIONS[row[0]];
        const pick = CHAMPIONS[row[1]];
        const card = document.createElement("div");
        card.className = "pick-row";
        const text = document.createElement("div");
        text.className = "pick-text";
        const title = document.createElement("strong");
        title.append(enemy.name);
        const vs = document.createElement("span");
        vs.className = "pick-vs";
        vs.textContent = "には";
        const choice = document.createElement("span");
        choice.className = "pick-choice-" + (PICK_CHOICE_CLASSES[pick.name] || "garen");
        choice.textContent = pick.name;
        title.append(vs, choice);
        const reason = document.createElement("p");
        reason.textContent = row[2];
        text.append(title, reason);
        card.append(pickPortrait(enemy), text, pickPortrait(pick));
        list.append(card);
      });
    }
    document.getElementById("pickSearch").addEventListener("input", renderPickGuide);
    const pickButtons = document.querySelectorAll("[data-pick]");
    pickButtons.forEach(button => button.addEventListener("click", () => {
      pickFilter = button.dataset.pick;
      setPressed(pickButtons, button);
      renderPickGuide();
    }));
    renderPickGuide();

    // ==========================================
    // 画面の切り替え
    // ==========================================
    const navTabs = document.querySelectorAll(".nav-tab");
    navTabs.forEach(tab => {
      tab.addEventListener("click", () => {
        setPressed(navTabs, tab);
        const target = tab.getAttribute("data-tab");
        viewChampsEl.hidden = target !== "champions";
        viewItemsEl.hidden = target !== "items";
        viewPicksEl.hidden = target !== "picks";
        if (target === "items") renderItemsList();
        window.scrollTo(0, 0);
      });
    });

    // ==========================================
    // チャンピオン一覧の検索と絞り込み
    // ==========================================
    searchInput.addEventListener("input", e => {
      searchKeyword = e.target.value;
      renderList();
    });
    // 候補が1体に絞れたら Enter でそのまま開く
    searchInput.addEventListener("keydown", e => {
      if (e.key === "Enter" && lastMatchedIds.length === 1) {
        e.preventDefault();
        searchInput.blur();
        openDetail(lastMatchedIds[0]);
      }
    });

    const roleButtons = document.querySelectorAll(".role-btn");
    roleButtons.forEach(btn => {
      btn.addEventListener("click", () => {
        setPressed(roleButtons, btn);
        currentRole = btn.getAttribute("data-role");
        renderList();
      });
    });

    function updateChampFilterCount() {
      const count = (currentAttackFilter !== "ALL" ? 1 : 0) + (currentDamageFilter !== "ALL" ? 1 : 0) + currentTraitFilters.size;
      const badge = document.getElementById("champFilterCount");
      if (!badge) return;
      badge.textContent = String(count);
      badge.hidden = count === 0;
    }

    document.querySelectorAll("#champFilterBar .chip-btn").forEach(btn => {
      btn.addEventListener("click", () => {
        const filterType = btn.getAttribute("data-filter");
        const val = btn.getAttribute("data-val");
        if (btn.classList.contains("toggle-chip")) {
          const on = !btn.classList.contains("active");
          btn.classList.toggle("active", on);
          btn.setAttribute("aria-pressed", String(on));
          if (on) currentTraitFilters.add(val); else currentTraitFilters.delete(val);
        } else {
          const group = btn.closest(".filter-group");
          if (group) group.querySelectorAll(".chip-btn").forEach(b => b.classList.toggle("active", b === btn));
          if (filterType === "attack") currentAttackFilter = val;
          else if (filterType === "damage") currentDamageFilter = val;
        }
        updateChampFilterCount();
        renderList();
      });
    });

    const chipResetBtn = document.getElementById("chipResetBtn");
    if (chipResetBtn) {
      chipResetBtn.addEventListener("click", () => {
        currentAttackFilter = "ALL";
        currentDamageFilter = "ALL";
        currentTraitFilters.clear();
        document.querySelectorAll("#champFilterBar .chip-btn").forEach(btn => {
          btn.classList.toggle("active", btn.getAttribute("data-val") === "ALL");
          if (btn.classList.contains("toggle-chip")) btn.setAttribute("aria-pressed", "false");
        });
        updateChampFilterCount();
        renderList();
      });
    }

    // 初期レンダリング
    renderList();
    renderItemsList();
    renderRecents();

    // チャンピオン画像バックグラウンド・プリフェッチ（完全オフライン化）
    function prewarmChampionImages() {
      if (!('serviceWorker' in navigator) || !navigator.onLine || navigator.connection?.saveData || ['slow-2g','2g','3g'].includes(navigator.connection?.effectiveType)) return;
      const champList = Object.values(CHAMPIONS);
      let idx = 0;
      function fetchNextBatch() {
        if (idx >= champList.length || !navigator.onLine || navigator.connection?.saveData || ['slow-2g','2g','3g'].includes(navigator.connection?.effectiveType)) return;
        const end = Math.min(idx + 10, champList.length);
        for (let i = idx; i < end; i++) {
          const c = champList[i];
          const patch = c.patch || DEFAULT_PATCH;
          const imgUrl = `https://ddragon.leagueoflegends.com/cdn/${patch}/img/champion/${c.id}.png`;
          if (safeImageUrl(imgUrl) === "icon.png") continue;   // 形式の外れた ID・パッチは取りに行かない
          const img = new Image();
          img.src = imgUrl;
        }
        idx = end;
        setTimeout(fetchNextBatch, 250);
      }
      setTimeout(fetchNextBatch, 1200);
    }
    prewarmChampionImages();

    // Service Worker 登録（更新チェック付き）
    if ('serviceWorker' in navigator) {
      window.addEventListener('load', () => {
        navigator.serviceWorker.register('sw.js')
          .then(reg => {
            console.log('ServiceWorker registered:', reg.scope);
            reg.update();
          })
          .catch(err => console.log('ServiceWorker registration failed:', err));
      });
    }
