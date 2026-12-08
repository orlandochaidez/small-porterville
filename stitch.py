#!/usr/bin/env python3
"""Stitch the 25 downtown Porterville redraw tiles into one map.

Method
------
Ground plane is east/north metres relative to the grid centre
(36.0653, -119.0168), with 1 deg lat = 111,000 m and 1 deg lon = 89,800 m.

The ground-to-screen affine is FITTED from the centre tile's depth grid
(r2_c2_depth-grid.json, ground samples only, height 105-113 m, least
squares, 3,461 samples, RMSE ~1.9 m), not taken from the render-log diag:

    u = 1024 - 3.6323*E + 3.6187*N
    v = 1024 + 2.5671*E + 2.5622*N

where (u, v) is the tile PNG pixel (u right, v down) and (E, N) is ground
metres east/north of that tile's centre.

Why not the diag vectors: the diag in render-log.json gives east 200 m ->
(-652, +461) px and north 200 m -> (+723, +511) px. North matches the fit
to 0.1%, but east is ~11% short in both components. Tested directly on
the source renders: warping adjacent renders r2_c2/r2_c3 into one frame,
the FIT affine gives mean absolute difference 4.1/255 in the overlap
(near-identical renders), the DIAG affine gives 63.2/255 (completely
misaligned). The diag east/west vectors are wrong; the depth fit is
right. The fit also reproduces the known check: screen centre maps to
lon -119.01678, lat 36.06531, within 2 m of the target centre.

Each tile's ground footprint is a 400 x 566 m rectangle rotated ~45 deg
(400 m across the screen-x axis, 566 m along the foreshortened screen-y
axis at 45 deg pitch). Neighbour centres are 300 m apart, so footprints
overlap heavily.

Seams: seam-cut, NOT cross-fade (cross-fade doubles cars). Each output
pixel comes from the single tile whose centre is closest in ground
distance (Voronoi / nearest-centre), so seams sit midway between
centres, inside the overlap zone. No blending, no feathering.

Canvas: ground E/N from -950 to +950 m (union of all footprints is
about +/-940 m), scale 1.6 px/m, 3040 x 3040 px. That is a downsample
from the native ~4.45 px/m, so no upscaling. Uncovered corners stay
white: the union is a rotated shape, its corners do not fill the
axis-aligned square.

Outputs: stitched-downtown.png, stitched-downtown-preview.jpg (1200 px),
stitched-seams.png (colour per tile), stitched-report.json.
"""
import json
import os
import sys

import numpy as np
from PIL import Image

ROOT = os.path.dirname(os.path.abspath(__file__))
TILES = os.path.join(ROOT, "tiles")
CLAT, CLON = 36.0653, -119.0168
LAT_M, LON_M = 111000.0, 89800.0
SCALE = 1.6          # px per ground metre on the output canvas
HALF = 950.0         # canvas covers E/N -950..+950 m
SIZE = int(2 * HALF * SCALE)  # 3040


def lonlat_to_en(lon, lat):
    return (lon - CLON) * LON_M, (lat - CLAT) * LAT_M


