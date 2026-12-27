"""Canyon stamps: real elevation (AWS Terrain Tiles) to a stamp image. No GUI code."""
import io
import math
import urllib.request

import numpy as np
from PIL import Image

import stampcore as core

TILE_URL = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"
MAX_ZOOM = 14
CORNER = 120              # pixels: rounding of the faded square's corners


# ---------------------------------------------------------------- elevation

def _tile(z, x, y):
    """One 256 x 256 tile of heights in metres, kept in the cache."""
    core.CACHE.mkdir(exist_ok=True)
    path = core.CACHE / f"terrain_{z}_{x}_{y}.png"
    if not path.exists():
        request = urllib.request.Request(TILE_URL.format(z=z, x=x, y=y),
                                         headers={"User-Agent": core.USER_AGENT})
        with urllib.request.urlopen(request, timeout=60) as response:
            raw = response.read()
        Image.open(io.BytesIO(raw)).verify()       # never cache a broken download
        path.write_bytes(raw)
    with Image.open(path) as image:
        a = np.asarray(image.convert("RGB")).astype(float)
    return a[..., 0] * 256 + a[..., 1] + a[..., 2] / 256 - 32768


def fetch_heights(lat, lon, width_m):
    """Heights in metres over the square, as a 512 x 512 array (north up)."""
    s, w, n, e = core._bbox(lat, lon, width_m)
    fine = 156543.03 * math.cos(math.radians(lat))       # metres per pixel at zoom 0
    z = min(max(math.ceil(math.log2(fine / (width_m / core.SIZE))), 0), MAX_ZOOM)
    count = 2 ** z

    across = w + (np.arange(core.SIZE) + 0.5) / core.SIZE * (e - w)
    down = n - (np.arange(core.SIZE) + 0.5) / core.SIZE * (n - s)
    px = (across + 180) / 360 * count * 256 - 0.5        # Web Mercator pixel places
    py = (1 - np.arcsinh(np.tan(np.radians(down))) / math.pi) / 2 * count * 256 - 0.5

    left, right = int(px.min()) // 256, (int(px.max()) + 1) // 256
    top, bottom = max(int(py.min()) // 256, 0), min((int(py.max()) + 1) // 256, count - 1)
    mosaic = np.vstack([np.hstack([_tile(z, x % count, y) for x in range(left, right + 1)])
                        for y in range(top, bottom + 1)])

    fx = np.clip(px - left * 256, 0, mosaic.shape[1] - 1.001)
    fy = np.clip(py - top * 256, 0, mosaic.shape[0] - 1.001)
    x0, y0 = fx.astype(int), fy.astype(int)
    fx, fy = fx - x0, (fy - y0)[:, None]
    upper = mosaic[y0][:, x0] * (1 - fx) + mosaic[y0][:, x0 + 1] * fx
    lower = mosaic[y0 + 1][:, x0] * (1 - fx) + mosaic[y0 + 1][:, x0 + 1] * fx
    return upper * (1 - fy) + lower * fy


def fetch_terrain(lat, lon, width_m):
    """The one thing that can be chosen for a canyon: the ground in the square."""
    heights = fetch_heights(lat, lon, width_m)
    return [{"key": "area", "name": "Terrain", "heights": heights, "width_m": width_m,
             "low": float(heights.min()), "high": float(heights.max())}]


# ---------------------------------------------------------------- shaping

def _blur(a, radius):
    """Three box blurs: close to a Gaussian, and quick."""
    r = int(round(radius))
    if r < 1:
        return a
    for _ in range(3):
        for axis in (0, 1):
            pad = [(r + 1, r) if i == axis else (0, 0) for i in (0, 1)]
            total = np.cumsum(np.pad(a, pad, mode="edge"), axis=axis)
            size = a.shape[axis]
            a = (total.take(range(2 * r + 1, 2 * r + 1 + size), axis=axis)
                 - total.take(range(size), axis=axis)) / (2 * r + 1)
    return a


def edge_fade(blocks):
    """1 in the middle, easing to 0 along a rounded square inside the image."""
    half = core.SIZE / 2 - core.EDGE_MARGIN
    offset = np.arange(core.SIZE) + 0.5 - core.SIZE / 2
    x, y = np.meshgrid(np.abs(offset), np.abs(offset))
    qx, qy = x - (half - CORNER), y - (half - CORNER)
    inside = np.where((qx > 0) & (qy > 0), CORNER - np.hypot(qx, qy),
                      half - np.maximum(x, y))
    t = np.clip(inside / (blocks / core.BLOCKS_PER_PIXEL), 0, 1)
    return t * t * (3 - 2 * t)


def relief(heights, shape):
    """Blocks to raise (+) or lower (-) the ground, for each pixel."""
    h = heights
    if shape["tilt"]:                          # take out the general slope
        y, x = np.mgrid[0:core.SIZE, 0:core.SIZE] - core.SIZE / 2
        h = h - (x * (x * h).sum() / (x * x).sum() + y * (y * h).sum() / (y * y).sum())
    h = _blur(h, shape["smooth"] / core.BLOCKS_PER_PIXEL / 2)

    low, rim, high = np.percentile(h, [0.5, shape["share"], 99.5])
    below = np.clip((rim - h) / max(rim - low, 1e-6), 0, 1)
    above = np.clip((h - rim) / max(high - rim, 1e-6), 0, 1)
    change = shape["rise"] * above - shape["depth"] * below
    if shape["invert"]:
        change = -change
    return change * edge_fade(shape["edge"])


def encode(change, water):
    """The stamp image for a height change. Red holds whole blocks away from 35
    and alpha takes off the fraction, so slopes do not come out as terraces."""
    size = np.abs(change)
    step = np.maximum(np.ceil(size), 35 - core.BANK_RED)
    red = 35 + np.where(change > 0, step, -step)
    alpha = np.clip(size / step, 0, 1) * 255
    blue = np.where(water & (change <= -3), core.WATER_BLUE, 0)
    rgba = np.dstack([red, np.zeros_like(red), blue, alpha])
    return Image.fromarray(rgba.round().clip(0, 255).astype(np.uint8), "RGBA")


def render_canyon(chosen, shape):
    return encode(relief(chosen[0]["heights"], shape), bool(shape["water"]))


# ---------------------------------------------------------------- pictures

def _shade(height, strength):
    """Light from the north-west."""
    dy, dx = np.gradient(height)
    return np.clip((dx + dy) * strength, -1, 1)


def picture(change, wet, ground=35):
    """The stamp pressed into flat ground, lit so the relief can be read."""
    shade = 165 + 2.2 * change + 70 * _shade(change, 0.35)
    img = np.dstack([shade, shade, shade])
    water = wet & (-change > ground - 30)
    img[water] = img[water] * [0.25, 0.45, 0.9] + [0, 0, 70]
    return Image.fromarray(img.clip(0, 255).astype(np.uint8))


def map_picture(terrain):
    """The real ground as a shaded relief, low green to high brown."""
    h, per_pixel = terrain["heights"], terrain["width_m"] / core.SIZE
    t = (h - h.min()) / max(h.max() - h.min(), 1e-6)
    stops = (0, 0.35, 0.7, 1)
    colours = np.array([(96, 132, 100), (190, 186, 128), (160, 116, 86), (238, 232, 224)])
    img = np.dstack([np.interp(t, stops, colours[:, i]) for i in range(3)])
    img += 90 * _shade(h / per_pixel, 0.7)[..., None]
    return Image.fromarray(img.clip(0, 255).astype(np.uint8))


def change_of_file(path):
    """(height change, water flag) of an existing stamp file."""
    if path.suffix.lower() == ".png":
        with Image.open(path) as image:
            a = np.asarray(image.convert("RGBA").resize((core.SIZE, core.SIZE))).astype(float)
        red, alpha, blue = a[..., 0], a[..., 3], a[..., 2]
    else:
        a = np.fromfile(path, "<u2")
        side = math.isqrt(a.size // 3)
        a = a.reshape(side, side, 3).astype(float) / 257
        a = np.dstack([np.asarray(Image.fromarray(a[..., i].astype(np.float32), "F")
                                  .resize((core.SIZE, core.SIZE))) for i in range(3)])
        red, alpha, blue = a[..., 0], a[..., 1], a[..., 2]
    return (red - 35) * alpha / 255, blue > 0
