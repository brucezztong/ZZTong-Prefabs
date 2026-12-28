"""Makes the real-place stamps, which are not in the app's list. Run from this folder."""
import sys
sys.path.insert(0, ".")
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

import canyoncore
import stampcore as core
import terraincore

CASES = (  # file name, label, lat, lon, width m, height in blocks
    ("mountains_zztong_matterhorn", "Matterhorn", 45.9763, 7.6586, 5000, 110),
    ("mountains_zztong_smokies", "Great Smokies", 35.654, -83.440, 6000, 110),
    ("hills_zztong_monumentvalley", "Monument Valley", 36.985, -110.100, 4000, 40),
)
out = Path("../Stamps")
sheet = Image.new("RGB", (512 * 3, 532), "white")
draw = ImageDraw.Draw(sheet)
for i, (name, label, lat, lon, width, tall) in enumerate(CASES):
    real = canyoncore.fetch_terrain(lat, lon, width)[0]["heights"].astype(float)
    base = np.percentile(real, 1)
    h = np.clip(real - base, 0, None) * terraincore._edge(150)
    h = h / h.max() * tall
    terraincore.write(out / f"{name}.raw", h)
    dy, dx = np.gradient(h)
    print(label, "relief m", round(float(real.max() - base)), "steepest 1%",
          round(float(np.percentile(np.hypot(dx, dy), 99)) / 1.45, 1), "per block")
    sheet.paste(terraincore.picture(h), (i * 512, 20))
    draw.text((i * 512 + 4, 4), label, fill="black")
if len(sys.argv) > 1:
    sheet.save(sys.argv[1])
