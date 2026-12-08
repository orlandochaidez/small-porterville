# Small Porterville — Google 3D Tiles orthographic render pipeline

One real downtown Porterville, CA block, rendered as a 2048 px orthographic
isometric image from Google Photorealistic 3D Tiles, the SmallSF /
Isometric Seattle way. The image model then redraws that render as an
illustration (that step is separate, and is not run here).

Centre: lat 36.0653, lon -119.0168 (Main St downtown).
Downtown box: lat 36.059 to 36.073, lon -119.025 to -119.008.

## Status (2026-11-30)

Verified in this VM, no money spent beyond the Google 3D Tiles free
tier (1 root request per render), no image-model call made in this task:

- CesiumJS 1.147.0 loads, WebGL2 works in the sandboxed Chromium
  (renderer: WebKit WebGL, SwiftShader).
- `node render.js --check-only` passes: orthographic frustum, width 400 m,
  heading 225 deg (southwest), pitch -45 deg. See `check-result.json`.
- No-key run fails cleanly: `MISSING_KEY`, exit 2, no `render-test.png`.
- Fake-key run fails cleanly: Google returns 400 `API_KEY_INVALID`,
  proxied through Node (2 root requests), no fake PNG written.
  Before the proxy was added the same run failed with
  `ERR_INTERNET_DISCONNECTED`, which was a browser-network problem,
  not a key problem.

**First real render — VERIFIED 2026-11-30** (after the camera bug fix
below, `python3 run_render.py`):

- `render-test.png` (2048x2048) is a full-frame downtown Porterville
  block: Main St runs diagonally through the centre, streets,
  buildings, parking lots all recognisable. Non-white bbox spans
  the whole frame (x 0-2040, y 0-2040). No large white border.
- Status: stage `done`, `tilesLoaded: true`, 17 tiles requested,
  ~825 tile requests proxied through Node, frustum width 400 at
  every stage and 400 in the final status, heading 225, pitch -45.
- Depth grid: 4031 of 4096 samples valid, heights 105.1 to 124.3 m
  (ground ~105-112 m ellipsoidal, tallest roofs ~124 m). Lon range
  -119.0205 to -119.0131, lat 36.0623 to 36.0683 — a ~660 m span,
  which is correct for a 400 m frustum at 45 deg pitch (the ground
  footprint is a diamond; screen-y foreshortens by 1/sin 45 deg).
  Fitted scale is exactly 0.195 m/px. Screen centre (1024,1024)
  maps to lon -119.01678, lat 36.06531 — within 2 m of the target
  centre — and `centreWindow` is (1024.3, 1024.8).
- `style-test-low.png` is an imagined downtown made by GPT Image 2
  as a style test, not a render of a real block. Do not use it as a tile.
- GPT redraw of the centre tile is done and the style is LOCKED
  (Orlando, 2026-11-30): `render-redraw-high.png`, gpt-image-2 edit,
  2048x2048 high, ~$0.44. Exact prompt in `style-prompt.txt`.

## Downtown batch — COMPLETE 2026-11-30 (25 of 25 tiles)

- Grid: 5x5, centre 36.0653, -119.0168 (row 2, col 2). Centre spacing
  300 m (lat step 0.0027027 deg, lon step 0.0033408 deg). Rows run
  south (r0, lat 36.0598946) to north (r4, lat 36.0707054); cols run
  west (c0, lon -119.0234815) to east (c4, lon -119.0101185).
  Frustum 400 m, footprint diamond ~660 m, so neighbours overlap
  ~360 m for seam cutting later. Box lat 36.059-36.073,
  lon -119.025 to -119.008.
- All 25 tiles rendered from Google 3D Tiles and redrawn with the
  locked prompt (gpt-image-2 edits, 2048x2048, high). Files in
  `tiles/`: `r<row>_c<col>_render.png`, `_redraw.png`,
  `_depth-grid.json`, `_height.png`, `_render-log.json` per tile,
  plus `manifest.json` (row, col, centre, status, token usage,
  cost per tile). 126 files total.
