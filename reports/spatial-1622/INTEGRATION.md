# BlackSwanLabz spatial issue #1622 — integration checkpoint
Timestamp (UTC): 2026-12-27T05:22:56Z (Dec 26 America/Chicago)
Target: https://github.com/NASA-AMMOS/3DTilesRendererJS/issues/1622
Upstream baseline: 11d084ce0038a0a79fc86db747dd36e4086ed5ae.
Candidate patch: b12013ed579d4dda490ae18e8db033512ba44eeb; SHA-256 bb57a8172e9391adbb12b10d22e9fe2f2e2ccac91e98d74aa82d80cfc0db7845.
Scope: opt-in visibility-based image scheduling; not full issue resolution or production release.

**Summary:** Candidate passed 1,574/1,574 upstream tests across x86-64 and ARM64 after the documented ARM replay; unchanged upstream failed the targeted negative control. Geometry processing is separated from imagery loading and deferred cleanup no longer waits on unrelated imagery metadata. Not submitted upstream. Fallback/progress, browser rendering, real traversal, projection boundaries, and maintainer review remain open.
- 95% fewer synthetic imagery requests is a request-count reduction, not latency or bandwidth. Whether the skipped requests were redundant or merely deferred is not established.
- No prior parent-child fallback test was executed. Prior planar integration and shared-region cache tests are partial adjacent evidence only.
- Provisional 8/10 assessment basis: tested source correction, regressions, two architectures and real planar integration; remaining quality, traversal, fallback/progress and upstream acceptance prevent a complete assessment. This is subjective, not a measured benchmark.
- Cross-domain observation: the same inversion question surfaced the 3DTilesRendererJS virtual-child dependency, MovieDesk bridge --fresh validation-order bug, and reported Lean runs_downLoop._f replay bottleneck. Three reported examples are not evidence of universal transfer; the prior Lean receipt is not independently revalidated in this spatial run.

## Failed first
- Run 52061754143: both architectures originally failed candidate lint (missing blank line, 1385); baseline and candidate 787/787 tests and builds passed. Failure retained.
- Deferred cleanup waited on unrelated pending image metadata. New component control failed the first candidate (assertion, not an abort), then passed after removing the dependency in deferred mode. Eager behavior unchanged.
- Run 52062130652 first attempt: both real-renderer tests passed on both architectures and both unchanged-code negative controls failed as expected, but ARM64 full suite failed in both baseline and candidate (785/787 each). Both failures at test/core/implicitTiling.test.js lines 101 and 116. That test uses real external raw.githubusercontent.com fetches plus a 10-second deadline. External retrieval/timing is a plausible explanation, not proven. No tests removed, no verdict overridden. ARM job replay requested.
- Actual browser/WebGL, traversal with live local tileset, cartographic rendering, alpha-mask visual semantics, ADD/REPLACE virtual child lifecycle, parent imagery fallback and load-progress API remain open. No claim of full issue completion.

## Survived
- Run 52061957832: Linux x86-64 and ARM64 each passed 787 baseline and 787 candidate tests, lint/typechecks and build. Six exit-code-zero gates on each.
- Local new component test 17/17, two repeats. Original candidate hash manifest rechecked unchanged.
- Run 52062130652: x86-64 all 8 gates passed. Both architectures verified real Three.js geometry/material, real renderer/queue/resource-tracker, planar UV equality against eager, actual DataTexture association and resource release, duplicate visibility admission, pending metadata cleanup. Image response and visibility events are controlled; no browser pixels or full traversal. Negative control asserts deferred geometry hook must finish without imagery and original fails that assertion.
- 100 synthetic distinct tile ranges, 5 visible: request initiations 100 to 5 (95% reduction under fixture assumptions only). Updated two component traces for 25/100/250ms delayed imagery: eager 25.571–250.808ms vs deferred 0.022–0.133ms geometry hook. Not end-to-end frame rate or memory saving.

