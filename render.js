#!/usr/bin/env node
/**
 * Small Porterville - Google Photorealistic 3D Tiles orthographic render.
 *
 * Renders ONE 2048x2048 orthographic isometric image of downtown Porterville
 * (45 deg tilt, looking southwest) from Google Photorealistic 3D Tiles via
 * CesiumJS 1.147 in a headless Chromium (Playwright + SwiftShader WebGL2).
 *
 *   node render.js                          # full render, needs GOOGLE_3D_TILES_KEY
 *   node render.js --check-only            # no Google call: proves Cesium loads,
 *                                           # WebGL2 works, camera is orthographic
 *   node render.js --out render-test.png --log render-log.json
 *
 * Env: GOOGLE_3D_TILES_KEY - Map Tiles API key. Never hardcode it, never
 * put it in a URL or a file. The existing grub-places GOOGLE_PLACES_KEY
 * will NOT work: it is restricted to Places API (New) only.
 */
const fs = require('fs');
const path = require('path');
const { chromium } = require('playwright');

const ROOT = __dirname;
function argFloat(name, def) {
  const i = process.argv.indexOf(name);
  const v = i >= 0 && process.argv[i + 1] ? parseFloat(process.argv[i + 1]) : NaN;
  return Number.isFinite(v) ? v : def;
}
const LAT = argFloat('--lat', 36.0653);   // Main St downtown Porterville
const LON = argFloat('--lon', -119.0168);
const WIDTH_M = 400;   // orthographic frustum width, metres (~0.195 m/px at 2048 px)
const RANGE_M = 1200;  // camera distance from centre, metres

function arg(name, def) {
  const i = process.argv.indexOf(name);
  return i >= 0 && process.argv[i + 1] ? process.argv[i + 1] : def;
}
const CHECK_ONLY = process.argv.includes('--check-only');
const SETTLE_S = argFloat('--settle-timeout', 150); // seconds the page waits for tiles to settle
const SETTLE_MS = Math.round(SETTLE_S * 1000);
const SSE = argFloat('--sse', 8); // Cesium maximumScreenSpaceError; higher = coarser/faster
const OUT = path.resolve(arg('--out', path.join(ROOT, 'render-test.png')));
const LOG = path.resolve(arg('--log', path.join(ROOT, 'render-log.json')));
const DEPTH_OUT = path.resolve(arg('--depth', path.join(ROOT, 'depth-grid.json')));
const HEIGHT_OUT = path.resolve(arg('--height', path.join(ROOT, 'height.png')));

const MIME = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.json': 'application/json', '.png': 'image/png', '.wasm': 'application/wasm' };

// Local files are served by Playwright route interception, not by an HTTP
// server: the sandboxed Chromium cannot reach the host loopback (127.0.0.1
// is connection-refused from inside the sandbox), but intercepted requests
// never touch the network. External requests (Google tiles) pass through.
function localFileFor(urlPath) {
  let file;
  if (urlPath === '/' || urlPath === '/render.html') file = path.join(ROOT, 'render.html');
  else if (urlPath.startsWith('/cesium/')) file = path.join(ROOT, 'node_modules', 'cesium', urlPath.slice('/cesium/'.length));
  else return null;
  if (!file.startsWith(ROOT)) return null;
  return fs.existsSync(file) ? file : null;
}

