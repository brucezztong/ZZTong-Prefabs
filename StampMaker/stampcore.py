"""StampMaker core: map URLs, OpenStreetMap waterways and river stamp images.

No GUI code here, so it can be tested and reused on its own.
Stamp rules are recorded in 7D2D-POIs/Stamps.md.
"""
import json
import math
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
CACHE = HERE / "cache"
LIST_FILE = HERE / "stampmaker.json"

SIZE = 512
# A water stamp covers pixels x random(1..2) x 1.4 blocks; this is the middle.
BLOCKS_PER_PIXEL = 2.1
BANK_RED = 32          # as the game's river_01: 3 blocks below ground at the edge
WATER_BLUE = 29
LIP_RED = 43           # 8 blocks up, the tallest lip
EDGE_MARGIN = 8        # pixels kept empty around the image
EDGE_TAPER = 36        # pixels over which a river fades out near the edge

OVERPASS = "https://overpass-api.de/api/interpreter"
USER_AGENT = "StampMaker/1.0"

# Cross-section of a river, in blocks. These copy the game's river_01.
GAME_RIVER = {"top_width": 140, "bed_width": 38, "depth": 21, "roundness": 1.0,
              "lip_height": 0, "lip_width": 30}
# The lake settings. The game's lake_01 is about 15 deep with a 125 block shore,
# lake_02 about 21 deep with 90; both are about 950 blocks across.
GAME_LAKE = {"size": 900, "depth": 21, "shore_width": 90, "roundness": 1.0,
             "ragged": 0, "islands": 1, "lip_height": 0, "lip_width": 30,
             "island_grow": 8, "island_rise": 12}
GAME_LAKES = {"lake_01": dict(GAME_LAKE, depth=15, shore_width=125, size=950),
              "lake_02": dict(GAME_LAKE, size=930)}
# The game's canyon_01 is up to 32 blocks deep, with no water.
CANYON = {"depth": 30, "rise": 0, "share": 40, "smooth": 4, "edge": 80,
          "tilt": 1, "water": 0, "invert": 0}
# The game's crater_01 is a cluster of bowls up to 14 deep with low rims.
CRATER = {"count": 9, "largest": 240, "smallest": 60, "depth": 16, "rim": 3,
          "floor": 10, "rough": 40, "peak": 0, "seed": 1, "spread": 100}
# Terrain stamps: made from noise, written as .raw, named for a biome or for all.
TERRAIN = ("plains", "hills", "mountains")
GENERATED = ("crater",) + TERRAIN          # no map, nothing to download
BIOMES = (("Any", ""), ("Forest", "forest"), ("Burnt forest", "burntForest"),
          ("Desert", "desert"), ("Snow", "snow"), ("Wasteland", "wasteland"))
_TERRAIN = {"style": 0, "cover": 100, "rough": 50, "steep": 80, "edge": 60, "seed": 1, "biome": 0}
_BUMPS = {"bumps": 0, "bump_height": 15, "bump_width": 20}     # plains and hills only
PLAINS = dict(_TERRAIN, height=10, size=120, **_BUMPS)
HILLS = dict(_TERRAIN, height=18, size=170, cover=55, **_BUMPS)
MOUNTAINS = dict(_TERRAIN, height=110, size=260, cover=55)
_TERRAIN_LIMITS = {"cover": (5, 100), "rough": (0, 100), "steep": (0, 100), "edge": (10, 200),
                   "seed": (0, 99999), "biome": (0, 5)}
DEFAULTS = {"river": GAME_RIVER, "lake": dict(GAME_LAKE, depth=24, shore_width=60),
            "canyon": CANYON, "crater": CRATER,
            "plains": PLAINS, "hills": HILLS, "mountains": MOUNTAINS}