def fit_affine():
    """Least-squares ground->pixel matrix from the centre tile depth grid."""
    d = json.load(open(os.path.join(TILES, "r2_c2_depth-grid.json")))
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
    manifest = json.load(open(os.path.join(TILES, "manifest.json")))
    M, rmse, n_fit = fit_affine()
    print(f"affine M (ground->pixel):\n{M}")
    print(f"fit from {n_fit} ground samples, RMSE {rmse:.2f} m")
    print(f"per 200 m: east {M @ np.array([200.0, 0.0])}, north {M @ np.array([0.0, 200.0])}")

    tiles = []
    for t in manifest["tiles"]:
        E, N = lonlat_to_en(t["lon"], t["lat"])
        tiles.append({
            "row": t["row"], "col": t["col"], "E": E, "N": N,
            "path": os.path.join(TILES, t["redraw_path"].split("/")[-1]),
        })
    centres = np.array([[t["E"], t["N"]] for t in tiles])  # (25, 2)

    # Output canvas: X -> E, Y -> N (north up, so Y=0 is the north edge)
    W = H = SIZE
    # Seam = nearest tile centre AMONG TILES THAT COVER THE PIXEL.
    # (Nearest overall would leave white holes: a pixel can sit in tile
    # A's Voronoi cell but outside A's rotated footprint, while a
    # diagonal neighbour covers it. Choosing among covering tiles only
    # closes those holes.)
    out = np.full((H, W, 3), 255, np.uint8)
    seam = np.full((H, W), -1, np.int16)
    best_d2 = np.full((H, W), np.inf, np.float32)
    covered = np.zeros((H, W), bool)
    # Affine coefficients per tile (canvas -> tile pixel), reused below.
    affines = []
    for t in tiles:
        a = M[0, 0] / SCALE
        b = -M[0, 1] / SCALE
        c = 1024 + M[0, 0] * (-HALF - t["E"]) + M[0, 1] * (HALF - t["N"])
        dd = M[1, 0] / SCALE
        e = -M[1, 1] / SCALE
        f = 1024 + M[1, 0] * (-HALF - t["E"]) + M[1, 1] * (HALF - t["N"])
        affines.append((a, b, c, dd, e, f))
    strip = 256
    for i, t in enumerate(tiles):
        a, b, c, dd, e, f = affines[i]
        for y0 in range(0, H, strip):
            y1 = min(H, y0 + strip)
            ys = np.arange(y0, y1)[:, None]
            xs = np.arange(W)[None, :]
            u = a * xs + b * ys + c
            v = dd * xs + e * ys + f
            in_bounds = (u >= 0) & (u < 2048) & (v >= 0) & (v < 2048)
            E = -HALF + xs / SCALE
            N = HALF - ys / SCALE
            d2 = (E - t["E"]) ** 2 + (N - t["N"]) ** 2
            upd = in_bounds & (d2 < best_d2[y0:y1])
            seam[y0:y1][upd] = i
            best_d2[y0:y1][upd] = d2[upd]
            covered[y0:y1] |= upd

    # Warp each tile onto the canvas and paste where it is nearest + in bounds.
    for i, t in enumerate(tiles):
        img = Image.open(t["path"]).convert("RGB")
        # Canvas pixel (X,Y) -> tile pixel (u,v):
        #   E = -HALF + X/SCALE ; N = HALF - Y/SCALE
        #   u = 1024 + M00*(E-cx) + M01*(N-cy)
        #   v = 1024 + M10*(E-cx) + M11*(N-cy)
        # PIL AFFINE maps output -> input: u = a*X + b*Y + c ; v = d*X + e*Y + f
        a = M[0, 0] / SCALE
        b = -M[0, 1] / SCALE
        c = 1024 + M[0, 0] * (-HALF - t["E"]) + M[0, 1] * (HALF - t["N"])
        dd = M[1, 0] / SCALE
        e = -M[1, 1] / SCALE
        f = 1024 + M[1, 0] * (-HALF - t["E"]) + M[1, 1] * (HALF - t["N"])
        warped = img.transform((W, H), Image.AFFINE, (a, b, c, dd, e, f),
                               resample=Image.BICUBIC)
        w = np.array(warped)
        # In-bounds mask: recompute u,v for this tile over the canvas.
        xs = np.arange(W)[None, :]
        ys = np.arange(H)[:, None]
        u = a * xs + b * ys + c
        v = dd * xs + e * ys + f
        in_bounds = (u >= 0) & (u < 2048) & (v >= 0) & (v < 2048)
        take = (seam == i) & in_bounds
        out[take] = w[take]
        covered |= take
        print(f"r{t['row']}_c{t['col']}: pasted {int(take.sum())} px, "
              f"in-bounds {int(in_bounds.sum())} px")

    Image.fromarray(out).save(os.path.join(ROOT, "stitched-downtown.png"))
    # Seam map: distinct colour per tile.
    rng = np.random.default_rng(7)
    palette = rng.integers(0, 256, size=(25, 3), dtype=np.uint8)
    seam_img = np.full((H, W, 3), 255, np.uint8)
    valid = seam >= 0
    seam_img[valid] = palette[seam[valid]]
    Image.fromarray(seam_img).save(os.path.join(ROOT, "stitched-seams.png"))
    # Preview.
    Image.fromarray(out).resize((1200, 1200), Image.LANCZOS).save(
        os.path.join(ROOT, "stitched-downtown-preview.jpg"), quality=88)

    report = {
        "canvas_px": SIZE,
        "scale_px_per_m": SCALE,
        "ground_range_m": [-HALF, HALF],
        "affine_M": M.tolist(),
        "fit_rmse_m": rmse,
        "fit_samples": n_fit,
        "covered_px": int(covered.sum()),
        "total_px": int(H * W),
        "covered_fraction": float(covered.mean()),
        "per_tile_pasted_px": {},
    }
    for i, t in enumerate(tiles):
        report["per_tile_pasted_px"][f"r{t['row']}_c{t['col']}"] = int((seam == i).sum())
    json.dump(report, open(os.path.join(ROOT, "stitched-report.json"), "w"), indent=2)
    print(f"covered {report['covered_fraction']:.3f} of canvas")
    print("wrote stitched-downtown.png, stitched-seams.png, "
          "stitched-downtown-preview.jpg, stitched-report.json")


if __name__ == "__main__":
    main()
