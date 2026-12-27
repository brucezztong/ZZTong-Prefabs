"""Lake stamps: OpenStreetMap water outlines and the stamp image. No GUI code."""
import json
import math

import numpy as np
from PIL import Image, ImageDraw

import stampcore as core

DETAIL_M = 60000          # wider views than this only ask for big lakes
RING_STEP = 3.0           # pixels between shoreline points
TYPICAL_DROP = 14         # typical ground 44, less water level 30
NOT_LAKES = {"river", "stream", "canal", "ditch", "drain"}


# ---------------------------------------------------------------- map data

def _area_data(lat, lon, width_m):
    """Water outlines covering the square. In a wide view only shores longer
    than a third of its width are asked for, to keep the download sensible."""
    shortest = int(width_m * 0.3) if width_m > DETAIL_M else 0
    wanted = core._bbox(lat, lon, width_m)
    core.CACHE.mkdir(exist_ok=True)
    for cache in core.CACHE.glob("shore*_*.json"):
        parts = cache.stem.split("_")
        limit = int(parts[0][5:])
        s, w, n, e = (float(v) for v in parts[1:])
        covers = s <= wanted[0] and w <= wanted[1] and n >= wanted[2] and e >= wanted[3]
        # usable if it left out nothing we would show now
        if covers and limit <= shortest and (shortest or not limit):
            return json.loads(cache.read_text(encoding="utf-8"))
    s, w, n, e = core._bbox(lat, lon, width_m * (1.2 if shortest else 1.5))
    box = f"({s:.6f},{w:.6f},{n:.6f},{e:.6f})"
    only = f"(if: length() > {shortest})" if shortest else ""
    raw = core._download(f'[out:json][timeout:110];(way["natural"="water"]{box}{only};'
                         f'relation["natural"="water"]{box}{only};);out geom;')
    data = json.loads(raw)
    if "remark" in data and "error" in data["remark"].lower():
        raise RuntimeError("Map server: " + data["remark"])
    (core.CACHE / f"shore{shortest}_{s:.6f}_{w:.6f}_{n:.6f}_{e:.6f}.json").write_bytes(raw)
    return data


def _join(pieces):
    """Join way pieces end to end into rings."""
    pieces = [list(p) for p in pieces if len(p) > 1]
    rings = []
    while pieces:
        ring = pieces.pop()
        while ring[0] != ring[-1]:
            for i, piece in enumerate(pieces):
                if piece[0] == ring[-1]:
                    ring += piece[1:]
                elif piece[-1] == ring[-1]:
                    ring += piece[::-1][1:]
                else:
                    continue
                del pieces[i]
                break
            else:
                break                      # a gap in the map data: close it
        if len(ring) > 3:
            rings.append(ring)
    return rings


def _thin(ring, spacing):
    """Drop points closer together than 'spacing'; big lakes have far too many."""
    kept = [ring[0]]
    for x, y in ring[1:-1]:
        if abs(x - kept[-1][0]) + abs(y - kept[-1][1]) >= spacing:
            kept.append((x, y))
    return kept + [ring[-1]]


def _area(ring):
    x, y = np.array(ring).T
    return abs(float(np.dot(x, np.roll(y, 1)) - np.dot(y, np.roll(x, 1)))) / 2