_BUMP_LIMITS = {"bumps": (0, 5), "bump_height": (3, 40), "bump_width": (8, 80)}
LIMITS = {
    "plains": dict(_TERRAIN_LIMITS, **_BUMP_LIMITS, style=(0, 1), height=(2, 30), size=(30, 400)),
    "hills": dict(_TERRAIN_LIMITS, **_BUMP_LIMITS, style=(0, 3), height=(4, 80), size=(40, 500)),
    "mountains": dict(_TERRAIN_LIMITS, style=(0, 2), height=(20, 200), size=(60, 700)),
    "crater": {"count": (1, 300), "largest": (20, 600), "smallest": (10, 400), "depth": (3, 34),
               "rim": (0, 10), "floor": (0, 80), "rough": (0, 100), "peak": (0, 1),
               "seed": (0, 99999), "spread": (15, 100)},
    "canyon": {"depth": (4, 34), "rise": (0, 60), "share": (5, 95), "smooth": (0, 30),
               "edge": (10, 250), "tilt": (0, 1), "water": (0, 1), "invert": (0, 1)},
    "river": {"top_width": (8, 300), "bed_width": (0, 299), "depth": (4, 34),
              "roundness": (0, 1), "lip_height": (0, 8), "lip_width": (8, 80)},
    "lake": {"size": (150, 1000), "depth": (4, 34), "shore_width": (8, 200),
             "roundness": (0, 1), "ragged": (0, 40), "islands": (0, 1),
             "island_grow": (0, 40), "island_rise": (4, 60),
             "lip_height": (0, 8), "lip_width": (8, 80)},
}

# (name, what it is used for, the credit, address). Add each new data source here.
CREDITS = (
    ("OpenStreetMap", "The river and lake outlines in the stamps.",
     "\u00a9 OpenStreetMap contributors. Data available under the Open Database License.",
     "https://www.openstreetmap.org/copyright"),
    ("Overpass API", "The service StampMaker asks for OpenStreetMap data.",
     "Run by volunteers and supported by the OpenStreetMap community.",
     "https://overpass-api.de"),
    ("OpenTopoMap", "The map used to browse for places. None of its data is in the stamps.",
     "Map data \u00a9 OpenStreetMap contributors, SRTM. Map style \u00a9 OpenTopoMap (CC-BY-SA).",
     "https://opentopomap.org/about"),
    ("Terrain Tiles (Mapzen, hosted by AWS)", "The heights in the canyon stamps.",
     "ArcticDEM terrain data DEM(s) were created from DigitalGlobe, Inc., imagery and funded "
     "under National Science Foundation awards 1043681, 1559691, and 1542736; Australia terrain "
     "data \u00a9 Commonwealth of Australia (Geoscience Australia) 2017; Austria terrain data "
     "\u00a9 offene Daten \u00d6sterreichs \u2013 Digitales Gel\u00e4ndemodell (DGM) "
     "\u00d6sterreich; Canada terrain data contains information licensed under the Open "
     "Government Licence \u2013 Canada; Europe terrain data produced using Copernicus data and "
     "information funded by the European Union - EU-DEM layers; Global ETOPO1 terrain data U.S. "
     "National Oceanic and Atmospheric Administration; Mexico terrain data source: INEGI, "
     "Continental relief, 2016; New Zealand terrain data Copyright 2011 Crown copyright (c) Land "
     "Information New Zealand and the New Zealand Government (All rights reserved); Norway "
     "terrain data \u00a9 Kartverket; United Kingdom terrain data \u00a9 Environment Agency "
     "copyright and/or database right 2015. All rights reserved; United States 3DEP (formerly "
     "NED) and global GMTED2010 and SRTM terrain data courtesy of the U.S. Geological Survey.",
     "https://github.com/tilezen/joerd/blob/master/docs/attribution.md"),
)


def credits_text():
    lines = ["Credits for StampMaker and the stamps made with it", ""]
    for name, use, credit, address in CREDITS:
        lines += [name, "  " + use, "  " + credit, "  " + address, ""]
    return "\n".join(lines)


# ---------------------------------------------------------------- map URLs

def parse_map_url(url):
    """Return (zoom, lat, lon) from an OpenTopoMap or OpenStreetMap address."""
    m = re.search(r"#map=([\d.]+)/(-?[\d.]+)/(-?[\d.]+)", url)
    if not m:
        raise ValueError("The address has no '#map=zoom/latitude/longitude' part.")
    zoom, lat, lon = (float(g) for g in m.groups())
    lon = (lon + 180) % 360 - 180       # the web map counts on past the date line
    if not -85 <= lat <= 85:
        raise ValueError("Latitude is out of range.")
    return zoom, lat, lon


def default_width_m(zoom, lat):
    """Ground width of a 512 pixel square at this zoom."""
    return 156543.03 * math.cos(math.radians(lat)) / 2 ** zoom * SIZE


# ---------------------------------------------------------------- waterways

