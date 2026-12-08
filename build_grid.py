"""Build city-grid.json from the OSM Porterville boundary relation (pure stdlib).

Reads city-boundary-relation.xml (relation 114483), assembles outer/inner
rings, keeps 300m-spaced centres (anchored on downtown centre 36.0653,
-119.0168, lat step 0.0027027, lon step 0.0033408) that fall inside the
boundary or within 150m of it. Writes city-grid.json.
"""
import json, math, os
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.abspath(__file__))

t = ET.parse(os.path.join(ROOT, 'city-boundary-relation.xml')); r = t.getroot()
nodes = {int(n.get('id')): (float(n.get('lat')), float(n.get('lon'))) for n in r if n.tag == 'node'}
ways = {int(w.get('id')): [int(nd.get('ref')) for nd in w if nd.tag == 'nd'] for w in r if w.tag == 'way'}
rel = next(e for e in r if e.tag == 'relation')
outer_ids = [int(m.get('ref')) for m in rel if m.tag == 'member' and m.get('role') == 'outer']
inner_ids = [int(m.get('ref')) for m in rel if m.tag == 'member' and m.get('role') == 'inner']

def assemble(way_ids):
    segs = [ways[i][:] for i in way_ids]
    rings = []
    while segs:
        ring = segs.pop(0)
        changed = True
        while changed:
            changed = False
            for i, s in enumerate(segs):
                if s[0] == ring[-1]: ring += s[1:]; segs.pop(i); changed = True; break
                if s[-1] == ring[-1]: ring += s[-2::-1]; segs.pop(i); changed = True; break
                if s[-1] == ring[0]: ring = s[:-1] + ring; segs.pop(i); changed = True; break
                if s[0] == ring[0]: ring = s[:0:-1] + ring; segs.pop(i); changed = True; break
        rings.append(ring)
    return [[nodes[n] for n in ring] for ring in rings]

def point_in_ring(lat, lon, ring):
    inside = False; n = len(ring); j = n - 1
    for i in range(n):
        yi, xi = ring[i]; yj, xj = ring[j]
        if ((yi > lat) != (yj > lat)):
            if lon < (xj - xi) * (lat - yi) / (yj - yi) + xi: inside = not inside
        j = i
    return inside

def dist_to_ring_m(lat, lon, ring):
    best = 1e18; x0, y0 = lon * 89800, lat * 111000; n = len(ring)
    for i in range(n):
        la1, lo1 = ring[i]; la2, lo2 = ring[(i + 1) % n]
        x1, y1 = lo1 * 89800, la1 * 111000; x2, y2 = lo2 * 89800, la2 * 111000
        dx, dy = x2 - x1, y2 - y1; L2 = dx * dx + dy * dy
        tt = 0.0 if L2 == 0 else max(0.0, min(1.0, ((x0 - x1) * dx + (y0 - y1) * dy) / L2))
        best = min(best, math.hypot(x0 - (x1 + tt * dx), y0 - (y1 + tt * dy)))
    return best

outer_rings = assemble(outer_ids)
inner_rings = assemble(inner_ids)
LAT0, LON0 = 36.0653, -119.0168
DLAT, DLON = 0.0027027, 0.0033408
BUF = 150.0
all_lats = [p[0] for ring in outer_rings for p in ring]
all_lons = [p[1] for ring in outer_rings for p in ring]
rmin = math.floor((min(all_lats) - 0.002 - LAT0) / DLAT); rmax = math.ceil((max(all_lats) + 0.002 - LAT0) / DLAT)
cmin = math.floor((min(all_lons) - 0.002 - LON0) / DLON); cmax = math.ceil((max(all_lons) + 0.002 - LON0) / DLON)
tiles = []
for ri in range(rmin, rmax + 1):
    for ci in range(cmin, cmax + 1):
        lat = LAT0 + ri * DLAT; lon = LON0 + ci * DLON
        in_outer = any(point_in_ring(lat, lon, ring) for ring in outer_rings)
        in_hole = any(point_in_ring(lat, lon, ring) for ring in inner_rings)
        if in_outer and not in_hole:
            keep, inside = True, True
        else:
            d = min(dist_to_ring_m(lat, lon, ring) for ring in outer_rings)
            keep, inside = (d <= BUF and not in_hole), False
        if keep:
            tiles.append({"row": ri, "col": ci, "lat": round(lat, 7), "lon": round(lon, 7), "inside_boundary": inside})
out = {"centre": {"lat": LAT0, "lon": LON0}, "spacing_m": 300, "lat_step": DLAT, "lon_step": DLON,
       "boundary_relation": 114483, "buffer_m": 150, "tiles": tiles}
json.dump(out, open(os.path.join(ROOT, 'city-grid.json'), 'w'), indent=2)
print(f"tiles: {len(tiles)} (inside {sum(1 for x in tiles if x['inside_boundary'])}, buffer-only {sum(1 for x in tiles if not x['inside_boundary'])})")
if __name__ == '__main__':
    pass