def fetch_lakes(lat, lon, width_m):
    """Lakes touching the square, largest first:
    {key, name, kind, area_km2, outers: [ring], inners: [ring]} in view pixels."""
    s, w, n, e = core._bbox(lat, lon, width_m)
    data = _area_data(lat, lon, width_m)

    def pixels(geometry):
        return [((p["lon"] - w) / (e - w) * core.SIZE, (n - p["lat"]) / (n - s) * core.SIZE)
                for p in geometry if p]

    lakes = []
    for item in data.get("elements", []):
        tags = item.get("tags", {})
        if tags.get("water") in NOT_LAKES:
            continue
        if item["type"] == "way":
            outers, inners = _join([pixels(item.get("geometry", []))]), []
        else:
            members = item.get("members", [])
            outers = _join([pixels(m.get("geometry", [])) for m in members if m.get("role") != "inner"])
            inners = _join([pixels(m.get("geometry", [])) for m in members if m.get("role") == "inner"])
        if not outers:
            continue
        xs = [x for r in outers for x, _ in r]
        ys = [y for r in outers for _, y in r]
        if max(xs) < 0 or min(xs) > core.SIZE or max(ys) < 0 or min(ys) > core.SIZE \
                or max(max(xs) - min(xs), max(ys) - min(ys)) < 8:
            continue                       # out of view, or too small to pick
        # no finer than the stamp can show, and no specks of islands
        spacing = max(max(xs) - min(xs), max(ys) - min(ys)) / 1500
        outers = [_thin(r, spacing) for r in outers]
        inners = [_thin(r, spacing) for r in inners]
        inners = [r for r in inners if len(r) > 3 and _area(r) > (4 * spacing) ** 2]
        area = sum(map(_area, outers)) - sum(map(_area, inners))
        kind = tags.get("water", "water")
        key = f"{item['type']}:{item['id']}"
        name = tags.get("name:en") or tags.get("name") or f"(unnamed {kind} {item['id']})"
        lakes.append({"key": key, "name": name, "kind": kind, "outers": outers, "inners": inners,
                      "area_km2": max(area, 0) * (width_m / core.SIZE / 1000) ** 2})
    return sorted(lakes, key=lambda g: -g["area_km2"])


def contains(lake, x, y):
    """Is the point in the lake's water (inside a shore, not on an island)?"""
    inside = False
    for ring in lake["outers"] + lake["inners"]:
        for (x0, y0), (x1, y1) in zip(ring, ring[1:] + ring[:1]):
            if (y0 > y) != (y1 > y) and x < x0 + (y - y0) / (y1 - y0) * (x1 - x0):
                inside = not inside
    return inside


def default_selection(lakes):
    """The lake under the middle of the view, else the largest."""
    for lake in lakes:
        if contains(lake, core.SIZE / 2, core.SIZE / 2):
            return [lake["key"]]
    return [lakes[0]["key"]] if lakes else []


# ---------------------------------------------------------------- rendering

def _noise(points, wavelength, seed):
    """Smooth random values in -1..1 (two per point), the same every time."""
    grid = np.random.default_rng(seed).uniform(-1, 1, (64, 64, 2))
    p = points / wavelength
    base = np.floor(p).astype(int)
    f = p - base
    f = f * f * (3 - 2 * f)
    x0, y0 = base[:, 0] % 64, base[:, 1] % 64
    x1, y1 = (x0 + 1) % 64, (y0 + 1) % 64
    fx, fy = f[:, :1], f[:, 1:]
    top = grid[y0, x0] * (1 - fx) + grid[y0, x1] * fx
    bottom = grid[y1, x0] * (1 - fx) + grid[y1, x1] * fx
    return top * (1 - fy) + bottom * fy


def _shoreline(ring, scale, offset, ragged_px):
    """One ring moved into the stamp, evenly spaced, and roughened."""
    points = np.array(ring + ring[:1]) * scale + offset
    along = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(points, axis=0).T))])
    count = max(int(along[-1] / RING_STEP), 8)
    at = np.linspace(0, along[-1], count, endpoint=False)
    points = np.stack([np.interp(at, along, points[:, i]) for i in (0, 1)], axis=1)
    if ragged_px:
        points = points + ragged_px * (0.7 * _noise(points, 22.0, 1) + 0.3 * _noise(points, 8.0, 2))
    ring = [tuple(map(float, p)) for p in points]
    return ring + ring[:1]


def _mask(rings):
    image = Image.new("1", (core.SIZE, core.SIZE))
    draw = ImageDraw.Draw(image)
    for ring in rings:
        draw.polygon(ring, fill=1)
    return np.array(image, dtype=bool)