def _bbox(lat, lon, width_m):
    dlat = width_m / 2 / 111320
    dlon = dlat / math.cos(math.radians(lat))
    return lat - dlat, lon - dlon, lat + dlat, lon + dlon


def _download(query):
    """Ask the map server, waiting and retrying if it says it is busy."""
    request = urllib.request.Request(
        OVERPASS,
        data=urllib.parse.urlencode({"data": query}).encode(),
        headers={"User-Agent": USER_AGENT})
    for pause in (5, 15, None):
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                return response.read()
        except urllib.error.HTTPError as error:
            if error.code not in (429, 504):
                raise
            if pause is None:
                raise RuntimeError(
                    "The OpenStreetMap server is busy or limiting requests. "
                    "Wait a minute, then press Find waterways.") from error
            time.sleep(pause)


def _area_data(lat, lon, width_m):
    """OpenStreetMap data covering the square. A wider area than asked for is
    downloaded and kept, so moving around nearby needs no new request."""
    if width_m > 250000:
        tier, kinds = 3, "river"
    elif width_m > 40000:
        tier, kinds = 2, "river|canal"
    else:
        tier, kinds = 1, "river|stream|canal"
    wanted = _bbox(lat, lon, width_m)
    CACHE.mkdir(exist_ok=True)
    for cache in CACHE.glob(f"area{tier}_*.json"):
        s, w, n, e = (float(v) for v in cache.stem.split("_")[1:])
        if s <= wanted[0] and w <= wanted[1] and n >= wanted[2] and e >= wanted[3]:
            return json.loads(cache.read_text(encoding="utf-8"))

    s, w, n, e = _bbox(lat, lon, width_m * (2.5 if tier == 1 else 1.5))
    raw = _download(f'[out:json][timeout:90];way["waterway"~"^({kinds})$"]'
                    f"({s:.6f},{w:.6f},{n:.6f},{e:.6f});out geom;")
    data = json.loads(raw)
    if "remark" in data and "error" in data["remark"].lower():
        raise RuntimeError("Map server: " + data["remark"])
    (CACHE / f"area{tier}_{s:.6f}_{w:.6f}_{n:.6f}_{e:.6f}.json").write_bytes(raw)
    return data


def fetch_waterways(lat, lon, width_m):
    """Waterways in the square, as a list of groups:
    {key, name, kind, length_km, lines: [[(x, y), ...]]}
    with x and y in image pixels."""
    s, w, n, e = _bbox(lat, lon, width_m)
    data = _area_data(lat, lon, width_m)

    groups = {}
    for way in data.get("elements", []):
        geometry = way.get("geometry")
        if not geometry:
            continue
        tags = way.get("tags", {})
        name = tags.get("name:en") or tags.get("name")
        kind = tags.get("waterway", "waterway")
        key = f"name:{name}" if name else f"way:{way['id']}"
        group = groups.setdefault(key, {
            "key": key, "name": name or f"(unnamed {kind} {way['id']})",
            "kind": kind, "length_km": 0.0, "lines": []})
        line = [((p["lon"] - w) / (e - w) * SIZE, (n - p["lat"]) / (n - s) * SIZE)
                for p in geometry]
        for (x0, y0), (x1, y1) in zip(line, line[1:]):
            if 0 <= (x0 + x1) / 2 <= SIZE and 0 <= (y0 + y1) / 2 <= SIZE:
                group["length_km"] += math.hypot(x1 - x0, y1 - y0) * width_m / SIZE / 1000
        group["lines"].append(line)
    named_first = lambda g: (g["key"].startswith("way:"), -g["length_km"])
    return sorted((g for g in groups.values() if g["length_km"] > 0), key=named_first)


def default_selection(groups):
    """The longest named river, or failing that the longest waterway."""
    if not groups:
        return []
    rivers = [g for g in groups if g["kind"] == "river"] or groups
    return [max(rivers, key=lambda g: g["length_km"])["key"]]


# ---------------------------------------------------------------- rendering