- Pilot first: r2_c3, r3_c2, r3_c3 rendered and redrawn and checked
  visually before the rest ran. All three passed: full frame,
  locked style, no text, no diorama base. Spot-checked after the
  batch: r0_c0, r3_c4, r4_c2, r4_c4 — same style, no text, no base.
- Depth grids: every tile 4026-4032 of 4096 samples valid, heights
  roughly 100-138 m (ground ~102-107 m, tallest roofs ~138 m
  at r1_c4).
- Total GPT cost: **$11.03** (42,600 input tokens, 356,800 output
  tokens; $0.4412 per new tile, centre tile $0.44 recorded).
  Inside the ~$12 cap. Google 3D Tiles renders were inside the
  free tier (1 root request per render).
- Failures, all recovered, none left failed: r0_c0 and r3_c4 each
  failed render twice with `TILES_NEVER_SETTLED` (tiles did not
  settle within 150 s) and then succeeded on a later fresh retry
  — transient slowness, not thin coverage. r4_c0's redraw was
  interrupted by a runtime restart with no file saved; it was
  re-run cleanly. If OpenAI billed that interrupted call, the
  true total could be $11.47, still inside the cap.
- Render flakiness seen during the batch: the first render attempt
  fails often (~1 in 3 tiles, `TILES_NEVER_SETTLED`) and the retry
  usually succeeds. The batch runner (`batch.py`) retries each
  render once and each redraw once, then marks the tile failed
  and moves on. Resume with `python3 batch.py --all` (skips
  tiles already marked `redrawn`) or `--tiles rX_cY,...`.
- `render.js` now takes `--lat` / `--lon` (defaults 36.0653 /
  -119.0168). Renders run only via `run_render.py`, which passes
  args through and supplies the Google key as a surrogate.
- Next step (not done here): a viewer for the stitched map, then
  the live layer (buses, planes, weather, traffic).

## Stitch — DONE 2026-11-30 (`stitch.py`)

- One map from the 25 redraws, north up: `stitched-downtown.png`
  (3040x3040, 16 MB), preview `stitched-downtown-preview.jpg`
  (1200 px), seam map `stitched-seams.png`, numbers in
  `stitched-report.json`. No GPT calls, no spend, local image work
  only. Run it with `python3 stitch.py`.
- Ground plane is east/north metres from the grid centre
  (36.0653, -119.0168); 1 deg lat = 111,000 m, 1 deg lon = 89,800 m.
  Canvas E/N -950 to +950 m at 1.6 px/m (a downsample from the
  native ~4.45 px/m, so no upscaling).
- Affine (ground -> tile pixel), FITTED from the centre tile's depth
  grid (ground samples only, height 105-113 m, 3,461 samples,
  RMSE 1.87 m), not from the render-log diag:

      u = 1024 - 3.6323*E + 3.6187*N
      v = 1024 + 2.5671*E + 2.5622*N

  The diag vectors are WRONG on the east axis: diag says east 200 m
  -> (-652, +461) px, north 200 m -> (+723, +511) px. North matches
  the fit to 0.1%, east is ~11% short. Proved on the source renders:
  warping adjacent renders r2_c2/r2_c3 into one frame, the fit
  affine gives mean abs difference 4.1/255 in the overlap
  (near-identical), the diag affine gives 63.2/255 (misaligned).
  Do NOT use the diag east/west vectors for stitching. The fit
  reproduces the known check (screen centre -> lon -119.01678,
  lat 36.06531, within 2 m).
- Seams: seam-cut, NOT cross-fade. Each output pixel comes from the
  single tile whose centre is closest in ground distance among the
  tiles that actually cover that pixel (Voronoi / nearest-centre).
  First version used nearest overall and left white holes where the
  nearest tile's rotated footprint did not reach but a diagonal
  neighbour did; choosing among covering tiles only closed them
  (coverage 79.8% -> 81.5%). No blending or feathering.
