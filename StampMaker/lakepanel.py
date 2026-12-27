"""The lake work area: the shore's cross-section, and the lake's size and outline."""
import math
import tkinter as tk
from tkinter import ttk

import numpy as np

import lakecore
import stampcore as core
from riverpanel import GROUND_CHOICES, GROUND_Y, SCALE, TYPICAL_GROUND, WIDTH, RiverPanel

SHORE_X = 180             # screen column where the shore starts
HEIGHT = 166              # a little shorter than the river's, for the extra row


class LakePanel(RiverPanel):
    """Shares Undo and the read-only view with the river panel."""

    def __init__(self, parent, app, on_change):
        ttk.LabelFrame.__init__(self, parent, text="Lake shape", padding=6)
        self.app, self.on_change = app, on_change
        self.shape = app.shapes["lake"]
        self.grabbed = None
        self.history, self.widgets, self.boxes, self.sliders = [], [], [], {}
        self.view = None

        self.canvas = tk.Canvas(self, width=WIDTH, height=HEIGHT, background="#dce9f5",
                                highlightthickness=0)
        self.canvas.pack()
        self.canvas.bind("<ButtonPress-1>", self.on_press)
        self.canvas.bind("<B1-Motion>", self.on_drag)
        self.canvas.bind("<ButtonRelease-1>", self.on_release)

        numbers = ttk.Frame(self, padding=(0, 4, 0, 0))
        numbers.pack(fill="x")
        numbers.columnconfigure(1, weight=1)
        numbers.columnconfigure(5, weight=1)
        for line, column, label, key in (
                (0, 0, "Size (longest side)", "size"),
                (1, 0, "Depth below ground", "depth"),
                (2, 0, "Shore width (slope in)", "shore_width"),
                (0, 4, "Ragged shoreline", "ragged"),
                (1, 4, "Lip height (raised bank)", "lip_height"),
                (2, 4, "Lip width", "lip_width"),
                (3, 0, "Grow islands by", "island_grow"),
                (3, 4, "Island slope (less is taller)", "island_rise")):
            low, high = core.LIMITS["lake"][key]
            ttk.Label(numbers, text=label).grid(row=line, column=column, sticky="w",
                                               padx=(24 if column else 0, 8))
            position = tk.DoubleVar(value=self.read()[key])
            slider = ttk.Scale(numbers, from_=low, to=high, variable=position,
                               command=lambda _v, k=key: self.slide(k))
            slider.grid(row=line, column=column + 1, sticky="we", pady=2)
            slider.bind("<ButtonPress-1>", lambda _e: self.remember(), add="+")
            slider.bind("<ButtonRelease-1>", lambda _e: self.on_change(), add="+")
            box = ttk.Entry(numbers, textvariable=self.shape[key], width=6)
            box.grid(row=line, column=column + 2, padx=(8, 0))
            box.bind("<FocusIn>", lambda _e: self.remember())
            box.bind("<Return>", lambda _e: self.on_change())
            ttk.Label(numbers, text="blocks").grid(row=line, column=column + 3, padx=(4, 0))
            self.sliders[key] = position
            self.widgets.append(slider)
            self.boxes.append((box, key, tk.StringVar(self)))

        row = ttk.Frame(self, padding=(0, 1))
        row.pack(fill="x")
        self.roundness = tk.DoubleVar(value=self.read()["roundness"])
        self.islands = tk.BooleanVar(value=bool(self.read()["islands"]))
        self.ground = tk.IntVar(value=TYPICAL_GROUND)
        ttk.Label(row, text="Shore: straight").pack(side="left")
        sides = ttk.Scale(row, from_=0, to=1, variable=self.roundness,
                          command=self.set_roundness, length=100)
        sides.pack(side="left", padx=4)
        sides.bind("<ButtonPress-1>", lambda _e: self.remember(), add="+")
        sides.bind("<ButtonRelease-1>", lambda _e: self.on_change(), add="+")
        ttk.Label(row, text="curved").pack(side="left")
        keep = ttk.Checkbutton(row, text="Keep islands", variable=self.islands,
                               command=self.set_islands)
        keep.pack(side="left", padx=(16, 0))
        ttk.Label(row, text="Ground height preview:").pack(side="left", padx=(16, 4))
        for height, name in GROUND_CHOICES:
            ttk.Radiobutton(row, text=f"{height} {name}", value=height, variable=self.ground,
                            command=self.ground_changed).pack(side="left", padx=2)
        copy = ttk.Button(row, text="Copy game lake", command=self.use_game)
        copy.pack(side="right")
        undo = ttk.Button(row, text="Undo (Ctrl+Z)", command=self.undo)
        undo.pack(side="right", padx=6)
        self.widgets += [sides, keep, copy, undo]
        self.info = ttk.Label(self)
        self.info.pack(anchor="w")

        for var in self.shape.values():
            var.trace_add("write", lambda *_: self.draw())
        self.draw()

    def ground_changed(self):
        self.draw()
        self.on_change()           # the map preview shows water for this ground

    def read(self):
        shape = {}
        for key, var in self.shape.items():
            try:
                value = float(var.get())
                shape[key] = value if math.isfinite(value) else core.GAME_LAKE[key]
            except ValueError:
                shape[key] = core.GAME_LAKE[key]
            low, high = core.LIMITS["lake"][key]
            shape[key] = min(max(shape[key], low), high)
        return shape

    def outline(self, shape):
        xs = np.linspace(0, WIDTH, 481)
        blocks = (xs - SHORE_X) / SCALE
        cut = np.where(blocks > 0, lakecore.shore_cut(np.maximum(blocks, 0), shape), 0.0)
        if shape["lip_height"]:
            across = np.clip(-blocks / shape["lip_width"], 0, 1)
            cut = cut - shape["lip_height"] * np.sin(np.pi * across) ** 2
        return [(float(x), float(GROUND_Y + c * SCALE)) for x, c in zip(xs, cut)]

    def handle(self, shape):
        return (SHORE_X + shape["shore_width"] * SCALE, GROUND_Y + shape["depth"] * SCALE)

    def draw(self):
        c, mine = self.canvas, self.read()
        shape = self.view or mine
        other = mine if self.view else core.GAME_LAKE
        for key, position in self.sliders.items():
            if round(position.get()) != round(shape[key]):
                position.set(shape[key])
        self.roundness.set(shape["roundness"])
        self.islands.set(bool(shape["islands"]))
        c.delete("all")
        line = self.outline(shape)
        c.create_polygon([(0, HEIGHT)] + line + [(WIDTH, HEIGHT)], fill="#8a7560", outline="")
        ground = self.ground.get()
        water_y = GROUND_Y + (ground - 30) * SCALE
        wet = [p for p in line if p[1] > water_y and p[0] >= SHORE_X]
        if len(wet) > 1:
            c.create_polygon([(wet[0][0], water_y)] + wet + [(wet[-1][0], water_y)],
                             fill="#3b6fd1", outline="")
        c.create_line(line, fill="#2d2218", width=2)
        c.create_line(self.outline(other), fill="#e08a1e", dash=(5, 4))
        c.create_line(0, water_y, WIDTH, water_y, fill="#0b3d91", dash=(8, 3))
        bed_y = GROUND_Y + shape["depth"] * SCALE
        labels = [(GROUND_Y - 9, f"ground: height {ground}  (pretend)", "#2d2218"),
                  (water_y - 9, "water: always height 30", "#0b3d91"),
                  (bed_y + 9, f"lake bed: height {ground - shape['depth']:.0f}", "#ffffff")]
        if abs((water_y - 9) - (bed_y + 9)) < 16:
            labels[2] = (max(water_y, bed_y) + 17, labels[2][1], labels[2][2])
        if abs(water_y - GROUND_Y) < 14:
            labels[1] = (min(water_y, GROUND_Y) - 23, labels[1][1], labels[1][2])
        for y, text, colour in labels:
            c.create_text(WIDTH - 8, y, anchor="e", text=text, fill=colour)
        mark = SHORE_X + lakecore.waterline(shape) * SCALE
        c.create_line(mark, GROUND_Y - 16, mark, HEIGHT, fill="#f3e3c8", dash=(3, 3))
        c.create_text(mark + 4, HEIGHT - 10, anchor="w", text="map's shoreline", fill="#ffffff")
        # a player, 2 blocks tall, for scale
        c.create_rectangle(24, GROUND_Y - 1.4 * SCALE, 24 + SCALE, GROUND_Y, fill="#c02020", outline="")
        c.create_oval(24, GROUND_Y - 2 * SCALE, 24 + SCALE, GROUND_Y - 1.3 * SCALE,
                      fill="#c02020", outline="")
        c.create_text(32, GROUND_Y - 14, text="player", anchor="w", fill="#c02020")
        if not self.view:
            x, y = self.handle(shape)
            c.create_oval(x - 7, y - 7, x + 7, y + 7, fill="white", outline="black", width=2)
        c.create_text(10, 12, anchor="w", text=(
            "A GAME LAKE (read only, measured from its image). Orange dashes: your lake."
            if self.view else "One shore of the lake. Drag the white dot: shore width and depth. "
            "Orange dashes: a game lake."))

        water = 30 - (ground - shape["depth"])
        if not wet:
            verdict = "DRY. Make it deeper, or it needs lower ground."
        else:
            out = lakecore.waterline(shape) - lakecore.shore_distance(ground - 30, shape)
            edge = ("at the map's outline" if abs(out) < 2 else
                    f"about {abs(out):.0f} blocks {'outside' if out > 0 else 'inside'} the map's outline")
            verdict = f"water up to {water:.0f} deep, its edge {edge}."
            if ground + shape["lip_height"] - 30 < 3:
                verdict += " Very low banks: likely to look flooded."
        self.info.config(text=(
            f"Lake about {shape['size']:.0f} blocks on its longest side (the game's are about 950); "
            f"in game {shape['size'] * 0.67:.0f} to {shape['size'] * 1.33:.0f}.\n"
            f"On ground at {ground}: {verdict}"))

    def slide(self, key):
        if self.view:
            self.draw()
            return
        self.shape[key].set(f"{self.sliders[key].get():.0f}")

    def set_roundness(self, _value):
        if self.view:
            self.draw()
            return
        self.shape["roundness"].set(f"{self.roundness.get():.2f}")

    def set_islands(self):
        self.remember()
        self.shape["islands"].set("1" if self.islands.get() else "0")
        self.on_change()

    def on_press(self, event):
        self.grabbed = None
        if self.view:
            return
        x, y = self.handle(self.read())
        if math.hypot(event.x - x, event.y - y) < 16:
            self.grabbed = "shore"
            self.remember()

    def on_drag(self, event):
        if not self.grabbed:
            return
        for key, value in (("shore_width", (event.x - SHORE_X) / SCALE),
                           ("depth", (event.y - GROUND_Y) / SCALE)):
            low, high = core.LIMITS["lake"][key]
            self.shape[key].set(f"{min(max(round(value), low), high):.0f}")

    def use_game(self):
        """The game's shore and depth; size, islands and outline stay yours."""
        self.remember()
        for key in ("depth", "shore_width", "roundness"):
            self.shape[key].set(f"{core.GAME_LAKE[key]:.3g}")
        self.on_change()
