#!/usr/bin/env python3
"""
Check the 3D city model against independent open reference data.

The 3D city is built from three layers, and this script checks each one
against a source that did not go into it:

  footprints  Overture buildings (OSM hand-traced + Microsoft/Google ML)
              vs Google Open Buildings v3 polygons (independent of the OSM and
              Microsoft parts; Overture's Google-sourced part is skipped as
              circular). Agreement, not absolute truth: neither is surveyed.
  heights     the app's height per building (Overture height/floors when
              tagged, else the baked DIGIPIN L8 grid from Open Buildings 2.5D)
              vs (a) OSM height / building:levels tags, (b) GEDI spaceborne
              lidar rh98 over built-up ground, (c) Wikidata tall buildings.
  terrain     the app's DEM (AWS Terrarium tiles, SRTM-based, z13) and
              Copernicus GLO-30 vs GEDI lidar ground returns (elev_lowestmode),
              converted from the WGS84 ellipsoid to EGM96 heights.

Targets live in TARGETS below and in docs/ACCURACY_3D.md. Output:
data/qa/accuracy_3d.json (summary numbers per city and check).

Needs: duckdb, shapely, pyproj, numpy, pillow, earthengine-api (GEE auth as in
scripts/build_building_heights.py). Raw pulls are cached under
$ACC_CACHE (default /tmp/digipin-acc) so reruns are cheap.

    python3 scripts/check_3d_accuracy.py                 # everything
    python3 scripts/check_3d_accuracy.py --only terrain  # one check
"""
import argparse
import io
import json
import math
import os
import statistics
import sys
import urllib.request

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(ROOT, "pipeline"))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from _lib import digipin  # noqa: E402

CACHE = os.environ.get("ACC_CACHE", "/tmp/digipin-acc")
OUT = os.path.join(ROOT, "data", "qa", "accuracy_3d.json")
OVERTURE_RELEASE = os.environ.get("OVERTURE_RELEASE", "2026-11-18.0")

# Planning-grade targets: what an open-data DIGIPIN twin should reach for
# block-scale planning. Engineering-grade needs fresh capture (see the doc).
TARGETS = {
    "footprint_completeness_pct": 90,   # reference buildings found in the model
    "footprint_iou_median": 0.6,        # matched pairs
    "footprint_offset_p90_m": 3.0,      # centroid shift, 90th percentile
    "height_mae_m": 3.0,                # ~1 floor, per building
    "height_within_3m_pct": 70,
    "tall_within_20pct_pct": 80,        # buildings >= 50 m
    "terrain_rmse_m": 3.0,              # bare ground, after removing nothing
    "terrain_le90_m": 5.0,              # 90% of |error| under this
}

# ~1.2 km sample windows: an old dense core and a newer district per city.
WINDOWS = {
    "delhi_connaught_place": ("delhi", (77.208, 28.626, 77.222, 28.638)),
    "delhi_dwarka": ("delhi", (77.035, 28.585, 77.049, 28.597)),
    "mumbai_lower_parel": ("mumbai", (72.820, 18.993, 72.834, 19.005)),
    "mumbai_andheri_east": ("mumbai", (72.865, 19.110, 72.879, 19.122)),
    "bengaluru_koramangala": ("bengaluru", (77.615, 12.928, 77.629, 12.940)),
    "bengaluru_whitefield": ("bengaluru", (77.740, 12.965, 77.754, 12.977)),
    "indore_rajwada": ("indore_pilot", (75.850, 22.712, 75.864, 22.724)),
    "indore_vijay_nagar": ("indore_pilot", (75.888, 22.746, 75.902, 22.758)),
    "chennai_t_nagar": ("chennai", (80.228, 13.034, 80.242, 13.046)),
}
CITIES = ["delhi", "mumbai", "bengaluru", "indore_pilot", "chennai", "kolkata"]


# ---------------------------------------------------------------- helpers ----
def cache_json(name, fn):
    os.makedirs(CACHE, exist_ok=True)
    p = os.path.join(CACHE, name + ".json")
    if os.path.exists(p):
        with open(p) as fh:
            return json.load(fh)
    v = fn()
    with open(p, "w") as fh:
        json.dump(v, fh)
    return v


