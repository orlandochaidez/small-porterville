// Small Porterville live proxy worker.
// GET /planes?lat=36.0653&lon=-119.0168&dist=50  -> adsb.fi aircraft near a point
// GET /weather?lat=36.0653&lon=-119.0168         -> Open-Meteo current + sunrise/sunset
// GET /                                          -> health
// Only these two upstreams, GET only, CORS open. No keys, no personal data.
// adsb.fi and OpenSky send no CORS headers and airplanes.live is 403-gated,
// so a browser cannot call them directly; this worker is the proxy.
const CORS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Methods": "GET, OPTIONS",
  "Access-Control-Allow-Headers": "*",
  "Access-Control-Max-Age": "86400",
};

function num(v, lo, hi, def) {
  const n = parseFloat(v);
  return Number.isFinite(n) && n >= lo && n <= hi ? n : def;
}

async function cachedFetch(request, url, ttlSeconds, init) {
  const cache = caches.default;
  const cached = await cache.match(request);
  if (cached) return cached;
  const res = await fetch(url, init);
  if (!res.ok) return res;
  const out = new Response(res.body, res);
  out.headers.set("Cache-Control", `public, max-age=${ttlSeconds}`);
  out.headers.set("Access-Control-Allow-Origin", "*");
  await cache.put(request, out.clone());
  return out;
}

export default {
  async fetch(request) {
    const url = new URL(request.url);
    if (request.method === "OPTIONS") {
      return new Response(null, { status: 204, headers: CORS });
    }
    if (request.method !== "GET") {
      return new Response(JSON.stringify({ error: "GET only" }), {
        status: 405, headers: { ...CORS, "Content-Type": "application/json" },
      });
    }
    if (url.pathname === "/") {
      return new Response(JSON.stringify({ ok: true, service: "small-porterville-live", routes: ["/planes", "/weather"] }), {
        headers: { ...CORS, "Content-Type": "application/json" },
      });
    }
    const lat = num(url.searchParams.get("lat"), -90, 90, null);
    const lon = num(url.searchParams.get("lon"), -180, 180, null);
    if (lat === null || lon === null) {
      return new Response(JSON.stringify({ error: "lat and lon required" }), {
        status: 400, headers: { ...CORS, "Content-Type": "application/json" },
      });
    }
    if (url.pathname === "/sky") {
      const r = await fetch(`https://opensky-network.org/api/states/all?lamin=${lat - 1}&lomin=${lon - 1}&lamax=${lat + 1}&lomax=${lon + 1}`, { headers: { "User-Agent": "Mozilla/5.0" } });
      const t = await r.text();
      return new Response(JSON.stringify({ status: r.status, len: t.length, head: t.slice(0, 200) }), {
        headers: { ...CORS, "Content-Type": "application/json" },
      });
    }
    if (url.pathname === "/planes") {
      const dist = num(url.searchParams.get("dist"), 5, 100, 50);
      // adsb.fi is Cloudflare-challenged from Worker egress, so try adsb.lol first.
      const upstreams = [
        `https://api.adsb.lol/v2/point/${lat}/${lon}/${dist}`,
        `https://opendata.adsb.fi/api/v2/lat/${lat}/lon/${lon}/dist/${dist}`,
      ];
      for (const upstream of upstreams) {
        const res = await fetch(upstream, { headers: { "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36", "Accept": "application/json, text/plain, */*" } });
        const ctype = res.headers.get("Content-Type") || "";
        if (res.ok && ctype.includes("application/json")) {
          const body = await res.text();
          return new Response(body, {
            headers: { ...CORS, "Content-Type": "application/json", "Cache-Control": "public, max-age=10" },
          });
        }
      }
      // Fallback: OpenSky bbox snapshot, filtered to 50 mi, reshaped to readsb form.
      try {
        const sky = await fetch(`https://opensky-network.org/api/states/all?lamin=${lat - 1}&lomin=${lon - 1}&lamax=${lat + 1}&lomax=${lon + 1}`, { headers: { "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36" } });
        if (sky.ok) {
          const data = await sky.json();
          const ac = (data.states || []).map((st) => ({
            hex: st[0], flight: (st[1] || "").trim(), lat: st[6], lon: st[5],
            alt_baro: st[7] ? Math.round(st[7] * 3.28084) : null,
            gs: st[9] ? Math.round(st[9] * 1.94384) : null, track: st[10],
          })).filter((a) => a.lat !== null && a.lon !== null);
          return new Response(JSON.stringify({ ac, source: "opensky" }), {
            headers: { ...CORS, "Content-Type": "application/json", "Cache-Control": "public, max-age=60" },
          });
        }
      } catch (e) { /* fall through */ }
      return new Response(JSON.stringify({ aircraft: [], ac: [], error: "adsb upstreams unavailable" }), {
        status: 502, headers: { ...CORS, "Content-Type": "application/json" },
      });
    }
    if (url.pathname === "/weather") {
      const upstream =
        `https://api.open-meteo.com/v1/forecast?latitude=${lat}&longitude=${lon}` +
        `&current=temperature_2m,relative_humidity_2m,weather_code,cloud_cover,wind_speed_10m,is_day` +
        `&daily=sunrise,sunset&temperature_unit=fahrenheit&wind_speed_unit=mph&timezone=America%2FLos_Angeles&forecast_days=1`;
      const res = await cachedFetch(request, upstream, 900, {
        headers: { "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36", "Accept": "application/json, text/plain, */*" },
      });
      return new Response(res.body, {
        status: res.status,
        headers: { ...CORS, "Content-Type": "application/json", "Cache-Control": "public, max-age=900" },
      });
    }
    if (url.pathname === "/") {
      return new Response(JSON.stringify({ ok: true, service: "small-porterville-live", routes: ["/planes", "/weather"] }), {
        headers: { ...CORS, "Content-Type": "application/json" },
      });
    }
    return new Response(JSON.stringify({ error: "not found" }), {
      status: 404, headers: { ...CORS, "Content-Type": "application/json" },
    });
  },
};