def _distance_to_lines(lines, reach):
    """Distance in pixels from each pixel to the nearest line, up to 'reach'."""
    dist = np.full((SIZE, SIZE), np.inf)
    for line in lines:
        for (x0, y0), (x1, y1) in zip(line, line[1:]):
            left = max(int(min(x0, x1) - reach), 0)
            right = min(int(max(x0, x1) + reach) + 2, SIZE)
            top = max(int(min(y0, y1) - reach), 0)
            bottom = min(int(max(y0, y1) + reach) + 2, SIZE)
            if left >= right or top >= bottom:
                continue
            y, x = np.mgrid[top:bottom, left:right]
            dx, dy = x1 - x0, y1 - y0
            length2 = dx * dx + dy * dy or 1e-9
            t = np.clip(((x - x0) * dx + (y - y0) * dy) / length2, 0, 1)
            d = np.hypot(x - (x0 + t * dx), y - (y0 + t * dy))
            window = dist[top:bottom, left:right]
            np.minimum(window, d, out=window)
    return dist


def profile_of(entry):
    """The cross-section of a list entry, converting entries saved before
    the shape could be edited."""
    if entry.get("type") in TERRAIN:
        defaults = DEFAULTS[entry["type"]]
        return {key: entry.get(key, defaults[key]) for key in defaults}
    if entry.get("type") == "crater":
        return {key: entry.get(key, CRATER[key]) for key in CRATER}
    if entry.get("type") == "canyon":
        return {key: entry.get(key, CANYON[key]) for key in CANYON}
    if entry.get("type") == "lake":
        return {key: entry.get(key, GAME_LAKE[key]) for key in GAME_LAKE}
    if "top_width" in entry:
        return {key: entry.get(key, GAME_RIVER[key]) for key in GAME_RIVER}
    width = entry.get("channel_width", 50)
    return {"top_width": width, "bed_width": width / 2,
            "depth": entry.get("bed_depth", 23), "roundness": 1.0,
            "lip_height": 0, "lip_width": 30}


def cut_at(distance, shape):
    """Blocks cut below the ground at 'distance' blocks from the centre line.
    'roundness' 0 gives straight sides, 1 a smooth curve."""
    top = shape["top_width"] / 2
    bed = min(shape["bed_width"] / 2, top - 0.5)
    t = np.clip((top - distance) / (top - bed), 0, 1)
    r = shape["roundness"]
    return shape["depth"] * ((1 - r) * t + r * t * t * (3 - 2 * t))


def lip_at(distance, shape):
    """Blocks the bank is built UP beyond the channel's top edge."""
    height = shape.get("lip_height", 0)
    across = (distance - shape["top_width"] / 2) / shape.get("lip_width", 30)
    return height * np.sin(np.pi * np.clip(across, 0, 1)) ** 2   # eases in and out


def encode_cut(cut):
    """(red, alpha) that press the ground down by 'cut' blocks. Red only holds
    whole blocks and would make terraces, so it is rounded up and alpha (the
    strength) takes off the fraction. The first 3 blocks fade by alpha alone,
    as the game's stamps do."""
    step = np.maximum(np.ceil(cut), 35 - BANK_RED)
    return 35 - step, np.clip(cut / step, 0, 1) * 255


def render_river(lines, shape):
    """RGBA image for a river stamp with the given cross-section."""
    lip = shape.get("lip_height", 0)
    reach = (shape["top_width"] / 2 + (shape.get("lip_width", 30) if lip else 0)) / BLOCKS_PER_PIXEL
    dist = _distance_to_lines(lines, reach + 1)

    y, x = np.mgrid[0:SIZE, 0:SIZE]
    from_edge = np.minimum.reduce([x, y, SIZE - 1 - x, SIZE - 1 - y])
    fade = np.clip((from_edge - EDGE_MARGIN) / EDGE_TAPER, 0, 1)
    cut = cut_at(dist * BLOCKS_PER_PIXEL, shape) * fade

    edge = 35 - BANK_RED
    red, alpha = encode_cut(cut)
    blue = np.where(cut >= edge, WATER_BLUE, 0)
    if lip:
        # Height added is (red - 35) * alpha. Red only holds whole blocks, so
        # hold it at LIP_RED and let alpha give the fine steps.
        raised = lip_at(dist * BLOCKS_PER_PIXEL, shape) * fade
        on_lip = raised > 0
        red[on_lip] = LIP_RED
        alpha[on_lip] = raised[on_lip] / (LIP_RED - 35) * 255
    rgba = np.dstack([red, np.zeros_like(red), blue, alpha])
    return Image.fromarray(rgba.round().astype(np.uint8), "RGBA")


