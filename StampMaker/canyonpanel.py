"""The canyon work area: a slice through the stamp, and its settings."""
import math
import tkinter as tk
from tkinter import ttk

import numpy as np

import stampcore as core
from riverpanel import GROUND_CHOICES, TYPICAL_GROUND, WIDTH, RiverPanel

HEIGHT = 166
PLOT_LEFT, PLOT_WIDTH = 10, 940      # screen columns of the slice


class CanyonPanel(RiverPanel):
    """Shares Undo with the river panel. There is nothing to drag here."""

    kind = "canyon"

    def __init__(self, parent, app, on_change):
        ttk.LabelFrame.__init__(self, parent, text="Canyon shape", padding=6)
        self.app, self.on_change = app, on_change
        self.shape = app.shapes["canyon"]
        self.grabbed = None
        self.history, self.widgets, self.boxes, self.sliders = [], [], [], {}
        self.view = None
        self.change = None           # height change of the stamp on screen
        self.wet = None              # where a viewed file holds water

        self.canvas = tk.Canvas(self, width=WIDTH, height=HEIGHT, background="#dce9f5",
                                highlightthickness=0)
        self.canvas.pack()

        numbers = ttk.Frame(self, padding=(0, 4, 0, 0))
        numbers.pack(fill="x")
        numbers.columnconfigure(1, weight=1)
        numbers.columnconfigure(5, weight=1)
        for line, column, label, key, unit in (
                (0, 0, "Depth of the deepest point", "depth", "blocks"),
                (1, 0, "Rise of the highest point", "rise", "blocks"),
                (2, 0, "Part that is cut into", "share", "%"),
                (0, 4, "Smoothing", "smooth", "blocks"),
                (1, 4, "Fade at the edges", "edge", "blocks")):
            low, high = core.LIMITS[self.kind][key]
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
            ttk.Label(numbers, text=unit).grid(row=line, column=column + 3, padx=(4, 0), sticky="w")
            self.sliders[key] = position
            self.widgets.append(slider)
            self.boxes.append((box, key, tk.StringVar(self)))

        self.slice = tk.DoubleVar(value=50)
        ttk.Label(numbers, text="Slice shown (north to south)").grid(
            row=2, column=4, sticky="w", padx=(24, 8))
        ttk.Scale(numbers, from_=0, to=100, variable=self.slice,
                  command=self.move_slice).grid(row=2, column=5, sticky="we")

        row = ttk.Frame(self, padding=(0, 1))
        row.pack(fill="x")
        self.flags = {}
        for key, text in (("tilt", "Level a tilted area"), ("water", "Water (only beside other water)"),
                          ("invert", "Invert (mesas, ridges)")):
            var = tk.BooleanVar(value=bool(self.read()[key]))
            box = ttk.Checkbutton(row, text=text, variable=var,
                                  command=lambda k=key: self.set_flag(k))
            box.pack(side="left", padx=(0, 10))
            self.flags[key] = var
            self.widgets.append(box)
        self.ground = tk.IntVar(value=TYPICAL_GROUND)
        ttk.Label(row, text="Ground height preview:").pack(side="left", padx=(8, 4))
        for height, name in GROUND_CHOICES:
            ttk.Radiobutton(row, text=f"{height} {name}", value=height, variable=self.ground,
                            command=self.ground_changed).pack(side="left", padx=2)
        undo = ttk.Button(row, text="Undo (Ctrl+Z)", command=self.undo)
        undo.pack(side="right")
        self.widgets.append(undo)
        self.info = ttk.Label(self)
        self.info.pack(anchor="w")

        for var in self.shape.values():
            var.trace_add("write", lambda *_: self.draw())
        self.draw()

    def read(self):
        shape = {}
        for key, var in self.shape.items():
            try:
                value = float(var.get())
                shape[key] = value if math.isfinite(value) else core.DEFAULTS[self.kind][key]
            except ValueError:
                shape[key] = core.DEFAULTS[self.kind][key]
            low, high = core.LIMITS[self.kind][key]
            shape[key] = min(max(shape[key], low), high)
        return shape

    # ------------------------------------------------------------ what is shown

    def set_change(self, change):
        """The height change of the stamp now on screen (None: nothing)."""
        self.change = change
        self.draw()

    def show_file(self, change, wet):
        """Look at an existing stamp file: the settings are switched off."""
        self.view, self.wet = "file", wet
        for widget in self.widgets:
            widget.state(["disabled"])
        self.set_change(change)

    def row(self):
        return int(round(self.slice.get() / 100 * (core.SIZE - 1)))

    def move_slice(self, _value):
        self.draw()
        self.app.mark_slice()

    def ground_changed(self):
        self.draw()
        if not self.view:
            self.on_change()

    def draw(self):
        c, shape = self.canvas, self.read()
        for key, position in self.sliders.items():
            if round(position.get()) != round(shape[key]):
                position.set(shape[key])
        for key, var in self.flags.items():
            var.set(bool(shape[key]))
        c.delete("all")
        ground = self.ground.get()
        line = None if self.change is None else self.change[self.row()]
        # fit whatever the stamp holds into the height of the drawing
        top = max(float(line.max()) if line is not None else shape.get("rise", 0), 4)
        bottom = max(float(-self.change.min()) if self.change is not None else shape.get("depth", 0),
                     ground - 30, 4)
        scale = min(3.0, (HEIGHT - 40) / (top + bottom))
        ground_y = 24 + top * scale
        water_y = ground_y + (ground - 30) * scale
        if line is None:
            c.create_line(0, ground_y, WIDTH, ground_y, fill="#2d2218", width=2)
            c.create_text(WIDTH / 2, ground_y + 30, text="Load a terrain to see a slice of it.")
        else:
            xs = PLOT_LEFT + np.arange(core.SIZE) / (core.SIZE - 1) * PLOT_WIDTH
            points = [(float(x), float(ground_y - v * scale)) for x, v in zip(xs, line)]
            c.create_polygon([(0, HEIGHT), (0, points[0][1])] + points
                             + [(WIDTH, points[-1][1]), (WIDTH, HEIGHT)], fill="#8a7560", outline="")
            flags = self.wet[self.row()] if self.view else np.full(core.SIZE, bool(shape.get("water")))
            if flags.any():
                run = []
                for point, flag in zip(points + [(0, 0)], list(flags) + [False]):
                    if flag and point[1] > water_y:       # each wet dip
                        run.append(point)
                    elif run:
                        if len(run) > 1:
                            c.create_polygon([(run[0][0], water_y)] + run + [(run[-1][0], water_y)],
                                             fill="#3b6fd1", outline="")
                        run = []
            c.create_line(points, fill="#2d2218", width=2)
        c.create_line(0, water_y, WIDTH, water_y, fill="#0b3d91", dash=(8, 3))
        c.create_text(WIDTH - 8, water_y - 9, anchor="e", text="water: always height 30",
                      fill="#0b3d91")
        c.create_text(10, 12, anchor="w", text=(
            "AN EXISTING STAMP FILE (read only). One slice, west to east."
            if self.view else "One slice through the stamp, west to east (the red line above). "
            "Heights are drawn taller than they are."))
        c.create_text(WIDTH - 8, 12, anchor="e",
                      text=f"ground: height {ground}  (pretend)", fill="#2d2218")
        if self.change is None:
            self.info.config(text="The stamp covers about 1075 blocks (in game 700 to 1400).\n")
            return
        deep, tall = float(-self.change.min()), float(self.change.max())
        lowest = ground - deep
        text = (f"This stamp lowers the ground up to {max(deep, 0):.0f} blocks and raises it up to "
                f"{round(max(tall, 0))}. It covers about 1075 blocks (in game 700 to 1400).\n"
                f"On ground at {ground}: lowest point at height {lowest:.0f}")
        if lowest < 0:
            text += ", BELOW THE BOTTOM OF THE WORLD: use less depth."
        elif lowest < 30:
            text += f", {30 - lowest:.0f} under water level."
        else:
            text += ", above water level (dry)."
        self.info.config(text=text)

    # ------------------------------------------------------------ changing it

    def restore(self, values):
        for key, value in values.items():
            self.shape[key].set(value)
        self.on_change()

    def slide(self, key):
        if self.view:
            self.draw()
            return
        self.shape[key].set(f"{self.sliders[key].get():.0f}")

    def set_flag(self, key):
        self.remember()
        self.shape[key].set("1" if self.flags[key].get() else "0")
        self.on_change()
