"""The river work area: shaping the cross-section (the "U") by dragging."""
import math
import tkinter as tk
from tkinter import ttk

import numpy as np

import stampcore as core

WIDTH, HEIGHT = 960, 190
SCALE = 3.0            # pixels per block, the same across and down (true shape)
GROUND_Y = 50          # screen row of the ground
MIDDLE = WIDTH / 2
WATER_LEVEL = 30
# finished ground in eight generated 8k worlds: median 44, 80% between 37 and about 65
TYPICAL_GROUND, FLAT_START = 44, 35
GROUND_CHOICES = ((28, "Low ground"), (FLAT_START, "Flat start"), (TYPICAL_GROUND, "Typical"))


class RiverPanel(ttk.LabelFrame):
    """Changes go straight into the app's form; 'on_change' redraws the preview."""

    def __init__(self, parent, app, on_change):
        super().__init__(parent, text="River shape", padding=6)
        self.app, self.on_change = app, on_change
        self.shape = app.shapes["river"]
        self.grabbed = None
        self.history = []
        self.view = None          # a shape being looked at (read only), or None
        self.widgets = []         # controls that change the shape
        self.boxes = []           # (entry, shape key, display variable)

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
        self.sliders = {}
        for line, column, label, key, low, high in (
                (0, 0, "Width at top", "top_width", 8, 300),
                (1, 0, "Width of flat bed", "bed_width", 0, 296),
                (2, 0, "Depth below ground", "depth", 4, 34),
                (0, 4, "Lip height (raised bank)", "lip_height", 0, 8),
                (1, 4, "Lip width", "lip_width", 8, 80)):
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

        row = ttk.Frame(self, padding=(0, 4))
        row.pack(fill="x")
        self.roundness = tk.DoubleVar(value=self.read()["roundness"])
        self.ground = tk.IntVar(value=TYPICAL_GROUND)
        ttk.Label(row, text="Sides: straight").pack(side="left")
        sides = ttk.Scale(row, from_=0, to=1, variable=self.roundness,
                          command=self.set_roundness, length=140)
        sides.pack(side="left", padx=4)
        self.widgets.append(sides)
        sides.bind("<ButtonPress-1>", lambda _e: self.remember(), add="+")
        sides.bind("<ButtonRelease-1>", lambda _e: self.on_change(), add="+")
        ttk.Label(row, text="curved").pack(side="left")
        ttk.Label(row, text="Ground height preview:").pack(side="left", padx=(24, 4))
        for height, name in GROUND_CHOICES:
            ttk.Radiobutton(row, text=f"{height} {name}", value=height, variable=self.ground,
                            command=self.draw).pack(side="left", padx=4)
        copy = ttk.Button(row, text="Copy game river", command=self.use_game)
        copy.pack(side="right")
        undo = ttk.Button(row, text="Undo (Ctrl+Z)", command=self.undo)
        undo.pack(side="right", padx=6)
        self.widgets += [copy, undo]
        self.info = ttk.Label(self)
        self.info.pack(anchor="w")

        for var in self.shape.values():
            var.trace_add("write", lambda *_: self.draw())
        self.draw()

    def reset(self):
        """A different stamp is being edited: forget the Undo history."""
        self.history.clear()

    def show_view(self, shape):
        """Show another river's shape, read only; None goes back to your own."""
        if shape == self.view:
            return
        self.view = dict(shape) if shape else None
        self.grabbed = None
        for widget in self.widgets:
            widget.state(["disabled" if shape else "!disabled"])
        for box, key, display in self.boxes:
            if shape:
                display.set(f"{shape[key]:.3g}")
                box.config(textvariable=display, state="readonly")
            else:
                box.config(textvariable=self.shape[key], state="normal")
        self.draw()

    def snapshot(self):
        return {key: var.get() for key, var in self.shape.items()}

    def restore(self, values):
        for key, value in values.items():
            self.shape[key].set(value)
        self.roundness.set(self.read()["roundness"])
        self.on_change()

    def remember(self):
        """Note the shape before a change, for Undo."""
        now = self.snapshot()
        if not self.history or self.history[-1] != now:
            self.history.append(now)

    def undo(self):
        if self.view:
            return
        now = self.snapshot()
        while self.history:
            earlier = self.history.pop()
            if earlier != now:
                self.restore(earlier)
                return

    def read(self):
        """Current shape; game values stand in for anything half-typed."""
        shape = {}
        for key, var in self.shape.items():
            try:
                value = float(var.get())
                shape[key] = value if math.isfinite(value) else core.GAME_RIVER[key]
            except ValueError:
                shape[key] = core.GAME_RIVER[key]
        shape["top_width"] = min(max(shape["top_width"], 8), 300)
        shape["depth"] = min(max(shape["depth"], 4), 34)
        shape["bed_width"] = min(max(shape["bed_width"], 0), shape["top_width"] - 1)
        shape["roundness"] = min(max(shape["roundness"], 0), 1)
        shape["lip_height"] = min(max(shape["lip_height"], 0), 8)
        shape["lip_width"] = min(max(shape["lip_width"], 8), 80)
        return shape

    def outline(self, shape):
        half = shape["top_width"] / 2
        edge = half + (shape["lip_width"] if shape["lip_height"] else 0) + 1
        xs = np.linspace(-edge, edge, 320)
        cuts = core.cut_at(np.abs(xs), shape) - core.lip_at(np.abs(xs), shape)
        return [(MIDDLE + x * SCALE, GROUND_Y + c * SCALE) for x, c in zip(xs, cuts)]

    def handles(self, shape):
        return {"top": (MIDDLE + shape["top_width"] / 2 * SCALE, GROUND_Y),
                "bed": (MIDDLE + shape["bed_width"] / 2 * SCALE, GROUND_Y + shape["depth"] * SCALE)}

    def draw(self):
        c, mine = self.canvas, self.read()
        shape = self.view or mine
        other = mine if self.view else core.GAME_RIVER      # the dashed outline
        for key, position in self.sliders.items():     # follow dots, boxes, Undo
            if round(position.get()) != round(shape[key]):
                position.set(shape[key])
        c.delete("all")
        self.roundness.set(shape["roundness"])
        line = self.outline(shape)
        c.create_polygon([(0, GROUND_Y)] + line + [(WIDTH, GROUND_Y), (WIDTH, HEIGHT), (0, HEIGHT)],
                         fill="#8a7560", outline="")
        # water: wherever the bed is below level 30 for this ground height
        water_cut = self.ground.get() - WATER_LEVEL
        water_y = GROUND_Y + water_cut * SCALE
        half = shape["top_width"] / 2 * SCALE      # water only fills the channel
        wet = [p for p in line if p[1] > water_y and abs(p[0] - MIDDLE) <= half]
        if len(wet) > 1:
            c.create_polygon([(wet[0][0], water_y)] + wet + [(wet[-1][0], water_y)],
                             fill="#3b6fd1", outline="")
        c.create_line([(0, GROUND_Y)] + line + [(WIDTH, GROUND_Y)], fill="#2d2218", width=2)
        c.create_line(self.outline(other), fill="#e08a1e", dash=(5, 4))
        ground = self.ground.get()
        bed_height = ground - shape["depth"]
        bed_y = GROUND_Y + shape["depth"] * SCALE
        c.create_line(0, water_y, WIDTH, water_y, fill="#0b3d91", width=1, dash=(8, 3))
        c.create_line(MIDDLE, bed_y, WIDTH, bed_y, fill="#f3e3c8", dash=(2, 4))
        # the three heights, down the right-hand side
        labels = [(GROUND_Y - 9, f"ground: height {ground:.0f}  (pretend)", "#2d2218"),
                  (water_y - 9, "water: always height 30", "#0b3d91"),
                  (bed_y + 9, f"river bed: height {bed_height:.0f}", "#ffffff")]
        if abs((water_y - 9) - (bed_y + 9)) < 16:          # keep the two apart
            labels[2] = (max(water_y, bed_y) + 9 + 8, labels[2][1], labels[2][2])
        if abs(water_y - GROUND_Y) < 14:                   # water label goes on top
            labels[1] = (min(water_y, GROUND_Y) - 23, labels[1][1], labels[1][2])
        for y, text, colour in labels:
            c.create_text(WIDTH - 8, y, anchor="e", text=text, fill=colour)
        # what the depth setting measures
        c.create_line(110, GROUND_Y, 110, bed_y, arrow="both", fill="white")
        c.create_line(100, bed_y, 200, bed_y, fill="white", dash=(2, 4))
        c.create_text(116, (GROUND_Y + bed_y) / 2, anchor="w", fill="white",
                      text=f"depth {shape['depth']:.0f}")
        # a player, 2 blocks tall, for scale
        x = 24
        c.create_rectangle(x, GROUND_Y - 1.4 * SCALE, x + SCALE, GROUND_Y, fill="#c02020", outline="")
        c.create_oval(x, GROUND_Y - 2 * SCALE, x + SCALE, GROUND_Y - 1.3 * SCALE,
                      fill="#c02020", outline="")
        c.create_text(x + 8, GROUND_Y - 14, text="player", anchor="w", fill="#c02020")
        for px, py in (() if self.view else self.handles(shape).values()):
            c.create_oval(px - 7, py - 7, px + 7, py + 7, fill="white", outline="black", width=2)
        c.create_text(10, 12, anchor="w", text=(
            "THE GAME'S RIVER (read only, measured from its image). Orange dashes: your river."
            if self.view else "Drag the white dots. Upper dot: width at the top. "
            "Lower dot: bed width and depth. Orange dashes: the game's river."))
        side = (shape["top_width"] - shape["bed_width"]) / 2
        average = math.degrees(math.atan2(shape["depth"], side))
        steepest = math.degrees(math.atan(shape["depth"] / side * (1 + shape["roundness"] / 2)))
        wet_width = (wet[-1][0] - wet[0][0]) / SCALE if len(wet) > 1 else 0
        top = shape["top_width"]
        kind = next(name for limit, name in ((45, "Creek"), (90, "Small river"),
                                             (160, "Large river (the game's is 140)"),
                                             (999, "Very wide: can look like a lake"))
                    if top <= limit)
        self.info.config(text=(
            f"{kind}. In game about {top * 0.67:.0f} to {top * 1.33:.0f} blocks wide, "
            "as RWG resizes stamps.\n"
            f"Top {shape['top_width']:.0f}, bed {shape['bed_width']:.0f}, depth {shape['depth']:.0f} blocks.  "
            f"Sides average {average:.0f}°, steepest {steepest:.0f}°.  "
            f"On ground at {ground:.0f}: " + self.verdict(shape, ground, wet_width)))

    def slide(self, key):
        """A slider moved. The bed always stays narrower than the top."""
        if self.view:
            self.draw()          # put the slider back
            return
        shape = self.read()
        value = round(self.sliders[key].get())
        if key == "bed_width":
            value = min(value, int(shape["top_width"]) - 4)
        elif key == "top_width" and shape["bed_width"] > value - 4:
            self.shape["bed_width"].set(f"{value - 4:.0f}")
        self.shape[key].set(f"{value:.0f}")

    @staticmethod
    def verdict(shape, ground, wet_width):
        if not wet_width:
            return "DRY."
        water = 30 - (ground - shape["depth"])
        bank = ground + shape["lip_height"] - 30        # bank or lip above the water
        text = f"water {water:.0f} deep and about {wet_width:.0f} wide, "
        if bank < 0:
            text += "OVERFLOWS."
        elif bank < 3:
            text += f"only {bank:.0f} of bank: likely to look flooded."
        else:
            text += f"banks {bank:.0f} above it."
        if shape["lip_height"] and shape["lip_width"] < 4 * shape["lip_height"]:
            text += "  A lip this narrow will look like a wall."
        return text

    def on_press(self, event):
        self.grabbed = None
        if self.view:
            return
        shape = self.read()
        near = min(self.handles(shape).items(),
                   key=lambda h: math.hypot(event.x - h[1][0], event.y - h[1][1]))
        self.grabbed = near[0] if math.hypot(event.x - near[1][0], event.y - near[1][1]) < 16 else None
        if self.grabbed:
            self.remember()

    def on_drag(self, event):
        if not self.grabbed:
            return
        shape = self.read()
        half = abs(event.x - MIDDLE) / SCALE
        if self.grabbed == "top":
            width = min(max(round(half * 2), shape["bed_width"] + 4, 8), 300)
            self.shape["top_width"].set(f"{width:.0f}")
        else:
            bed = min(max(round(half * 2), 0), shape["top_width"] - 4)
            depth = min(max(round((event.y - GROUND_Y) / SCALE), 4), 34)
            self.shape["bed_width"].set(f"{bed:.0f}")
            self.shape["depth"].set(f"{depth:.0f}")

    def on_release(self, _event):
        if self.grabbed:
            self.grabbed = None
            self.on_change()

    def set_roundness(self, _value):
        if self.view:
            self.draw()
            return
        self.shape["roundness"].set(f"{self.roundness.get():.2f}")

    def use_game(self):
        self.remember()
        self.app.set_shape(core.GAME_RIVER)
        self.roundness.set(core.GAME_RIVER["roundness"])
        self.on_change()