def fit(lakes, shape):
    """(scale, offset) that gives the chosen lakes the wanted size, centred."""
    points = np.array([p for g in lakes for r in g["outers"] for p in r])
    low, high = points.min(axis=0), points.max(axis=0)
    spare = shape["ragged"] + waterline(shape) + (shape["lip_width"] if shape["lip_height"] else 0)
    room = core.SIZE - 2 * core.EDGE_MARGIN - 2 * spare / core.BLOCKS_PER_PIXEL
    scale = min(shape["size"] / core.BLOCKS_PER_PIXEL, room) / max(high - low)
    return scale, core.SIZE / 2 - (low + high) / 2 * scale


def shore_cut(inward, shape):
    """Blocks cut below the ground 'inward' blocks out from the shore."""
    t = np.clip(inward / shape["shore_width"], 0, 1)
    r = shape["roundness"]
    return shape["depth"] * ((1 - r) * t + r * t * t * (3 - 2 * t))


def shore_distance(drop, shape):
    """How far down the shore (blocks from the top) the cut reaches 'drop'."""
    inward = np.linspace(0, shape["shore_width"], 401)
    return float(np.interp(drop, shore_cut(inward, shape), inward))


def waterline(shape):
    """Width of bank outside the map's outline, so that the outline is the
    water's edge on typical ground."""
    return shore_distance(TYPICAL_DROP, shape)


def island_cut(onto, shape):
    """Cut around an island; 'onto' is blocks inland from its water's edge
    (negative out in the water). It climbs to full ground over 'island_rise'."""
    bank = waterline(shape)
    edge = float(shore_cut(bank, shape))
    t = np.clip(onto / shape["island_rise"], 0, 1)
    land = edge * (1 - t * t * (3 - 2 * t))
    return np.where(onto >= 0, land, shore_cut(bank - onto, shape))


def render_lake(lakes, shape):
    scale, offset = fit(lakes, shape)
    ragged = shape["ragged"] / core.BLOCKS_PER_PIXEL
    outers = [_shoreline(r, scale, offset, ragged) for g in lakes for r in g["outers"]]
    inners = [_shoreline(r, scale, offset, ragged) for g in lakes for r in g["inners"]] \
        if shape["islands"] else []
    land_around = _mask(outers)
    
    lip = shape["lip_height"]
    bank = waterline(shape)
    grow = shape["island_grow"]
    reach = max(shape["shore_width"] - bank,
                bank + (shape["lip_width"] if lip else 0)) / core.BLOCKS_PER_PIXEL
    blocks = core._distance_to_lines(outers, reach + 2) * core.BLOCKS_PER_PIXEL
    # distance in from the top of the bank: the map's outline is 'bank' down it
    cut = shore_cut(np.where(land_around, bank + blocks, bank - blocks), shape)

    if inners:
        reach = (max(shape["shore_width"], shape["island_rise"]) + grow) / core.BLOCKS_PER_PIXEL
        d = core._distance_to_lines(inners, reach + 2) * core.BLOCKS_PER_PIXEL
        onto = np.where(_mask(inners), d, -d) + grow      # >= 0 on the enlarged island
        cut = np.minimum(cut, island_cut(onto, shape))

    edge = 35 - core.BANK_RED
    red, alpha = core.encode_cut(cut)
    blue = np.where(cut >= edge, core.WATER_BLUE, 0)
    if lip:                                # raised bank, outside the lake only
        across = np.clip((blocks - bank) / shape["lip_width"], 0, 1)
        raised = np.where(land_around, 0.0, lip * np.sin(np.pi * across) ** 2)
        on_lip = raised > 0
        red[on_lip] = core.LIP_RED
        alpha[on_lip] = raised[on_lip] / (core.LIP_RED - 35) * 255
    rgba = np.dstack([red, np.zeros_like(red), blue, alpha])
    return Image.fromarray(rgba.round().astype(np.uint8), "RGBA")