- QC (preview + 4 full-res seam crops read by eye): streets continue
  across seams without jumps or duplication, no white gaps inside
  the map, no duplicated buildings/cars, no tile visibly brighter
  or darker than its neighbours (cell mean brightness 117-164,
  variation is content, not tile tint). Verified numerically that
  the stitch used the redraws, not the renders (mean abs diff 0.58
  vs the redraw warp, 42.2 vs the render warp in the centre cell).
- Remaining seam issues: the straight Voronoi seams sometimes cut
  through a building or roof instead of following a street (e.g.
  the E=-150 seam through the warehouse roof / dirt strip south of
  centre shows a faint tone step at full zoom); GPT redraws of the
  same trees/cars differ slightly between adjacent tiles, so a tree
  row or parked cars can change abruptly at a seam even though
  roads and buildings align. Both are subtle at map-view scale.
  A SmallSF-style seam path (follow streets/rooflines where the
  two drawings agree) would fix the first; nothing cheap fixes
  the second short of re-redrawing with shared context.
- The map's outer shape is a zigzag diamond, not a rectangle:
  each tile footprint is a 400x566 m rectangle rotated ~45 deg, so
  the union has pointed edges and white corners (81.5% of the
  canvas covered). The downtown box corners stick out beyond the
  union. A viewer should crop to the union or accept the shape.

## Files

- `render.js` — Node + Playwright driver. Launches Chromium, serves the
  page by route interception, waits for tiles to settle, screenshots
  2048x2048, saves depth data. Reads the key only from the env var.
- `render.html` — CesiumJS page. Creates the Viewer, sets the
  orthographic camera, loads Google Photorealistic 3D Tiles, samples
  the depth grid.
- `package.json` — `cesium@1.147.0`, `playwright@1.65.1`, local to this
  folder. `npm run check` / `npm run render`.
- `check-result.json`, `check-log.json` — last check-only run.
- `style-test-low.png` — earlier GPT Image 2 style test (imagined, not real).
- `render-test.png`, `depth-grid.json`, `height.png`, `render-log.json` —
  created by a successful full render. Verified real render, 2026-11-30.

## How it works

1. CesiumJS 1.147 loads Google Photorealistic 3D Tiles with the
   verified 1.124+ factory (from `Source/Cesium.d.ts` in the installed
   package, not from memory):
   `await Cesium.createGooglePhotorealistic3DTileset({ key, onlyUsingWithGoogleGeocoder: true }, { maximumScreenSpaceError: 8 })`
   Fallback if that factory fails: `Cesium.Cesium3DTileset.fromUrl("https://tile.googleapis.com/v1/3dtiles/root.json?key=...")`.
   Google's own docs give the same root URL. One root request covers
   at least 3 hours of tile fetches.
2. Camera: centre at ground level, camera placed northeast and above
   it at 1200 m range, looking southwest and down 45 deg.
   Heading 225 deg, pitch -45 deg, roll 0. `camera.switchToOrthographicFrustum()`,
   then the frustum width is overridden to exactly 400 m, aspect 1,
   near 1, far 10000. At 2048 px that is about 0.195 m per pixel.
   **Ground height matters:** the centre is defined at ellipsoidal
   height 110 m (`GROUND_H` in `render.html`), the real ground height
   in downtown Porterville, not at height 0. See the camera bug below.
   SmallSF uses 45 deg looking southwest; Dylan Martin's Seattle
   render used a camera facing east, tilted 30 deg down, at
   0.165 m per pixel. We follow the SmallSF spec for Porterville.
3. Tiles settle: poll `tileset.tilesLoaded` until it is true for
   3 consecutive 500 ms polls, then wait 1 s and screenshot.
   Timeout 150 s, then the run fails with `TILES_NEVER_SETTLED`.
4. Depth / height: after settling, `scene.pickPosition` is sampled
   every 32 px (64x64 samples at 2048 px), each converted to
   lon / lat / height and saved to `depth-grid.json`, plus a
   grayscale `height.png` for eyeballing. This is the SmallSF /
   Seattle depth grid: it gives every pixel a real height, so
   later vehicles can hide behind buildings and pixels can be
   mapped back to coordinates. Dylan sampled every 8 px; 32 px
   is the cheaper test-tile setting. Raise the density later
   by lowering `depthStride` in `render.html`.