def preview_of_stamp(rgba, ground=35):
    """What the stamp looks like pressed into flat ground of that height."""
    a = np.asarray(rgba).astype(float)
    red, blue, alpha = a[..., 0], a[..., 2], a[..., 3] / 255
    cut = (35 - red) * alpha
    shade = 190 - cut * 5
    img = np.dstack([shade, shade, shade])
    water = (blue > 0) & (cut > ground - 30)
    img[water] = img[water] * [0.25, 0.45, 0.9] + [0, 0, 70]
    return Image.fromarray(img.clip(0, 255).astype(np.uint8))


# ---------------------------------------------------------------- game stamps

GAME_DIR = r"C:\Program Files (x86)\Steam\steamapps\common\7 Days To Die"
STAMP_TYPES = ("river", "lake", "canyon", "crater", "plains", "hills",
               "mountains", "desert_mountains", "land_border",
               "desert_land_border", "water_border")


def game_stamps(data):
    """{name: path} of the game's landscape stamps (read only)."""
    folder = Path(data["game_dir"]) / "Data" / "Stamps"
    found = {}
    for path in sorted(folder.glob("*")):
        kind = re.sub(r"_\d+$", "", path.stem)
        if path.suffix.lower() in (".png", ".raw") and kind in STAMP_TYPES:
            found[path.stem] = path
    return dict(sorted(found.items(), key=lambda i: (STAMP_TYPES.index(
        re.sub(r"_\d+$", "", i[0])), i[0])))


