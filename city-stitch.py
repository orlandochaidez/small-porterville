#!/usr/bin/env python3
"""Stitch the 690 whole-city Porterville RAW renders into one map.

Same method as stitch.py (downtown), scaled up:
- Ground plane east/north metres relative to (36.0653, -119.0168),
  1 deg lat = 111,000 m, 1 deg lon = 89,800 m.
- Ground->pixel affine FITTED from the downtown centre tile's depth grid
  (same camera for every tile, so one affine serves the whole city).
  Verified on city tile pairs before stitching: adjacent-render overlap
  mean abs diff 3.6-3.8/255 E-W, 10-14/255 N-S (ground-height variation).
- Seams: seam-cut (Voronoi nearest-centre among covering tiles only),
  NOT cross-fade. No blending.
- Canvas: union bbox of all tile footprints + 350 m margin, 1.0 px/m
  (12,700 x 12,700 px). At city scale that is a downsample from the
  native ~4.45 px/m; streets (~8 m) are still ~8 px wide.
- Memory: out/seam/best_d2/covered arrays are ~1.6 GB at this size.
  Seam assignment and pasting are done per tile inside that tile's
  canvas bounding box only (not full-canvas scans), which keeps the
  runtime to tens of minutes instead of hours.

Outputs: stitched-city.png, stitched-city-seams.png,
stitched-city-preview.jpg (1200 px), stitched-city-report.json.
Does not touch stitch.py or any downtown file.
"""
import json
import os
import sys
import time

import numpy as np
from PIL import Image

ROOT = os.path.dirname(os.path.abspath(__file__))
CITY_TILES = os.path.join(ROOT, "city-tiles")
MANIFEST = os.path.join(ROOT, "city-manifest.json")
CLAT, CLON = 36.0653, -119.0168
LAT_M, LON_M = 111000.0, 89800.0
SCALE = 1.0          # px per ground metre on the output canvas
MARGIN = 350.0       # metres beyond the extreme tile centres


def lonlat_to_en(lon, lat):
    return (lon - CLON) * LON_M, (lat - CLAT) * LAT_M


def fit_affine():
    """Least-squares ground->pixel matrix from the downtown centre depth grid."""
    d = json.load(open(os.path.join(ROOT, "tiles", "r2_c2_depth-grid.json")))
    U, EN = [], []
    for s in d["samples"]:
        if s["lon"] is None or not (105 <= s["height"] <= 113):
            continue
        E, N = lonlat_to_en(s["lon"], s["lat"])
        U.append([s["x"] - 1024, s["y"] - 1024])
        EN.append([E, N])
    U = np.array(U, float)
    EN = np.array(EN, float)
    coef, *_ = np.linalg.lstsq(U, EN, rcond=None)  # pixel -> ground
    pred = U @ coef
    rmse = float(np.sqrt(((EN - pred) ** 2).mean()))
    M = np.linalg.inv(coef.T)  # ground -> pixel
    return M, rmse, len(U)


