"""Test stamps for the flooding question: the game's river shape, with and
without a raised bank. "L" shapes are plain; "+" shapes have the raised bank.
Delete the stamps after measuring the test world."""
from pathlib import Path

import numpy as np
from PIL import Image

import stampcore as core

RIM_HEIGHT = 4      # blocks above the surrounding ground
RIM_WIDTH = 40      # blocks, outward from the channel's top edge
STAMPS = Path(__file__).resolve().parent.parent / "Stamps"

L_SHAPE = [[(150, 90), (150, 410), (380, 410)]]
CROSS = [[(256, 80), (256, 432)], [(100, 200), (412, 200)]]


def with_rim(lines):
    """The same river as render_river, plus a low bank either side."""
    image = np.array(core.render_river(lines, core.GAME_RIVER))
    half = core.GAME_RIVER["top_width"] / 2
    dist = core._distance_to_lines(lines, (half + RIM_WIDTH) / core.BLOCKS_PER_PIXEL + 1)
    across = (dist * core.BLOCKS_PER_PIXEL - half) / RIM_WIDTH
    rim = RIM_HEIGHT * np.sin(np.pi * np.clip(across, 0, 1))
    on_rim = rim >= 0.5
    image[..., 0][on_rim] = np.round(35 + rim[on_rim])
    image[..., 3][on_rim] = 255
    return Image.fromarray(image, "RGBA")


if __name__ == "__main__":
    plain = core.render_river(L_SHAPE, core.GAME_RIVER)
    rimmed = with_rim(CROSS)
    for number in (1, 2, 3):
        plain.save(STAMPS / f"river_zzclaude_plain_{number:02d}.png")
        rimmed.save(STAMPS / f"river_zzclaude_rim_{number:02d}.png")