5. The screenshot is the source render. GPT Image 2 then traces
   it (separate step, helper at
   `~/workspace/custom-connectors/custom.openai-images/bin/gpt_image.py`).

## Run it

```bash
cd ~/workspace/small-porterville
npm install          # already done once; only needed on a fresh checkout
npm run check        # no Google call, proves Cesium + WebGL2 + camera
```

Full render (needs a real key, see below):

```bash
GOOGLE_3D_TILES_KEY=AIza... node render.js
# or: npm run render   (with the env var set in the same shell)
```

Outputs: `render-test.png` (2048x2048), `depth-grid.json`,
`height.png`, `render-log.json`. The key is redacted from the log
(`key=<redacted>`).

## What Orlando must do in Google Cloud (human step)

The existing grub-places `GOOGLE_PLACES_KEY` will NOT work. It is
restricted to Places API (New) only. A new key is needed.

1. In Google Cloud Console, open the same project that holds the
   $300 trial credit (expires 2027-01-19).
2. APIs and Services, Library: search for and enable **Map Tiles API**.
3. APIs and Services, Credentials: Create Credentials, API key.
   Name it something like `small-porterville-3d-tiles`.
4. Restrict the key: API restrictions, Restrict key, tick
   **Map Tiles API** only. Leave HTTP referrers / IP restrictions
   off for the render run (the render runs from this VM, not a
   website). You can tighten it later.
5. Copy the key once. Do not paste it in chat, do not commit it.
   Run the render from a shell with the env var set, as above.
   If the key ever leaks, delete it in Console and make a new one.

## Costs

Google Photorealistic 3D Tiles, Map Tiles API, Enterprise SKU:
first 1,000 root requests per month free, then $6.00 per 1,000
root requests up to 100,000. One root request covers at least
3 hours of tile fetches, and this script makes 1 root request
per successful render (2 if the first factory fails and the
fallback runs). A single test tile should cost $0 in Google
charges, inside the free tier and inside the $300 trial credit.
The $300 credit is only an overage buffer; it does not need
"using up".

GPT Image 2 is separate and is not called by this script:
about $0.21 per 1024x1024 high image, about $0.41 per 4K high
image, about $0.006 per 1024 low image.

## Camera bug found and fixed 2026-11-30 (do not re-learn it)

First real render came out mostly white: city only in the top-left
~420x270 px, frustum width reported 400, heading/pitch correct.
Camera and frustum were never the problem. Two real bugs:

1. **Canvas stuck at 300x150.** `render.html` never loaded Cesium's
   `widgets.css` and had no canvas size rule, so the Cesium canvas
   stayed at the HTML default 300x150 while its container was
   2048x2048. `CesiumWidget.resize()` is a no-op when the canvas
   client size has not changed, so only a 300x150 patch at the
   top-left ever rendered; the rest was white page background.
   Depth samples outside that patch returned far-plane / ray-plane
   garbage (heights down to -3411 m, lon/lat spanning ~3 km).
   Fix: CSS for `.cesium-viewer` / `#cesiumContainer > div` plus
   explicit 2048 px style sizes on the container, the
   `.cesium-widget` parent, and the canvas itself, then
   `viewer.resize()` / `forceResize()`. Percentages alone did not
   work — `height:100%` on the canvas resolved to 1024 px (half
   the container) because the `.cesium-viewer` div had no definite
   height without widgets.css. Explicit pixels fixed it: canvas
   is now 2048x2048 at every stage (see `diag` in `render-log.json`).
2. **Centre defined at ellipsoid height 0.** Real ground in
   Porterville is ~110 m ellipsoidal height, so the camera ray hit
   the ground ~110 m NE of the intended centre (camera is NE,
   looking SW-down at 45 deg, so higher ground intercepts the ray
   earlier, closer to the camera). Fix: `GROUND_H = 110` in
   `render.html`; the centre Cartesian is now
   `fromDegrees(LON, LAT, 110)` and the camera sits 958.6 m above
   the ellipsoid (848 m above ground). Screen centre now maps
   within 2 m of 36.0653, -119.0168.
