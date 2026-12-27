"""The crater work area: the canyon panel's slice view with crater settings."""
import random
import tkinter as tk
from tkinter import ttk

import numpy as np

import stampcore as core
from canyonpanel import HEIGHT, CanyonPanel
from riverpanel import GROUND_CHOICES, TYPICAL_GROUND, WIDTH


# (cause, what it looks like, settings to try)
CRATER_TYPES = (
    ("Meteorite",
     "A round bowl with a raised rim and rubble around it. Very large ones have a central "
     "peak. Usually one big crater, maybe with a few small ones.",
     "1 to 3 craters, largest 400 or more, rim 4, peak on."),
    ("Bombing or shelling",
     "Many small pits, close together and overlapping.",
     "150 craters, largest 40, smallest 15, depth 5, rim 1, broken ground 80, spread 60."),
    ("Underground nuclear test",
     "The ground caves in: a flat floor, fairly steep sides and no rim.",
     "5 to 15 craters, rim 0, flat floor 65, broken ground low."),
    ("Nuclear ground burst",
     "One very wide bowl with a heavy rim and lots of debris.",
     "1 crater, largest 500, depth 25, rim 6, broken ground 70."),
    ("Nuclear air burst",
     "Little or no crater, only flattened and burned surroundings.",
     "Nothing to stamp."),
)
HELP_NOTE = ("These are starting points based on real craters. A stamp only shapes the ground: it "
             "cannot add scorching, wreckage or radiation, or choose the biome it lands in.")


class CraterHelp(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app)
        self.title("Crater types")
        self.resizable(False, False)
        frame = ttk.Frame(self, padding=12)
        frame.pack()
        for name, looks, settings in CRATER_TYPES:
            ttk.Label(frame, text=name, font=("Segoe UI", 10, "bold")).pack(anchor="w")
            ttk.Label(frame, text=looks, wraplength=560).pack(anchor="w")
            ttk.Label(frame, text="Try: " + settings, wraplength=560,
                      foreground="#0b3d91").pack(anchor="w", pady=(0, 10))
        ttk.Label(frame, text=HELP_NOTE, wraplength=560, foreground="#555").pack(anchor="w")
        ttk.Button(frame, text="Close", command=self.destroy).pack(anchor="e", pady=(8, 0))
        self.bind("<Escape>", lambda _e: self.destroy())
        self.transient(app)
        self.wait_visibility()
        self.grab_set()