## Axiom Inversion / Mixture of Inversion Experts
| Lens | Inverted assumption | Evidence or remaining control |
|---|---|---|
| Performance | Geometry can load without every imagery request | Hook negative control plus 100-tile synthetic budget; need actual traversal time and network bytes. |
| Correctness | A green output could carry wrong UVs | Real planar UV array equals eager; cartographic, poles, boundaries and shader pixels still open. |
| Lifecycle | Completed work can target stale or hidden tiles | Mock tests cover cancellation, retries and identity; pending metadata cleanup reproduced/fixed; real splitting and change of projection still need coverage. |
| Compatibility | Opt-in is not a guarantee of correct default behavior | Full 787 tests across both architectures on run 2; preserved ARM baseline failure on run 3; custom overlays and alpha masks need explicit policy. |
| Test engineering | A red candidate could be a red baseline | Both pristine and changed snapshots failed identical network-dependent implicit tiling tests on ARM in run 3; rerun without suppressing failure. |
| Scope | Deferring overlays is not parent texture fallback or load progress | Both omitted; must be designed with independently testable coverage/coordinate and progress semantics, or agreed as follow-up by maintainer. |
| Governance | CI success is not maintainer acceptance | User-owned branch only; no upstream submission or merge. |

## Next
1. Inspect ARM replay, keep original failed attempt.
2. Local deterministic browser fixture with delayed imagery and actual initial visible geometry/pixels; test both alpha-mask and non-mask sources, network counts, resource ownership.
3. Add actual traversal, parent-coverage coordinate tests and progress semantics; avoid implementing unrelated architecture.
4. Before any upstream submission, verify issue state, current upstream branch and contribution rules; present bounded evidence and limitations for human review.

## Checkpoint update — 2026-12-27T05:23:58Z
ARM64 replay completed successfully (job 160977907714, run 52062130652 attempt 2). All eight gates: baseline test 787/787, lint and build; original negative specific assertion; candidate 787/787, lint and build; real-renderer integration 2/2. x86-64 first attempt job 160977362517 had already passed the same eight gates. Workflow overall success verified from GitHub. The preceding failed ARM attempt remains recorded, and no test was skipped or weakened. Network/timing attribution remains a hypothesis. The result demonstrates bounded cross-architecture compatibility, not browser-level quality, parent fallback or maintainer acceptance. Raw local component receipts saved as component-receipts.json.


## Parent fallback/progress gate — 2026-12-27T05:30:08Z (Dec 26 America/Chicago)
**RELEASE BLOCKED — both architectures returned 2 passed / 2 failed. No upstream PR. No candidate production source changed.**
Run: https://github.com/lordwilsonDev/fcve/actions/runs/52062978266
Jobs: x86-64 160980100296; ARM64 160980100569. Raw logs and JSON uploaded as workflow artifacts.

| Check | x86-64 | ARM64 | Observed |
|---|---|---|---|
| Covering parent imagery retained by visible child while exact imagery pending | FAIL | FAIL | Parent ready; child pending; child texture null; LAYER_0_EXISTS=0. Parent range [0,0,1,1], child [0,0,0.5,0.5]. |
| Combined geometry + imagery progress | FAIL (missing feature) | FAIL (missing feature) | Real tiles.loadProgress=1, geometry queue/download/parse counters=0, child overlay state pending. Existing accessor is geometry/tile scoped, not a defective combined counter; combined API is not implemented. |
| Exact child texture eventually applied | PASS | PASS | Distinct child texture applied; state done. |
| Actual virtual children removed while another overlay metadata promise pending | PASS | PASS | 4 created, 0 remaining, unrelatedMetadataReady=false. Explicit lifecycle calls and real Three.js geometry; not actual camera-driven traversal. |

Source evidence: upstream TilesRendererBase.js get loadProgress uses tile stats queued/downloading/parsing and inCacheSinceLoad; source RegionImageSource.js awaits _markImages before compositing and explicitly notes parent data fallback as a TODO. No dedicated prior parent fallback test found in inspected sources/search results. Not an exhaustive historical repo audit.

