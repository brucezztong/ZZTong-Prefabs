"""Terrain stamps (plains, hills, mountains), made from noise. No GUI code.

The game's terrain stamps hold the maximum height everywhere and put the whole
shape in the strength, and they need more steps than a PNG has, so these are
written as the game's own .raw: 512 x 512 x (height, strength, water), 16 bits.
"""
import heapq
import math

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

import stampcore as core

# about how many blocks one stamp pixel becomes, from the game's size settings
BLOCKS_PER_PIXEL = {"plains": 1.0, "hills": 1.3, "mountains": 1.45}
FULL = 255 - 35          # blocks above flat ground that full strength reaches
STYLES = {"plains": ("Gentle", "Lumpy"),
          "hills": ("Rolling hills", "Ridges", "Buttes", "Dunes"),
          "mountains": ("Peaks", "Range", "Mesas")}


def _value_noise(x, y, random):
    """Smooth noise from 0 to 1, one feature to each unit of x and y."""
    table = random.random((256, 256))
    xi, yi = np.floor(x).astype(int), np.floor(y).astype(int)
    fx, fy = x - xi, y - yi
    fx = fx * fx * fx * (fx * (fx * 6 - 15) + 10)
    fy = fy * fy * fy * (fy * (fy * 6 - 15) + 10)
    x0, x1, y0, y1 = xi % 256, (xi + 1) % 256, yi % 256, (yi + 1) % 256
    top = table[y0, x0] * (1 - fx) + table[y0, x1] * fx
    bottom = table[y1, x0] * (1 - fx) + table[y1, x1] * fx
    return top * (1 - fy) + bottom * fy


def _fractal(x, y, random, octaves, gain, ridged=False):
    """Layers of noise, each half the size of the one before."""
    total, weight, amount = np.zeros_like(x), 0.0, 1.0
    for level in range(octaves):
        turn = 0.6 + level * 1.1               # turned, so no grid shows
        u = (x * math.cos(turn) - y * math.sin(turn)) * 2 ** level
        v = (x * math.sin(turn) + y * math.cos(turn)) * 2 ** level
        n = _value_noise(u, v, random)
        if ridged:
            n = (1 - np.abs(2 * n - 1)) ** 2
        total += amount * n
        weight += amount
        amount *= gain
    return total / weight


def _smooth(t):
    t = np.clip(t, 0, 1)
    return t * t * (3 - 2 * t)


def _covered(n, cover):
    """0 to 1: only the highest 'cover' percent of the noise stands up."""
    floor = np.percentile(n, 100 - cover)
    return np.clip((n - floor) / max(n.max() - floor, 1e-9), 0, 1)


def _edge(fade):
    """1 inside, falling to 0 around a rounded square."""
    half = core.SIZE / 2 - core.EDGE_MARGIN
    corner = 150.0
    y, x = np.mgrid[0:core.SIZE, 0:core.SIZE] + 0.5 - core.SIZE / 2
    qx, qy = np.abs(x) - (half - corner), np.abs(y) - (half - corner)
    outside = np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) - corner
    inward = -(outside + np.minimum(np.maximum(qx, qy), 0))
    return _smooth(inward / fade)


