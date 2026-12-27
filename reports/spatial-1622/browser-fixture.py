from pathlib import Path
import base64,json,struct
root=Path('spatial-browser')
root.mkdir(exist_ok=True)
def make_gltf(name,size):
    vertices=[0,0,0.5,size,0,0.5,size,size,0.5,0,size,0.5]
    indices=[0,1,2,0,2,3]
    data=struct.pack('<12f6H',*vertices,*indices)
    obj={'asset':{'version':'2.0'},'scene':0,'scenes':[{'nodes':[0]}],'nodes':[{'mesh':0}],
         'meshes':[{'primitives':[{'attributes':{'POSITION':0},'indices':1,'material':0}]}],
         'materials':[{'doubleSided':True,'extensions':{'KHR_materials_unlit':{}}}],'extensionsUsed':['KHR_materials_unlit'],
         'buffers':[{'byteLength':len(data),'uri':'data:application/octet-stream;base64,'+base64.b64encode(data).decode()}],
         'bufferViews':[{'buffer':0,'byteOffset':0,'byteLength':48,'target':34962},{'buffer':0,'byteOffset':48,'byteLength':12,'target':34963}],
         'accessors':[{'bufferView':0,'componentType':5126,'count':4,'type':'VEC3','min':[0,0,.5],'max':[size,size,.5]},{'bufferView':1,'componentType':5123,'count':6,'type':'SCALAR'}]}
    (root/name).write_text(json.dumps(obj))
make_gltf('parent.gltf',1);make_gltf('child.gltf',.5)
tileset={'asset':{'version':'1.1','gltfUpAxis':'Z'},'geometricError':1,
 'root':{'boundingVolume':{'box':[.5,.5,.5,.5,0,0,0,.5,0,0,0,.01]},'geometricError':1,'refine':'REPLACE','content':{'uri':'parent.gltf'},'children':[
 {'boundingVolume':{'box':[.25,.25,.5,.25,0,0,0,.25,0,0,0,.01]},'geometricError':0,'content':{'uri':'child.gltf'}}]}}