def stats(errs):
    """Bias, MAE, RMSE, NMAD, LE90 of a list of signed errors."""
    if not errs:
        return {"n": 0}
    a = sorted(errs)
    med = statistics.median(a)
    absd = sorted(abs(e) for e in a)
    return {
        "n": len(a),
        "bias": round(statistics.fmean(a), 2),
        "median": round(med, 2),
        "mae": round(statistics.fmean(absd), 2),
        "rmse": round(math.sqrt(statistics.fmean([e * e for e in a])), 2),
        "nmad": round(1.4826 * statistics.median([abs(e - med) for e in a]), 2),
        "le90": round(absd[min(len(absd) - 1, int(0.9 * len(absd)))], 2),
    }


def pct(n, d):
    return round(100.0 * n / d, 1) if d else None


def city_bbox(region):
    with open(os.path.join(ROOT, "data", "heights", "index.json")) as fh:
        for c in json.load(fh):
            if c["region"] == region:
                return tuple(c["bbox"])
    raise KeyError(region)


_grids = {}


def height_grid(region):
    if region not in _grids:
        with open(os.path.join(ROOT, "data", "heights", f"{region}_heights_digipin.json")) as fh:
            _grids[region] = json.load(fh)
    return _grids[region]


def cell_height(region, lat, lon):
    g = height_grid(region)
    code = digipin.encode(lat, lon).replace("-", "")[: g["level"]]
    return g["cells"].get(code)


def hash01(s):
    """Same FNV hash as js/buildings-deck.js _hash01 (per-building jitter)."""
    h = 2166136261
    for ch in s:
        h ^= ord(ch)
        h = (h * 16777619) & 0xFFFFFFFF
    return (h % 100000) / 100000


def local_xy(lon0, lat0):
    kx = 111320 * math.cos(math.radians(lat0))
    return lambda lon, lat: ((lon - lon0) * kx, (lat - lat0) * 111320)


# ----------------------------------------------------------- data sources ----
def duck():
    import duckdb
    # The session may carry placeholder AWS keys; the Overture bucket is public.
    for k in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN"):
        os.environ.pop(k, None)
    con = duckdb.connect()
    con.execute("INSTALL httpfs; LOAD httpfs; INSTALL spatial; LOAD spatial;")
    con.execute("CREATE SECRET (TYPE s3, PROVIDER config, KEY_ID '', SECRET '', REGION 'us-west-2');")
    return con


def overture(bbox, tagged_only=False):
    w, s, e, n = bbox
    where = f"bbox.xmin>{w} AND bbox.xmax<{e} AND bbox.ymin>{s} AND bbox.ymax<{n}"
    if tagged_only:
        where += " AND (height IS NOT NULL OR num_floors IS NOT NULL)"
    rows = duck().execute(f"""
        SELECT id, height, num_floors, class, sources[1].dataset, ST_AsText(geometry)
        FROM read_parquet('s3://overturemaps-us-west-2/release/{OVERTURE_RELEASE}/theme=buildings/type=building/*',
                          hive_partitioning=1)
        WHERE {where}""").fetchall()
    return [dict(id=r[0], height=r[1], floors=r[2], cls=r[3], src=r[4], wkt=r[5]) for r in rows]


_ee = None


def ee():
    global _ee
    if _ee is None:
        from build_building_heights import ee_init
        _ee = ee_init()
    return _ee


def google_ob_polygons(bbox):
    """Open Buildings v3 polygons (confidence >= 0.75) in bbox, fetched in quads."""
    E = ee()
    w, s, e, n = bbox
    out = []
    mx, my = (w + e) / 2, (s + n) / 2
    for qb in [(w, s, mx, my), (mx, s, e, my), (w, my, mx, n), (mx, my, e, n)]:
        fc = (E.FeatureCollection("GOOGLE/Research/open-buildings/v3/polygons")
              .filterBounds(E.Geometry.Rectangle(list(qb)))
              .filter(E.Filter.gte("confidence", 0.75)))
        info = fc.limit(6000).getInfo()
        for f in info["features"]:
            c = f["geometry"]["coordinates"]
            ring = c[0] if f["geometry"]["type"] == "Polygon" else c[0][0]
            cx = sum(p[0] for p in ring) / len(ring)
            cy = sum(p[1] for p in ring) / len(ring)
            if qb[0] <= cx < qb[2] and qb[1] <= cy < qb[3]:
                out.append({"ring": ring, "conf": f["properties"].get("confidence")})
    return out