def heights(kind, shape):
    """Blocks above the ground, for each pixel."""
    random = np.random.default_rng(int(shape["seed"]))
    style = STYLES[kind][int(shape["style"])]
    cell = max(shape["size"] / BLOCKS_PER_PIXEL[kind], 4)      # feature size in pixels
    y, x = (np.mgrid[0:core.SIZE, 0:core.SIZE] + 0.5) / cell
    gain = 0.25 + 0.4 * shape["rough"] / 100
    cover, steep = shape["cover"], shape["steep"] / 100
    fine = _fractal(x * 6, y * 6, random, 3, 0.6) - 0.5        # small bumps

    if style in ("Gentle", "Rolling hills"):
        h = _covered(_fractal(x, y, random, 4, gain), cover)
    elif style == "Lumpy":
        h = _covered(_fractal(x, y, random, 6, 0.55 + 0.3 * shape["rough"] / 100), cover)
    elif style == "Ridges":
        lift = _covered(_fractal(x / 2, y / 2, random, 2, 0.5), cover)
        h = _fractal(x, y, random, 5, gain, ridged=True) * _smooth(lift * 2.5)
    elif style in ("Buttes", "Mesas"):
        n = _fractal(x, y, random, 4, gain)
        n = n + 0.05 * shape["rough"] / 100 * fine              # ragged outlines
        floor = np.percentile(n, 100 - min(cover, 70))
        width = (n.max() - n.min()) * (0.01 + 0.2 * (1 - steep))
        side = _smooth((n - floor) / width)
        upper = _smooth((n - np.percentile(n, 100 - cover / 4)) / width)   # a second step
        h = 0.7 * side + 0.3 * upper + 0.04 * side * fine
    elif style == "Dunes":
        turn = random.uniform(0, math.pi)
        warp = _fractal(x / 2, y / 2, random, 3, 0.5) * 2.5
        along = x * math.cos(turn) + y * math.sin(turn) + warp
        phase = along % 1.0
        wave = np.where(phase < 0.75, _smooth(phase / 0.75), _smooth((1 - phase) / 0.25))
        h = wave * _smooth(_covered(_fractal(x / 2, y / 2, random, 2, 0.5), cover) * 3)
    else:                                                       # Peaks and Range
        span = core.SIZE * BLOCKS_PER_PIXEL[kind] / max(shape["size"], 1)
        u, v = x - span / 2 - 0.5 / cell, y - span / 2 - 0.5 / cell
        u, v = u / span * 2, v / span * 2                       # -1 to 1 over the stamp
        u = u + 0.35 * (_fractal(x / 2, y / 2, random, 3, 0.5) - 0.5)
        v = v + 0.35 * (_fractal(x / 2, y / 2, random, 3, 0.5) - 0.5)
        if style == "Range":
            turn = random.uniform(0, math.pi)
            a = u * math.cos(turn) + v * math.sin(turn)
            b = v * math.cos(turn) - u * math.sin(turn)
            away = np.hypot(a, b / 0.45) + 0.5 * (_fractal(x, y, random, 3, 0.5) - 0.5)
        else:
            away = np.hypot(u, v) + 0.4 * (_fractal(x, y, random, 3, 0.5) - 0.5)
        mass = _smooth((0.3 + cover / 100 - away) / (0.3 + cover / 100))
        crags = _fractal(x, y, random, 6, gain, ridged=True)
        h = mass * (0.35 + 0.65 * crags) + 0.02 * mass * fine

    h = np.clip(h, 0, None) * _edge(shape["edge"])
    h = h / max(h.max(), 1e-9) * shape["height"]
    if style in ("Buttes", "Mesas"):
        h = _drain(h, BLOCKS_PER_PIXEL[kind], random)
    return h + _bumps(kind, shape)


NEAR = ((1, 0, 1.0), (-1, 0, 1.0), (0, 1, 1.0), (0, -1, 1.0),
        (1, 1, 1.4), (1, -1, 1.4), (-1, 1, 1.4), (-1, -1, 1.4))
DEEP = 4.0                # blocks: a hollow shallower than this can be left


def _filled(h):
    """The level water would stand at in each cell if it could not sink in."""
    side = len(h)
    level = h.copy()
    done = np.zeros(h.shape, bool)
    queue = []
    for i in range(side):
        for y, x in ((0, i), (side - 1, i), (i, 0), (i, side - 1)):
            if not done[y, x]:
                done[y, x] = True
                queue.append((level[y, x], y, x))
    heapq.heapify(queue)
    while queue:
        water, y, x = heapq.heappop(queue)
        for dy, dx, _ in NEAR[:4]:
            v, u = y + dy, x + dx
            if 0 <= v < side and 0 <= u < side and not done[v, u]:
                done[v, u] = True
                level[v, u] = max(h[v, u], water)
                heapq.heappush(queue, (level[v, u], v, u))
    return level


def _way_out(h, level, start, wander):
    """The easiest route from the bottom of a hollow to ground that drains."""
    side, bottom = len(h), h[start]
    best, came, queue = {start: 0.0}, {}, [(0.0, start)]
    while queue:
        cost, at = heapq.heappop(queue)
        if cost > best[at]:
            continue
        if h[at] <= bottom + 0.5 and level[at] <= bottom + 0.5 and at != start:
            route = [at]
            while route[-1] != start:
                route.append(came[route[-1]])
            return route
        for dy, dx, length in NEAR:
            to = (at[0] + dy, at[1] + dx)
            if 0 <= to[0] < side and 0 <= to[1] < side:
                # thin walls are cheaper to cut; the noise makes the route wind
                total = cost + length * (wander[to] + max(h[to] - bottom, 0) * 0.15)
                if total < best.get(to, 1e18):
                    best[to], came[to] = total, at
                    heapq.heappush(queue, (total, to))
    return None