def main():
    t0 = time.time()
    manifest = json.load(open(MANIFEST))
    tiles = [t for t in manifest["tiles"] if t.get("status") == "done"]
    print(f"{len(tiles)} done tiles to stitch")
    M, rmse, n_fit = fit_affine()
    print(f"affine M (ground->pixel):\n{M}")
    print(f"fit from {n_fit} ground samples, RMSE {rmse:.2f} m")

    for t in tiles:
        t["E"], t["N"] = lonlat_to_en(t["lon"], t["lat"])
        t["path"] = os.path.join(CITY_TILES, t["id"] + "_render.png")

    E_min = min(t["E"] for t in tiles) - MARGIN
    E_max = max(t["E"] for t in tiles) + MARGIN
    N_min = min(t["N"] for t in tiles) - MARGIN
    N_max = max(t["N"] for t in tiles) + MARGIN
    W = int((E_max - E_min) * SCALE)
    H = int((N_max - N_min) * SCALE)
    print(f"canvas E {E_min:.0f}..{E_max:.0f} m, N {N_min:.0f}..{N_max:.0f} m -> {W} x {H} px")

    out = np.full((H, W, 3), 255, np.uint8)
    seam = np.full((H, W), -1, np.int16)
    best_d2 = np.full((H, W), np.inf, np.float32)
    covered = np.zeros((H, W), bool)

    def affine_for(t):
        # Canvas pixel (X,Y) -> tile pixel (u,v):
        #   E = E_min + X/SCALE ; N = N_max - Y/SCALE
        #   u = 1024 + M00*(E-tE) + M01*(N-tN)
        #   v = 1024 + M10*(E-tE) + M11*(N-tN)
        a = M[0, 0] / SCALE
        b = -M[0, 1] / SCALE
        c = 1024 + M[0, 0] * (E_min - t["E"]) + M[0, 1] * (N_max - t["N"])
        d = M[1, 0] / SCALE
        e = -M[1, 1] / SCALE
        f = 1024 + M[1, 0] * (E_min - t["E"]) + M[1, 1] * (N_max - t["N"])
        return a, b, c, d, e, f

    def bbox_for(t):
        # Canvas bbox of the tile's rotated footprint, with a small pad.
        # Footprint corners in ground: centre +/- 341 m in E and N.
        R = 360.0
        x0 = max(0, int((t["E"] - R - E_min) * SCALE))
        x1 = min(W, int((t["E"] + R - E_min) * SCALE) + 1)
        y0 = max(0, int((N_max - (t["N"] + R)) * SCALE))
        y1 = min(H, int((N_max - (t["N"] - R)) * SCALE) + 1)
        return x0, x1, y0, y1

    # Pass 1: seam assignment, per tile bbox.
    for i, t in enumerate(tiles):
        a, b, c, d, e, f = affine_for(t)
        x0, x1, y0, y1 = bbox_for(t)
        xs = np.arange(x0, x1)[None, :]
        ys = np.arange(y0, y1)[:, None]
        u = a * xs + b * ys + c
        v = d * xs + e * ys + f
        in_bounds = (u >= 0) & (u < 2048) & (v >= 0) & (v < 2048)
        E = E_min + xs / SCALE
        N = N_max - ys / SCALE
        d2 = (E - t["E"]) ** 2 + (N - t["N"]) ** 2
        sub_best = best_d2[y0:y1, x0:x1]
        upd = in_bounds & (d2 < sub_best)
        sub_seam = seam[y0:y1, x0:x1]
        sub_seam[upd] = i
        sub_best[upd] = d2[upd]
        covered[y0:y1, x0:x1] |= upd
        if (i + 1) % 100 == 0:
            print(f"seam pass: {i + 1}/{len(tiles)} tiles, {time.time() - t0:.0f}s", flush=True)
    print(f"seam pass done in {time.time() - t0:.0f}s, covered {covered.mean():.3f} of canvas", flush=True)

    # Pass 2: warp each tile into its bbox and paste where it owns the seam.
    pasted = {}
    for i, t in enumerate(tiles):
        a, b, c, d, e, f = affine_for(t)
        x0, x1, y0, y1 = bbox_for(t)
        bw, bh = x1 - x0, y1 - y0
        # Crop-space affine: u = a*X' + b*Y' + c', with X' = X - x0.
        cc = c + a * x0 + b * y0
        ff = f + d * x0 + e * y0
        img = Image.open(t["path"]).convert("RGB")
        warped = img.transform((bw, bh), Image.AFFINE, (a, b, cc, d, e, ff),
                               resample=Image.BICUBIC)
        w = np.array(warped)
        xs = np.arange(x0, x1)[None, :]
        ys = np.arange(y0, y1)[:, None]
        u = a * xs + b * ys + c
        v = d * xs + e * ys + f
        in_bounds = (u >= 0) & (u < 2048) & (v >= 0) & (v < 2048)
        take = (seam[y0:y1, x0:x1] == i) & in_bounds
        sub = out[y0:y1, x0:x1]
        sub[take] = w[take]
        pasted[t["id"]] = int(take.sum())
        if (i + 1) % 100 == 0:
            print(f"paste pass: {i + 1}/{len(tiles)} tiles, {time.time() - t0:.0f}s", flush=True)

    print(f"writing stitched-city.png ({W}x{H})...", flush=True)
    Image.fromarray(out).save(os.path.join(ROOT, "stitched-city.png"))
    rng = np.random.default_rng(7)
    palette = rng.integers(0, 256, size=(len(tiles), 3), dtype=np.uint8)
    seam_img = np.full((H, W, 3), 255, np.uint8)
    valid = seam >= 0
    seam_img[valid] = palette[seam[valid]]
    Image.fromarray(seam_img).save(os.path.join(ROOT, "stitched-city-seams.png"))
    Image.fromarray(out).resize((1200, int(1200 * H / W)), Image.LANCZOS).save(
        os.path.join(ROOT, "stitched-city-preview.jpg"), quality=88)

    report = {
        "canvas_px": [W, H],
        "scale_px_per_m": SCALE,
        "ground_E_m": [E_min, E_max],
        "ground_N_m": [N_min, N_max],
        "tiles_stitched": len(tiles),
        "affine_M": M.tolist(),
        "fit_rmse_m": rmse,
        "fit_samples": n_fit,
        "covered_px": int(covered.sum()),
        "total_px": int(H * W),
        "covered_fraction": float(covered.mean()),
        "per_tile_pasted_px": pasted,
        "seconds": round(time.time() - t0, 1),
    }
    json.dump(report, open(os.path.join(ROOT, "stitched-city-report.json"), "w"), indent=2)
    print(f"covered {report['covered_fraction']:.3f} of canvas in {report['seconds']}s")
    print("wrote stitched-city.png, stitched-city-seams.png, "
          "stitched-city-preview.jpg, stitched-city-report.json")


if __name__ == "__main__":
    main()