def preview_of_game_stamp(path):
    """(picture, description) of a game stamp pressed into flat ground."""
    if path.suffix.lower() == ".png":
        with Image.open(path) as image:
            a = np.asarray(image.convert("RGBA")).astype(float)
        red, alpha, blue = a[..., 0], a[..., 3] / 255, a[..., 2]
    else:        # .raw: three 16-bit values a pixel (height, strength, water)
        a = np.fromfile(path, "<u2")
        side = math.isqrt(a.size // 3)
        a = a.reshape(side, side, 3).astype(float) / 257
        red, alpha, blue = a[..., 0], a[..., 1] / 255, a[..., 2]
    height = 35 + (red - 35) * alpha
    low, high = float(height.min()), float(height.max())
    up = np.clip((height - 35) / max(high - 35, 40), 0, 1)
    down = np.clip((35 - height) / 30, 0, 1)
    shade = 150 + 105 * up - 110 * down
    img = np.dstack([shade, shade, shade])
    water = (blue > 0) & (height < 30)
    img[water] = img[water] * [0.25, 0.45, 0.9] + [0, 0, 70]
    picture = Image.fromarray(img.clip(0, 255).astype(np.uint8)).resize((SIZE, SIZE))
    return picture, f"height {low:.0f} to {high:.0f} (flat ground is 35)"


# ---------------------------------------------------------------- the list

def load_list():
    if LIST_FILE.exists():
        data = json.loads(LIST_FILE.read_text(encoding="utf-8"))
    else:
        data = {}
    data.setdefault("output_dir", "../Stamps")
    data.setdefault("prefix", "custom")
    data.setdefault("game_dir", GAME_DIR)
    data.setdefault("stamps", [])
    return data


def save_list(data):
    temp = LIST_FILE.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    temp.replace(LIST_FILE)


def output_dir(data):
    path = Path(data["output_dir"])
    return path if path.is_absolute() else (HERE / path).resolve()


def suffix(kind):
    return ".raw" if kind in TERRAIN else ".png"


def stamp_path(data, entry):
    return output_dir(data) / f"{entry['file']}{suffix(entry['type'])}"


def stem_start(kind, biome=0):
    """What a file name of this type and biome has to begin with."""
    word = BIOMES[int(biome)][1] if kind in TERRAIN else ""
    return f"{word}_{kind}" if word else kind


def with_biome(name, kind, biome):
    """'name' with its beginning changed to suit the biome."""
    if kind not in TERRAIN:
        return name
    words = "|".join(word for _, word in BIOMES if word)
    rest = re.sub(rf"^((?:{words})_)?{kind}", "", name)
    return stem_start(kind, biome) + rest


def suggest_name(data, kind, biome=0):
    taken = {s["file"].lower() for s in data["stamps"]}
    folder = output_dir(data)
    number = 1
    while True:
        name = f"{stem_start(kind, biome)}_{data['prefix']}_{number:02d}"
        if name.lower() not in taken and not (folder / f"{name}{suffix(kind)}").exists():
            return name
        number += 1


def name_problem(data, entry, name, biome=0):
    """Why 'name' cannot be used for 'entry' (None if it is fine)."""
    if not re.fullmatch(r"[A-Za-z0-9_]+", name):
        return "Use only letters, numbers and underscores."
    start = stem_start(entry["type"], biome)
    if not name.startswith(start):
        return f"The name must start with '{start}', or the game will not use it."
    for other in data["stamps"]:
        if other is not entry and other.get("id") != entry.get("id") \
                and other["file"].lower() == name.lower():
            return "Another stamp in the list has that name."
    return None


def _shape_signature(entry):
    shape = profile_of(entry)
    if entry.get("type") in TERRAIN:
        del shape["biome"]               # only the file name depends on it
        if shape["style"] == 2 and entry["type"] != "plains":
            shape["outlets"] = 1         # buttes and mesas: rebuild those made before
        if not shape.get("bumps"):       # same image as before there were bumps
            for key in _BUMPS:
                shape.pop(key, None)
        return shape
    shape["heights"] = "fine"            # rebuild images made with whole blocks
    if shape.get("spread") == 100:       # same image as before there was a spread
        del shape["spread"]
    if entry.get("type") in ("canyon", "crater"):
        return shape
    if not shape["lip_height"]:          # no lip: same image as before lips existed
        del shape["lip_height"], shape["lip_width"]
    else:
        shape["lip_style"] = 2       # smoothed: rebuild lips made before
    return shape


def signature(entry):
    """What the image depends on, to tell whether the PNG is out of date."""
    return json.dumps([entry["url"], round(entry["width_m"]), sorted(entry["waterways"]),
                       _shape_signature(entry)], sort_keys=True)


def is_stale(data, entry):
    """True if the PNG is missing or was built from other settings."""
    return (not stamp_path(data, entry).exists()
            or entry.get("built") != signature(entry))


def fetch(kind, lat, lon, width_m):
    """The things of this kind that can be chosen in the square."""
    if kind in TERRAIN:
        return [{"key": "area", "name": kind.title()}]
    if kind == "canyon":
        import canyoncore
        return canyoncore.fetch_terrain(lat, lon, width_m)
    if kind == "crater":                     # made up: nothing to download
        return [{"key": "area", "name": "Craters"}]
    if kind == "lake":
        import lakecore
        return lakecore.fetch_lakes(lat, lon, width_m)
    return fetch_waterways(lat, lon, width_m)


def render(kind, chosen, shape):
    """The stamp image for the chosen waterways, lakes or terrain.
    For plains, hills and mountains it is an array of heights instead."""
    if kind in TERRAIN:
        import terraincore
        return terraincore.heights(kind, shape)
    if kind == "canyon":
        import canyoncore
        return canyoncore.render_canyon(chosen, shape)
    if kind == "crater":
        import cratercore
        return cratercore.render_crater(shape)
    if kind == "lake":
        import lakecore
        return lakecore.render_lake(chosen, shape)
    return render_river([line for g in chosen for line in g["lines"]], shape)


def build_stamp(data, entry):
    """Render one list entry and write its PNG. Returns the path."""
    zoom, lat, lon = parse_map_url(entry["url"])
    groups = fetch(entry["type"], lat, lon, entry["width_m"])
    chosen = [g for g in groups if g["key"] in entry["waterways"]]
    if not chosen:
        raise ValueError("None of the chosen waterways or lakes were found.")
    image = render(entry["type"], chosen, profile_of(entry))
    path = stamp_path(data, entry)
    path.parent.mkdir(parents=True, exist_ok=True)
    if entry["type"] in TERRAIN:
        import terraincore
        terraincore.write(path, image)
    else:
        image.save(path)
    entry["built"] = signature(entry)
    return path


def generate(data, report=lambda text: None):
    """Build every stamp that is unlocked or missing."""
    built = skipped = 0
    failed = []
    for entry in data["stamps"]:
        if entry.get("locked") and stamp_path(data, entry).exists():
            skipped += 1
            continue
        report(f"Generating {entry['file']}...")
        try:
            build_stamp(data, entry)
            built += 1
        except Exception as error:   # keep going; report at the end
            failed.append(f"{entry['file']}: {error}")
    return built, skipped, failed
