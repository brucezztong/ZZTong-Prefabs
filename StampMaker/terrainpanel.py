"""The plains, hills and mountains work area: a slice view with generator settings."""
import random
import tkinter as tk
from tkinter import ttk

import numpy as np

import stampcore as core
import terraincore
from canyonpanel import HEIGHT, CanyonPanel
from riverpanel import GROUND_CHOICES, TYPICAL_GROUND, WIDTH

# the tallest of the game's own stamps of each type, to compare with
GAME_TALLEST = {"plains": "about 15", "hills": "about 16",
                "mountains": "120 to 135 (60 in the desert)"}


HELP = (
    ("How the game chooses",
     "The start of a file name says what a stamp is for. For each spot, the game first looks "
     "for stamps named for that biome, such as forest_hills. Only if there are none does it "
     "use the general ones, such as hills. One stamp is then picked at random from that group, "
     "and it is turned and resized each time."),
    ("Biome: Any",
     "Named like hills_01. Mixed in with the game's own stamps, in every biome that has no "
     "stamps of its own for that type."),
    ("A biome",
     "Named like forest_hills_01. Your stamps REPLACE the game's for that type in that biome "
     "only, so one stamp there means the same shape everywhere. Make several."),
    ("The desert mountains exception",
     "The game already has desert_mountains stamps. Yours join them, and the general mountains "
     "stamps are never used in the desert."),
    ("Mixing with the game's in one biome",
     "Copy the game's stamps from its Data\\Stamps folder into yours under the biome's name, "
     "for example plains_01.raw as forest_plains_game_01.raw. Those are the game maker's files: "
     "do not share them."),
    ("How often one turns up",
     "It depends on how many stamps share the group. One stamp with a lone bump among nine "
     "without gives a bump about one time in ten."),
    ("Turning a stamp off",
     "Move it out of the Stamps folder. The game reads every file there, so renaming the "
     "extension is not enough."),
)


class BiomeHelp(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app)
        self.title("Biomes and file names")
        self.resizable(False, False)
        frame = ttk.Frame(self, padding=12)
        frame.pack()
        for heading, text in HELP:
            ttk.Label(frame, text=heading, font=("Segoe UI", 10, "bold")).pack(anchor="w")
            ttk.Label(frame, text=text, wraplength=560).pack(anchor="w", pady=(0, 8))
        ttk.Button(frame, text="Close", command=self.destroy).pack(anchor="e")
        self.bind("<Escape>", lambda _e: self.destroy())
        self.transient(app)
        self.wait_visibility()
        self.grab_set()