(root/'tileset.json').write_text(json.dumps(tileset))
Path('spatial-browser.config.mjs').write_text("import { packageAliases } from './vite.config.js'; export default { root: '.', resolve: { alias: packageAliases } };")
(root/'index.html').write_text('''<!doctype html><meta charset="utf-8"><title>Spatial candidate browser gate</title><pre id="result">PENDING</pre><script type="module">
import { Color, DataTexture, Matrix4, NearestFilter, PerspectiveCamera, Scene, WebGLRenderer, WebGLRenderTarget } from 'three';
import { TilesRenderer } from '3d-tiles-renderer/three';
import { ImageOverlayPlugin } from '../src/three/plugins/images/ImageOverlayPlugin.js';
import { DataCache } from '../src/three/plugins/images/utils/DataCache.js';
const out=document.getElementById('result'), facts={}, errors=[];
window.addEventListener('error',e=>errors.push(String(e.message)));
window.addEventListener('unhandledrejection',e=>errors.push(String(e.reason)));
const assert=(c,m)=>{if(!c)throw new Error(m);};
const requests=[];
class Cache extends DataCache {
 fetchItem(range){let resolve;const promise=new Promise(r=>resolve=r);requests.push({range,resolve});return promise;}
 disposeItem(t){t?.dispose();}
}
const cache=new Cache();
const overlay={isReady:true,isPlanarProjection:true,frame:new Matrix4(),aspectRatio:1,color:new Color(1,1,1),opacity:1,alphaMask:false,alphaInvert:false,
 init:async()=>{},whenReady:async()=>{},setResolution(){},hasContent:()=>true,shouldSplit:()=>false,
 lockTexture:r=>cache.lock(...r),lockTextureSafe:r=>cache.lock(...r),getTexture:r=>cache.get(...r),releaseTexture:r=>cache.release(...r),setRegionVisible(){},getAttributions(){}};
function tex(bytes,w,h){const t=new DataTexture(new Uint8Array(bytes),w,h);t.magFilter=t.minFilter=NearestFilter;t.needsUpdate=true;return t;}
let renderer,tiles;
try{
 renderer=new WebGLRenderer({antialias:false,preserveDrawingBuffer:true});renderer.setSize(256,256);document.body.append(renderer.domElement);
 const scene=new Scene();scene.background=new Color(0,0,0);
 const camera=new PerspectiveCamera(60,1,0.01,100);
 tiles=new TilesRenderer('./tileset.json');tiles.errorTarget=15;
 const plugin=new ImageOverlayPlugin({overlays:[overlay],loadOnVisible:true,enableTileSplitting:false});
 tiles.registerPlugin(plugin);scene.add(tiles.group);tiles.setCamera(camera);tiles.setResolution(camera,256,256);
 tiles.addEventListener('load-error', e=>errors.push(String(e.error)));
 const target=new WebGLRenderTarget(256,256);
 const position=z=>{camera.position.set(.25,.25,z);camera.lookAt(.25,.25,.5);camera.updateMatrixWorld(true);};
 const frame=()=>{tiles.group.updateMatrixWorld(true);tiles.update();renderer.setRenderTarget(target);renderer.render(scene,camera);renderer.setRenderTarget(null);renderer.render(scene,camera);};
 const until=async(fn,label)=>{for(let i=0;i<180;i++){frame();if(fn())return;await new Promise(r=>setTimeout(r,20));}throw Error(label+'; requests '+JSON.stringify(requests.map(r=>r.range))+' visible '+tiles.visibleTiles.size+' errors '+errors.join(';'));};
 const pixel=()=>{frame();const p=new Uint8Array(4);renderer.readRenderTargetPixels(target,128,128,1,1,p);return Array.from(p);};
 const red=p=>p[0]>100&&p[1]<30&&p[2]<30, green=p=>p[1]>100&&p[0]<30&&p[2]<30;
 position(30);
 await until(()=>requests.length===1&&tiles.visibleTiles.has(tiles.root),'parent not selected');
 const parent=tex([255,0,0,255, 0,0,255,255, 255,255,0,255, 255,255,255,255],2,2);
 requests[0].resolve(parent);
 await until(()=>plugin.overlayLoadProgress?.loaded===1,'parent imagery not ready');
 facts.parentPixel=pixel();assert(red(facts.parentPixel),'parent sample not red '+facts.parentPixel);
 position(1.8);
 await until(()=>requests.length===2&&tiles.visibleTiles.has(tiles.root.children[0])&&!tiles.visibleTiles.has(tiles.root)&&plugin.overlayLoadProgress?.fallback===1,'child not visible with fallback');
 facts.fallbackPixel=pixel();facts.pendingProgress=plugin.overlayLoadProgress;
 assert(red(facts.fallbackPixel),'borrowed subregion pixel not red '+facts.fallbackPixel);
 assert(facts.pendingProgress.pending===1&&facts.pendingProgress.percent===0,'incorrect pending progress');
 requests[1].resolve(tex([0,255,0,255],1,1));
 await until(()=>plugin.overlayLoadProgress?.loaded===1&&plugin.overlayLoadProgress?.fallback===0,'child imagery not ready');
 facts.exactPixel=pixel();assert(green(facts.exactPixel),'exact sample not green '+facts.exactPixel);
 position(30);await until(()=>tiles.visibleTiles.has(tiles.root)&&!tiles.visibleTiles.has(tiles.root.children[0]),'zoom out not selected');
 facts.returnPixel=pixel();assert(red(facts.returnPixel),'return sample not red '+facts.returnPixel);
 facts.requests=requests.map(r=>r.range);facts.errors=errors;
 assert(errors.length===0,'browser errors '+errors.join(';'));
 tiles.dispose();await new Promise(r=>setTimeout(r,20));facts.cacheCount=cache.count;assert(cache.count===0,'cache not empty');target.dispose();renderer.dispose();
 out.textContent='PASS '+JSON.stringify(facts);document.documentElement.dataset.verdict='PASS';
}catch(e){facts.errors=errors;out.textContent='FAIL '+JSON.stringify({message:String(e),facts});document.documentElement.dataset.verdict='FAIL'; console.error(e);}
</script>''')
