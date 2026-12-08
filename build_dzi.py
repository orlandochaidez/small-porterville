#!/usr/bin/env python3
"""Build a Deep Zoom (DZI) pyramid from city-map.jpg (8192x8191).

Standard OSD layout: city.dzi + city_files/{level}/{x}_{y}.jpg
TileSize 1024, Overlap 0, JPEG q75. Levels built by progressive halving
(LANCZOS) from the full-res image so every level is a true downsample.
"""
import math
import os
from PIL import Image

SRC = "/home/hatch/workspace/small-porterville/site-city/city-map.jpg"
OUT = "/home/hatch/workspace/small-porterville/site-city/dzi"
TILE = 1024
QUALITY = 75

img = Image.open(SRC)
W, H = img.size
assert (W, H) == (8192, 8191), f"unexpected source size {(W, H)}"
print(f"source: {W}x{H}")

max_level = math.ceil(math.log2(max(W, H)))  # 13
print(f"max_level: {max_level}")

os.makedirs(f"{OUT}/city_files", exist_ok=True)

def level_dims(level):
    k = max_level - level
    return (math.ceil(W / 2**k), math.ceil(H / 2**k))

# Progressive halving: start at full res, halve each step.
cur = img.convert("RGB")
cur_level = max_level
total_tiles = 0
total_bytes = 0
per_level = {}

for level in range(max_level, -1, -1):
    lw, lh = level_dims(level)
    if (cur.size[0], cur.size[1]) != (lw, lh):
        cur = cur.resize((lw, lh), Image.LANCZOS)
    assert cur.size == (lw, lh), (level, cur.size, (lw, lh))
    nx = math.ceil(lw / TILE)
    ny = math.ceil(lh / TILE)
    count = 0
    for ty in range(ny):
        for tx in range(nx):
            x0, y0 = tx * TILE, ty * TILE
            x1, y1 = min(x0 + TILE, lw), min(y0 + TILE, lh)
            tile = cur.crop((x0, y0, x1, y1))
            d = f"{OUT}/city_files/{level}"
            os.makedirs(d, exist_ok=True)
            p = f"{d}/{tx}_{ty}.jpg"
            tile.save(p, "JPEG", quality=QUALITY)
            total_bytes += os.path.getsize(p)
            count += 1
    per_level[level] = (lw, lh, nx, ny, count)
    total_tiles += count
    print(f"level {level:2d}: {lw:5d}x{lh:5d}  {nx}x{ny} tiles = {count}")
    if level > 0:
        # halve for the next level down
        nlw, nlh = level_dims(level - 1)
        cur = cur.resize((nlw, nlh), Image.LANCZOS)

dzi = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<Image xmlns="http://schemas.microsoft.com/deepzoom/2008" '
    f'Format="jpg" Overlap="0" TileSize="{TILE}">\n'
    f'  <Size Width="{W}" Height="{H}"/>\n'
    "</Image>\n"
)
with open(f"{OUT}/city.dzi", "w") as f:
    f.write(dzi)

print(f"lowest level (0): {per_level[0][4]} tile(s) — expected 1")
print(f"TOTAL tiles: {total_tiles}, TOTAL bytes: {total_bytes} ({total_bytes/1e6:.1f} MB)")
assert per_level[0][4] == 1, "lowest level must be a single tile"
assert total_tiles < 100, f"tile count {total_tiles} exceeds ~100 budget"
print("DZI OK")