def gedi_samples(bbox, n=5000):
    """Quality GEDI L2A shots in bbox with rh98, ground elevation and context."""
    E = ee()
    region = E.Geometry.Rectangle(list(bbox))

    def qmask(im):
        return im.updateMask(im.select("quality_flag").eq(1)
                             .And(im.select("degrade_flag").eq(0))
                             .And(im.select("sensitivity").gte(0.95)))
    gedi = (E.ImageCollection("LARSE/GEDI/GEDI02_A_002_MONTHLY").filterBounds(region)
            .map(qmask).select(["rh98", "elev_lowestmode", "num_detectedmodes"]).mosaic())
    ob = (E.ImageCollection("GOOGLE/Research/open-buildings-temporal/v1")
          .filter(E.Filter.calendarRange(2023, 2023, "year")).filterBounds(region).mosaic())
    ob_h = ob.select("building_height").updateMask(ob.select("building_presence").gte(0.5)).unmask(0)
    # GEDI footprint is ~25 m: compare with the max/mean OB height within 12.5 m.
    k = E.Kernel.circle(12.5, "meters")
    ob_max = ob_h.reduceNeighborhood(E.Reducer.max(), k).rename("ob_max")
    ob_mean = ob_h.reduceNeighborhood(E.Reducer.mean(), k).rename("ob_mean")
    wc = E.ImageCollection("ESA/WorldCover/v200").first()
    built = wc.eq(50).reduceNeighborhood(E.Reducer.mean(), k).rename("built_frac")
    tree = wc.eq(10).reduceNeighborhood(E.Reducer.mean(), k).rename("tree_frac")
    cop = E.ImageCollection("COPERNICUS/DEM/GLO30").filterBounds(region).select("DEM").mosaic().rename("cop30")
    img = gedi.addBands([ob_max, ob_mean, built, tree, cop])
    fc = img.sample(region=region, scale=25, numPixels=n * 60, seed=7, geometries=True, dropNulls=True).limit(n)
    out = []
    for f in fc.getInfo()["features"]:
        p = f["properties"]
        p["lon"], p["lat"] = f["geometry"]["coordinates"]
        out.append(p)
    return out


