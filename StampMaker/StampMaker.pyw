"""StampMaker: build 7 Days to Die RWG stamps from real places. (Rivers, lakes, canyons and craters.)"""
import math
import re
import threading
import tkinter as tk
import uuid
import random
import webbrowser
from tkinter import filedialog, messagebox, ttk

import numpy as np
from PIL import Image, ImageDraw, ImageTk

import canyoncore
import cratercore
import terraincore
import lakecore
import stampcore as core
from canyonpanel import CanyonPanel
from craterpanel import CraterPanel
from terrainpanel import TerrainPanel
from lakepanel import LakePanel
from riverpanel import RiverPanel

BROWSE_URL = "https://opentopomap.org/#map=13/39.33177/-82.07208"


SLICED = ("canyon", "crater") + core.TERRAIN      # types shown as lit relief with a slice


class OptionsDialog(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app)
        self.title("Options")
        self.resizable(False, False)
        self.app = app
        frame = ttk.Frame(self, padding=10)
        frame.pack()
        self.prefix = tk.StringVar(self, app.data["prefix"])
        self.output = tk.StringVar(self, app.data["output_dir"])
        self.game = tk.StringVar(self, app.data["game_dir"])
        ttk.Label(frame, text="Name part for new files").grid(row=0, column=0, sticky="w")
        ttk.Entry(frame, textvariable=self.prefix, width=20).grid(row=0, column=1, sticky="w")
        self.example = ttk.Label(frame, foreground="#555")
        self.example.grid(row=1, column=1, sticky="w", pady=(0, 8))
        for row, label, variable in ((2, "Output folder", self.output), (3, "Game folder", self.game)):
            ttk.Label(frame, text=label).grid(row=row, column=0, sticky="w", padx=(0, 8), pady=2)
            ttk.Entry(frame, textvariable=variable, width=70).grid(row=row, column=1)
            ttk.Button(frame, text="Browse...",
                       command=lambda v=variable: self.browse(v)).grid(row=row, column=2, padx=(6, 0))
        buttons = ttk.Frame(frame)
        buttons.grid(row=4, column=0, columnspan=3, sticky="e", pady=(10, 0))
        ttk.Button(buttons, text="OK", command=self.ok).pack(side="left", padx=6)
        ttk.Button(buttons, text="Cancel", command=self.destroy).pack(side="left")
        self.prefix.trace_add("write", lambda *_: self.show_example())
        self.show_example()
        self.bind("<Escape>", lambda _e: self.destroy())
        self.transient(app)
        self.wait_visibility()
        self.grab_set()

    def show_example(self):
        self.example.config(text=f"Example: river_{self.prefix.get().strip()}_01.png. "
                                 "Existing files are not renamed.")

    def browse(self, variable):
        start = core.output_dir({"output_dir": variable.get()})
        folder = filedialog.askdirectory(parent=self, initialdir=start)
        if folder:
            variable.set(folder)

    def ok(self):
        prefix = self.prefix.get().strip()
        if not re.fullmatch(r"[A-Za-z0-9_]+", prefix):
            messagebox.showerror("Options", "The name part may use only letters, "
                                 "numbers and underscores.", parent=self)
            return
        output = self.output.get().strip() or "../Stamps"
        game = self.game.get().strip()
        self.destroy()
        self.app.apply_options(prefix, output, game)