class CraterPanel(CanyonPanel):
    kind = "crater"

    def __init__(self, parent, app, on_change):
        ttk.LabelFrame.__init__(self, parent, text="Crater shape", padding=6)
        self.app, self.on_change = app, on_change
        self.shape = app.shapes["crater"]
        self.grabbed = None
        self.history, self.widgets, self.boxes, self.sliders = [], [], [], {}
        self.view = None
        self.change = self.wet = None

        self.canvas = tk.Canvas(self, width=WIDTH, height=HEIGHT, background="#dce9f5",
                                highlightthickness=0)
        self.canvas.pack()

        numbers = ttk.Frame(self, padding=(0, 4, 0, 0))
        numbers.pack(fill="x")
        numbers.columnconfigure(1, weight=1)
        numbers.columnconfigure(5, weight=1)
        for line, column, label, key, unit in (
                (0, 0, "Number of craters", "count", ""),
                (1, 0, "Largest across", "largest", "blocks"),
                (2, 0, "Smallest across", "smallest", "blocks"),
                (3, 0, "Depth of the largest", "depth", "blocks"),
                (0, 4, "Rim height", "rim", "blocks"),
                (1, 4, "Flat floor", "floor", "%"),
                (2, 4, "Broken ground", "rough", "%"),
                (3, 4, "Spread (less is tighter)", "spread", "%")):
            low, high = core.LIMITS["crater"][key]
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
            box.bind("<Return>", lambda _e: (self.snap(), self.on_change()))
            box.bind("<FocusOut>", lambda _e: self.snap())
            ttk.Label(numbers, text=unit).grid(row=line, column=column + 3, padx=(4, 0), sticky="w")
            self.sliders[key] = position
            self.widgets.append(slider)
            self.boxes.append((box, key, tk.StringVar(self)))

        row = ttk.Frame(self, padding=(0, 1))
        row.pack(fill="x")
        ttk.Label(row, text="Seed").pack(side="left", padx=(0, 4))
        seed = ttk.Entry(row, textvariable=self.shape["seed"], width=7)
        seed.pack(side="left")
        self.seed_before = None
        seed.bind("<FocusIn>", lambda _e: self.start_seed())
        seed.bind("<Return>", lambda _e: self.typed_seed())
        seed.bind("<FocusOut>", lambda _e: self.typed_seed())
        shuffle = ttk.Button(row, text="Reroll", command=self.new_layout)
        shuffle.pack(side="left", padx=(4, 0))
        ttk.Button(row, text="Crater types...", command=lambda: CraterHelp(app)).pack(
            side="left", padx=(6, 0))
        peak = tk.BooleanVar(value=bool(self.read()["peak"]))
        box = ttk.Checkbutton(row, text="Peak in big craters", variable=peak,
                              command=lambda: self.set_flag("peak"))
        box.pack(side="left", padx=10)
        self.flags = {"peak": peak}
        self.ground = tk.IntVar(value=TYPICAL_GROUND)
        ttk.Label(row, text="Ground:").pack(side="left", padx=(0, 4))
        for height, name in GROUND_CHOICES:
            ttk.Radiobutton(row, text=f"{height} {name}", value=height, variable=self.ground,
                            command=self.ground_changed).pack(side="left", padx=2)
        undo = ttk.Button(row, text="Undo (Ctrl+Z)", command=self.undo)
        undo.pack(side="right")
        self.widgets += [shuffle, seed, box, undo]
        foot = ttk.Frame(self)
        foot.pack(fill="x")
        self.slice = tk.DoubleVar(value=50)
        ttk.Scale(foot, from_=0, to=100, variable=self.slice, length=130,
                  command=self.move_slice).pack(side="right")
        ttk.Label(foot, text="Slice, north to south").pack(side="right", padx=(8, 6))
        self.info = ttk.Label(foot)
        self.info.pack(side="left", anchor="w")

        for var in self.shape.values():
            var.trace_add("write", lambda *_: self.draw())
        self.draw()

    def slide(self, key):
        """The smallest crater never exceeds the largest: one pushes the other."""
        super().slide(key)
        if self.view:
            return
        shape = self.read()
        if shape["smallest"] > shape["largest"]:
            self.shape["smallest"].set(f"{shape['largest']:.0f}")

    def snap(self):
        """Bring typed numbers inside their limits, so the boxes match the sliders."""
        if self.view:
            return
        shape = self.read()                  # already held inside the limits
        shape["smallest"] = min(shape["smallest"], shape["largest"])
        for key in self.sliders:
            try:
                if float(self.shape[key].get()) == shape[key]:
                    continue
            except ValueError:
                pass
            self.shape[key].set(f"{shape[key]:.6g}")

    def start_seed(self):
        self.remember()                       # so Undo can go back
        self.seed_before = self.shape["seed"].get()

    def typed_seed(self):
        """Redraw if a different seed was typed."""
        now = self.shape["seed"].get()
        if not self.view and now != self.seed_before:
            self.seed_before = now
            self.on_change()

    def new_layout(self):
        self.remember()
        self.shape["seed"].set(str(random.randrange(100000)))
        self.on_change()

    def set_change(self, change):
        """Also move the slice to the deepest spot when the stamp is new."""
        if change is not None and (self.change is None or not np.array_equal(change, self.change)):
            row = np.unravel_index(np.argmin(change), change.shape)[0]
            self.slice.set(row / (core.SIZE - 1) * 100)
        super().set_change(change)