3. **Depth filter:** samples are kept only if height is 0-500 m
   and within 2 km of centre; null / sky / far-plane samples are
   dropped and counted (`depthValid` / `depthDropped` in the
   status). This alone did not fix the bug — it only hid the
   garbage; the canvas fix is what made the depth sane.
4. **Diagnostic fix:** `centreWindow` was always null because
   `render.html` called `Cesium.SceneTransforms.wgs84ToWindowCoordinates`,
   which does not exist in Cesium 1.147. The correct name is
   `worldToWindowCoordinates`. It now reports (1024.3, 1024.8).
   Check-only mode also now includes the `diag` block.

The centre, heading (225 SW), pitch (-45), and 400 m width spec
did not change.

## VM quirks found while building this (do not re-learn them)

- Playwright browser download is blocked in this VM. `npx playwright
  install chromium` returns 403: downloading Chromium into the
  runtime cell is blocked. Do not try again. Use the sandboxed
  image Chromium at `/opt/hatch/bin/hatch-chromium-sandbox`,
  via Playwright `executablePath` (already wired in `render.js`,
  override with `CHROMIUM_PATH`). The cached `chromium-1248`
  that was here earlier is gone.
- The sandboxed Chromium has NO internet access:
  `ERR_INTERNET_DISCONNECTED` for example.com, tile.googleapis.com
  and open-meteo.com alike. It also cannot reach the host
  loopback: an HTTP server on 127.0.0.1 is connection-refused
  from inside the sandbox.
- Fix, already in `render.js`: local files are served by Playwright
  route interception (`http://localhost/render.html` and
  `/cesium/*` are fulfilled from disk, never over the network),
  and every `https://tile.googleapis.com/` request is fetched
  in Node (which does reach Google) and fulfilled in-page.
  The key never leaves the VM via the browser network.
  If Cesium ever fetches tiles from another Google host, add
  that host to the proxy branch in `render.js`.
- Cesium 1.147 with `globe: false`: `viewer.scene.sun` (and
  sometimes `moon` / `skyBox`) is undefined. Guard them, as
  `render.html` now does, instead of setting `.show` directly.
- The production Cesium build is minified, so
  `camera.frustum.constructor.name` is `Yd`, not
  `OrthographicFrustum`. Test with
  `frustum instanceof Cesium.OrthographicFrustum` instead.
- CesiumJS 1.124+ has no synchronous `Cesium3DTileset`
  constructor. Use the async factories above.

## Fallback if Google 3D coverage for Porterville is thin

Orlando confirmed in Google Earth that downtown Porterville is
in 3D, so this is a backup, not the plan. If a tile comes back
flat, patchy, or with melted buildings:

1. Cesium OSM Buildings: `await Cesium.createOsmBuildingsAsync()`.
   Extruded OpenStreetMap building footprints, no Google key
   needed, but it needs a Cesium ion access token and the
   buildings are plain boxes with inferred colours, not
   photoreal facades. Good enough to prove the camera, depth
   grid and viewer, not good enough as a trace source.
2. 2D satellite plus OSM building heights: fetch the satellite
   imagery for the tile, fetch building footprints and heights
   from OpenStreetMap (Overpass), extrude them in the render.
   This is close to Dylan Martin's first attempt: LiDAR heights
   plus aerial photos gave a decent city shape for free, but
   sparse detail, and the image model invented fake details
   when tracing blank grey walls. Use it only as a stopgap.
3. Shrink the box: render a smaller, better-covered core
   (for example Main St between Olive Ave and Putnam Ave only)
   and grow outward from there, the way SmallSF grew outward
   from the Ferry Building.

## Troubleshooting

- `MISSING_KEY`, exit 2: the env var is not set. See the
  Google Cloud steps above.
- `TILESET_LOAD_FAILED: Request has failed. Status Code: 400`:
  Google rejected the key. Check the key value, that Map Tiles
  API is enabled in that project, and that the key is restricted
  to Map Tiles API (not Places API). The fake-key run in testing
  produced exactly this error, which proves the request reached
  Google.