class CreditsDialog(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app)
        self.title("Credits")
        self.resizable(False, False)
        frame = ttk.Frame(self, padding=12)
        frame.pack()
        for name, use, credit, address in core.CREDITS:
            ttk.Label(frame, text=name, font=("Segoe UI", 10, "bold")).pack(anchor="w")
            ttk.Label(frame, text=f"{use}\n{credit}", wraplength=900, justify="left").pack(anchor="w")
            link = tk.Label(frame, text=address, fg="#0b57d0", cursor="hand2",
                            font=("Segoe UI", 9, "underline"))
            link.pack(anchor="w", pady=(0, 10))
            link.bind("<Button-1>", lambda _e, a=address: webbrowser.open(a))
        ttk.Button(frame, text="Close", command=self.destroy).pack(anchor="e")
        self.bind("<Escape>", lambda _e: self.destroy())
        self.transient(app)
        self.wait_visibility()
        self.grab_set()


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("StampMaker")
        self.data = core.load_list()
        self.entry_id = None      # list entry being edited (None = new)
        self.viewing_game = False # a game stamp is on screen
        self.show_game = tk.BooleanVar(self, value=False)
        self.groups = []          # waterways of the current place
        self.fetched_for = None   # (url, width) the waterways belong to
        self.busy = False
        self.photo = None
        self.press = None
        self.zoom_job = None      # pending reload after wheel zooming
        self.live_job = None      # pending preview while shaping the river
        self.kind = "river"       # type of the stamp in the form
        self.panel = None         # the work area on screen
        self.on_map = False       # the preview shows the map (drag, click, zoom)
        self.mode = tk.StringVar(self, value="river")   # the choice above the list
        self.last = {}            # entry last open in each mode
        self.map_image = None     # the waterway picture, and the view it shows
        self.map_view = None
        self._build()
        self.refresh_list()
        self.new_entry("river")
        self.watch_state()
        self.protocol("WM_DELETE_WINDOW", self.ask_close)

    # ------------------------------------------------------------ layout

    def _build(self):
        left = ttk.Frame(self, padding=8)
        left.grid(row=0, column=0, rowspan=2, sticky="nsew")
        middle = ttk.Frame(self, padding=8)
        middle.grid(row=0, column=1, sticky="nsew")
        right = ttk.Frame(self, padding=8)
        right.grid(row=0, column=2, sticky="nsew")
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)

        head = ttk.Frame(left)
        head.pack(fill="x", pady=(0, 2))
        ttk.Label(head, text="Stamps:").pack(side="left")
        for kind, title in (("river", "Rivers"), ("lake", "Lakes"), ("canyon", "Canyons"),
                            ("crater", "Craters")):
            ttk.Radiobutton(head, text=title, value=kind, variable=self.mode,
                            command=self.switch_mode).pack(side="left", padx=(12, 0))
        land = ttk.Frame(left)
        land.pack(fill="x", pady=(0, 2))
        ttk.Label(land, text="Terrain:").pack(side="left")
        for kind in core.TERRAIN:
            ttk.Radiobutton(land, text=kind.title(), value=kind, variable=self.mode,
                            command=self.switch_mode).pack(side="left", padx=(12, 0))
        self.tree = ttk.Treeview(left, columns=("file", "desc", "state"),
                                 show="headings", height=20, selectmode="browse")
        for column, title, width in (("file", "File name", 155),
                                     ("desc", "Description", 180),
                                     ("state", "State", 90)):
            self.tree.heading(column, text=title)
            self.tree.column(column, width=width)
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self.on_select)
        row = ttk.Frame(left)
        row.pack(fill="x", pady=4)
        ttk.Button(row, text="New", command=self.ask_new).pack(side="left")
        ttk.Button(row, text="Lock / Unlock", command=self.toggle_lock).pack(side="left", padx=4)
        ttk.Button(row, text="Remove", command=self.remove_entry).pack(side="left")
        ttk.Button(left, text="Generate unlocked stamps (all modes)", command=self.generate).pack(fill="x", pady=(8, 2))
        extras = ttk.Frame(left)
        extras.pack(fill="x")
        ttk.Button(extras, text="Options...", command=self.options).pack(
            side="left", fill="x", expand=True)
        ttk.Button(extras, text="Credits", command=lambda: CreditsDialog(self)).pack(
            side="left", fill="x", expand=True, padx=(4, 0))
        ttk.Checkbutton(left, text="Show the game's stamps", variable=self.show_game,
                        command=self.refresh_list).pack(anchor="w", pady=(4, 0))
        self.folder_label = ttk.Label(left, wraplength=380, foreground="#555")
        self.folder_label.pack(anchor="w", pady=4)

        self.url = tk.StringVar()
        self.desc = tk.StringVar()
        self.file = tk.StringVar()
        self.width_km = tk.StringVar()
        # one set of shape variables for each type; self.shape is the current one
        self.shapes = {kind: {key: tk.StringVar() for key in core.DEFAULTS[kind]}
                       for kind in core.DEFAULTS}
        self.shape = self.shapes["river"]

        ttk.Button(middle, text="Open OpenTopoMap", command=self.open_map).grid(
            row=0, column=0, columnspan=2, sticky="we")
        fields = (("Map address (paste)", self.url), ("Description", self.desc),
                  ("File name", self.file), ("Area width (km)", self.width_km))
        for index, (label, variable) in enumerate(fields, start=1):
            ttk.Label(middle, text=label).grid(row=index, column=0, sticky="w", pady=2)
            ttk.Entry(middle, textvariable=variable, width=42).grid(row=index, column=1, sticky="we")
        self.url.trace_add("write", self.on_url)
        for variable in [v for shape in self.shapes.values() for v in shape.values()]:
            variable.trace_add("write", lambda *_: self.shape_dragged())
        self.find_button = ttk.Button(middle, command=self.find)
        self.find_button.grid(
            row=7, column=0, columnspan=2, sticky="we", pady=(6, 2))
        self.ways_label = ttk.Label(middle)
        self.ways_label.grid(
            row=8, column=0, columnspan=2, sticky="w")
        self.ways = tk.Listbox(middle, selectmode="multiple", height=9, exportselection=False)
        self.ways.grid(row=9, column=0, columnspan=2, sticky="nsew")
        self.ways.bind("<<ListboxSelect>>", lambda e: self.show_map())
        ttk.Button(middle, text="Revert", command=self.revert).grid(
            row=10, column=0, sticky="we", pady=4)
        ttk.Button(middle, text="Save to list", command=self.save_and_show).grid(
            row=10, column=1, sticky="we", pady=4)
        self.saved_label = tk.Label(middle, font=("Segoe UI", 10, "bold"), fg="white", pady=4)
        self.saved_label.grid(row=11, column=0, columnspan=2, sticky="we")

        views = ttk.Frame(right)
        views.pack(fill="x")
        self.map_button = ttk.Button(views, text="Show map", command=self.view_map)
        self.map_button.pack(side="left")
        self.stamp_button = ttk.Button(views, text="Show stamp", command=self.preview)
        self.stamp_button.pack(side="left", padx=4)
        self.caption = ttk.Label(views, text="Preview")
        self.caption.pack(side="left", padx=4)
        self.canvas = tk.Canvas(right, width=core.SIZE, height=core.SIZE,
                                background="#ddd8cc", highlightthickness=0)
        self.canvas.pack()
        self.canvas.bind("<ButtonPress-1>", self.on_press)
        self.canvas.bind("<B1-Motion>", self.on_drag)
        self.canvas.bind("<ButtonRelease-1>", self.on_release)
        self.canvas.bind("<MouseWheel>", self.on_wheel)
        # one work area per stamp type, in the same place
        self.panels = {"river": RiverPanel(self, self, on_change=self.shape_changed),
                       "lake": LakePanel(self, self, on_change=self.shape_changed),
                       "canyon": CanyonPanel(self, self, on_change=self.shape_changed),
                       "crater": CraterPanel(self, self, on_change=self.shape_changed)}
        for kind in core.TERRAIN:
            self.panels[kind] = TerrainPanel(self, self, self.shape_changed, kind)
        # controls about picking a real place; craters have none
        self.place_widgets = [w for w in middle.grid_slaves()
                              if int(w.grid_info()["row"]) in (0, 1, 4, 7, 8, 9)]
        self.place_widgets.append(self.map_button)
        self.bind("<Control-z>", lambda _e: self.panel.undo())
        self.status = ttk.Label(self, padding=(8, 2), foreground="#333")
        self.status.grid(row=2, column=0, columnspan=3, sticky="w")

    # ------------------------------------------------------------ saved or not

    def unsaved_changes(self):
        """True if the form differs from the list entry it shows."""
        s = self.entry()
        if not s:
            return True
        try:
            same = (self.url.get().strip() == s["url"]
                    and self.desc.get().strip() == s["description"]
                    and self.file.get().strip() == s["file"]
                    and abs(self.width_m() - s["width_m"]) < 1
                    and all(abs(float(self.shape[k].get()) - v) < 0.006
                            for k, v in core.profile_of(s).items()))
        except ValueError:
            return True
        if same and self.groups and self.is_current():
            found = {g["key"] for g in self.groups}
            same = set(self.chosen()) == found & set(s["waterways"])
        return not same

    def watch_state(self):
        """Keep the saved / not saved bar up to date."""
        s = self.entry()
        if not s and self.untouched():
            text, colour = "New stamp", "#777777"
        elif not s:
            text, colour = "NOT SAVED: not in the list yet", "#c0392b"
        elif self.unsaved_changes():
            text, colour = "UNSAVED CHANGES", "#c0392b"
        elif core.is_stale(self.data, s):
            text, colour = "Saved. Needs generating", "#b9770e"
        else:
            text, colour = "Saved and generated", "#2e7d32"
        if s and s.get("locked"):
            text += "  (locked)"
        self.saved_label.config(text=text, bg=colour)
        self.after(300, self.watch_state)

    def ok_to_leave(self):
        """Before the form is replaced: offer to save. False means stay."""
        if self.entry():
            if not self.unsaved_changes():
                return True
        elif self.untouched():
            return True                  # an untouched new stamp
        name = self.file.get().strip() or "this stamp"
        answer = messagebox.askyesnocancel(
            "Unsaved changes",
            f"Save the changes to {name}?\n\nYes: save them\nNo: discard them\n"
            "Cancel: keep editing")
        if answer is None:
            return False
        return bool(self.save_entry()) if answer else True

    def ask_new(self):
        if self.ok_to_leave():
            self.new_entry()

    def switch_mode(self):
        """Another type was chosen: show its list, and what was open there."""
        kind = self.mode.get()
        if kind == self.kind:
            return
        if not self.ok_to_leave():
            self.mode.set(self.kind)
            return
        self.last[self.kind] = self.entry_id
        back = self.last.get(kind)
        self.new_entry(kind)
        if any(s["id"] == back for s in self.data["stamps"]):
            self.load(back)
            self.tree.selection_set(back)

    def ask_close(self):
        if self.ok_to_leave():
            self.destroy()

    # ------------------------------------------------------------ helpers

    def say(self, text):
        self.status.config(text=text)

    def entry(self):
        return next((s for s in self.data["stamps"] if s["id"] == self.entry_id), None)

    def view_panel(self, kind, shape=None):
        """Put a type's work area on screen; with 'shape', read only."""
        panel = self.panels[kind]
        if panel is not self.panel:
            if self.panel:
                self.panel.grid_remove()
            panel.grid(row=1, column=1, columnspan=2, sticky="nsew", padx=8, pady=(0, 4))
            self.panel = panel
        panel.show_view(shape)

    def set_kind(self, kind):
        """The form now holds a stamp of this type."""
        changed = kind != self.kind
        self.kind, self.shape = kind, self.shapes[kind]
        self.mode.set(kind)
        if kind == "canyon":
            self.find_button.config(text="Load terrain")
            self.ways_label.config(text="Terrain (drag or wheel the map to move)")
        else:
            noun = "lakes" if kind == "lake" else "waterways"
            self.find_button.config(text=f"Find {noun}")
            self.ways_label.config(text=f"{noun.title()} (click here or on the map to choose)")
        self.view_panel(kind)
        self.show_place_controls(kind not in core.GENERATED)
        if changed:
            self.entry_id = None
            self.refresh_list()

    def show_place_controls(self, wanted):
        for widget in self.place_widgets:
            if widget is self.map_button:
                if not wanted:
                    widget.pack_forget()
                elif not widget.winfo_manager():
                    widget.pack(side="left", before=self.stamp_button)
            elif wanted:
                widget.grid()
            else:
                widget.grid_remove()

    def untouched(self):
        """A new stamp that nothing has been done to."""
        if self.kind not in core.GENERATED:
            return not self.url.get().strip()
        defaults = core.DEFAULTS[self.kind]
        return not self.desc.get().strip() and all(
            var.get() == f"{defaults[key]:.6g}" for key, var in self.shape.items() if key != "seed")

    def chosen_groups(self):
        selected = set(self.chosen())
        return [g for g in self.groups if g["key"] in selected]

    def ground(self):
        """Ground height the preview's water is drawn for."""
        return 35 if self.kind == "river" else self.panels[self.kind].ground.get()

    def picture_of(self, rgba, ground):
        """The preview picture of a stamp image, and its height change."""
        if self.kind in core.TERRAIN:
            return terraincore.picture(rgba), rgba          # already heights
        if self.kind not in SLICED:
            return core.preview_of_stamp(rgba, ground), None
        a = np.asarray(rgba).astype(float)
        change = (a[..., 0] - 35) * a[..., 3] / 255
        return canyoncore.picture(change, a[..., 2] > 0, ground), change

    def mark_slice(self):
        """Show on a canyon preview where the panel's slice is taken."""
        self.canvas.delete("slice")
        if not self.on_map and getattr(self.panel, "change", None) is not None:
            y = self.panel.row()
            self.canvas.create_line(0, y, core.SIZE, y, fill="#d0342c", dash=(6, 4), tags="slice")

    def show_image(self, image, caption):
        self.viewing_game = False
        self.on_map = False
        self.view_panel(self.kind)
        self.photo = ImageTk.PhotoImage(image)
        self.canvas.delete("all")
        self.canvas.create_image(0, 0, anchor="nw", image=self.photo)
        self.caption.config(text=caption)

    def chosen(self):
        return [self.groups[i]["key"] for i in self.ways.curselection()]

    def width_m(self):
        width = float(self.width_km.get()) * 1000
        if not (math.isfinite(width) and 200 <= width <= 600000):
            raise ValueError("Area width must be between 0.2 and 600 km.")
        return width

    def settings(self):
        """The shape from the form, checked."""
        try:
            shape = {key: float(var.get()) for key, var in self.shape.items()}
        except ValueError:
            raise ValueError("The shape values must be numbers.")
        for key, (low, high) in core.LIMITS[self.kind].items():
            if not low <= shape[key] <= high:
                raise ValueError(f"{key.replace('_', ' ').capitalize()} must be {low} to {high}.")
        if self.kind in core.GENERATED and shape["seed"] != int(shape["seed"]):
            raise ValueError("The seed must be a whole number.")
        if self.kind == "river" and shape["bed_width"] >= shape["top_width"]:
            raise ValueError("The bed must be narrower than the top.")
        return shape

    def set_shape(self, shape):
        for key, var in self.shape.items():
            var.set(f"{shape[key]:.6g}")     # crater layout numbers have 5 digits

    def shape_dragged(self):
        """Redraw as a slider or dot moves, if the waterways are already here."""
        if self.groups and self.is_current() and not self.live_job:
            self.live_job = self.after(150, self.live_preview)

    def shape_changed(self):
        """A shape change is finished: show it, fetching waterways if need be."""
        if self.url.get().strip() and not self.live_job:
            self.live_job = self.after(150, self.live_preview)

    def live_preview(self):
        self.live_job = None
        if not self.url.get().strip():
            return
        if self.busy:
            self.live_job = self.after(150, self.live_preview)
            return
        try:
            self.settings()           # say nothing while a value is half typed
            self.width_m()
        except ValueError:
            return
        self.preview()

    def view_map(self):
        if self.is_current() and self.groups:
            self.show_map()
        else:
            self.fetch()

    def revert(self):
        """Back to the saved entry (or to the game's shape for a new one)."""
        s = self.entry()
        if not s:
            self.panel.remember()
            self.set_shape(core.DEFAULTS[self.kind])
            self.shape_changed()
            return
        self.load(s["id"])

    def run_in_background(self, work, done):
        """Run 'work' off the GUI thread, then pass its result to 'done'."""
        if self.busy:
            self.say("Still working on the last request.")
            return
        self.busy = True
        self.config(cursor="watch")
        result = {}

        def worker():
            try:
                result["value"] = work()
            except Exception as error:
                result["error"] = error

        thread = threading.Thread(target=worker, daemon=True)
        thread.start()

        def poll():
            if thread.is_alive():
                self.after(100, poll)
                return
            self.busy = False
            self.config(cursor="")
            if "error" in result:
                self.say("Failed.")
                messagebox.showerror("StampMaker", str(result["error"]))
            else:
                done(result["value"])

        poll()

    # ------------------------------------------------------------ the list

    def refresh_list(self):
        self.tree.delete(*self.tree.get_children())
        mine = [s for s in self.data["stamps"] if s["type"] == self.kind]
        for s in mine:
            state = ("locked" if s.get("locked") else "unlocked") + \
                (", needs build" if core.is_stale(self.data, s) else "")
            self.tree.insert("", "end", iid=s["id"], values=(s["file"], s["description"], state))
        for name in self.other_files():
            self.tree.insert("", "end", iid="file:" + name, tags=("game",),
                             values=(name, "Not made here", "read only"))
        self.tree.tag_configure("game", foreground="#666666")
        if self.show_game.get():
            for name in core.game_stamps(self.data):
                if re.sub(r"_\d+$", "", name).replace("desert_mountains", "mountains") != self.kind:
                    continue
                self.tree.insert("", "end", iid="game:" + name, tags=("game",),
                                 values=(name, "Game stamp", "read only"))
        if self.entry_id and self.tree.exists(self.entry_id):
            self.tree.selection_set(self.entry_id)
        self.folder_label.config(
            text=f"{len(mine)} {self.kind} stamp{'' if len(mine) == 1 else 's'}, {len(self.data['stamps'])} in all. "
                 f"Output: {core.output_dir(self.data)}")

    def new_entry(self, kind=None):
        self.cancel_zoom()
        self.set_kind(kind or self.kind)
        self.panel.reset()
        self.entry_id = None
        self.groups, self.fetched_for = [], None
        self.tree.selection_set(())
        self.url.set("")
        self.desc.set("")
        self.width_km.set("")
        self.file.set(core.suggest_name(self.data, self.kind))
        self.set_shape(core.DEFAULTS[self.kind])
        self.ways.delete(0, "end")
        self.canvas.delete("all")
        self.caption.config(text="Preview")
        for kind_name in SLICED:
            self.panels[kind_name].set_change(None)
        self.on_map = False
        if self.live_job:
            self.after_cancel(self.live_job)
            self.live_job = None
        if self.kind in core.GENERATED:
            self.url.set(cratercore.NO_PLACE)
            self.width_km.set("1")
            self.shape["seed"].set(str(random.randrange(100000)))
            self.live_job = self.after(150, self.live_preview)
            self.say("Set the sliders, press Reroll until you like it, then Save to list.")
            if self.kind in core.TERRAIN:
                self.say("Choose a style and biome, press Reroll until you like it, then Save to list.")
        else:
            self.say(f"New {self.kind}: paste a map address, then press Find.")

    def on_select(self, _event):
        selection = self.tree.selection()
        if not selection:
            return
        if selection[0].startswith("game:"):
            self.show_game_stamp(selection[0][5:])
            return
        if selection[0].startswith("file:"):
            self.show_other_file(selection[0][5:])
            return
        if selection[0] == self.entry_id:
            if self.viewing_game:        # put our own picture back
                self.show_own()
            return
        target = selection[0]
        if not self.ok_to_leave():
            back = self.entry_id
            self.tree.selection_set(back if back and self.tree.exists(back) else ())
            return
        self.tree.selection_set(target)     # saving moves the highlight
        self.load(target)

    def load(self, entry_id):
        """Put a list entry in the form."""
        self.cancel_zoom()
        self.entry_id = entry_id
        s = self.entry()
        self.set_kind(s["type"])
        self.entry_id = entry_id
        self.panel.reset()
        self.url.set(s["url"])
        self.desc.set(s["description"])
        self.file.set(s["file"])
        self.width_km.set(f"{s['width_m'] / 1000:g}")
        self.set_shape(core.profile_of(s))
        self.groups, self.fetched_for = [], None
        self.ways.delete(0, "end")
        self.show_own()
        if self.live_job:       # loading the values is not a change to redraw
            self.after_cancel(self.live_job)
            self.live_job = None
        self.say("Press Find to change which water is used.")

    def show_own(self):
        """The picture for the form: the built image if it still matches,
        otherwise a fresh preview."""
        s = self.entry()
        if s and not self.unsaved_changes() and not core.is_stale(self.data, s):
            self.show_built()
            return
        self.show_built()            # something to look at while drawing
        if self.url.get().strip():
            self.preview()

    def show_built(self):
        self.viewing_game = False
        self.on_map = False
        self.view_panel(self.kind)
        s = self.entry()
        path = s and core.stamp_path(self.data, s)
        if path and path.exists():
            if self.kind in core.TERRAIN:
                rgba = canyoncore.change_of_file(path)[0]
            else:
                with Image.open(path) as image:
                    rgba = image.convert("RGBA")
            picture, change = self.picture_of(rgba, self.ground())
            self.show_image(picture, f"Built stamp, water as on ground at {self.ground()}"
                            if self.kind == "lake" else f"Built stamp: {s['file']}")
            if change is not None:
                self.panel.set_change(change)
                self.mark_slice()
        else:
            self.canvas.delete("all")
            self.caption.config(text="Not built yet")
            for kind in SLICED:
                self.panels[kind].set_change(None)

    def show_game_stamp(self, name):
        try:
            picture, detail = core.preview_of_game_stamp(core.game_stamps(self.data)[name])
        except (OSError, KeyError, ValueError) as error:
            self.say(f"Could not read {name}: {error}")
            return
        self.show_image(picture, f"Game stamp: {name}, {detail}")
        self.viewing_game = True
        if name.startswith(("canyon", "crater")):
            self.show_relief_file(core.game_stamps(self.data)[name], f"Game stamp: {name}, {detail}")
        elif self.kind in core.TERRAIN:
            self.show_relief_file(core.game_stamps(self.data)[name], f"Game stamp: {name}")
        if name.startswith("river"):
            self.view_panel("river", core.GAME_RIVER)
        elif name in core.GAME_LAKES:
            self.view_panel("lake", core.GAME_LAKES[name])
        self.say("Game stamps are for viewing only. Your form is unchanged.")

    def show_relief_file(self, path, caption):
        """A canyon or crater from a file: lit relief, and a slice in the panel."""
        change, wet = canyoncore.change_of_file(path)
        picture = terraincore.picture(change) if self.kind in core.TERRAIN \
            else canyoncore.picture(change, wet, self.panels[self.kind].ground.get())
        self.show_image(picture, caption)
        self.viewing_game = True
        self.view_panel(self.kind)
        self.panel.show_file(change, wet)
        self.mark_slice()

    def other_files(self):
        """Stamp images of this type in the output folder that are not in the list."""
        listed = {s["file"].lower() for s in self.data["stamps"]}
        words = [""] + [f"{word}_" for _, word in core.BIOMES if word and self.kind in core.TERRAIN]
        found = [path for word in words for path in core.output_dir(self.data).glob(
            f"{word}{self.kind}*{core.suffix(self.kind)}")]
        return {path.stem: path for path in sorted(found) if path.stem.lower() not in listed}

    def show_other_file(self, name):
        try:
            path = self.other_files()[name]
            caption = f"{path.name}: not made with this list"
            if self.kind in SLICED:
                self.show_relief_file(path, caption)
            else:
                picture, detail = core.preview_of_game_stamp(path)
                self.show_image(picture, f"{caption}, {detail}")
                self.viewing_game = True
        except (OSError, KeyError, ValueError) as error:
            self.say(f"Could not read {name}: {error}")
            return
        self.say("This file is for viewing only. Your form is unchanged.")

    def own_selection(self):
        """False (with a note) if a game stamp is highlighted."""
        if any(i.startswith(("game:", "file:")) for i in self.tree.selection()):
            self.say("That stamp is for viewing only.")
            return False
        return True

    def toggle_lock(self):
        if not self.own_selection():
            return
        s = self.entry()
        if not s:
            self.say("Select a stamp in the list first.")
            return
        s["locked"] = not s.get("locked")
        core.save_list(self.data)
        self.refresh_list()
        self.tree.selection_set(s["id"])

    def remove_entry(self):
        if not self.own_selection():
            return
        s = self.entry()
        if not s:
            return
        if not messagebox.askyesno("Remove", f"Remove {s['file']} from the list?\n\n"
                                   "Its image file, if built, stays in the output folder."):
            return
        self.data["stamps"].remove(s)
        core.save_list(self.data)
        self.refresh_list()
        self.new_entry()

    def options(self):
        OptionsDialog(self)

    def apply_options(self, prefix, output, game):
        biome = self.biome()
        suggested = self.entry_id is None and \
            self.file.get() == core.suggest_name(self.data, self.kind, biome)
        self.data.update(prefix=prefix, output_dir=output, game_dir=game)
        core.save_list(self.data)
        if suggested:
            self.file.set(core.suggest_name(self.data, self.kind, biome))
        self.refresh_list()

    # ------------------------------------------------------------ editing

    def biome(self):
        return int(self.shape["biome"].get()) if self.kind in core.TERRAIN else 0

    def name_for_biome(self):
        """The biome is part of the file name."""
        if self.entry():
            self.file.set(core.with_biome(self.file.get().strip(), self.kind, self.biome()))
        else:
            self.file.set(core.suggest_name(self.data, self.kind, self.biome()))

    def open_map(self):
        webbrowser.open(self.url.get().strip() or BROWSE_URL)

    def on_url(self, *_):
        """A newly pasted address sets the area width from its zoom."""
        s = self.entry()
        if s and s["url"] == self.url.get().strip():
            return
        try:
            zoom, lat, _lon = core.parse_map_url(self.url.get())
        except ValueError:
            return
        self.width_km.set(f"{core.default_width_m(zoom, lat) / 1000:.2f}")

    def find(self):
        """The Find / Load terrain button. A canyon has nothing to choose, so
        it goes straight to the stamp; Show map is there for framing."""
        self.fetch(then=self.preview if self.kind == "canyon" else None)

    def save_and_show(self):
        if self.kind in core.GENERATED:
            self.panels[self.kind].snap()
        if self.save_entry():
            self.preview()

    def fetch(self, then=None):
        try:
            url = self.url.get().strip()
            _zoom, lat, lon = core.parse_map_url(url)
            width = self.width_m()
        except ValueError as error:
            messagebox.showerror("StampMaker", str(error))
            return
        keep = self.chosen()
        saved = self.entry()
        if not keep and saved and saved["url"] == url:
            keep = saved["waterways"]
        kind = self.kind
        self.say("Downloading elevation..." if kind == "canyon" else "Asking OpenStreetMap...")

        def done(groups):
            if kind != self.kind:       # the form moved on while we waited
                return
            self.groups, self.fetched_for = groups, (url, width)
            pick = {"lake": lakecore.default_selection, "river": core.default_selection,
                    "canyon": lambda found: ["area"]}.get(kind, lambda found: ["area"])
            selected = [k for k in keep if any(g["key"] == k for g in groups)] or pick(groups)
            self.ways.delete(0, "end")
            for index, g in enumerate(groups):
                if kind in core.GENERATED:
                    text = g["name"]
                elif kind == "canyon":
                    text = f"{g['name']}  (ground from {g['low']:.0f} m to {g['high']:.0f} m)"
                else:
                    size = f"{g['area_km2']:.2f} km²" if kind == "lake" else f"{g['length_km']:.1f} km"
                    text = f"{g['name']}  ({g['kind']}, {size})"
                self.ways.insert("end", text)
                if g["key"] in selected:
                    self.ways.selection_set(index)
                    self.ways.see(index)
            self.show_map()
            self.say("Elevation: Terrain Tiles (see Credits)." if kind == "canyon"
                     else f"{len(groups)} found. (c) OpenStreetMap contributors.")
            if then:
                then()

        self.run_in_background(lambda: core.fetch(kind, lat, lon, width), done)

    def is_current(self):
        try:
            return self.fetched_for == (self.url.get().strip(), self.width_m())
        except ValueError:
            return False

    def show_map(self):
        if not self.groups or self.kind in core.GENERATED:
            return
        image = Image.new("RGB", (core.SIZE, core.SIZE), "#ddd8cc")
        draw = ImageDraw.Draw(image)
        selected = set(self.chosen())
        order = sorted(self.groups, key=lambda g: g["key"] in selected)
        if self.kind == "canyon":
            image = canyoncore.map_picture(self.groups[0])
            note = "The real ground."
        elif self.kind == "lake":
            for lake in order:
                fill = "#d0342c" if lake["key"] in selected else "#6f93b8"
                for ring in lake["outers"]:
                    draw.polygon(ring, fill=fill)
                for ring in lake["inners"]:
                    draw.polygon(ring, fill="#ddd8cc")
            note = "Lakes (red = chosen)."
        else:
            for group in order:
                picked = group["key"] in selected
                for line in group["lines"]:
                    draw.line(line, fill="#d0342c" if picked else "#6f93b8", width=4 if picked else 2)
            inset = core.EDGE_MARGIN + core.EDGE_TAPER      # rivers fade outside this
            far = core.SIZE - inset
            for start in range(inset, far, 12):
                end = min(start + 6, far)
                for edge in (inset, far):
                    draw.line([(start, edge), (end, edge)], fill="#777")
                    draw.line([(edge, start), (edge, end)], fill="#777")
            note = "Waterways (red = chosen)."
        self.map_image = image
        _zoom, lat, lon = core.parse_map_url(self.fetched_for[0])
        self.map_view = (lat, lon, self.fetched_for[1])
        how = "" if self.kind == "canyon" else "Click to choose, "
        self.show_image(image, f"{note} {how}{'D' if not how else 'd'}rag to move, wheel to zoom.")
        self.on_map = True

    def on_press(self, event):
        self.press = None
        if self.groups and not self.busy and not self.zoom_job and self.on_map:
            self.press = (event.x, event.y)
            self.dragging = False

    def on_drag(self, event):
        if not self.press:
            return
        dx, dy = event.x - self.press[0], event.y - self.press[1]
        if self.dragging or math.hypot(dx, dy) > 5:
            self.dragging = True
            self.canvas.coords("all", dx, dy)

    def on_release(self, event):
        if not self.press:
            return
        dx, dy = event.x - self.press[0], event.y - self.press[1]
        self.press = None
        if self.dragging:
            self.move_view(dx, dy)
        else:
            self.on_click(event)

    def move_view(self, dx, dy):
        """Recentre after the map was dragged (dx, dy) pixels, keeping the width."""
        try:
            zoom, lat, lon = core.parse_map_url(self.url.get())
            width = self.width_m()
        except ValueError:
            self.show_map()
            return
        per_pixel = width / core.SIZE / 111320          # degrees of latitude
        new_lat = lat + dy * per_pixel
        new_lon = lon - dx * per_pixel / math.cos(math.radians(lat))
        width_text = self.width_km.get()
        self.url.set(f"https://opentopomap.org/#map={zoom:g}/{new_lat:.5f}/{new_lon:.5f}")
        self.width_km.set(width_text)                   # keep it, whatever the zoom says
        self.fetch()

    def on_wheel(self, event):
        """Zoom about the mouse pointer. The reload waits for the wheel to stop."""
        if not (self.map_view and self.groups and not self.busy and self.on_map):
            return
        try:
            zoom, lat, lon = core.parse_map_url(self.url.get())
            width = self.width_m()
        except ValueError:
            return
        step = 0.8 if event.delta > 0 else 1.25          # wheel up zooms in
        new_width = min(max(width * step, 200), 600000)
        # keep the ground under the pointer where it is
        shift = (width - new_width) / core.SIZE / 111320
        new_lat = lat - (event.y - core.SIZE / 2) * shift
        new_lon = lon + (event.x - core.SIZE / 2) * shift / math.cos(math.radians(lat))
        self.url.set(f"https://opentopomap.org/#map={zoom:g}/{new_lat:.5f}/{new_lon:.5f}")
        self.width_km.set(f"{new_width / 1000:.2f}")
        self.show_zoomed(new_lat, new_lon, self.width_m())
        self.cancel_zoom()
        self.zoom_job = self.after(500, self.zoom_done)

    def show_zoomed(self, lat, lon, width):
        """Stretch the picture already on screen to the new view, as a stand-in."""
        old_lat, old_lon, old_width = self.map_view
        scale = width / old_width
        per_pixel = old_width / core.SIZE / 111320
        dx = (lon - old_lon) * math.cos(math.radians(old_lat)) / per_pixel
        dy = (old_lat - lat) / per_pixel
        half = core.SIZE / 2
        image = self.map_image.transform(
            (core.SIZE, core.SIZE), Image.AFFINE,
            (scale, 0, half + dx - half * scale, 0, scale, half + dy - half * scale),
            fillcolor="#ddd8cc")
        self.show_image(image, self.caption.cget("text"))
        self.on_map = True
        self.say(f"Area width {width / 1000:.2f} km")

    def cancel_zoom(self):
        if self.zoom_job:
            self.after_cancel(self.zoom_job)
            self.zoom_job = None

    def zoom_done(self):
        if self.busy:
            self.zoom_job = self.after(300, self.zoom_done)
            return
        self.zoom_job = None
        self.fetch()

    def on_click(self, event):
        """Toggle the lake under the click, or the waterway nearest to it."""
        if self.kind == "canyon":
            return
        best, best_distance = None, 8.0
        if self.kind == "lake":      # the smallest first: ponds inside larger outlines
            for index in range(len(self.groups) - 1, -1, -1):
                if lakecore.contains(self.groups[index], event.x, event.y):
                    best = index
                    break
        for index, group in enumerate(self.groups if self.kind == "river" else []):
            for line in group["lines"]:
                for (x0, y0), (x1, y1) in zip(line, line[1:]):
                    dx, dy = x1 - x0, y1 - y0
                    t = ((event.x - x0) * dx + (event.y - y0) * dy) / (dx * dx + dy * dy or 1e-9)
                    t = min(max(t, 0), 1)
                    distance = math.hypot(event.x - x0 - t * dx, event.y - y0 - t * dy)
                    if distance < best_distance:
                        best, best_distance = index, distance
        if best is None:
            return
        if self.ways.selection_includes(best):
            self.ways.selection_clear(best)
        else:
            self.ways.selection_set(best)
            self.ways.see(best)
        self.show_map()

    def preview(self):
        if not self.is_current():
            self.fetch(then=self.preview)
            return
        try:
            shape = self.settings()
        except ValueError as error:
            messagebox.showerror("StampMaker", str(error))
            return
        kind, groups, ground = self.kind, self.chosen_groups(), self.ground()
        if not groups:
            self.say("Choose something on the map or in the list.")
            return
        self.say("Drawing...")
        def work():
            rgba = core.render(kind, groups, shape)
            note = f"Stamp preview (water as on ground at {ground})" if kind == "lake" \
                else "Stamp preview (on flat ground)"
            return rgba, note

        def done(result):
            if kind == self.kind:
                rgba, note = result
                picture, change = self.picture_of(rgba, ground)
                self.show_image(picture, note)
                if change is not None:
                    self.panel.set_change(change)
                    self.mark_slice()
                self.say("Save to list when you are happy with it.")

        self.run_in_background(work, done)

    def save_entry(self):
        existing = self.entry()
        if existing and existing.get("locked"):
            messagebox.showinfo("StampMaker", "This stamp is locked. Unlock it before changing it.")
            return
        try:
            url = self.url.get().strip()
            core.parse_map_url(url)
            width = self.width_m()
            shape = self.settings()
        except ValueError as error:
            messagebox.showerror("StampMaker", str(error))
            return
        if self.groups and self.is_current():
            waterways = self.chosen()
        elif existing and existing["url"] == url and existing["width_m"] == width:
            waterways = existing["waterways"]
        else:
            self.say("Press Find first.")
            return
        if not waterways:
            self.say("Choose something on the map or in the list.")
            return
        entry = dict(existing) if existing else {"id": uuid.uuid4().hex, "type": self.kind, "locked": False}
        name = self.file.get().strip()
        if entry["type"] in core.TERRAIN:          # keep the name in step with the biome
            name = core.with_biome(name, entry["type"], shape["biome"])
            self.file.set(name)
        problem = core.name_problem(self.data, entry, name, shape.get("biome", 0))
        renamed = existing is not None and existing["file"] != name
        target = core.output_dir(self.data) / f"{name}{core.suffix(entry['type'])}"
        if not problem and (existing is None or renamed) and target.exists():
            problem = "A file with that name is already in the output folder."
        if problem:
            messagebox.showerror("StampMaker", problem)
            return
        if renamed:
            old = core.stamp_path(self.data, existing)
            if old.exists():
                old.rename(target)
        entry.update(file=name, description=self.desc.get().strip(), url=url, width_m=width,
                     waterways=waterways, **shape)
        entry.pop("channel_width", None)
        entry.pop("bed_depth", None)
        if existing:
            existing.clear()
            existing.update(entry)
        else:
            self.data["stamps"].append(entry)
        core.save_list(self.data)
        self.entry_id = entry["id"]
        self.refresh_list()
        self.tree.selection_set(entry["id"])
        self.say(f"Saved {name}. Generate to build it.")
        return True

    def generate(self):
        def done(result):
            built, skipped, failed = result
            core.save_list(self.data)          # remembers what each PNG was built from
            self.refresh_list()
            self.say(f"Built {built}, skipped {skipped} locked, {len(failed)} failed.")
            if self.entry() and not self.unsaved_changes():
                self.show_built()
            if failed:
                messagebox.showwarning("StampMaker", "\n".join(failed))

        self.say("Generating...")
        self.run_in_background(lambda: core.generate(self.data), done)


if __name__ == "__main__":
    App().mainloop()
