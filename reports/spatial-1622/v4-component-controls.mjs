import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { performance } from 'node:perf_hooks';
import { DataCache } from './upstream/DataCache.js';
import { PriorityQueue } from './upstream/PriorityQueue.js';
const source=readFileSync(new URL(process.argv[2] || './candidate/ImageOverlayPlugin.js',import.meta.url),'utf8');
const start=source.indexOf('export class ImageOverlayPlugin {');
const end=source.indexOf('\n}',start)+2;
const body=source.slice(start,end).replace('export class','class');
const queue=new PriorityQueue();
queue._schedulingCallback=fn=>setImmediate(fn);
const Plugin=new Function('BufferAttribute','_matrix','getMeshesCartographicRange','getMeshesPlanarRange','MemoryUtils','TiledTextureComposer','PROCESS_QUEUE','ORIGINAL_REFINE','SPLIT_HASH','wrapOverlaysMaterial','requestAnimationFrame',body+'\nreturn ImageOverlayPlugin;')(
  class {constructor(array,size){this.array=array;this.itemSize=size;}},
  {identity(){return this;},copy(){return this;},makeScale(){return this;},multiply(){return this;}},
  (meshes,s,m,p,range)=>({range:range||[0,0,1,1],uvs:meshes.map(()=>[0,0,0,1,1,0])}),
  meshes=>({range:[0,0,1,1],uvs:meshes.map(()=>[0,0,0,1,1,0]),heightRange:[0,1]}),
  {getTextureByteLength:()=>4},class{},queue,Symbol(),Symbol(),()=>({layerMaps:{value:[]},layerInfo:{value:[]}}),fn=>setImmediate(fn)
);
const tick=()=>new Promise(resolve=>setImmediate(resolve));
async function drain(){for(let i=0;i<12;i++)await tick();}
function deferred(){let resolve,reject;const promise=new Promise((r,j)=>{resolve=r;reject=j});return{promise,resolve,reject};}
function makeOverlay({ready=true,content=true,planar=false}={}){
 const meta=deferred();if(ready)meta.resolve();
 const pending=[];const counts=new Map();let requests=0,locks=0,releases=0;
 class Cache extends DataCache{
  fetchItem(keys,signal){requests++;const d=deferred();pending.push(d);signal.addEventListener('abort',()=>d.reject(signal.reason),{once:true});return d.promise;}
 }
 const cache=new Cache();
 const o={isReady:ready,isPlanarProjection:planar,aspectRatio:1,frame:planar?{clone(){return this;},equals(){return true;}}:null,
  projection:{clampToBounds:r=>r,fromCartographicToNormalizedRange:r=>r},
  init:()=>meta.promise.then(()=>o.isReady=true),whenReady:()=>meta.promise.then(()=>o.isReady=true),setResolution(){},
  lockTexture:r=>{locks++;return cache.lock(...r);},lockTextureSafe:r=>{const p=o.lockTexture(r);p?.catch(()=>{});return p;},
  releaseTexture:r=>{releases++;cache.release(...r);},getTexture:r=>cache.get(...r),hasContent:()=>content,
  setRegionVisible(r,v){const k=r.join('_');const n=(counts.get(k)||0)+(v?1:-1);assert.ok(n>=0,'visibility underflow');if(n)counts.set(k,n);else counts.delete(k);},
  stats:()=>({requests,locks,releases,visible:[...counts.values()].reduce((a,b)=>a+b,0),cacheCount:cache.count}),
  resolve:(i=0,value={id:i})=>pending[i].resolve(value),reject:(i=0)=>pending[i].reject(new Error('injected source failure')),
  ready:()=>meta.resolve(),failReady:()=>meta.reject(new Error('metadata failure'))
 };return o;
}
function fixture({eager=false,overlays=[makeOverlay()]}={}){
 const plugin=new Plugin({...(eager?{}:{loadOnVisible:true}),enableTileSplitting:false,overlays});
 const listeners=new Map(),events=[],owned=new Map(),models=new Map();
 const tiles={visibleTiles:new Set(),surface:{},group:{matrixWorldInverse:{}},
  forEachLoadedModel:fn=>models.forEach((s,t)=>fn(s,t)),
  addEventListener:(k,fn)=>listeners.set(k,fn),removeEventListener:k=>listeners.delete(k),
  dispatchEvent:e=>{events.push(e);listeners.get(e.type)?.(e);},
  resourceTracker:{track(t,tex){if(!owned.has(t))owned.set(t,new Set());owned.get(t).add(tex);},release(t,tex){owned.get(t)?.delete(tex);}}};
 plugin.init(tiles);
 function tile(){
  const t={boundingVolume:{region:[0,0,1,1,0,10]},refine:'REPLACE',children:[],internal:{virtualChildCount:0}};
  const attrs=new Map();
  const mesh={isMesh:true,material:{defines:{}},geometry:{getAttribute:k=>attrs.get(k),setAttribute:(k,v)=>attrs.set(k,v),dispose(){}}};
  const scene={parent:null,traverse:fn=>fn(mesh),updateMatrixWorld(){}};
  return {t,mesh,scene,attrs};
 }
 const change=(t,v)=>{v?tiles.visibleTiles.add(t):tiles.visibleTiles.delete(t);tiles.dispatchEvent({type:'tile-visibility-change',tile:t,visible:v});};
 const load=async x=>{tiles.dispatchEvent({type:'tile-download-start',tile:x.t,url:'fixture.b3dm'});await plugin.processTileModel(x.scene,x.t);models.set(x.t,x.scene);};
 const dispose=x=>{if(tiles.visibleTiles.has(x.t))change(x.t,false);plugin.disposeTile(x.t);owned.delete(x.t);models.delete(x.t);};
 const info=(x,o=overlays[0])=>plugin.overlayInfo.get(o)?.tileInfo.get(x.t);
 const texture=(x,i=0)=>plugin.meshParams.get(x.mesh).layerMaps.value[i];
 return{plugin,tiles,events,owned,overlays,tile,change,load,dispose,info,texture};
}
const tests=[];
async function test(name,fn){try{await fn();await drain();assert.equal(queue.currJobs,0,'queue still active');assert.equal(queue.items.length,0,'queued jobs remain');tests.push({name,pass:true});}catch(e){tests.push({name,pass:false,error:String(e.stack||e)});console.error(name,e);process.exitCode=1;throw e;}}
await test('never-visible tile: zero requests, safe disposal',async()=>{const f=fixture(),x=f.tile(),o=f.overlays[0];let settled=false;const job=f.load(x).then(()=>settled=true);await drain();assert.equal(o.stats().requests,0);assert.equal(settled,true,'hidden geometry hook must complete');await job;assert.equal(f.texture(x),null);f.dispose(x);assert.equal(o.stats().releases,0);});
await test('visible texture applied, repeated visibility idempotent',async()=>{const f=fixture(),x=f.tile(),o=f.overlays[0];await f.load(x);f.change(x.t,true);f.change(x.t,true);await drain();assert.equal(o.stats().requests,1);assert.equal(f.texture(x),null);o.resolve(0,{id:'correct'});await drain();assert.equal(f.texture(x).id,'correct');assert.equal(x.mesh.material.defines.LAYER_0_EXISTS,1);assert.equal(o.stats().visible,1);assert.equal(f.owned.get(x.t).size,1);f.change(x.t,false);f.change(x.t,false);f.change(x.t,true);await drain();assert.equal(o.stats().requests,1);f.dispose(x);await drain();assert.deepEqual(o.stats(),{requests:1,locks:1,releases:1,visible:0,cacheCount:0});});
await test('hide during metadata wait prevents texture request',async()=>{const o=makeOverlay({ready:false}),f=fixture({overlays:[o]}),x=f.tile();await f.load(x);f.change(x.t,true);await drain();f.change(x.t,false);o.ready();await drain();assert.equal(o.stats().requests,0);f.change(x.t,true);await drain();assert.equal(o.stats().requests,1);o.resolve();await drain();assert.ok(f.texture(x));f.dispose(x);});
await test('dispose pending tile, reload same identity: stale result not applied',async()=>{const f=fixture(),x=f.tile(),o=f.overlays[0];await f.load(x);f.change(x.t,true);await drain();f.dispose(x);await drain();assert.equal(o.stats().cacheCount,0);await f.load(x);f.change(x.t,true);await drain();o.resolve(0,{id:'stale'});o.resolve(1,{id:'new'});await drain();assert.equal(f.texture(x).id,'new');assert.equal(f.owned.get(x.t).size,1);f.dispose(x);});
await test('delete and re-add overlay while pending: no stale resource',async()=>{const f=fixture(),x=f.tile(),o=f.overlays[0];await f.load(x);f.change(x.t,true);await drain();f.plugin.deleteOverlay(o);await drain();f.plugin.addOverlay(o);await drain();o.resolve(0,{id:'stale'});o.resolve(1,{id:'new'});await drain();assert.equal(f.texture(x).id,'new');assert.equal(o.stats().visible,1);f.dispose(x);});
await test('source failure is reported, retry restores exact texture',async()=>{const f=fixture(),x=f.tile(),o=f.overlays[0];await f.load(x);f.change(x.t,true);await drain();o.reject();await drain();assert.equal(f.events.filter(e=>e.type==='load-error').length,1);assert.equal(f.texture(x),null);assert.equal(f.info(x).deferredState,'failed');f.plugin.resetFailedOverlays();await drain();assert.equal(o.stats().requests,2);o.resolve(1,{id:'retry'});await drain();assert.equal(f.texture(x).id,'retry');f.dispose(x);});
await test('empty overlay coverage: no lock, no texture',async()=>{const o=makeOverlay({content:false}),f=fixture({overlays:[o]}),x=f.tile();await f.load(x);f.change(x.t,true);await drain();assert.equal(o.stats().requests,0);assert.equal(f.info(x).deferredState,'done');f.dispose(x);});
await test('planar overlay: same UV and texture application',async()=>{const o=makeOverlay({planar:true}),f=fixture({overlays:[o]}),x=f.tile();await f.load(x);f.change(x.t,true);await drain();o.resolve();await drain();assert.deepEqual([...x.attrs.get('layer_uv_0').array],[0,0,0,1,1,0]);assert.ok(f.texture(x));f.dispose(x);});
await test('two tiles share region, individual ownership and balanced locks',async()=>{const f=fixture(),a=f.tile(),b=f.tile(),o=f.overlays[0];await f.load(a);await f.load(b);f.change(a.t,true);f.change(b.t,true);await drain();assert.equal(o.stats().requests,1);assert.equal(o.stats().locks,2);f.dispose(a);await drain();o.resolve();await drain();assert.ok(f.texture(b));assert.equal(o.stats().visible,1);f.dispose(b);await drain();assert.equal(o.stats().cacheCount,0);});
await test('multiple overlays: fast layer not held by slow layer',async()=>{const a=makeOverlay(),b=makeOverlay(),f=fixture({overlays:[a,b]}),x=f.tile();await f.load(x);f.change(x.t,true);await drain();a.resolve(0,{id:'fast'});await drain();assert.equal(f.texture(x,0).id,'fast');assert.equal(f.texture(x,1),null);b.resolve(0,{id:'slow'});await drain();assert.equal(f.texture(x,1).id,'slow');f.dispose(x);});
await test('metadata rejection does not block geometry or cause unhandled rejection',async()=>{const o=makeOverlay({ready:false}),f=fixture({overlays:[o]}),x=f.tile();await f.load(x);f.change(x.t,true);o.failReady();await drain();assert.equal(f.events.filter(e=>e.type==='load-error').length,1);assert.equal(o.stats().requests,0);f.dispose(x);});
await test('retry disposed before animation callback: no reacquisition',async()=>{const f=fixture(),x=f.tile(),o=f.overlays[0];await f.load(x);f.change(x.t,true);await drain();o.reject();await drain();f.plugin.resetFailedOverlays();f.dispose(x);await drain();assert.equal(o.stats().requests,1);assert.equal(o.stats().cacheCount,0);});
await test('legacy default still blocks and preloads',async()=>{const f=fixture({eager:true}),x=f.tile(),o=f.overlays[0];let settled=false;const job=f.load(x).then(()=>settled=true);await drain();assert.equal(settled,false);assert.equal(o.stats().requests,1);o.resolve();await job;assert.ok(settled);assert.ok(f.texture(x));f.dispose(x);});
await test('queued job disposed before processing: queue removes job, lock released',async()=>{
 const f=fixture(),x=f.tile(),o=f.overlays[0];queue.maxJobs=0;
 try{await f.load(x);f.change(x.t,true);await drain();assert.equal(queue.items.length,1);f.dispose(x);await drain();assert.equal(queue.items.length,0);assert.equal(o.stats().cacheCount,0);assert.equal(f.events.filter(e=>e.type==='load-error').length,0);}
 finally{queue.maxJobs=6;}
});
await test('100 tiles with unique ranges: only five visible initiate requests',async()=>{
 const f=fixture(),o=f.overlays[0],xs=Array.from({length:100},(_,i)=>{const x=f.tile();x.t.boundingVolume.region=[i,0,i+1,1,0,10];return x;});
 for(const x of xs)await f.load(x);
 assert.equal(o.stats().requests,0);
 for(const x of xs.slice(0,5))f.change(x.t,true);
 await drain();assert.equal(o.stats().requests,5);
 for(let i=0;i<5;i++)o.resolve(i);
 await drain();assert.equal(xs.filter(x=>f.texture(x)!==null).length,5);
 for(const x of xs)f.dispose(x);await drain();assert.equal(o.stats().cacheCount,0);
});
await test('legacy 100-tile preload control independently measures all requests',async()=>{
 const f=fixture({eager:true}),o=f.overlays[0],xs=Array.from({length:100},(_,i)=>{const x=f.tile();x.t.boundingVolume.region=[i,0,i+1,1,0,10];return x;});
 for(const x of xs)f.tiles.dispatchEvent({type:'tile-download-start',tile:x.t,url:'fixture.b3dm'});
 assert.equal(o.stats().requests,100);
 for(let i=0;i<100;i++)o.resolve(i);
 await drain();
 for(const x of xs)f.dispose(x);await drain();assert.equal(o.stats().cacheCount,0);
});
await test('deferred virtual-child reset does not wait on unrelated unresolved metadata',async()=>{
 const o=makeOverlay({ready:false}),f=fixture({overlays:[o]});let done=false;
 const reset=f.plugin.resetVirtualChildren(true).then(()=>done=true);
 await drain();assert.equal(done,true,'cleanup must not wait for unrelated overlay metadata');
 o.ready();await reset;
});
await test('visible readiness distinguishes pending, fallback-independent failure, no coverage and hidden',async()=>{
 const a=makeOverlay(),b=makeOverlay({content:false}),f=fixture({overlays:[a,b]}),x=f.tile();
 await f.load(x);assert.equal(f.plugin.overlayLoadProgress.total,0);
 f.change(x.t,true);await drain();
 assert.deepEqual(f.plugin.overlayLoadProgress,{total:2,loaded:0,noCoverage:1,pending:1,failed:0,fallback:0,percent:50});
 a.reject();await drain();
 assert.deepEqual(f.plugin.overlayLoadProgress,{total:2,loaded:0,noCoverage:1,pending:0,failed:1,fallback:0,percent:50});
 f.change(x.t,false);assert.equal(f.plugin.overlayLoadProgress.total,0);
 f.change(x.t,true);f.plugin.resetFailedOverlays();await drain();
 a.resolve(1);await drain();
 assert.deepEqual(f.plugin.overlayLoadProgress,{total:2,loaded:1,noCoverage:1,pending:0,failed:0,fallback:0,percent:100});
 f.dispose(x);
});
await test('optional parent lock throw does not block exact child',async()=>{
 const f=fixture(),o=f.overlays[0],p=f.tile(),c=f.tile();
 c.t.parent=p.t; p.t.boundingVolume.region=[0,0,.5,.5,0,10]; c.t.boundingVolume.region=[0,0,.25,.25,0,10];
 await f.load(p);f.change(p.t,true);await drain();o.resolve(0,{id:'parent'});await drain();
 const lock=o.lockTexture;o.lockTexture=r=>{if(r[2]===.5)throw Error('optional borrow failed');return lock(r);};
 await f.load(c);f.change(c.t,true);await drain();assert.equal(o.stats().requests,2);assert.equal(f.texture(c),null);
 o.resolve(1,{id:'exact'});await drain();assert.equal(f.texture(c).id,'exact');f.dispose(c);f.dispose(p);
});
await test('retry clears stale display after parent eviction',async()=>{
 const f=fixture(),o=f.overlays[0],p=f.tile(),c=f.tile();
 c.t.parent=p.t;p.t.boundingVolume.region=[0,0,.5,.5,0,10];c.t.boundingVolume.region=[0,0,.25,.25,0,10];
 await f.load(p);f.change(p.t,true);await drain();o.resolve(0,{id:'parent'});await drain();
 await f.load(c);f.change(c.t,true);await drain();assert.equal(f.texture(c).id,'parent');f.dispose(p);
 o.reject(1);await drain();assert.equal(f.info(c).deferredState,'failed');f.plugin.resetFailedOverlays();assert.equal(f.texture(c),null);
 await drain();o.resolve(2,{id:'exact'});await drain();assert.equal(f.texture(c).id,'exact');f.dispose(c);
});
await test('mask switch releases borrowed color texture on next update',async()=>{
 const f=fixture(),o=f.overlays[0],p=f.tile(),c=f.tile();
 c.t.parent=p.t;p.t.boundingVolume.region=[0,0,.5,.5,0,10];c.t.boundingVolume.region=[0,0,.25,.25,0,10];
 await f.load(p);f.change(p.t,true);await drain();o.resolve(0,{id:'parent'});await drain();
 await f.load(c);f.change(c.t,true);await drain();assert.equal(f.texture(c).id,'parent');o.alphaMask=true;await f.plugin._onUpdateAfter();
 assert.equal(f.texture(c),null);o.resolve(1,{id:'exact'});await drain();assert.equal(f.texture(c).id,'exact');f.dispose(c);f.dispose(p);
});
const timing=[];
for(const delay of [25,100,250])for(const eager of [true,false]){
 const f=fixture({eager}),x=f.tile(),o=f.overlays[0];
 const t=performance.now();const job=f.load(x).then(()=>performance.now()-t);
 if(eager){await drain();setTimeout(()=>o.resolve(),delay);}
 const elapsed=await job;
 if(!eager){f.change(x.t,true);await drain();await new Promise(r=>setTimeout(r,delay));o.resolve();}
 await drain();assert.ok(f.texture(x));f.dispose(x);await drain();
 timing.push({delay_ms:delay,mode:eager?'legacy':'deferred',geometry_hook_ms:elapsed});
}
console.log(JSON.stringify({scope:'component tests: real plugin, queue, DataCache; mocked renderer, projection, texture source and GPU',tests,timing},null,2));