def _channel(route, scale, random):
    """A winding, uneven gorge (0 to 1) along a route of coarse cells."""
    points = np.array(route, float) * 4 + 2
    for _ in range(12):                                  # take the corners off
        points[1:-1] = (points[:-2] + 2 * points[1:-1] + points[2:]) / 4
    along = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(points, axis=0).T))])
    at = np.arange(0, along[-1] + 1, 2.0)
    ys, xs = np.interp(at, along, points[:, 0]), np.interp(at, along, points[:, 1])

    def wobble(spacing):                                 # smooth noise from -1 to 1
        knots = random.uniform(-1, 1, int(at[-1] / spacing) + 3)
        return np.interp(at / spacing, np.arange(len(knots)), knots)

    ease = np.minimum(1, np.minimum(at, at[-1] - at) / 20)       # ends stay put
    ys, xs = ys + 9 * wobble(22) * ease, xs + 9 * wobble(22) * ease
    radius = (6 + 2.5 * wobble(30)) / scale
    mask = Image.new("L", (core.SIZE, core.SIZE), 0)
    draw = ImageDraw.Draw(mask)
    for y, x, r in zip(ys, xs, radius):
        draw.ellipse([x - r, y - r, x + r, y + r], fill=255)
    mask = np.asarray(mask).astype(float) / 255
    # ragged walls: look up each pixel a little to one side
    y, x = np.mgrid[0:core.SIZE, 0:core.SIZE]
    dy = (_fractal((x + 0.5) / 18, (y + 0.5) / 18, random, 3, 0.6) - 0.5) * 16
    dx = (_fractal((y + 0.5) / 18, (x + 0.5) / 18, random, 3, 0.6) - 0.5) * 16
    mask = mask[np.clip(np.round(y + dy), 0, core.SIZE - 1).astype(int),
                np.clip(np.round(x + dx), 0, core.SIZE - 1).astype(int)]
    soft = Image.fromarray((mask * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(1.5))
    return np.asarray(soft).astype(float) / 255


def _drain(h, scale, random):
    """Give every enclosed hollow an outlet, as the water that cut it would have."""
    step = 4                                      # look for routes on a coarser grid
    blocks = (core.SIZE // step, step, core.SIZE // step, step)
    y, x = (np.mgrid[0:blocks[0], 0:blocks[0]] + 0.5) / 7
    wander = 0.2 + 4 * _fractal(x, y, random, 3, 0.6) ** 2
    for _ in range(40):
        small = h.reshape(blocks).mean(axis=(1, 3))
        level = _filled(small)
        hollow = level - small > DEEP
        if not hollow.any():
            break
        depth = np.where(hollow, level - small, 0)
        start = tuple(int(v) for v in np.unravel_index(depth.argmax(), depth.shape))
        route = _way_out(small, level, start, wander)
        if not route:
            break
        blend = _channel(route, scale, random)
        h = h * (1 - blend) + np.minimum(h, small[start]) * blend
    return h


def _bumps(kind, shape):
    """A few lone, steep bumps to add on top, placed by the seed."""
    out = np.zeros((core.SIZE, core.SIZE))
    count = int(round(shape.get("bumps", 0)))
    if not count:
        return out
    random = np.random.default_rng([int(shape["seed"]), 7])     # leaves the terrain as it was
    radius = max(shape["bump_width"] / BLOCKS_PER_PIXEL[kind] / 2, 3)
    y, x = np.mgrid[0:core.SIZE, 0:core.SIZE] + 0.5
    ragged = _fractal(x / radius, y / radius, random, 3, 0.5) - 0.5
    margin = core.EDGE_MARGIN + shape["edge"] * 0.7 + radius * 1.3      # clear of the fade
    margin = min(margin, core.SIZE * 0.35)
    places = []
    for _ in range(500):
        spot = random.uniform(margin, core.SIZE - margin, 2)
        if all(math.dist(spot, other) > radius * 4 for other in places):
            places.append(spot)
            away = np.hypot(x - spot[0], y - spot[1]) + radius * 0.6 * ragged
            out = np.maximum(out, _smooth((radius - away) / (radius * 0.7)))
            if len(places) == count:
                break
    return out * shape["bump_height"]


def write(path, h):
    raw = np.zeros((core.SIZE, core.SIZE, 3), "<u2")
    raw[..., 0] = 65535
    raw[..., 1] = np.round(np.clip(h / FULL, 0, 1) * 65535)
    raw.tofile(path)


def picture(h):
    """The stamp on flat ground: lit from the north-west, higher is paler."""
    dy, dx = np.gradient(h)
    scale = max(float(h.max()), 30.0)
    light = 95 * np.tanh((dx + dy) * (1.3 if scale > 40 else 2.5))
    shade = 125 + 60 * h / scale + light
    img = np.dstack([shade, shade, shade])
    return Image.fromarray(img.clip(0, 255).astype(np.uint8))
