#!/usr/bin/env python3
"""Raw-only batch render of the whole-city Porterville grid (NO GPT, $0).

Usage:
  python3 city_batch.py            # render every tile in city-grid.json not yet done
  python3 city_batch.py --tiles r097_c112,r098_c112   # specific tile ids
  python3 city_batch.py --workers 2                    # override concurrency (default 3)

Resume-safe: city-manifest.json is updated after every tile; tiles marked
'done' with a render file present are skipped. Downtown tiles whose centres
coincide with the 5x5 downtown grid reuse the existing renders (copied, not
re-rendered). Max 1 retry per tile on TILES_NEVER_SETTLED (2 attempts total).
Each render attempt is ~1 Google root request (free tier: 1,000/month).
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

ROOT = os.path.dirname(os.path.abspath(__file__))
GRID = os.path.join(ROOT, "city-grid.json")
MANIFEST = os.path.join(ROOT, "city-manifest.json")
CITY_TILES = os.path.join(ROOT, "city-tiles")
DOWNTOWN = os.path.join(ROOT, "tiles")
RENDER_PY = os.path.join(ROOT, "render.js")
RUN_RENDER = os.path.join(ROOT, "run_render.py")

_lock = threading.Lock()


def tile_id(tile):
    return f"r{tile['row'] + 100:03d}_c{tile['col'] + 100:03d}"


def tile_paths(tid):
    return {
        "render": os.path.join(CITY_TILES, f"{tid}_render.png"),
        "depth": os.path.join(CITY_TILES, f"{tid}_depth-grid.json"),
        "height": os.path.join(CITY_TILES, f"{tid}_height.png"),
        "log": os.path.join(CITY_TILES, f"{tid}_render-log.json"),
    }


def file_ok(path):
    return os.path.exists(path) and os.path.getsize(path) > 100_000


def load_manifest():
    if os.path.exists(MANIFEST):
        with open(MANIFEST) as f:
            return json.load(f)
    grid = json.load(open(GRID))
    m = {
        "created": time.strftime("%Y-%m-%d"),
        "grid": "city-grid.json",
        "boundary_relation": grid.get("boundary_relation"),
        "buffer_m": grid.get("buffer_m"),
        "spacing_m": 300,
        "frustum_m": 400,
        "root_requests_used": 0,
        "tiles": [],
    }
    for t in grid["tiles"]:
        tid = tile_id(t)
        m["tiles"].append({
            "id": tid, "row": t["row"], "col": t["col"],
            "lat": t["lat"], "lon": t["lon"],
            "inside_boundary": t["inside_boundary"],
            "status": "pending",
        })
    return m


def save_manifest(m):
    with _lock:
        tmp = MANIFEST + ".tmp"
        with open(tmp, "w") as f:
            json.dump(m, f, indent=2)
        os.replace(tmp, MANIFEST)


def downtown_source(tile):
    """Return downtown tile dict if this centre coincides (within 1e-6 deg)."""
    dm = json.load(open(os.path.join(DOWNTOWN, "manifest.json")))
    for d in dm["tiles"]:
        if abs(d["lat"] - tile["lat"]) < 1e-6 and abs(d["lon"] - tile["lon"]) < 1e-6:
            return d
    return None


def run_render(tile, paths, manifest, settle_timeout=300):
    for attempt in (1, 2):
        with _lock:
            manifest["root_requests_used"] += 1
        r = subprocess.run(
            ["python3", RUN_RENDER,
             "--lat", str(tile["lat"]), "--lon", str(tile["lon"]),
             "--settle-timeout", str(settle_timeout),
             "--out", paths["render"], "--depth", paths["depth"],
             "--height", paths["height"], "--log", paths["log"]],
            capture_output=True, text=True, timeout=settle_timeout + 180,
        )
        tile["attempts"] = attempt
        if r.returncode == 0 and file_ok(paths["render"]):
            try:
                log = json.load(open(paths["log"]))
                st = log.get("status", {})
                depth = json.load(open(paths["depth"]))
                valid = sum(1 for s in depth["samples"] if s["height"] is not None)
                tile["depth_valid"] = valid
                tile["depth_min_m"] = depth.get("minHeight")
                tile["depth_max_m"] = depth.get("maxHeight")
                if st.get("stage") == "done" and valid >= 3000:
                    return True
                tile["error"] = f"render stage={st.get('stage')} valid={valid}"
            except Exception as e:  # noqa: BLE001
                tile["error"] = f"render log read failed: {e}"
        else:
            tile["error"] = (r.stdout + r.stderr)[-500:]
        print(f"  {tile['id']}: render attempt {attempt} failed", flush=True)
        time.sleep(5)
    return False


def process_tile(tile, manifest, settle_timeout=300):
    tid = tile["id"]
    paths = tile_paths(tid)
    tile["render_path"] = os.path.relpath(paths["render"], ROOT)
    tile["depth_path"] = os.path.relpath(paths["depth"], ROOT)
    tile["height_path"] = os.path.relpath(paths["height"], ROOT)
    tile["log_path"] = os.path.relpath(paths["log"], ROOT)
    if tile.get("status") == "done" and file_ok(paths["render"]):
        return f"{tid}: already done, skipping"
    # Downtown reuse: same centre already rendered this morning.
    if tile.get("status") in (None, "pending"):
        src = downtown_source(tile)
        if src is not None:
            base = f"r{src['row']}_c{src['col']}"
            for kind, ext in (("render", "_render.png"), ("depth", "_depth-grid.json"),
                              ("height", "_height.png"), ("log", "_render-log.json")):
                s = os.path.join(DOWNTOWN, base + ext)
                if os.path.exists(s):
                    shutil.copy2(s, paths[kind])
            tile["status"] = "done"
            tile["source"] = "downtown"
            tile["depth_valid"] = src.get("depth_valid")
            tile["depth_min_m"] = src.get("depth_min_m")
            tile["depth_max_m"] = src.get("depth_max_m")
            tile["attempts"] = 0
            save_manifest(manifest)
            return f"{tid}: reused downtown {base}"
    print(f"{tid}: lat={tile['lat']} lon={tile['lon']} rendering...", flush=True)
    tile["status"] = "rendering"
    save_manifest(manifest)
    if run_render(tile, paths, manifest, settle_timeout):
        tile["status"] = "done"
        tile["source"] = "rendered"
        tile.pop("error", None)
        save_manifest(manifest)
        return f"{tid}: DONE depth={tile.get('depth_valid')}"
    tile["status"] = "render_failed"
    save_manifest(manifest)
    return f"{tid}: RENDER FAILED: {tile.get('error', '')[:200]}"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--tiles", help="comma-separated tile ids")
    p.add_argument("--workers", type=int, default=2)
    p.add_argument("--settle-timeout", type=int, default=300,
                   help="seconds the page waits for tiles to settle per attempt")
    args = p.parse_args()

    os.makedirs(CITY_TILES, exist_ok=True)
    manifest = load_manifest()
    by_id = {t["id"]: t for t in manifest["tiles"]}
    if args.tiles:
        todo = [by_id[k.strip()] for k in args.tiles.split(",") if k.strip() in by_id]
    else:
        todo = [t for t in manifest["tiles"]
                if not (t.get("status") == "done" and file_ok(tile_paths(t["id"])["render"]))]
    print(f"todo: {len(todo)} of {len(manifest['tiles'])} tiles, workers={args.workers}", flush=True)
    done = failed = 0
    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = {ex.submit(process_tile, t, manifest, args.settle_timeout): t for t in todo}
        for fut in as_completed(futs):
            msg = fut.result()
            print(msg, flush=True)
            if ": DONE" in msg or "reused downtown" in msg or "already done" in msg:
                done += 1
            elif "FAILED" in msg:
                failed += 1
    ndone = sum(1 for t in manifest["tiles"] if t.get("status") == "done")
    print(json.dumps({"done": ndone, "total": len(manifest["tiles"]),
                      "failed_this_run": failed,
                      "root_requests_used": manifest["root_requests_used"]}), flush=True)


if __name__ == "__main__":
    main()
