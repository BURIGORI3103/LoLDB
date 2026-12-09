// LoLDBのHTML内容検証付き2層キャッシュ v2.8.21-f9e1b676
const CACHE_PREFIX = 'loldb-';
const CORE_CACHE = 'loldb-core-v2.8.21-f9e1b676';
const HTML_HASH = 'f9e1b676da4c039231dbef55edb5dd1f3d9055c8c5abcc1f42a545f0149f8562';
// 外部画像（Data Dragon）はパッチごとのキャッシュに分け、新しいパッチの画像を入れたら古いパッチの分を消す
const IMAGE_CACHE_PREFIX = 'loldb-images-';
const ASSETS_TO_CACHE = ['./index.html', './manifest.json', './icon.png', './icon-512.png'];
// 電波が弱いときに画面が出ないまま待たせないよう、保存済みの版があればこの時間で切り替える
const NAVIGATION_TIMEOUT_MS = 4000;

function imageCacheName(url) {
  const match = /\/cdn\/(\d+\.\d+\.\d+)\//.exec(url.pathname);
  return IMAGE_CACHE_PREFIX + (match ? match[1] : 'other');
}

function comparePatch(a, b) {
  const left = a.split('.').map(Number), right = b.split('.').map(Number);
  for (let i = 0; i < 3; i++) if (left[i] !== right[i]) return left[i] - right[i];
  return 0;
}

async function pruneOlderImageCaches(current) {
  const patch = current.slice(IMAGE_CACHE_PREFIX.length);
  if (!/^\d+\.\d+\.\d+$/.test(patch)) return;
  for (const key of await caches.keys()) {
    const other = key.slice(IMAGE_CACHE_PREFIX.length);
    if (key.startsWith(IMAGE_CACHE_PREFIX) && /^\d+\.\d+\.\d+$/.test(other) && comparePatch(other, patch) < 0) {
      await caches.delete(key);
    }
  }
}

async function matchesHtml(response) {
  if (!response || !response.ok) return false;
  const text = (await response.clone().text()).replace(/\r\n/g, '\n');
  const bytes = new TextEncoder().encode(text);
  const digest = await crypto.subtle.digest('SHA-256', bytes);
  const hash = Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, '0')).join('');
  return hash === HTML_HASH;
}

function freshUrl(value) {
  const url = new URL(value, self.registration.scope);
  url.searchParams.set('__loldb_build', HTML_HASH.slice(0, 8));
  url.searchParams.set('__loldb_refresh', Date.now() + '-' + Math.random());
  return url.href;
}

self.addEventListener('install', event => {
  event.waitUntil((async () => {
    const assets = await Promise.all(ASSETS_TO_CACHE.map(async asset => {
      const response = await fetch(freshUrl(asset), {cache: 'no-store'});
      if (!response.ok) throw new Error('コア取得失敗: ' + asset);
      if (asset === './index.html' && !await matchesHtml(response)) throw new Error('HTMLハッシュ不一致');
      return [asset, response];
    }));
    const cache = await caches.open(CORE_CACHE);
    for (const [asset, response] of assets) {
      if (asset === './index.html') await cache.put('./', response.clone());
      await cache.put(asset, response);
    }
    await self.skipWaiting();
  })());
});

self.addEventListener('activate', event => {
  event.waitUntil((async () => {
    for (const key of await caches.keys()) {
      // 旧版のコアと、パッチで分けていなかった頃の画像キャッシュ（loldb-images-v1）を消す
      if (key.startsWith(CACHE_PREFIX) && key !== CORE_CACHE
          && !(key.startsWith(IMAGE_CACHE_PREFIX) && key !== IMAGE_CACHE_PREFIX + 'v1')) await caches.delete(key);
    }
    await self.clients.claim();
  })());
});

self.addEventListener('fetch', event => {
  if (event.request.method !== 'GET') return;
  const url = new URL(event.request.url);
  const inScope = url.href.startsWith(self.registration.scope);
  if (inScope && (event.request.mode === 'navigate' || url.pathname.endsWith('index.html') || url.pathname.endsWith('/'))) {
    event.respondWith((async () => {
      const cache = await caches.open(CORE_CACHE);
      const network = (async () => {
        const response = await fetch(freshUrl(event.request.url), {cache: 'no-store'});
        if (!response.ok) throw new Error('HTML取得失敗');
        // 新版のオンライン表示は許し、別ビルドの内容を現キャッシュへ混入させない。
        if (await matchesHtml(response)) {
          await cache.put('./index.html', response.clone());
          await cache.put('./', response.clone());
        }
        return response;
      })();
      const cached = await cache.match('./index.html') || await cache.match('./');
      if (!cached) {
        try {
          return await network;
        } catch {
          return new Response('オフライン用データが未取得です。オンラインで開き直してください。', {status: 503, headers: {'Content-Type':'text/plain; charset=utf-8'}});
        }
      }
      // 時限を過ぎたら保存済みの版を返し、取得と検証は裏で続ける（次に開いたときに反映される）
      event.waitUntil(network.catch(() => {}));
      let timer;
      const timeout = new Promise(resolve => { timer = setTimeout(resolve, NAVIGATION_TIMEOUT_MS, null); });
      try {
        return await Promise.race([network, timeout]) || cached;
      } catch {
        return cached;
      } finally {
        clearTimeout(timer);
      }
    })());
    return;
  }
  // アイコンなどのコア資産は画像の判定より先に、ビルドごとに作り直すコアキャッシュから返す（更新が届くように）
  const coreAsset = inScope && ASSETS_TO_CACHE.some(asset => new URL(asset, self.registration.scope).pathname === url.pathname);
  const isImage = !coreAsset && (event.request.destination === 'image' || /\.(png|jpg|jpeg|svg|webp|ico)$/i.test(url.pathname)
    || url.hostname === 'ddragon.leagueoflegends.com');
  event.respondWith((async () => {
    const cacheName = isImage ? imageCacheName(url) : CORE_CACHE;
    const cache = await caches.open(cacheName);
    const cached = await cache.match(event.request, coreAsset ? {ignoreSearch: true} : undefined);
    const refresh = async () => {
      const response = await fetch(event.request);
      if (response.ok || isImage && response.type === 'opaque') {
        await cache.put(event.request, response.clone());
        if (isImage) await pruneOlderImageCaches(cacheName);
      }
      return response;
    };
    if (cached) {
      // 画像は手元の分をすぐ返しつつ裏で取り直す（一時的な取得失敗の応答を残し続けない）
      if (isImage) event.waitUntil(refresh().catch(() => {}));
      return cached;
    }
    try {
      return await refresh();
    } catch {
      if (isImage) return await (await caches.open(CORE_CACHE)).match('./icon.png') || Response.error();
      return Response.error();
    }
  })());
});
