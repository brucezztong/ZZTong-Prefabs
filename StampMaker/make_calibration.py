"""Builds the F-shaped calibration river used to check the size, depth and
water of RWG water stamps. Delete the stamp once it has been measured."""
from pathlib import Path

import numpy as np
from PIL import Image

SIZE = 512
BANK_RED = 32          # ground height at the channel's edge (as river_01)
WATER_BLUE = 29        # as river_01; any value above 0 means water
HALF_WIDTH = 18        # channel half width in pixels (36 px channel)
BANK = 24              # width of the fading bank in pixels

# Centre lines in image pixels, and the bed height of each arm
ARMS = [
    ((180, 76), (180, 436), 8),    # stem, 360 px long, deepest
    ((180, 76), (400, 76), 16),    # top arm, 220 px long
    ((180, 236), (330, 236), 24),  # middle arm, 150 px long, shallowest
]

y, x = np.mgrid[0:SIZE, 0:SIZE].astype(float)
red = np.full((SIZE, SIZE), float(BANK_RED))
dist = np.full((SIZE, SIZE), np.inf)

for (x0, y0), (x1, y1), bed in ARMS:
    dx, dy = x1 - x0, y1 - y0
    t = np.clip(((x - x0) * dx + (y - y0) * dy) / (dx * dx + dy * dy), 0, 1)
    d = np.hypot(x - (x0 + t * dx), y - (y0 + t * dy))
    # flat bed over the middle 60%, then slope up to the edge
    slope = np.clip((d / HALF_WIDTH - 0.6) / 0.4, 0, 1)
    arm = np.where(d <= HALF_WIDTH, bed + (BANK_RED - bed) * slope, BANK_RED)
    red = np.minimum(red, arm)
    dist = np.minimum(dist, d)

water = dist <= HALF_WIDTH
alpha = np.clip(1 - (dist - HALF_WIDTH) / BANK, 0, 1) * 255
blue = np.where(water, WATER_BLUE, 0)

rgba = np.dstack([red, np.zeros_like(red), blue, alpha]).round().astype(np.uint8)
out = Path(__file__).resolve().parent.parent / "Stamps" / "river_zzclaude_calibration.png"
Image.fromarray(rgba, "RGBA").save(out)
print(out)