def wikidata_buildings():
    q = """SELECT ?b ?bLabel ?h ?fl ?coord (GROUP_CONCAT(DISTINCT ?tl; separator="|") AS ?types) WHERE {
      ?b wdt:P17 wd:Q668; wdt:P625 ?coord.
      {?b p:P2048/psn:P2048/wikibase:quantityAmount ?h} UNION {?b wdt:P1101 ?fl}
      ?b wdt:P31 ?t. ?t rdfs:label ?tl FILTER(lang(?tl)="en")
      SERVICE wikibase:label { bd:serviceParam wikibase:language "en". } }
      GROUP BY ?b ?bLabel ?h ?fl ?coord"""
    url = "https://query.wikidata.org/sparql?format=json&query=" + urllib.parse.quote(q)
    req = urllib.request.Request(url, headers={"User-Agent": "digipin-accuracy-check/0.1"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.load(r)["results"]["bindings"]


_tiles = {}


def terrarium(lat, lon, z=13):
    """App DEM: AWS Terrarium tile elevation (bilinear) at z13, as js/terrain.js."""
    import numpy as np
    from PIL import Image
    n = 2 ** z
    xf = (lon + 180) / 360 * n
    yf = (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n
    tx, ty = int(xf), int(yf)
    key = (z, tx, ty)
    if key not in _tiles:
        p = os.path.join(CACHE, "terrarium", f"{z}_{tx}_{ty}.png")
        if not os.path.exists(p):
            os.makedirs(os.path.dirname(p), exist_ok=True)
            url = f"https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{tx}/{ty}.png"
            for attempt in range(4):
                try:
                    with urllib.request.urlopen(url, timeout=60) as r:
                        data = r.read()
                    break
                except OSError:
                    if attempt == 3:
                        raise
                    import time
                    time.sleep(2 ** attempt)
            with open(p, "wb") as fh:
                fh.write(data)
        a = np.asarray(Image.open(p).convert("RGB")).astype("float64")
        _tiles[key] = a[..., 0] * 256 + a[..., 1] + a[..., 2] / 256 - 32768
    arr = _tiles[key]
    px, py = (xf - tx) * 256 - 0.5, (yf - ty) * 256 - 0.5
    x0, y0 = max(0, min(254, int(math.floor(px)))), max(0, min(254, int(math.floor(py))))
    fx, fy = min(1, max(0, px - x0)), min(1, max(0, py - y0))
    return float(arr[y0, x0] * (1 - fx) * (1 - fy) + arr[y0, x0 + 1] * fx * (1 - fy)
                 + arr[y0 + 1, x0] * (1 - fx) * fy + arr[y0 + 1, x0 + 1] * fx * fy)


_geoid = None


def egm96(lat, lon):
    """EGM96 geoid undulation N (m) at a point (PROJ grid us_nga_egm96_15)."""
    global _geoid
    if _geoid is None:
        import pyproj
        grid = os.path.join(pyproj.datadir.get_user_data_dir(True), "us_nga_egm96_15.tif")
        if not os.path.exists(grid):
            with urllib.request.urlopen("https://cdn.proj.org/us_nga_egm96_15.tif", timeout=120) as r, \
                    open(grid, "wb") as fh:
                fh.write(r.read())
        _geoid = pyproj.Transformer.from_crs("EPSG:4979", "EPSG:4326+5773", always_xy=True)
    _, _, H = _geoid.transform(lon, lat, 0.0)
    if not math.isfinite(H):
        raise RuntimeError("EGM96 grid not applied; check the PROJ data dir")
    return -H   # ellipsoid height 0 -> orthometric -N


# ---------------------------------------------------------------- checks ----
def check_footprints():
    from shapely import wkt as swkt
    from shapely.geometry import Polygon
    from shapely.ops import transform
    from shapely.strtree import STRtree
    res = {}
    for name, (region, bbox) in WINDOWS.items():
        ov = cache_json(f"ov_{name}", lambda: overture(bbox))
        gob = cache_json(f"gob_{name}", lambda: google_ob_polygons(bbox))
        tf = local_xy((bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2)
        to_m = lambda g: transform(lambda x, y, z=None: tf(x, y), g)  # noqa: E731
        # Keep buildings whose centroid is inside an inner window, so edge clips
        # don't count as misses.
        pad = 0.0008
        inner = (bbox[0] + pad, bbox[1] + pad, bbox[2] - pad, bbox[3] - pad)
        inside = lambda g: inner[0] <= g.centroid.x <= inner[2] and inner[1] <= g.centroid.y <= inner[3]  # noqa: E731
        ovg = []
        for b in ov:
            g = swkt.loads(b["wkt"])
            if g.geom_type == "MultiPolygon":
                g = max(g.geoms, key=lambda p: p.area)
            if g.is_valid and not g.is_empty:
                ovg.append((b, g))
        refg = [Polygon(r["ring"]) for r in gob]
        refg = [g for g in refg if g.is_valid]
        ov_m = [to_m(g) for _, g in ovg]
        ref_m = [to_m(g) for g in refg]
        tree_ref, tree_ov = STRtree(ref_m), STRtree(ov_m)
        by_src = {}
        for (b, g), gm in zip(ovg, ov_m):
            if not inside(g) or b["src"] == "Google Open Buildings":
                continue   # the Google-sourced part is not independent of the reference
            best = 0.0
            for j in tree_ref.query(gm):
                r = ref_m[j]
                inter = gm.intersection(r).area
                if inter:
                    iou = inter / gm.union(r).area
                    if iou > best:
                        best, bj = iou, j
            d = by_src.setdefault(b["src"], {"n": 0, "matched": 0, "covered": 0, "iou": [], "off": [],
                                             "dx": [], "dy": [], "area_ratio": []})
            d["n"] += 1
            # Many-to-one: OSM often draws a block or a terrace as one polygon
            # where the ML layer splits it (or the reverse), so also count a
            # building as present if half its area is under reference roofs.
            cov = sum(gm.intersection(ref_m[j]).area for j in tree_ref.query(gm))
            if cov >= 0.5 * gm.area:
                d["covered"] += 1
            if best >= 0.3:
                d["matched"] += 1
                d["iou"].append(best)
                d["off"].append(gm.centroid.distance(ref_m[bj].centroid))
                d["dx"].append(gm.centroid.x - ref_m[bj].centroid.x)
                d["dy"].append(gm.centroid.y - ref_m[bj].centroid.y)
                d["area_ratio"].append(gm.area / ref_m[bj].area)
        # Completeness: share of reference buildings (>= 30 m^2) that overlap any
        # Overture building by >= 30% of their own area.
        n_ref = found = 0
        for g, gm in zip(refg, ref_m):
            if not inside(g) or gm.area < 30:
                continue
            n_ref += 1
            cov = sum(gm.intersection(ov_m[j]).area for j in tree_ov.query(gm))
            if cov >= 0.3 * gm.area:
                found += 1
        srcs = {}
        for s, d in by_src.items():
            srcs[s] = {
                "buildings": d["n"],
                "matched_pct": pct(d["matched"], d["n"]),
                "covered_pct": pct(d["covered"], d["n"]),
                # A shared shift (imagery misregistration in one source) vs scatter.
                "shift_east_m": round(statistics.median(d["dx"]), 2) if d["dx"] else None,
                "shift_north_m": round(statistics.median(d["dy"]), 2) if d["dy"] else None,
                "iou_median": round(statistics.median(d["iou"]), 2) if d["iou"] else None,
                "offset_median_m": round(statistics.median(d["off"]), 2) if d["off"] else None,
                "offset_p90_m": round(sorted(d["off"])[int(0.9 * len(d["off"]))], 2) if d["off"] else None,
                "area_ratio_median": round(statistics.median(d["area_ratio"]), 2) if d["area_ratio"] else None,
            }
        mix = {}
        for b, g in ovg:
            if inside(g):
                mix[b["src"]] = mix.get(b["src"], 0) + 1
        res[name] = {"region": region, "bbox": bbox, "overture_buildings": sum(mix.values()),
                     "overture_sources": mix, "reference_buildings": n_ref,
                     "completeness_pct": pct(found, n_ref), "by_source": srcs}
        print(f"  footprints {name}: {res[name]['completeness_pct']}% complete, {srcs}")
    return res


def app_height(b, region, lat, lon, key):
    """Height the app draws (js/buildings-deck.js featuresToPolygons)."""
    if b.get("height") is not None:
        return max(3.0, float(b["height"])), "overture"
    if b.get("floors") is not None:
        return math.floor(float(b["floors"])) * 3.6, "overture"
    h = cell_height(region, lat, lon)
    if h:
        return max(3.0, h * (0.85 + 0.3 * hash01(key))), "baked"
    return None, "estimate"


def check_heights_osm():
    """Baked L8 grid vs OSM height / building:levels tags (via Overture)."""
    from shapely import wkt as swkt
    res = {}
    for region in CITIES:
        tagged = cache_json(f"ovtag_{region}", lambda: overture(city_bbox(region), tagged_only=True))
        errs, errs_floor, rows = [], [], 0
        for b in tagged:
            if b["src"] != "OpenStreetMap":
                continue
            ref = float(b["height"]) if b["height"] is not None else (
                float(b["floors"]) * 3.3 if b["floors"] is not None else None)
            if not ref or ref < 3 or ref > 400:
                continue
            c = swkt.loads(b["wkt"]).centroid
            h = cell_height(region, c.y, c.x)
            if not h:
                continue
            rows += 1
            errs.append(h - ref)
            if b["height"] is None:
                errs_floor.append(h - ref)
        s = stats(errs)
        s["within_3m_pct"] = pct(sum(1 for e in errs if abs(e) <= 3), len(errs))
        res[region] = {"tagged_osm_buildings": rows, "baked_vs_tags": s,
                       "floors_only": stats(errs_floor)}
        print(f"  heights/osm {region}: {s}")
    return res


def check_heights_gedi():
    """Open Buildings 2.5D height (source raster) and baked grid vs GEDI rh98."""
    res = {}
    for region in CITIES:
        pts = cache_json(f"gedi_{region}", lambda: gedi_samples(city_bbox(region)))
        e_ob, e_baked, n_built = [], [], 0
        for p in pts:
            # Built-up shots with few trees, where rh98 is the roof top.
            if p.get("built_frac", 0) < 0.8 or p.get("tree_frac", 1) > 0.1:
                continue
            if p.get("ob_max", 0) < 2 or p["rh98"] < 2:
                continue
            n_built += 1
            e_ob.append(p["ob_max"] - p["rh98"])
            h = cell_height(region, p["lat"], p["lon"])
            if h:
                e_baked.append(h - p["rh98"])
        res[region] = {"gedi_shots": len(pts), "built_shots": n_built,
                       "ob25d_max_vs_rh98": stats(e_ob), "baked_cell_vs_rh98": stats(e_baked)}
        print(f"  heights/gedi {region}: {res[region]}")
    return res


def check_tall():
    """Wikidata buildings with a published height or floor count."""
    import re
    from shapely import wkt as swkt
    from shapely.geometry import Point
    rows = cache_json("wikidata", wikidata_buildings)
    skip = ("bridge", "statue", "metro station", "dam", "barrage", "inscription", "lighthouse",
            "minaret", "gate", "arch", "fort", "tomb", "mausoleum", "monument", "tower",
            "pillar", "proposed", "stadium", "cricket", "temple", "mosque", "synagogue",
            "clock", "economic zone", "complex", "museum", "hill", "palace")
    by = {}
    for r in rows:
        t = r["types"]["value"].lower()
        if any(k in t for k in skip) and "skyscraper" not in t and "tower block" not in t \
                and "tower building" not in t:
            continue
        m = re.match(r"Point\(([-\d.]+) ([-\d.]+)\)", r["coord"]["value"])
        if not m:
            continue
        lon, lat = float(m[1]), float(m[2])
        name = r["bLabel"]["value"]
        d = by.setdefault(name, {"name": name, "lat": lat, "lon": lon})
        if "h" in r:
            d["h"] = float(r["h"]["value"])
        if "fl" in r:
            d["fl"] = int(float(r["fl"]["value"]))
    out = []
    for d in by.values():
        ref = d.get("h") or (d["fl"] * 3.5 if d.get("fl") else None)
        if not ref or ref < 30:
            continue
        region = None
        for c in CITIES + ["hyderabad", "pune", "ahmedabad", "jaipur", "lucknow", "bhopal"]:
            w, s, e, n = city_bbox(c)
            if w <= d["lon"] <= e and s <= d["lat"] <= n:
                region = c
        if not region:
            continue
        # Wikidata points are often 20-80 m off the tower: take the tallest
        # baked cell and the tallest Overture building within 80 m.
        dl = 80 / 111320
        dx = dl / math.cos(math.radians(d["lat"]))
        win = (d["lon"] - dx, d["lat"] - dl, d["lon"] + dx, d["lat"] + dl)
        g = height_grid(region)
        best_cell = 0
        for i in range(-2, 3):
            for j in range(-2, 3):
                h = cell_height(region, d["lat"] + i * dl / 2, d["lon"] + j * dx / 2)
                best_cell = max(best_cell, h or 0)
        safe = d["name"].replace("/", "_")[:40]
        ov = cache_json(f"ovpt_{safe}", lambda: overture(win))
        pt = Point(d["lon"], d["lat"])
        best_app, src = 0, None
        for b in ov:
            c = swkt.loads(b["wkt"]).centroid
            h, s_ = app_height(b, region, c.y, c.x, f"{c.x:.6f},{c.y:.6f}")
            if h and h > best_app:
                best_app, src = h, s_
        out.append({"name": d["name"], "region": region, "ref_m": round(ref, 1),
                    "ref_kind": "height" if d.get("h") else "floors x 3.5",
                    "baked_max_m": best_cell, "app_max_m": round(best_app, 1), "app_source": src,
                    "baked_err_pct": round(100 * (best_cell - ref) / ref, 1),
                    "app_err_pct": round(100 * (best_app - ref) / ref, 1) if best_app else None})
        print(f"  tall {d['name']}: ref {ref:.0f} baked {best_cell} app {best_app:.0f} ({src})")
    _ = g
    return sorted(out, key=lambda r: -r["ref_m"])


def check_terrain():
    res = {}
    for region in CITIES:
        pts = cache_json(f"gedi_{region}", lambda: gedi_samples(city_bbox(region)))
        e_app, e_cop, n = [], [], 0
        for p in pts:
            # Bare or low ground: rh98 under 3 m means the waveform saw no roof
            # or canopy, so elev_lowestmode is the ground.
            if p["rh98"] >= 3 or p.get("num_detectedmodes", 0) < 1:
                continue
            # Sea and creeks: both sit at the DEM datum and GEDI sees the water
            # surface plus tide, which is not ground.
            if p.get("cop30") is None or p["cop30"] <= 1.0:
                continue
            H = p["elev_lowestmode"] - egm96(p["lat"], p["lon"])
            n += 1
            e_app.append(terrarium(p["lat"], p["lon"]) - H)
            if p.get("cop30") is not None:
                e_cop.append(p["cop30"] - H)
        # Drop gross blunders (cloud/ multipath returns) beyond 50 m.
        e_app = [e for e in e_app if abs(e) < 50]
        e_cop = [e for e in e_cop if abs(e) < 50]
        res[region] = {"ground_shots": n, "app_dem_terrarium": stats(e_app), "copernicus_glo30": stats(e_cop)}
        print(f"  terrain {region}: {res[region]}")
    return res


def coverage():
    """Which height source the app uses for buildings in each window."""
    res = {}
    for name, (region, bbox) in WINDOWS.items():
        ov = cache_json(f"ov_{name}", lambda: overture(bbox))
        cnt = {"overture": 0, "baked": 0, "estimate": 0}
        from shapely import wkt as swkt
        for b in ov:
            c = swkt.loads(b["wkt"]).centroid
            _, s = app_height(b, region, c.y, c.x, f"{c.x:.6f},{c.y:.6f}")
            cnt[s] += 1
        tot = sum(cnt.values())
        res[name] = {k: pct(v, tot) for k, v in cnt.items()}
        res[name]["buildings"] = tot
    return res


def tall_summary(rows):
    """Share of >= 50 m buildings drawn within 20% of their published height."""
    res = {}
    for label, lo, hi in (("30-50 m", 30, 50), (">= 50 m", 50, 1e9), (">= 100 m", 100, 1e9)):
        sel = [r for r in rows if lo <= r["ref_m"] < hi]
        res[label] = {
            "n": len(sel),
            "baked_within_20pct": pct(sum(1 for r in sel if abs(r["baked_err_pct"]) <= 20), len(sel)),
            "app_within_20pct": pct(sum(1 for r in sel if r["app_err_pct"] is not None
                                        and abs(r["app_err_pct"]) <= 20), len(sel)),
            "baked_median_err_pct": round(statistics.median([r["baked_err_pct"] for r in sel]), 1) if sel else None,
        }
    return res


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", choices=["footprints", "heights_osm", "heights_gedi", "tall", "terrain", "coverage"])
    args = ap.parse_args()
    checks = {"footprints": check_footprints, "heights_osm": check_heights_osm,
              "heights_gedi": check_heights_gedi, "tall": check_tall, "terrain": check_terrain,
              "coverage": coverage}
    out = {}
    if os.path.exists(OUT):
        with open(OUT) as fh:
            out = json.load(fh)
    out.update({"targets": TARGETS, "overture_release": OVERTURE_RELEASE,
                "windows": {k: {"region": r, "bbox": b} for k, (r, b) in WINDOWS.items()}})
    for name, fn in checks.items():
        if args.only and args.only != name:
            continue
        print(f"[{name}]")
        out[name] = fn()
        if name == "tall":
            out["tall_summary"] = tall_summary(out["tall"])
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w") as fh:
        json.dump(out, fh, indent=1)
    print("wrote", OUT)


if __name__ == "__main__":
    import urllib.parse  # noqa: F401
    main()