class TerrainPanel(CanyonPanel):
    def __init__(self, parent, app, on_change, kind):
        ttk.LabelFrame.__init__(self, parent, text=f"{kind.title()} shape", padding=6)
        self.kind = kind
        self.app, self.on_change = app, on_change
        self.shape = app.shapes[kind]
        self.grabbed = None
        self.history, self.widgets, self.boxes, self.sliders = [], [], [], {}
        self.view = None
        self.change = self.wet = None
        self.flags = {}

        self.canvas = tk.Canvas(self, width=WIDTH, height=HEIGHT, background="#dce9f5",
                                highlightthickness=0)
        self.canvas.pack()

        choices = ttk.Frame(self, padding=(0, 4, 0, 0))
        choices.pack(fill="x")
        ttk.Label(choices, text="Style").pack(side="left", padx=(0, 6))
        self.style = ttk.Combobox(choices, state="readonly", width=16,
                                  values=terraincore.STYLES[kind])
        self.style.pack(side="left")
        self.style.bind("<<ComboboxSelected>>", lambda _e: self.choose("style", self.style))
        ttk.Label(choices, text="Biome").pack(side="left", padx=(20, 6))
        self.biome = ttk.Combobox(choices, state="readonly", width=16,
                                  values=[label for label, _ in core.BIOMES])
        self.biome.pack(side="left")
        self.biome.bind("<<ComboboxSelected>>", lambda _e: self.choose("biome", self.biome))
        ttk.Button(choices, text="Biomes and names...",
                   command=lambda: BiomeHelp(app)).pack(side="left", padx=(6, 0))
        self.name_note = ttk.Label(choices, foreground="#555")
        self.name_note.pack(side="left", padx=(12, 0))

        numbers = ttk.Frame(self, padding=(0, 2, 0, 0))
        numbers.pack(fill="x")
        numbers.columnconfigure(1, weight=1)
        numbers.columnconfigure(5, weight=1)
        extra = [] if "bumps" not in core.DEFAULTS[kind] else [
            (0, 8, "Extra bumps", "bumps", ""),
            (1, 8, "Bump height", "bump_height", "blocks"),
            (2, 8, "Bump width", "bump_width", "blocks")]
        if extra:
            numbers.columnconfigure(9, weight=1)
        for line, column, label, key, unit in [
                (0, 0, "Height", "height", "blocks"),
                (1, 0, "Feature size", "size", "blocks"),
                (2, 0, "Amount of the area used", "cover", "%"),
                (0, 4, "Roughness", "rough", "%"),
                (1, 4, "Steep sides (buttes, mesas)", "steep", "%"),
                (2, 4, "Fade at edges", "edge", "pixels")] + extra:
            low, high = core.LIMITS[kind][key]
            ttk.Label(numbers, text=label).grid(row=line, column=column, sticky="w",
                                               padx=(24 if column else 0, 8))
            position = tk.DoubleVar(value=self.read()[key])
            slider = ttk.Scale(numbers, from_=low, to=high, variable=position, length=90,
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
        self.ground = tk.IntVar(value=TYPICAL_GROUND)
        ttk.Label(row, text="Ground:").pack(side="left", padx=(20, 4))
        for height, name in GROUND_CHOICES:
            ttk.Radiobutton(row, text=f"{height} {name}", value=height, variable=self.ground,
                            command=self.ground_changed).pack(side="left", padx=2)
        undo = ttk.Button(row, text="Undo (Ctrl+Z)", command=self.undo)
        undo.pack(side="right")
        self.widgets += [shuffle, seed, undo, self.style, self.biome]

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

    def choose(self, key, box):
        self.remember()
        self.shape[key].set(str(box.current()))
        if key == "biome":
            self.app.name_for_biome()
        self.on_change()

    def draw(self):
        super().draw()
        shape = self.read()
        if self.view:
            self.name_note.config(text="")
        else:
            self.style.current(int(shape["style"]))
            self.biome.current(int(shape["biome"]))
            word = core.BIOMES[int(shape["biome"])][1]
            self.name_note.config(text=f"Replaces the game's {self.kind} there." if word
                                  else f"Mixed in with the game's {self.kind}.")
        span = core.SIZE * terraincore.BLOCKS_PER_PIXEL[self.kind]
        if self.change is None:
            self.info.config(text=f"The stamp covers about {span:.0f} blocks.\n")
            return
        tall = float(self.change.max())
        self.info.config(text=(
            f"Up to {tall:.0f} blocks above the ground; the game's {self.kind} reach "
            f"{GAME_TALLEST[self.kind]}. Covers about {span:.0f} blocks.\n"
            "Stamps overlap in game, so hills and peaks can pile higher than shown."))
        if shape.get("bumps"):
            self.info.config(text=self.info.cget("text").replace(
                "Stamps overlap", "Bumps sit on top of the terrain. Stamps overlap"))

    def new_layout(self):
        self.remember()
        self.shape["seed"].set(str(random.randrange(100000)))
        self.on_change()

    def start_seed(self):
        self.remember()
        self.seed_before = self.shape["seed"].get()

    def typed_seed(self):
        now = self.shape["seed"].get()
        if not self.view and now != self.seed_before:
            self.seed_before = now
            self.on_change()

    def snap(self):
        """Bring typed numbers inside their limits, so the boxes match the sliders."""
        if self.view:
            return
        shape = self.read()
        for key in self.sliders:
            try:
                if float(self.shape[key].get()) == shape[key]:
                    continue
            except ValueError:
                pass
            self.shape[key].set(f"{shape[key]:.6g}")

    def set_change(self, change):
        """Also move the slice to the highest spot when the stamp is new."""
        if change is not None and (self.change is None or not np.array_equal(change, self.change)):
            row = np.unravel_index(np.argmax(change), change.shape)[0]
            self.slice.set(row / (core.SIZE - 1) * 100)
        super().set_change(change)
