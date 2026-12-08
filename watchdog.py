#!/usr/bin/env python3
"""Watchdog for the whole-city raw render batch.

Run hourly from cron. Exits quietly if the batch is healthy (a render
landed in the last 90 minutes) or finished (stitched-city.png exists).
If renders have gone stale, resumes the batch itself: renders up to 12
missing tiles, 3 at a time, then exits. Never spends money (renders only,
no GPT calls). Skip logic is by file existence, so it is safe to run
alongside the main agent — worst case both render the same tile and the
last writer wins with a valid file.
"""
import fcntl
import glob
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.abspath(__file__))
STALE_S = 90 * 60
MAX_TILES_PER_RUN = 12
CONCURRENCY = 3
LOG_PATH = os.path.join(ROOT, "watchdog.log")


def log(msg):
    line = time.strftime("%Y-%m-%d %H:%M:%S") + " watchdog: " + msg
    print(line)
    with open(LOG_PATH, "a") as f:
        f.write(line + "\n")


def tile_id(t):
    return "r%03d_c%03d" % (t["row"] + 100, t["col"] + 100)


def render_tile(t):
    tid = tile_id(t)
    base = os.path.join(ROOT, "city-tiles", tid)
    cmd = [
        sys.executable, os.path.join(ROOT, "run_render.py"),
        "--lat", str(t["lat"]), "--lon", str(t["lon"]),
        "--out", base + "_render.png",
        "--log", base + "_render-log.json",
        "--depth", base + "_depth-grid.json",
        "--height", base + "_height.png",
    ]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=420)
        ok = r.returncode == 0 and os.path.exists(base + "_render.png")
        log(("OK  " if ok else "FAIL") + " " + tid)
        return ok
    except Exception as e:
        log("FAIL %s (%s)" % (tid, e))
        return False


def main():
    lock_path = os.path.join(ROOT, "watchdog.lock")
    lock_f = open(lock_path, "w")
    try:
        fcntl.flock(lock_f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        log("another watchdog run is active, exiting")
        return 0

    if os.path.exists(os.path.join(ROOT, "stitched-city.png")):
        log("stitched map exists, batch finished, exiting")
        return 0

    renders = glob.glob(os.path.join(ROOT, "city-tiles", "*_render.png"))
    if renders:
        newest = max(os.path.getmtime(p) for p in renders)
        age_min = (time.time() - newest) / 60
        if age_min < 90:
            log("healthy: newest render %.0f min ago (%d rendered), exiting" % (age_min, len(renders)))
            return 0
    else:
        age_min = None

    grid = json.load(open(os.path.join(ROOT, "city-grid.json")))["tiles"]
    have = set(os.path.basename(p)[:-len("_render.png")] for p in renders)
    missing = [t for t in grid if tile_id(t) not in have]
    log("STALE (newest render %s) — %d rendered, %d missing, resuming up to %d tiles"
        % ("none yet" if age_min is None else "%.0f min ago" % age_min,
           len(renders), len(missing), MAX_TILES_PER_RUN))
    if not missing:
        log("nothing missing, awaiting stitch, exiting")
        return 0

    todo = missing[:MAX_TILES_PER_RUN]
    with ThreadPoolExecutor(max_workers=CONCURRENCY) as ex:
        results = list(ex.map(render_tile, todo))
    done = sum(1 for r in results if r)
    log("run complete: %d/%d rendered, %d total now"
        % (done, len(todo), len(renders) + done))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
