import { describe, it, expect, vi } from 'vitest';
import { Color, DataTexture, Group, Matrix4, Mesh, MeshBasicMaterial, PlaneGeometry } from 'three';
import { TilesRenderer } from '3d-tiles-renderer/three';
import { ImageOverlayPlugin } from './src/three/plugins/images/ImageOverlayPlugin.js';

function source({ metadataPending = false, split = false } = {}) {
  let ready;
  const metadata = new Promise(r => { ready = r; });
  if (!metadataPending) ready();
  const requests = [];
  const byRange = new Map();
  const o = {
    isReady: !metadataPending, isPlanarProjection: true, frame: new Matrix4(),
    aspectRatio: 1, color: new Color(1,1,1), opacity: 1, alphaMask: false, alphaInvert: false,
    init: () => metadata.then(() => { o.isReady = true; }),
    whenReady: () => metadata, setResolution() {}, hasContent: () => true, shouldSplit: () => split,
    lockTexture(range) {
      const key = range.join(',');
      let resolve;
      const promise = new Promise(r => { resolve = r; });
      const req = { range: [...range], promise, resolve, texture: null };
      requests.push(req); byRange.set(key, req);
      return promise;
    },
    lockTextureSafe: range => o.lockTexture(range),
    getTexture: range => byRange.get(range.join(',')).promise,
    releaseTexture() {}, setRegionVisible() {},
    finish(i) {
      const tex = new DataTexture(new Uint8Array(i === 0 ? [255,0,0,255] : [0,255,0,255]), 1, 1);
      requests[i].texture = tex; requests[i].resolve(tex); return tex;
    },
    ready, requests,
  };
  return o;
}
function fixture(overlays, enableTileSplitting = false) {
  const tiles = new TilesRenderer();
  const plugin = new ImageOverlayPlugin({ loadOnVisible: true, enableTileSplitting, overlays });
  plugin.init(tiles);
  const records = [];
  function model(size = 1, center = 0.5, parent = null) {
    const scene = new Group();
    const mesh = new Mesh(new PlaneGeometry(size,size).translate(center,center,0.5), new MeshBasicMaterial());
    scene.add(mesh);
    const tile = { parent, boundingVolume: { sphere: [center,center,0.5,size] }, children: [], refine: 'REPLACE', geometricError: 1,
      engineData: { transformInverse: new Matrix4() },
      internal: { renderer: tiles, virtualChildCount: 0, depth: parent ? 1 : 0 } };
    if (parent) parent.children.push(tile);
    const r = { scene, mesh, tile };
    records.push(r); return r;
  }
  function show(r, visible) {
    if (visible) tiles.visibleTiles.add(r.tile); else tiles.visibleTiles.delete(r.tile);
    tiles.dispatchEvent({ type: 'tile-visibility-change', tile: r.tile, visible });
  }
  const texture = r => plugin.meshParams.get(r.mesh).layerMaps.value[0];
  const state = (r,o) => plugin.overlayInfo.get(o).tileInfo.get(r.tile).deferredState;
  async function cleanup() {
    for (const o of overlays) { o.ready(); for (const req of o.requests) req.resolve(req.texture); }
    for (const r of records.reverse()) {
      if (tiles.visibleTiles.has(r.tile)) show(r,false);
      plugin.disposeTile(r.tile); tiles.resourceTracker.releaseAll(r.tile);
      r.mesh.geometry.dispose(); r.mesh.material.dispose();
    }
    plugin.dispose();
    for (const o of overlays) for (const req of o.requests) req.texture?.dispose();
    await new Promise(r => setTimeout(r, 0));
  }
  return { tiles, plugin, model, show, texture, state, load: r => plugin.processTileModel(r.scene,r.tile), cleanup };
}
async function parentChild() {
  const o = source(), f = fixture([o]);
  const parent = f.model(), child = f.model(0.5,0.25,parent.tile);
  await f.load(parent); f.show(parent,true);
  await vi.waitFor(() => expect(o.requests).toHaveLength(1));
  const parentTexture = o.finish(0);
  await vi.waitFor(() => expect(f.texture(parent)).toBe(parentTexture));
  await f.load(child); f.show(child,true);
  await vi.waitFor(() => expect(o.requests).toHaveLength(2));
  expect(o.requests[0].range).not.toEqual(o.requests[1].range);
  expect(f.state(child,o)).toBe('pending');
  f.show(parent,false);
  return { o,f,parent,child,parentTexture };
}
describe('issue 1622 fallback and progress release gates', () => {
  it('control: after child imagery arrives it replaces the pending state with its exact texture', async () => {
    const {o,f,child,parentTexture} = await parentChild();
    try {
      const exact = o.finish(1);
      await vi.waitFor(() => expect(f.texture(child)).toBe(exact));
      expect(exact).not.toBe(parentTexture);
      expect(f.state(child,o)).toBe('done');
    } finally { await f.cleanup(); }
  });
  it('GATE fallback: visible child must have imagery while exact child response is held', async () => {
    const {o,f,parent,child,parentTexture} = await parentChild();
    try {
      console.log('FALLBACK_OBSERVED', JSON.stringify({ parentReady: f.texture(parent) === parentTexture,
        childPending: f.state(child,o), childTexture: f.texture(child)?.uuid ?? null,
        childLayerExists: child.mesh.material.defines.LAYER_0_EXISTS, requests: o.requests.map(r=>r.range) }));
      expect(f.texture(child), 'visible child has no imagery while valid covering parent imagery is ready').not.toBeNull();
      expect(child.mesh.material.defines.LAYER_0_EXISTS).toBe(1);
    } finally { o.finish(1); await f.cleanup(); }
  });
  it('GATE progress: geometry-only 100% must not be interpreted as combined completion during pending imagery', async () => {
    const {o,f,child} = await parentChild();
    try {
      const {tiles} = f;
      // Geometry is settled in this lifecycle fixture. No private stats are mutated.
      console.log('PROGRESS_OBSERVED', JSON.stringify({ loadProgress: tiles.loadProgress,
        geometryStats: {queued:tiles.stats.queued,downloading:tiles.stats.downloading,parsing:tiles.stats.parsing},
        childOverlayState: f.state(child,o) }));
      expect(tiles.loadProgress, 'combined completion unavailable: existing geometry-only progress equals 1 with imagery pending').toBeLessThan(1);
    } finally { o.finish(1); await f.cleanup(); }
  });
  it('control: actual virtual children created and removed with another source metadata pending', async () => {
    const o = source({split:true}), pending = source({metadataPending:true}), f = fixture([o,pending],true);
    const p = f.model();
    try {
      await f.load(p); f.show(p,true);
      await vi.waitFor(() => expect(o.requests).toHaveLength(1));
      o.finish(0);
      await vi.waitFor(() => expect(p.tile.internal.virtualChildCount).toBeGreaterThan(0));
      const created = p.tile.internal.virtualChildCount;
      expect(f.state(p,pending)).toBe('pending');
      f.show(p,false);
      await f.plugin.resetVirtualChildren(true);
      console.log('SPLIT_OBSERVED', JSON.stringify({created, remaining:p.tile.internal.virtualChildCount, children:p.tile.children.length, unrelatedMetadataReady:pending.isReady}));
      expect(p.tile.internal.virtualChildCount).toBe(0);
      expect(p.tile.children).toHaveLength(0);
      expect(pending.isReady).toBe(false);
    } finally { await f.cleanup(); }
  });
});