- `TILES_NEVER_SETTLED`: tiles did not finish in 150 s. Could
  be a slow connection, thin coverage, or a very high
  `maximumScreenSpaceError` demand. Retry once; if it repeats,
  check the tile in Google Earth and consider the fallback above.
- `NO_WEBGL2`: headless Chromium has no WebGL2. The SwiftShader
  flags in `render.js` are required; do not remove them.
- `render-test.png` exists but is white / empty: tiles did not
  load, or the camera is pointing at sky. Check `render-log.json`
  for the status stage and `tilesLoaded`. A successful run ends
  at stage `done` with `tilesLoaded: true`.
  If the image is a small city patch in the top-left corner, the
  canvas is not 2048x2048 — check `diag` in `render-log.json`
  for `canvasW`/`canvasH` at every stage; see the camera-bug
  section above. Do not touch the camera first; check canvas size.
- After a failed run, do not trust a stale `render-test.png`.
  The script only writes it after a successful settle, and the
  no-key / fake-key runs write none.

## Terms note

Google's Map Tiles API policies say Photorealistic 3D Tiles are
for map visualisation, and restrict pre-fetching, caching beyond
what the terms allow, extracting geodata, and using the tiles
to train models. The renders made here are transient source
images for tracing, in line with what SmallSF and Isometric
Seattle did. Keep the source renders out of any public repo
unless you have checked the current terms.

## Whole-city raw build — DONE 2026-12-01/02 (no GPT, $0)

Orlando picked raw Google renders over the illustrated style (2026-11-30):
"i kinda like the raw google". Whole city, no redraws, no spend.

- Grid: Porterville boundary from OSM relation 114483 (3 outer rings,
  6 inner holes), 300 m spacing anchored on downtown centre, centres
  inside the boundary + 150 m buffer = 690 tiles; +12 hole-fill tiles
  for the two inner holes big enough to show as white diamonds
  (total 702). Grid in `city-grid.json`, builder `build_grid.py`,
  boundary XML `city-boundary-relation.xml`.
- Batch: `city_batch.py` (resume-safe `city-manifest.json`, downtown
  5x5 renders reused by coordinate match, 1 retry per tile).
  Runner `batch_loop.sh` relaunches passes until all done.
  Throughput ~200 s/tile, ~18 tiles/hour: renders are CPU-bound
  (one render saturates ~1.4 of the VM's 1.5 shared CPUs in
  SwiftShader), so workers=1; workers=2 measured no faster,
  workers=3 mostly timed out even at 300 s settle. SSE 16 tested,
  no speedup, batch stayed at SSE 8. Settle timeout is now a
  `--settle-timeout` flag on render.js (default 150 s), wired
  through to render.html; batch uses 300 s.
- Result: 702/702 rendered, 0 failed. Depth 4026-4032/4096 valid
  on every tile. Google root requests used: 736 of the 1,000/month
  free tier. No GPT calls, $0.
- Stitch: `city-stitch.py` (downtown stitch.py untouched), same
  Voronoi seam-cut + depth-fitted affine (verified on city pairs:
  overlap 3.6-3.8/255 E-W, 10-14/255 N-S). Canvas 12,700x12,699 px
  at 1.0 px/m, E -7550..5150 m, N -6650..6050 m. Covered 44.7% of
  the bounding square (rest is outside the jagged city shape);
  no white holes inside the city after the hole-fill.
  `stitched-city.png` (180 MB), `stitched-city-preview.jpg`,
  `stitched-city-seams.png`, `stitched-city-report.json`.
- Edge verdicts: West + North proven drawable (real 3D). The
  East/South/Northeast spot-check points all sit 129-715 m OUTSIDE
  the city boundary in farmland with no photogrammetry — the grid
  tiles just inside the boundary there render fine.
- Live site NOT touched: orlandochaidez.com/small-porterville/
  still shows the illustrated downtown until Orlando sees this
  raw city map and picks.