### AIL falsification sweep
Sequentially admitted 20 batches of 5 distinct synthetic tile ranges, hid the preceding group each time.
Initial view: 5 initiated requests. When all 100 become visible: 100 initiated requests, 100 locks, 100 releases, zero remaining cache items. Every newly visible tile received its exact texture. See visibility-sweep.json and visibility-sweep.mjs (reproduce with prior component snapshot source files).
Thus the 95% figure is view-limited request avoidance/deferral, not permanent computation or bandwidth elimination. Real camera path and actual network bytes still unmeasured.

### Next minimal correction (not performed)
- Implement fallback only from compatible same-overlay parent imagery with verified full coverage; remap child UVs into parent range rather than copying parent texture blindly. Test nonmatching projection, disjoint bounds, alpha masks, partial coverage, parent eviction, ownership and child replacement.
- Provide an explicitly named overlay/combined progress accessor rather than silently redefining the existing tile-only loadProgress contract. Specify visible-work denominator, pending/loaded/failed/no-coverage and cancellation transitions.
- Retest these red gates, add spatial sampling checks (current fallback assertion is a necessary non-null check, not sufficient proof of correct pixels), then browser/WebGL/traversal tests. Preserve earlier green runs and current red result.


## Candidate v3 headless checkpoint — 2026-12-27T05:37:12Z (Dec 26 America/Chicago)
**HEADLESS PASS. Browser gate pending, release not signed.** Prior v2 red tests and patch preserved.
Patch: reports/spatial-1622/candidate-v3.patch, SHA-256 710ba1e6da4cde011c8d23dab4ed046c9b0377ab2151c3eff393cb7e44838455.
Run https://github.com/lordwilsonDev/fcve/actions/runs/52063670907: x86-64 and ARM64 each 787/787 upstream tests, lint/typecheck, library build, 10/10 targeted integration tests. Local v3 component suite 17/17 twice.

Design: for a child vertex, normalized child UV is converted to the child's actual projected range, then to normalized coordinates within the ancestor's exact texture range. The z/height channel is preserved. Same overlay and projection object/scheme, matching frame and aspect ratio, full range containment, finite UVs are required. Incompatible or partial bounds, ambiguous cartographic ranges wider than half the normalized world and alpha masks are deliberately not borrowed. This is a conservative supported subset, not general seam/alpha-mask fallback. Tested actual planar and EPSG:4326 coordinates near longitude edge; wrapping and projection-frame mutation rejected. A second reference is taken from the existing region cache only when the cached target identity is verified synchronously; custom asynchronous lock implementations do not receive fallback. The parent borrow is released on exact completion, disposal, cull/unbind, overlay deletion or retry. DataCache tests confirmed parent eviction does not dispose borrowed texture, cull releases and reappearance reacquires once. Real geometry virtual split created 4 children and removed all while another overlay metadata remained pending.

Progress API: separate overlayLoadProgress object (null in eager mode). Denominator currently visible processed tile/overlay pairs, because hidden work does not block current view readiness. Loaded means exact imagery ready; noCoverage is settled; failed remains incomplete; fallback count is separate, no credit toward exact readiness. Empty set is 100% by convention. Existing geometry-only loadProgress unchanged. Test for combined progress was replaced with a test of the new named API rather than modifying the old geometry contract; old red report preserved. Observed while child pending: existing tile loadProgress=1, overlay percent=0 and fallback=1; after exact texture percent=100. 

Next: browser/WebGL local tileset real camera zoom and sampled pixels, scoped to non-mask planar fallback. Full visual coverage, custom sources, masking behavior, cartographic seam fallback and maintainer review remain open. No upstream PR.


