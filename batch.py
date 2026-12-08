#!/usr/bin/env python3
"""Batch render + GPT-redraw the downtown Porterville tile grid, sequentially.

Usage:
  python3 batch.py --pilot        # 3 pilot tiles adjacent to the centre tile
  python3 batch.py --all          # every tile in the manifest not yet redrawn
  python3 batch.py --tiles r2_c3,r3_c2   # specific tiles
Resume-safe: tiles already marked 'redrawn' with a redraw file present are skipped.
Manifest is updated after every tile. Max 1 retry per redraw, 1 retry per render.
No parallel GPT calls. Cost per redraw ~$0.44 (output $30/M, image input $8/M, text $5/M).
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.abspath(__file__))
TILES = os.path.join(ROOT, "tiles")
MANIFEST = os.path.join(TILES, "manifest.json")
RENDER_PY = os.path.join(ROOT, "run_render.py")
EDIT_PY = "/home/hatch/workspace/custom-connectors/custom.openai-images/bin/gpt_image_edit.py"

PROMPT = (
    "Redraw this exact aerial city block as a clean flat isometric illustrated map tile, in the style of SmallSF: "
    "flat muted colors, soft short shadows, simple clean rooftops, light grey roads with faint lane markings, small green trees, tiny simplified parked cars. "
    "Preserve the exact geometry and layout of the input image: keep every street, intersection, building, rooftop, parking lot and tree in the same place, same size, same orientation, same diagonal Main Street running southwest to northeast. "
    "Change only the rendering style from photorealistic aerial photo to flat illustration. "
    "Do NOT add, remove, move or invent any buildings, roads, lots or trees. Do NOT add any text, labels, numbers, logos, watermarks or street names. "
    "Do NOT add a diorama base, pedestal, frame or white border. Fill the entire square edge to edge with the map."
)

PILOT = ["r2_c3", "r3_c2", "r3_c3"]


def load_manifest():
    with open(MANIFEST) as f:
        return json.load(f)


def save_manifest(m):
    tmp = MANIFEST + ".tmp"
    with open(tmp, "w") as f:
        json.dump(m, f, indent=2)
    os.replace(tmp, MANIFEST)


def tile_paths(tile):
    base = f"r{tile['row']}_c{tile['col']}"
    return {
        "render": os.path.join(TILES, f"{base}_render.png"),
        "redraw": os.path.join(TILES, f"{base}_redraw.png"),
        "depth": os.path.join(TILES, f"{base}_depth-grid.json"),
        "height": os.path.join(TILES, f"{base}_height.png"),
        "log": os.path.join(TILES, f"{base}_render-log.json"),
    }


def file_ok(path):
    return os.path.exists(path) and os.path.getsize(path) > 100_000


def cost_of(usage):
    if not usage:
        return 0.0
    out = usage.get("output_tokens", 0)
    det = usage.get("input_tokens_details", {}) or {}
    img = det.get("image_tokens", 0)
    txt = det.get("text_tokens", 0)
    if not img and not txt:
        img = usage.get("input_tokens", 0)
    return out * 30e-6 + img * 8e-6 + txt * 5e-6


def run_render(tile, paths):
    for attempt in (1, 2):
        r = subprocess.run(
            ["python3", RENDER_PY,
             "--lat", str(tile["lat"]), "--lon", str(tile["lon"]),
             "--out", paths["render"], "--depth", paths["depth"],
             "--height", paths["height"], "--log", paths["log"]],
            capture_output=True, text=True, timeout=300,
        )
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
        print(f"  render attempt {attempt} failed for r{tile['row']}_c{tile['col']}", flush=True)
        time.sleep(5)
    return False


def run_redraw(tile, paths):
    for attempt in (1, 2):
        r = subprocess.run(
            ["python3", EDIT_PY, "--image", paths["render"], "--prompt", PROMPT,
             "--out", paths["redraw"], "--size", "2048x2048",
             "--quality", "high", "--model", "gpt-image-2"],
            capture_output=True, text=True, timeout=400,
        )
        if file_ok(paths["redraw"]):
            try:
                out = json.loads(r.stdout.strip().splitlines()[-1])
                usage = out.get("usage") or {}
                tile["input_tokens"] = usage.get("input_tokens")
                tile["output_tokens"] = usage.get("output_tokens")
                tile["cost_usd"] = round(cost_of(usage), 4)
                return True
            except Exception:  # noqa: BLE001
                # File was written but usage unparsable; count cost as estimate.
                tile["input_tokens"] = 1704
                tile["output_tokens"] = 14272
                tile["cost_usd"] = 0.44
                tile["error"] = "redraw usage unparsable, file present, cost estimated"
                return True
        tile["error"] = (r.stdout + r.stderr)[-500:]
        print(f"  redraw attempt {attempt} failed for r{tile['row']}_c{tile['col']}", flush=True)
        time.sleep(5)
    return False


def main():
    p = argparse.ArgumentParser()
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--pilot", action="store_true")
    g.add_argument("--all", action="store_true")
    g.add_argument("--tiles", help="comma-separated rX_cY keys")
    args = p.parse_args()

    m = load_manifest()
    by_key = {f"r{t['row']}_c{t['col']}": t for t in m["tiles"]}
    if args.pilot:
        keys = PILOT
    elif args.all:
        keys = [f"r{t['row']}_c{t['col']}" for t in m["tiles"]]
    else:
        keys = [k.strip() for k in args.tiles.split(",") if k.strip()]

    for key in keys:
        tile = by_key[key]
        paths = tile_paths(tile)
        tile["render_path"] = os.path.relpath(paths["render"], ROOT)
        tile["redraw_path"] = os.path.relpath(paths["redraw"], ROOT)
        tile["depth_path"] = os.path.relpath(paths["depth"], ROOT)
        tile["log_path"] = os.path.relpath(paths["log"], ROOT)
        if tile.get("status") == "redrawn" and file_ok(paths["redraw"]):
            print(f"{key}: already redrawn, skipping", flush=True)
            continue
        print(f"{key}: lat={tile['lat']} lon={tile['lon']} render...", flush=True)
        tile["status"] = "rendering"
        save_manifest(m)
        if not run_render(tile, paths):
            tile["status"] = "render_failed"
            save_manifest(m)
            print(f"{key}: RENDER FAILED: {tile.get('error', '')[:200]}", flush=True)
            continue
        print(f"{key}: rendered, depth valid={tile.get('depth_valid')} "
              f"heights {tile.get('depth_min_m')} to {tile.get('depth_max_m')} m, redrawing...", flush=True)
        tile["status"] = "redrawing"
        save_manifest(m)
        if not run_redraw(tile, paths):
            tile["status"] = "redraw_failed"
            save_manifest(m)
            print(f"{key}: REDRAW FAILED: {tile.get('error', '')[:200]}", flush=True)
            continue
        tile["status"] = "redrawn"
        tile.pop("error", None)
        save_manifest(m)
        total = sum(t.get("cost_usd") or 0 for t in m["tiles"])
        print(f"{key}: REDRAWN cost=${tile.get('cost_usd')} running total=${total:.2f}", flush=True)

    total = sum(t.get("cost_usd") or 0 for t in m["tiles"])
    done = sum(1 for t in m["tiles"] if t.get("status") == "redrawn")
    print(json.dumps({"done": done, "total_tiles": len(m["tiles"]),
                      "total_cost_usd": round(total, 2)}), flush=True)


if __name__ == "__main__":
    main()
