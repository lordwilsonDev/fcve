import { describe, it, expect, vi } from 'vitest';
import { Color, DataTexture, Group, Matrix4, Mesh, MeshBasicMaterial, PlaneGeometry } from 'three';
import { TilesRenderer } from '3d-tiles-renderer/three';
import { ImageOverlayPlugin } from './src/three/plugins/images/ImageOverlayPlugin.js';

// Real renderer, Three geometry/material, projection, queue and tracker.
// Source response and lifecycle event timing are controlled; no GPU/network.
function fixture(deferred, metadataPending = false) {
  const tiles = new TilesRenderer();
  const scene = new Group();
  const mesh = new Mesh(new PlaneGeometry(0.5, 0.5).translate(0.5, 0.5, 0.5), new MeshBasicMaterial());
  scene.add(mesh);
  let ready, resolveTexture, texturePromise;
  const metadata = new Promise(r => ready = r);
  if (!metadataPending) ready();
  const texture = new DataTexture(new Uint8Array([255, 0, 0, 255]), 1, 1);
  const overlay = {
    isReady: !metadataPending, isPlanarProjection: true, frame: new Matrix4(),
    aspectRatio: 1, color: new Color(1,1,1), opacity: 1, alphaMask: false, alphaInvert: false,
    init: () => metadata.then(() => { overlay.isReady = true; }),
    whenReady: () => metadata,
    setResolution: vi.fn(), hasContent: () => true, shouldSplit: () => false,
    lockTexture: vi.fn(() => texturePromise = new Promise(r => resolveTexture = r)),
    lockTextureSafe: range => overlay.lockTexture(range),
    getTexture: () => texturePromise, releaseTexture: vi.fn(), setRegionVisible: vi.fn(),
  };
  const plugin = new ImageOverlayPlugin({ loadOnVisible: deferred, enableTileSplitting: false, overlays: [overlay] });
  plugin.init(tiles);
  const tile = { boundingVolume: {}, children: [], refine: 'REPLACE', internal: { renderer: tiles, virtualChildCount: 0 } };
  const info = () => plugin.overlayInfo.get(overlay).tileInfo.get(tile);
  const show = visible => {
    if (visible) tiles.visibleTiles.add(tile); else tiles.visibleTiles.delete(tile);
    tiles.dispatchEvent({ type: 'tile-visibility-change', tile, visible });
  };
  const load = () => plugin.processTileModel(scene, tile);
  const finish = () => resolveTexture(texture);
  const cleanup = () => {
    if (resolveTexture) resolveTexture(texture);
    if (tiles.visibleTiles.has(tile)) show(false);
    plugin.deleteOverlay(overlay);
    plugin.disposeTile(tile);
    plugin.dispose();
    mesh.geometry.dispose();
    mesh.material.dispose();
    texture.dispose();
  };
  return { tiles, scene, mesh, texture, overlay, plugin, tile, info, show, load, finish, ready, cleanup };
}
describe('issue 1622 real Three integration, controlled image response', () => {
  it('deferred hook settles before texture; final real planar UVs match eager', async () => {
    const a = fixture(true), b = fixture(false);
    try {
      let geometryReady = false;
      const geometry = a.load().then(() => geometryReady = true);
      await vi.waitFor(() => expect(geometryReady, 'deferred geometry hook must finish without imagery').toBe(true), { timeout: 500 });
      await geometry;
      expect(a.overlay.lockTexture).toHaveBeenCalledTimes(0);
      expect(a.mesh.material.defines.LAYER_0_EXISTS).toBe(0);
      a.show(true); a.show(true);
      await vi.waitFor(() => expect(a.overlay.lockTexture).toHaveBeenCalledTimes(1));
      let legacyDone = false;
      const legacy = b.load().then(() => legacyDone = true);
      await vi.waitFor(() => expect(b.overlay.lockTexture).toHaveBeenCalledTimes(1));
      expect(legacyDone).toBe(false);
      a.finish(); b.finish();
      await legacy;
      await vi.waitFor(() => expect(a.mesh.material.defines.LAYER_0_EXISTS).toBe(1));
      expect(a.plugin.meshParams.get(a.mesh).layerMaps.value[0]).toBe(a.texture);
      expect(Array.from(a.mesh.geometry.getAttribute('layer_uv_0').array)).toEqual(Array.from(b.mesh.geometry.getAttribute('layer_uv_0').array));
      expect(a.tiles.resourceTracker.getBytes(a.tile, 'ImageOverlayPlugin')).toBeGreaterThan(0);
      a.show(false);
      a.plugin.deleteOverlay(a.overlay);
      expect(a.tiles.resourceTracker.getBytes(a.tile, 'ImageOverlayPlugin')).toBe(0);
    } finally { a.cleanup(); b.cleanup(); }
  });
  it('cleanup returns even while metadata is unresolved', async () => {
    const a = fixture(true, true);
    try {
      await a.load();
      let done = false;
      const reset = a.plugin.resetVirtualChildren(true).then(() => done = true);
      await vi.waitFor(() => expect(done).toBe(true), { timeout: 500 });
      a.ready();
      await reset;
      expect(a.overlay.lockTexture).toHaveBeenCalledTimes(0);
    } finally { a.ready(); a.cleanup(); }
  });
});