## Browser/WebGL checkpoint — 2026-12-27T05:40:32Z (Dec 26 America/Chicago)
**PASS for controlled non-mask planar camera traversal. Upstream submission remains pending.**
- First browser run 52063896253 failed before the root was selected: virtual-time headless dump did not yield parent imagery requests. Preserved as a harness failure, not a candidate verdict.
- Real-time CDP browser replay: https://github.com/lordwilsonDev/fcve/actions/runs/52064012688 (job 160983356438), Linux x86-64 Chrome with SwiftShader. Actual local glTF tileset and renderer traversal, controlled imagery source. No candidate patch change between runs.
- Parent pixel RGBA [255,0,0,255]; visible child with its exact imagery pending [255,0,0,255]; exact child arrival [0,255,0,255]; camera return to parent [255,0,0,255]. Pending progress total=1, loaded=0, noCoverage=0, pending=1, failed=0, fallback=1, percent=0. Two imagery ranges requested; zero browser errors, final cacheCount=0.
- Browser artifact spatial-1622-browser (17957492738) includes final screenshot, DOM, environment, verdict and logs.
- Expanded local suite 18/18 including mixed coverage/failure/hidden/retry progress. Synthetic sweep 5 initial requests, 100 across all visible groups, 100 locks/100 releases, zero cache entries. No permanent 95% request reduction claimed.
- Issue #1622 rechecked open, created June 7 2026. No upstream PR submitted. The user-owned fork lookup failed (unavailable or insufficient permission). Remaining review scope: alpha-mask fallback excluded by design; general cartographic seam support and custom async source compatibility not demonstrated; no ARM browser/hardware GPU run; mutable configuration and retry while borrowed require additional adversarial controls; actual performance on real-world network workloads not measured. Maintainer agreement on supported subset and progress semantics remains necessary.


## Final v4 lifecycle correction — 2026-12-27T06:40:17Z
Run https://github.com/lordwilsonDev/fcve/actions/runs/52070076195 (x86 161002655582, ARM 161002655818, browser 161002655887): all jobs success.
Three new controls failed on v3 on each architecture (stale fallback after retry, optional parent lock failure, alpha mask transition). v4 synchronously refreshes layers on failed reset, isolates a throwing optional borrow from exact texture processing, and drops a borrowed color texture on a visible alpha-mask transition on update. Initial alpha-mask fallback refusal separately checked. Local mock controls 21/21; first mock mask update had missing SPLIT_HASH fixture binding (harness error; retained and fixed).
v4: 14/14 real-renderer tests per architecture; 787/787 upstream tests per architecture; lint/typecheck and build pass. Browser real-time pixel test red→red→green→red, no errors, final cache=0. Source patch SHA256 54003b138aa06c4b811798751c800faf251f6558b343ce660eed0c7e1bf5c323. Scope remains conservative: no alpha-mask parent fallback or general wraparound support; custom throwing optional lock must throw before acquiring ownership; no full network workload or hardware GPU evaluation. Existing geometry progress unchanged.
Created actual public fork https://github.com/lordwilsonDev/3DTilesRendererJS and branch fix/image-overlay-load-on-visible from pinned upstream. Source commit f81e8375567b041dbdd65b2e63c54d7e51b6ff25; blob IDs e8b5297555dd70337f0b6bcd2b5cd569317a9846 and dcafee66d7fbcc93593a53d522ebd0e447119f0d match local files. Upstream CONTRIBUTING.md requests focused PR and issue reference. Node 20 (upstream CI version) permanent-test validation pending; no PR yet.


## Upstream submission checkpoint — 2026-12-27T06:45:11Z (00:45 CST)
**Submitted; maintainer acceptance pending.** Node 20 verification completed successfully at https://github.com/lordwilsonDev/fcve/actions/runs/52070294662 (job 161003333450): fork source, 801/801 tests, lint/typecheck/library build pass. Permanent formatted regression test blob b3a28377a8b3ba78f6de2693b2d8dfc1fe7c7eda verified on fork; final fork head a40943b589bea1d4f99d0c2b21c20a9482d72a5e. Four commits, four changed files before submission. Opened upstream draft PR https://github.com/NASA-AMMOS/3DTilesRendererJS/pull/1856 via GitHub UI after connector permission error; browser confirmed Draft and two upstream workflow approvals pending, and issue API confirmed open PR record. No claim of maintainer approval, merge, universal compatibility or measured real-world bandwidth savings. All previously stated limitations remain. Final deliverable is a tested, opt-in contribution for maintainer review, not a released upstream fix.
