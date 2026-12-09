// 実際の生成SWで、古い配信内容によるキャッシュ汚染とオフライン復帰を再現する。
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const {webcrypto}=require('node:crypto');
const sw=fs.readFileSync('sw.js','utf8');
const html=fs.readFileSync('index.html','utf8').replace(/\r\n/g,'\n');
const base='https://example.test/LoLDB/';
const key=sw.match(/const CORE_CACHE = '([^']+)'/)[1];
function harness(body=html,timers={setTimeout,clearTimeout}){
 const stores=new Map(),handlers={};let network=body,skipped=false;
 const absolute=value=>new URL(typeof value==='string'?value:value.url,base).href;
 const fetch=async request=>{if(typeof network==='function')return network(request);if(network===null)throw Error('ネットワーク切断');return new Response(network,{status:200,headers:{'Content-Type':'text/html'}});};
 const caches={async open(name){if(!stores.has(name))stores.set(name,new Map());const map=stores.get(name);return {async put(r,v){map.set(absolute(r),v.clone());},async match(r){return map.get(absolute(r))?.clone();},async addAll(values){for(const value of values)this.put(value,await fetch(value));}};},async keys(){return [...stores.keys()];},async delete(name){return stores.delete(name);},async match(request){for(const name of stores.keys()){const value=await(await this.open(name)).match(request);if(value)return value;}}};
 const self={registration:{scope:base},location:{href:base+'sw.js'},clients:{async claim(){}},async skipWaiting(){skipped=true;},addEventListener:(event,callback)=>handlers[event]=callback};
 vm.runInNewContext(sw,{self,caches,fetch,URL,Request,Response,crypto:webcrypto,TextEncoder,console,...timers});
 return {caches,stores,setNetwork(value){network=value;},get skipped(){return skipped;},async install(){let promise;handlers.install({waitUntil:p=>promise=p});return promise;},async activate(){let promise;handlers.activate({waitUntil:p=>promise=p});await promise;},async navigate(){const started=this.startNavigate();const result=await started.response;await started.background();return result;},startNavigate(){let promise;const waits=[];handlers.fetch({request:{url:base+'index.html',mode:'navigate',method:'GET'},respondWith:p=>promise=p,waitUntil:p=>waits.push(p)});return {response:promise,background:()=>Promise.all(waits)};},async get(url,destination=''){let promise;const waits=[];handlers.fetch({request:{url,mode:'no-cors',method:'GET',destination},respondWith:p=>promise=p,waitUntil:p=>waits.push(p)});const result=await promise;await Promise.all(waits);return result;}};
}
(async()=>{
 const stale=harness('<html>旧版の配信内容</html>');
 await assert.rejects(stale.install(),/HTML|ハッシュ/,'旧HTMLのプリキャッシュは失敗する必要がある');
 assert.equal(stale.skipped,false,'取得検証前に新SWへ切り替えない');
 const current=harness();await current.install();assert(current.skipped);
 const cache=await current.caches.open(key);assert.equal(await(await cache.match('./index.html')).text(),html);
 current.setNetwork('<html>一時的に古い配信内容</html>');await current.navigate();
 assert.equal(await(await cache.match('./index.html')).text(),html,'古いオンライン応答で検証済みキャッシュを上書きしない');
 current.setNetwork(null);assert.equal(await(await current.navigate()).text(),html,'切断後も検証済みのHTMLを返す');
 await current.caches.open('other-app-cache');await current.caches.open('loldb-core-old');await current.caches.open('loldb-images-v1');await current.caches.open('loldb-images-16.1.1');await current.activate();
 assert(current.stores.has('other-app-cache'));assert(current.stores.has('loldb-images-16.1.1'));assert(!current.stores.has('loldb-images-v1'),'パッチで分けていなかった頃の画像キャッシュは消す');assert(!current.stores.has('loldb-core-old'));
 // 2026-12-02 レビュー #15：アイコンはコアキャッシュ（ビルドごとに作り直す）から返し、画像キャッシュに入れない
 current.setNetwork(null);assert.equal(await(await current.get(base+'icon.png','image')).text(),html);
 assert(![...current.stores.keys()].some(name=>name.startsWith('loldb-images-other')),'アイコンを画像キャッシュへ入れない');
 // 新しいパッチの画像を入れたら、古いパッチの画像キャッシュを消す。手元の画像は返しつつ裏で取り直す
 current.setNetwork('新しい画像');await current.get('https://ddragon.leagueoflegends.com/cdn/16.2.1/img/item/1001.png','image');
 assert(current.stores.has('loldb-images-16.2.1'));assert(!current.stores.has('loldb-images-16.1.1'),'古いパッチの画像キャッシュを消す');
 current.setNetwork('取り直した画像');const imageUrl='https://ddragon.leagueoflegends.com/cdn/16.2.1/img/item/1001.png';
 assert.equal(await(await current.get(imageUrl,'image')).text(),'新しい画像');
 assert.equal(await(await(await current.caches.open('loldb-images-16.2.1')).match(imageUrl)).text(),'取り直した画像');
 // 通信がほぼ止まっていても、時限を過ぎたら保存済みの版を返し、取得と検証は裏で続ける（時限は短縮して検証）
 const quick={setTimeout:(callback,ms,...args)=>setTimeout(callback,Math.min(ms,20),...args),clearTimeout};
 const slow=harness(html,quick);await slow.install();
 let release;slow.setNetwork(()=>new Promise(resolve=>release=resolve));
 const pending=slow.startNavigate();
 // 応答が来ないまま終わると node は黙って終了するため、期限を過ぎたら失敗にする
 let deadline;const expired=new Promise((_,reject)=>deadline=setTimeout(()=>reject(Error('保存済みの版を返さず待ち続けた')),2000));
 const shown=await Promise.race([pending.response,expired]);clearTimeout(deadline);
 assert.equal(await shown.text(),html,'通信が止まっていても保存済みの版を返す');
 release(new Response('<html>遅れて届いた別ビルド</html>',{status:200,headers:{'Content-Type':'text/html'}}));await pending.background();
 assert.equal(await(await(await slow.caches.open(key)).match('./index.html')).text(),html,'遅れて届いた別ビルドで検証済みキャッシュを上書きしない');
 // 保存済みの版がない初回は、時限で切らずに取得を待つ
 const first=harness(html,quick);let late;first.setNetwork(()=>new Promise(resolve=>late=resolve));
 const firstNav=first.startNavigate();setTimeout(()=>late(new Response(html,{status:200,headers:{'Content-Type':'text/html'}})),60);
 assert.equal(await(await firstNav.response).text(),html,'初回は時限で503にせず取得を待つ');
 console.log('SW検証: 旧HTMLの拒否、切替順序、汚染防止、オフライン復帰、通信停滞時の保存版表示、他アプリのキャッシュ保護、コア資産とパッチ別の画像キャッシュ OK');
})().catch(error=>{console.error(error);process.exitCode=1;});