(async () => {
  const key = (process.env.GOOGLE_3D_TILES_KEY || '').trim();
  if (!CHECK_ONLY && !key) {
    console.error('MISSING_KEY: set GOOGLE_3D_TILES_KEY env var first. See README.md.');
    console.error('Example: GOOGLE_3D_TILES_KEY=AIza... node render.js');
    process.exit(2);
  }
  if (CHECK_ONLY) console.log('[render] check-only mode: no Google call will be made');

  const log = { mode: CHECK_ONLY ? 'check-only' : 'render', lat: LAT, lon: LON, widthMeters: WIDTH_M, rangeMeters: RANGE_M, console: [], errors: [] };
  let browser;
  try {
    // This VM blocks downloading Chromium (Playwright's CDN returns 403:
    // "downloading Chromium into the runtime cell is blocked"). Use the
    // sandboxed image Chromium kept current by the runtime instead.
    // Override with CHROMIUM_PATH if a different binary is needed.
    const fs2 = require('fs');
    const sandboxChromium = '/opt/hatch/bin/hatch-chromium-sandbox';
    const executablePath = process.env.CHROMIUM_PATH
      || (fs2.existsSync(sandboxChromium) ? sandboxChromium : undefined);
    browser = await chromium.launch({
      headless: true,
      executablePath,
      args: [
        '--no-sandbox',
        '--disable-gpu-sandbox',
        '--use-angle=swiftshader',
        '--use-gl=angle',
        '--enable-unsafe-swiftshader',
        '--disable-dev-shm-usage',
      ],
    });
    const page = await browser.newPage({ viewport: { width: 2048, height: 2048 }, deviceScaleFactor: 1 });
    page.on('console', (m) => log.console.push(m.type() + ': ' + m.text()));
    page.on('pageerror', (e) => log.errors.push('pageerror: ' + String(e)));
    const redact = (u) => String(u).replace(/key=[^&]*/g, 'key=<redacted>');
    page.on('requestfailed', (r) => log.errors.push('requestfailed: ' + redact(r.url()) + ' ' + (r.failure() || {}).errorText));
    // Tile proxy: the sandboxed Chromium has NO internet access at all
    // (ERR_INTERNET_DISCONNECTED for example.com, tile.googleapis.com,
    // open-meteo.com - verified 2026-11-30). Node in this VM DOES reach
    // tile.googleapis.com (a fake key returns a proper 400 API_KEY_INVALID).
    // So Node fetches every Google tile request and fulfills it in-page.
    // The key therefore never leaves the VM via the browser network; only
    // Node talks to Google. Cesium tile URLs carry a session token, not
    // the key, after the root request.
    let proxied = 0;
    await page.route('**/*', async (route) => {
      const url = route.request().url();
      if (url.startsWith('http://localhost/')) {
        const urlPath = decodeURIComponent(new URL(url).pathname);
        const file = localFileFor(urlPath);
        if (file) {
          await route.fulfill({ status: 200, contentType: MIME[path.extname(file)] || 'application/octet-stream', body: fs.readFileSync(file) });
          return;
        }
        await route.fulfill({ status: 404, body: 'not found' });
        return;
      }
      if (url.startsWith('https://tile.googleapis.com/')) {
        try {
          const res = await fetch(url, { headers: { 'User-Agent': 'SmallPorterville-render/1.0' } });
          const buf = Buffer.from(await res.arrayBuffer());
          proxied += 1;
          log.proxiedTiles = proxied;
          await route.fulfill({ status: res.status, contentType: res.headers.get('content-type') || 'application/octet-stream', body: buf });
        } catch (e) {
          log.errors.push('tile-proxy failed: ' + redact(url) + ' ' + String(e));
          await route.abort('failed');
        }
        return;
      }
      await route.continue();
    });
    await page.addInitScript((cfg) => { window.__CFG__ = cfg; }, {
      key, lat: LAT, lon: LON, widthMeters: WIDTH_M, rangeMeters: RANGE_M,
      depthStride: 32, mode: CHECK_ONLY ? 'check-only' : 'render',
      settleTimeoutMs: SETTLE_MS, maxSSE: SSE,
    });
    await page.goto('http://localhost/render.html', { waitUntil: 'load', timeout: 60000 });
    await page.waitForFunction(() => window.__DONE__ === true, null, { timeout: SETTLE_MS + 120000 });
    const status = await page.evaluate(() => window.__STATUS__);
    log.status = status;
    console.log('[render] status: ' + JSON.stringify(status));

    if (status.error) {
      console.error('[render] FAILED: ' + status.error);
      fs.writeFileSync(LOG, JSON.stringify(log, null, 2));
      process.exit(1);
    }

    if (CHECK_ONLY) {
      if (!status.frustumIsOrtho) {
        console.error('[render] FAILED: frustum is not OrthographicFrustum');
        fs.writeFileSync(LOG, JSON.stringify(log, null, 2));
        process.exit(1);
      }
      fs.writeFileSync(path.join(ROOT, 'check-result.json'), JSON.stringify({ ok: true, status }, null, 2));
      console.log('[render] CHECK-ONLY OK: Cesium ' + status.cesiumVersion + ', WebGL2 ok, orthographic frustum width ' + status.frustumWidth + ' m');
      fs.writeFileSync(LOG, JSON.stringify(log, null, 2));
      return;
    }

    // Full render: screenshot the viewport (2048x2048 canvas).
    await page.screenshot({ path: OUT });
    const depth = await page.evaluate(() => window.__DEPTH__);
    if (depth) fs.writeFileSync(DEPTH_OUT, JSON.stringify(depth, null, 2));
    const heightPng = await page.evaluate(() => window.__HEIGHT_PNG__ || null);
    if (heightPng) {
      fs.writeFileSync(HEIGHT_OUT, Buffer.from(heightPng.split(',')[1], 'base64'));
    }
    console.log('[render] wrote ' + OUT);
    if (depth) console.log('[render] wrote ' + DEPTH_OUT + ' (' + depth.samples.length + ' samples, height ' + depth.minHeight + ' to ' + depth.maxHeight + ' m)');
    if (heightPng) console.log('[render] wrote ' + HEIGHT_OUT);
    fs.writeFileSync(LOG, JSON.stringify(log, null, 2));
  } catch (e) {
    console.error('[render] FAILED: ' + (e && e.stack ? e.stack : e));
    log.errors.push(String(e && e.stack ? e.stack : e));
    fs.writeFileSync(LOG, JSON.stringify(log, null, 2));
    process.exit(1);
  } finally {
    if (browser) await browser.close();
  }
})();
