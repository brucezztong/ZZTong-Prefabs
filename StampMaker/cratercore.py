"""Crater stamps, made up from settings and a layout number. No GUI code."""
import math

import numpy as np

import canyoncore
import lakecore
import stampcore as core

# Craters have no map. This stands in for the address so saving and building
# work the same way as for the other types.
NO_PLACE = "https://generated.invalid/#map=1/0/0"
APRON = 1.6           # raised ground around a crater reaches this many radii
PEAK_FROM = 150       # blocks across before a crater can have a central peak


def layout(shape):
    """The craters as (x, y, diameter) in blocks from the stamp's corner,
    oldest first. The same settings always give the same craters."""
    random = np.random.default_rng(int(shape["seed"]))
    side = core.SIZE * core.BLOCKS_PER_PIXEL
    margin = core.EDGE_MARGIN * core.BLOCKS_PER_PIXEL
    largest = shape["largest"]
    smallest = min(shape["smallest"], largest)
    sizes = [largest] + sorted((smallest * (largest / smallest) ** (random.random() ** 2)
                                for _ in range(int(shape["count"]) - 1)), reverse=True)
    placed = []
    for size in sizes:
        reach = margin + size / 2 * APRON
        low, high = min(reach, side / 2), max(side - reach, side / 2)
        middle, spread = side / 2, shape.get("spread", 100) / 100
        if spread < 1:                 # gathered into the middle of the stamp
            low = middle + (low - middle) * spread
            high = middle + (high - middle) * spread
        best = None
        for _ in range(60):            # look for room, so they rarely sit on each other
            x, y = random.uniform(low, high, 2)
            if spread < 1 and high > low:          # a round cluster, not a square one
                out = math.hypot(x - middle, y - middle) / ((high - low) / 2)
                if out > 1:
                    x, y = middle + (x - middle) / out, middle + (y - middle) / out
            room = min((math.hypot(x - a, y - b) - 0.45 * (size + d) for a, b, d in placed),
                       default=1.0)
            if best is None or room > best[0]:
                best = (room, x, y)
            if room > 0:
                break
        placed.append((best[1], best[2], size))
    random.shuffle(placed)
    return placed


def relief(shape):
    """Blocks to raise (+) or lower (-) the ground, for each pixel."""
    y, x = (np.mgrid[0:core.SIZE, 0:core.SIZE] + 0.5) * core.BLOCKS_PER_PIXEL
    change = np.zeros((core.SIZE, core.SIZE))
    ring = np.zeros((core.SIZE, core.SIZE))          # where the ground is broken up
    flat = shape["floor"] / 100
    for cx, cy, size in layout(shape):
        reach = size / 2 * APRON                     # work only where this one reaches
        left, right = (int(np.clip((cx + d) / core.BLOCKS_PER_PIXEL, 0, core.SIZE))
                       for d in (-reach - 3, reach + 3))
        top, bottom = (int(np.clip((cy + d) / core.BLOCKS_PER_PIXEL, 0, core.SIZE))
                       for d in (-reach - 3, reach + 3))
        area = (slice(top, bottom), slice(left, right))
        r = np.hypot(x[area] - cx, y[area] - cy) / (size / 2)
        depth = shape["depth"] * (size / shape["largest"]) ** 0.7
        rim = shape["rim"] * (size / shape["largest"]) ** 0.5
        t = np.clip((r - flat) / (1 - flat), 0, 1)
        fall = np.clip((APRON - r) / (APRON - 1), 0, 1)
        inside = r <= 1
        crater = np.where(inside, -depth + (depth + rim) * t ** 2, rim * fall ** 2)
        if shape["peak"] and size >= PEAK_FROM:
            crater = crater + np.where(inside, 0.55 * depth * np.exp(-(r / 0.18) ** 2), 0)
        weight = np.where(inside, 1.0, fall ** 2)    # a newer crater wipes what was there
        change[area] = change[area] * (1 - weight) + crater * weight
        ring[area] = (ring[area] * (1 - weight)
                      + np.where(inside, np.clip((r - 0.75) * 4, 0, 1), fall) * weight)
    points = np.stack([x.ravel(), y.ravel()], axis=1)
    noise = lakecore._noise(points, 11.0, int(shape["seed"]) + 7)[:, 0].reshape(change.shape)
    return change + ring * noise * shape["rough"] / 100 * 3


def render_crater(shape):
    return canyoncore.encode(relief(shape), False)
