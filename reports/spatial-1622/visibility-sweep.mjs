import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { performance } from 'node:perf_hooks';
import { DataCache } from '../upstream/DataCache.js';
import { PriorityQueue } from '../upstream/PriorityQueue.js';
const source=readFileSync(new URL(process.argv[2] || '../integration-v2/candidate/ImageOverlayPlugin.js',import.meta.url),'utf8');
const start=source.indexOf('export class ImageOverlayPlugin {');
const end=source.indexOf('\n}',start)+2;
const body=source.slice(start,end).replace('export class','class');
const queue=new PriorityQueue();
queue._schedulingCallback=fn=>setImmediate(fn);
const Plugin=new Function('BufferAttribute','_matrix','getMeshesCartographicRange','getMeshesPlanarRange','MemoryUtils','TiledTextureComposer','PROCESS_QUEUE','ORIGINAL_REFINE','wrapOverlaysMaterial','requestAnimationFrame',body+'\nreturn ImageOverlayPlugin;')(
  class {constructor(array,size){this.array=array;this.itemSize=size;}},
  {identity(){return this;},copy(){return this;},makeScale(){return this;},multiply(){return this;}},
  (meshes,s,m,p,range)=>({range:range||[0,0,1,1],uvs:meshes.map(()=>[0,0,0,1,1,0])}),
  meshes=>({range:[0,0,1,1],uvs:meshes.map(()=>[0,0,0,1,1,0]),heightRange:[0,1]}),
  {getTextureByteLength:()=>4},class{},queue,Symbol(),()=>({layerMaps:{value:[]},layerInfo:{value:[]}}),fn=>setImmediate(fn)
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

const f=fixture(),o=f.overlays[0],xs=Array.from({length:100},(_,i)=>{
 const x=f.tile();x.t.boundingVolume.region=[i,0,i+1,1,0,10];return x;
});
for(const x of xs) await f.load(x);
assert.equal(o.stats().requests,0);
const stages=[];
for(let start=0;start<100;start+=5){
 if(start>0)for(const x of xs.slice(start-5,start))f.change(x.t,false);
 for(const x of xs.slice(start,start+5))f.change(x.t,true);
 await drain();
 assert.equal(o.stats().requests,start+5);
 for(let i=start;i<start+5;i++)o.resolve(i,{id:i});
 await drain();
 for(let i=start;i<start+5;i++)assert.equal(f.texture(xs[i]).id,i);
 stages.push({visible_batch:start/5+1, requests:o.stats().requests, visible_textured:5});
}
for(const x of xs)f.dispose(x);
await drain();
assert.equal(o.stats().cacheCount,0);
assert.equal(queue.currJobs,0);
assert.equal(queue.items.length,0);
console.log(JSON.stringify({scope:'synthetic visibility batches only; not actual camera traversal',first_view_requests:5,all_100_visited_requests:o.stats().requests,stages,final:o.stats()},null,2));
