"""Shared desktop controls for rendered elements and tracker setup."""

from dataclasses import asdict, replace
import tkinter as tk
from tkinter import colorchooser, filedialog, ttk

from creative_panel import MODES as CREATIVE_MODES, TITLES, CreativePanel
from creative_settings import (CONTOURS, CRT, ETHEREAL, FINISH_RANGES, ISOLATION_OUTPUTS, ISOLATION_RANGES, ISOLATION_SCOPES, LIGHT_SCOPES, STROKE_PROFILES,
                               SUBJECT_RANGES, TEMPORAL_RANGES, TORUS, TRAIL_RANGES)
from dots_effect import DOTS
from dots_panel import DotsPanel
from graphics_settings import (
    ASCII, DETECTORS, GRAPHIC_MODES, LINES, MARKS, PATH_MOTIONS, SHAPES, TEXT_SOURCES, VECTORS,
    TEXT_ALIGN, TEXT_CASES, TEXT_FIELDS, TEXT_FONTS, TEXT_ORDERS, TEXT_SPLITS, TEXT_STYLES,
)
from look_art import (DITHER_COLORS, DITHER_RANGES, GlobalDitherArt, OUTLINE_SHAPES, PATCH_BLENDS, PATCH_RANGES,
                      SAMPLERS, SCENE_LINKS, SCENE_RANGES, SCENE_SHAPES, SCREENS,
                      VECTOR_GEOMETRY, VECTOR_HEADS, VECTOR_RANGES, VECTOR_TIPS)
from nexus_detection import COLOR_BANDS, COLOR_DETECTORS, POSE_DETECTORS, SEMANTIC_DETECTORS
from scene_effects import SCENE_MODES, WEB
from studio_effects import ARTWORK, AUTO, DITHER, MOSAIC, OUTLINE, SIGNAL, SUBJECT


TRACKING_MODES = tuple(mode for mode in SCENE_MODES if mode not in (CONTOURS, CRT))
TRAIL_MODES = (CRT, CONTOURS, VECTORS, WEB, ASCII)
LINELESS_MODES = (DOTS, CRT, DITHER, MOSAIC, ARTWORK)
PATCH_MODES = {
    MOSAIC: ("Pixels", ("sampler", "pixel_aspect", "tint_mix")),
    SIGNAL: ("Signal", ("edge_threshold", "edge_strength", "grid_strength", "horizontal", "vertical", "scanlines")),
    OUTLINE: ("Tracking outline", ("outline_shape", "lost_notice")),
    ARTWORK: ("Overlay", ("art_blend", "art_scale", "art_rotation", "art_x", "art_y", "art_mirror")),
}
SCENE_STYLE_MODES = tuple(mode for mode in TRACKING_MODES if mode not in (*GRAPHIC_MODES, TORUS, ETHEREAL))


class ControlsWindow(tk.Toplevel):
    def __init__(self, app, title, size, minimum):
        super().__init__(app)
        self.app = app
        self.title(title)
        self.geometry(size)
        self.minsize(*minimum)
        self.protocol("WM_DELETE_WINDOW", self.finish)
        self.pending = None
        self.syncing = False
        self.last_field = ""
        self.valid = True
        self.variables = {}
        self.message = tk.StringVar(self, "Changes update the preview while it plays or pauses.")
        self.content = ttk.Frame(self, padding=(10, 8))
        self.content.pack(fill="both", expand=True)
        bottom = ttk.Frame(self, padding=(12, 4, 12, 10))
        bottom.pack(fill="x")
        ttk.Label(bottom, textvariable=self.message, wraplength=480).pack(side="left", fill="x", expand=True)
        ttk.Button(bottom, text="Close", command=self.finish).pack(side="right")

    def add_variables(self, values):
        for key, value in values.items():
            cls = tk.BooleanVar if type(value) is bool else tk.IntVar if type(value) is int else tk.StringVar
            variable = cls(self, value)
            variable.trace_add("write", lambda *_, field=key: self.change(field))
            self.variables[key] = variable

    def title_row(self, tab, row, text):
        ttk.Label(tab, text=text, width=26).grid(row=row, column=0, sticky="w", pady=2)

    def select(self, tab, row, caption, key, values, state="readonly"):
        self.title_row(tab, row, caption)
        ttk.Combobox(tab, state=state, textvariable=self.variables[key],
                     values=values).grid(row=row, column=1, columnspan=2, sticky="ew", pady=2)

    def slider(self, tab, row, caption, key, minimum, maximum):
        self.title_row(tab, row, caption)
        tk.Scale(tab, from_=minimum, to=maximum, resolution=1, orient="horizontal", showvalue=False,
                 variable=self.variables[key], width=12, sliderlength=14, highlightthickness=0,
                 borderwidth=0).grid(row=row, column=1, sticky="ew")
        self.number(tab, row, key, minimum, maximum, 2)

    def number(self, tab, row, key, minimum, maximum, column):
        ttk.Spinbox(tab, from_=minimum, to=maximum, textvariable=self.variables[key], width=6).grid(
            row=row, column=column, sticky="w", padx=(8, 0), pady=2)

    def toggle(self, tab, row, caption, key):
        ttk.Checkbutton(tab, text=caption, variable=self.variables[key]).grid(
            row=row, column=1, columnspan=2, sticky="w", pady=4)

    @staticmethod
    def note(tab, row, text):
        label = ttk.Label(tab, text=text, wraplength=510)
        label.grid(row=row, column=0, columnspan=3, sticky="w", pady=(7, 0))
        return label

    def change(self, field):
        if not self.syncing:
            self.last_field = field
            if self.pending is None:
                self.pending = self.after(80, self.apply)

    def cancel_pending(self):
        if self.pending is not None:
            self.after_cancel(self.pending)
            self.pending = None

    def apply(self):
        self.cancel_pending()
        try:
            self.commit({key: variable.get() for key, variable in self.variables.items()})
        except (tk.TclError, ValueError) as error:
            self.message.set(str(error))
            self.valid = False
        else:
            self.message.set("Preview updated. Save a preset to reuse these settings.")
            self.valid = True
        return self.valid

    def sync_values(self, values):
        self.cancel_pending()
        self.syncing = True
        try:
            for key, value in values.items():
                self.variables[key].set(value)
        finally:
            self.syncing = False
        self.valid = True
        self.last_field = ""
        self.message.set("Changes update the preview while it plays or pauses.")

    def flush(self):
        return self.apply() if self.pending is not None else self.valid

    def color_field(self, tab, row, caption, key):
        self.title_row(tab, row, caption)
        field = ttk.Frame(tab)
        field.grid(row=row, column=1, columnspan=2, sticky="w", pady=3)
        ttk.Entry(field, textvariable=self.variables[key], width=10).pack(side="left")
        ttk.Button(field, text="Choose…", command=lambda: self.color(key)).pack(side="left", padx=(6, 0))

    def color(self, key):
        try:
            _, color = colorchooser.askcolor(self.variables[key].get(), parent=self)
        except tk.TclError:
            _, color = colorchooser.askcolor(parent=self)
        if color:
            self.variables[key].set(color)

    def finish(self):
        if self.flush():
            self.close()


class DitherPanel(ControlsWindow):
    def __init__(self, app, options):
        super().__init__(app, "Nexus · Dithering", "565x425", (500, 405))
        self.add_variables(asdict(options))
        self.content.columnconfigure(1, weight=1)
        self.build(self.content)

    def build(self, tab):
        self.toggle(tab, 0, "Enable global dither", "enabled")
        self.slider(tab, 1, "Overlay opacity %", "opacity", 0, 100)
        pages = ttk.Notebook(tab)
        pages.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(5, 0))
        pattern = ttk.Frame(pages, padding=8)
        color = ttk.Frame(pages, padding=8)
        for panel, name in ((pattern, "Pattern & tone"), (color, "Color")):
            panel.columnconfigure(1, weight=1)
            pages.add(panel, text=name)
        self.select(pattern, 0, "Screen", "screen", SCREENS)
        for row, (key, title) in enumerate((("cell", "Cell size (pixels)"), ("levels", "Tonal levels"),
                                              ("screen_strength", "Screen strength %"), ("brightness", "Brightness"),
                                              ("contrast", "Contrast"), ("shadow", "Shadow floor %")), 1):
            limits = (1, DITHER_RANGES[key][1]) if key == "cell" else DITHER_RANGES[key]
            self.slider(pattern, row, title, ""+key, *limits)
        self.toggle(pattern, 7, "Invert tones", "invert")
        self.select(color, 0, "Palette", "color", DITHER_COLORS)
        self.color_field(color, 1, "Tint color", "tint")
        self.color_field(color, 2, "Duotone shadow", "dark_color")
        self.color_field(color, 3, "Duotone highlight", "light_color")
        self.note(tab, 3, "Applies to the whole image after the selected look, including any overlay or tracked layers. "
                          "These settings carry across looks and are saved with presets.")

    def commit(self, values):
        self.app.apply_controls(global_dither=GlobalDitherArt(**values))

    def synchronize(self, options):
        self.sync_values(asdict(options))

    def close(self):
        self.cancel_pending()
        self.app.dither_panel = None
        self.destroy()


class GraphicsPanel(ControlsWindow):
    def __init__(self, app, look):
        super().__init__(app, "Nexus · Live controls", "810x610", (755, 565))
        self.mode = None
        self.look_panel = None
        self.words = None
        self.tabs = ttk.Notebook(self.content)
        self.tabs.pack(fill="both", expand=True)
        self.detector_status = None
        self.synchronize(look)

    @staticmethod
    def values(look):
        common = {} if look.mode == DOTS else {"opacity": look.opacity}
        if look.mode not in (DOTS, CRT, ARTWORK):
            common["tint"] = look.tint
        if look.mode in (DITHER, MOSAIC, SIGNAL):
            common["detail"] = look.detail
        if look.mode in SCENE_MODES:
            common["animation_speed"] = look.animation_speed
        if look.mode == ARTWORK:
            common["artwork"] = look.artwork
        graphic = {}
        if look.mode in GRAPHIC_MODES:
            graphic = {key: value for key, value in asdict(look.graphics).items()
                       if key not in ("custom_text", "stroke", "vector_width", *TrackingPanel.DETECTION_FIELDS)
                       and not key.startswith("ascii_")}
        elif look.mode in SCENE_STYLE_MODES:
            graphic = {key: getattr(look.graphics, key) for key in TEXT_FIELDS}
        finish = asdict(look.finish)
        finish["glow_enabled"] = bool(look.finish.bloom)
        finish["width"] = f"{look.finish.width/100:.2f}" if look.finish.width else "Auto"
        if look.mode in LINELESS_MODES:
            del finish["width"], finish["density"]
        mode = look.mode
        specific = {}
        if mode == VECTORS:
            specific = {"vector_"+key: val for key, val in asdict(look.vector_art).items()}
        elif mode == DITHER:
            specific = {"dither_"+key: val for key, val in asdict(look.dither_art).items()}
        elif mode in PATCH_MODES:
            specific = {"patch_"+key: getattr(look.patch_art, key) for key in PATCH_MODES[mode][1]}
        elif mode in SCENE_STYLE_MODES:
            specific = {"scene_"+key: val for key, val in asdict(look.scene_art).items()}
        stability = {"stable_"+key: val for key, val in asdict(look.temporal).items()}
        isolation = {"iso_"+key: val for key, val in asdict(look.isolation).items()}
        trails = {"trail_"+key: val for key, val in asdict(look.trail_art).items()} if mode in TRAIL_MODES else {}
        return {**common, **graphic, **finish, **specific, **stability, **isolation, **trails}

    def clear_tabs(self):
        if self.look_panel is not None:
            self.look_panel.close()
            self.look_panel = None
        for tab in self.tabs.tabs():
            self.tabs.nametowidget(tab).destroy()
        self.variables.clear()
        self.words = None
        self.detector_status = None

    def page(self, name):
        frame = ttk.Frame(self.tabs, padding=10)
        frame.columnconfigure(1, weight=1)
        self.tabs.add(frame, text=name)
        return frame

    def build_tabs(self, look):
        if self.mode != DOTS:
            self.appearance(self.page("Appearance"))
        self.special_tab = None
        if self.mode == DOTS or self.mode in CREATIVE_MODES:
            name = "Soft Dots" if self.mode == DOTS else TITLES[self.mode]
            self.special_tab = self.page(name)
            panel = DotsPanel if self.mode == DOTS else CreativePanel
            self.look_panel = panel(self.special_tab, self.app, look)
            self.look_panel.pack(fill="both", expand=True)
        elif self.mode == DITHER:
            self.special_tab = self.page("Dither")
            self.dither_page(self.special_tab)
        elif self.mode in PATCH_MODES:
            self.special_tab = self.page(PATCH_MODES[self.mode][0])
            self.patch_page(self.special_tab)
        if self.mode in SCENE_STYLE_MODES:
            self.scene_page(self.page("Scene style"))
        if self.mode in GRAPHIC_MODES:
            self.marks(self.page("Marks & links"))
            self.motion_page(self.page("Line motion"))
        if self.mode == VECTORS:
            self.vector_page(self.page("Vector design"))
        if self.mode in (*GRAPHIC_MODES, *SCENE_STYLE_MODES):
            self.text(self.page("Text"))
        self.lighting(self.page("Lighting"))
        self.stability_page(self.page("Stability"))
        self.isolation_page(self.page("Isolation"))
        dither = self.page("Global dither")
        ttk.Button(dither, text="Open Dithering…", command=self.app.open_dither).grid(row=0, column=0, sticky="w")
        self.note(dither, 1, "Dithering opens its own window. Ordered dither controls for a selected region stay under Dither.")
        if self.mode in (*TRACKING_MODES, CRT) or self.mode in PATCH_MODES or self.mode == DITHER:
            self.detector_page(self.page("Detector"))
        if self.mode == DITHER:
            self.tabs.select(self.special_tab)

    def select_look_settings(self):
        if self.special_tab is not None:
            self.tabs.select(self.special_tab)

    def appearance(self, tab):
        self.slider(tab, 0, "Effect opacity %", "opacity", 0, 100)
        if "tint" in self.variables:
            self.color_field(tab, 1, "Effect tint", "tint")
        if "detail" in self.variables:
            self.slider(tab, 2, "Pattern size", "detail", 2, 24)
        if "animation_speed" in self.variables:
            self.slider(tab, 3, "Animation speed %", "animation_speed", 0, 250)
        if "artwork" in self.variables:
            self.title_row(tab, 4, "Overlay image")
            ttk.Button(tab, text="Choose image…", command=self.choose_artwork).grid(row=4, column=1, sticky="w")
            ttk.Label(tab, textvariable=self.variables["artwork"], wraplength=425).grid(
                row=5, column=1, columnspan=2, sticky="w")
        if "width" in self.variables:
            self.select(tab, 4, "Line width (px)", "width",
                        ("Auto", "0.05", "0.10", "0.25", "0.50", "1.00", "1.50", "2.00", "4.00", "8.00"),
                        state="normal")
            self.slider(tab, 5, "Line density %", "density", *FINISH_RANGES["density"])
            self.note(tab, 6, "Width applies to boxes, links, paths, and outlines. Auto uses the look’s saved strokes. "
                              "1.00 is one rendered pixel. Fractions soften the stroke. "
                              "Density changes how many lines are drawn.")
        if self.mode in TRAIL_MODES:
            self.slider(tab, 8, "Trail frequency (Hz)", "trail_rate", *TRAIL_RANGES["rate"])
            self.slider(tab, 9, "Trail smoothing %", "trail_smooth", *TRAIL_RANGES["smooth"])
            hint = ("Frequency changes the spacing of Echo copies. Smoothing rounds their paths."
                    if self.mode == CONTOURS else
                    "Zero uses the look's built-in cadence. Smoothing softens transitions between samples.")
            self.note(tab, 10, hint)

    def dither_page(self, tab):
        self.select(tab, 0, "Screen", "dither_screen", SCREENS)
        for row, (key, title) in enumerate((("cell", "Cell size (0 = Auto)"), ("levels", "Tonal levels"),
                                              ("screen_strength", "Screen strength %"), ("brightness", "Brightness"),
                                              ("contrast", "Contrast"), ("shadow", "Shadow floor %")), 1):
            self.slider(tab, row, title, "dither_"+key, *DITHER_RANGES[key])
        self.toggle(tab, 7, "Invert tones", "dither_invert")
        self.select(tab, 8, "Palette", "dither_color", DITHER_COLORS)
        self.color_field(tab, 9, "Duotone shadow", "dither_dark_color")
        self.color_field(tab, 10, "Duotone highlight", "dither_light_color")
        self.note(tab, 11, "Auto cell size uses Pattern size on Appearance. In Tint mode the Effect tint controls color. "
                           "Drag a subject box on frame one, then press Play preview.")

    def isolation_page(self, tab):
        self.select(tab, 0, "Apply effects to", "iso_scope", ISOLATION_SCOPES)
        self.select(tab, 1, "Output", "iso_output", ISOLATION_OUTPUTS)
        for row, (key, label) in enumerate((("edge", "Shrink / expand edge"),
                                           ("feather", "Feather"), ("refine", "Edge detail %"),
                                           ("bias", "Matte coverage")), 2):
            self.slider(tab, row, label, "iso_"+key, *ISOLATION_RANGES[key])
        self.color_field(tab, 6, "Cutout fill", "iso_fill")
        self.note(tab, 7, "Subject only and Background only mask the effects, including Global dither. "
                          "Use Composite to keep the footage visible. Matte view shows the AI mask.")

    def stability_page(self, tab):
        self.toggle(tab, 0, "Stabilize across frames", "stable_enabled")
        self.toggle(tab, 1, "Analyze footage before tracking", "stable_analyze")
        for row, (key, label) in enumerate((
                ("strength", "Smoothing %"), ("response", "Motion response %"),
                ("hold", "Hold missing (frames)"), ("confirm", "Confirm after scans")), 2):
            self.slider(tab, row, label, "stable_"+key, *TEMPORAL_RANGES[key])
        if self.mode == CONTOURS:
            self.slider(tab, 6, "Outline scan every (frames)", "stable_outline_interval",
                        *TEMPORAL_RANGES["outline_interval"])
        self.note(tab, 7, "Analysis checks motion forward and backward before preview or export. The result is "
                          "cached for the clip and reused across looks. Smoothing dampens small changes. Raise Motion response to follow fast movement "
                          "more closely. Hold carries a target through short misses. Confirm filters brief "
                          "detections in contour and blob-based looks. Intentional animation keeps playing.")

    def patch_page(self, tab):
        fields = {
            MOSAIC: (("sampler", "Pixel sampler", SAMPLERS), ("pixel_aspect", "Pixel width %"), ("tint_mix", "Tint mix %")),
            SIGNAL: (("edge_threshold", "Edge threshold"), ("edge_strength", "Edge strength %"),
                     ("grid_strength", "Grid strength %"), ("horizontal", "Horizontal grid", None),
                     ("vertical", "Vertical grid", None), ("scanlines", "Dark scanlines", None)),
            OUTLINE: (("outline_shape", "Outline style", OUTLINE_SHAPES), ("lost_notice", "Show target-lost message", None)),
            ARTWORK: (("art_blend", "Blend", PATCH_BLENDS), ("art_scale", "Image scale %"),
                      ("art_rotation", "Rotation (°)"), ("art_x", "Offset X %"), ("art_y", "Offset Y %"),
                      ("art_mirror", "Mirror image", None)),
        }
        for row, (key, caption, *options) in enumerate(fields[self.mode]):
            name = "patch_"+key
            if not options:
                self.slider(tab, row, caption, name, *PATCH_RANGES[key])
            elif options[0] is None:
                self.toggle(tab, row, caption, name)
            else:
                self.select(tab, row, caption, name, options[0])
        self.note(tab, len(fields[self.mode]), "The effect follows your first-frame selection. "
                                              "For perspective changes, choose Surface corners under Advanced → Tracking.")

    def scene_page(self, tab):
        self.slider(tab, 0, "Background grade %", "scene_grade", *SCENE_RANGES["grade"])
        self.select(tab, 1, "Box style", "scene_box_shape", SCENE_SHAPES)
        self.slider(tab, 2, "Box size %", "scene_box_scale", *SCENE_RANGES["box_scale"])
        self.select(tab, 3, "Link style", "scene_link_style", SCENE_LINKS)
        self.slider(tab, 4, "Link reach %", "scene_link_reach", *SCENE_RANGES["link_reach"])
        self.slider(tab, 5, "Link opacity %", "scene_link_opacity", *SCENE_RANGES["link_opacity"])
        self.toggle(tab, 6, "Show anchor marks", "scene_anchor_marks")
        self.note(tab, 7, "Auto retains the look’s starting shapes. Use Text for labels and Advanced → Layers for layer switches.")

    def detector_page(self, tab):
        self.detector_status = self.note(tab, 0, "")
        ttk.Button(tab, text="Detector settings…", command=self.app.open_tracking).grid(
            row=1, column=0, sticky="w", pady=10)
        self.note(tab, 2, "These are the same settings available from Advanced → Tracking. "
                          "They update together during preview.")

    def update_detector_summary(self, summary):
        if self.detector_status is not None:
            self.detector_status.configure(text=summary)

    def lighting(self, tab):
        self.toggle(tab, 0, "Enable glow", "glow_enabled")
        self.select(tab, 1, "Apply lighting to", "scope", LIGHT_SCOPES)
        for row, (key, caption) in enumerate((("luminance", "Luminance"), ("glow", "Glow %"),
                                               ("glow_radius", "Glow radius"),
                                               ("glow_threshold", "Glow threshold %")), 2):
            self.slider(tab, row, caption, key, *FINISH_RANGES[key])
        self.note(tab, 6, "Shapes & vectors lights drawn marks. Effect only also includes texture and grading. "
                          "Whole frame also lights the footage. Lower the threshold for very thin lines.")

    def choose_artwork(self):
        path = filedialog.askopenfilename(parent=self, title="Choose overlay image",
                                          filetypes=[("PNG or JPG", "*.png *.jpg *.jpeg")])
        if path:
            self.variables["artwork"].set(path)

    def marks(self, tab):
        self.select(tab, 0, "Show", "marks", MARKS)
        self.select(tab, 1, "Box style", "shape", SHAPES)
        self.slider(tab, 2, "Box size %", "box_scale", 20, 300)
        self.select(tab, 3, "Line style", "line_style", LINES)
        self.slider(tab, 4, "Links per target", "link_density", 0, 6)
        self.slider(tab, 5, "Link reach %", "link_range", 0, 100)
        self.slider(tab, 6, "Vector length %", "vector_gain", 0, 350)
        self.note(tab, 7, "Links per target sets the connection limit for each target. "
                          "Enable links and trails under Advanced → Layers.")

    def vector_page(self, tab):
        book = ttk.Notebook(tab)
        book.pack(fill="both", expand=True)
        shaft, heads = (ttk.Frame(book, padding=9) for _ in range(2))
        for page, title in ((shaft, "Stroke"), (heads, "Arrowheads")):
            page.columnconfigure(1, weight=1)
            book.add(page, text=title)
        self.select(shaft, 0, "Vector path", "vector_geometry", VECTOR_GEOMETRY)
        self.select(shaft, 1, "Stroke profile", "vector_profile", STROKE_PROFILES)
        for row, (key, label) in enumerate((("profile_amount", "Profile strength %"), ("spacing", "Pattern spacing"),
                                           ("fill", "Slit coverage %")), 2):
            self.slider(shaft, row, label, "vector_"+key, *VECTOR_RANGES[key])
        self.note(shaft, 5, "Automatic keeps the look’s path style. The profile describes the stroke along it. "
                             "Width and density are under Appearance, with animation under Line motion.")
        self.select(heads, 0, "Place arrowheads", "vector_heads", VECTOR_HEADS)
        self.select(heads, 1, "Arrowhead style", "vector_tip_style", VECTOR_TIPS)
        self.toggle(heads, 2, "Reverse arrowhead direction", "vector_reverse")
        for row, (key, label) in enumerate((("head_position", "Placement along line %"), ("head_count", "Repeat count"),
                                            ("head_size", "Head length %"), ("head_width", "Head spread %")), 3):
            self.slider(heads, row, label, "vector_"+key, *VECTOR_RANGES[key])
        self.note(heads, 7, "Set placement to None for plain streaks. Placement moves the heads inward. Repeat count "
                             "applies when Repeating is selected. Reverse turns the heads without changing the vector itself.")

    def text(self, tab):
        pages = ttk.Notebook(tab)
        pages.pack(fill="both", expand=True)
        content = ttk.Frame(pages, padding=9)
        style = ttk.Frame(pages, padding=9)
        for page, title in ((content, "Content & order"), (style, "Typography")):
            page.columnconfigure(1, weight=1)
            pages.add(page, text=title)
        self.select(content, 0, "Label source", "label_source", TEXT_SOURCES)
        self.select(content, 1, "Split pasted text by", "text_split", TEXT_SPLITS)
        self.select(content, 2, "Assign in reading order", "text_order", TEXT_ORDERS)
        text_row = ttk.Frame(content)
        text_row.grid(row=3, column=0, columnspan=3, pady=(8, 2), sticky="nsew")
        content.rowconfigure(3, weight=1)
        self.words = tk.Text(text_row, height=7, wrap="word", undo=True,
                             font=("Segoe UI", 10), padx=8, pady=6)
        self.words.pack(side="left", fill="both", expand=True)
        self.words.bind("<<Modified>>", self.text_changed)
        scroll = ttk.Scrollbar(text_row, orient="vertical", command=self.words.yview)
        scroll.pack(side="right", fill="y")
        self.words.configure(yscrollcommand=scroll.set)
        self.note(content, 4, "Top or bottom order reassigns snippets as points move so the text stays readable. "
                              "Track ID keeps each snippet with a point. Enable Labels under Advanced → Layers.")

        self.select(style, 0, "Typeface", "label_font", TEXT_FONTS)
        self.select(style, 1, "Text style", "label_style", TEXT_STYLES)
        self.select(style, 2, "Letter case", "label_case", TEXT_CASES)
        self.select(style, 3, "Align around anchor", "label_align", TEXT_ALIGN)
        self.slider(style, 4, "Label size %", "label_size", 40, 250)
        self.slider(style, 5, "Label density %", "label_density", 0, 100)
        self.slider(style, 6, "Letter spacing", "label_spacing", 0, 16)
        self.slider(style, 7, "Label opacity %", "label_opacity", 0, 100)
        toggles = ttk.Frame(style)
        toggles.grid(row=8, column=1, sticky="w")
        for caption, key in (("Bold", "label_bold"), ("Italic", "label_italic")):
            ttk.Checkbutton(toggles, text=caption, variable=self.variables[key]).pack(side="left", padx=(0, 10))
        self.color_field(style, 9, "Label color", "label_color")
        self.note(style, 10, "Leave color blank to use the effect's tint. Bold and italic use the installed font variants.")

    def motion_page(self, tab):
        self.select(tab, 0, "Animation pattern", "path_motion", PATH_MOTIONS)
        for row, (label, key, lo, hi) in enumerate((
            ("Vertices", "vertices", 2, 24), ("Branches per path", "branches", 0, 6),
            ("Motion amount %", "path_amount", 0, 100), ("Path speed %", "path_speed", 0, 250),
            ("Curve / branch bend %", "path_bend", 0, 100),
        ), 1):
            self.slider(tab, row, label, key, lo, hi)
        self.note(tab, 6, "Vertices shape curves, glitches, and dashes. Path speed scales line motion within the overall animation speed.")

    def text_changed(self, _event):
        if self.words is not None and self.words.edit_modified():
            self.words.edit_modified(False)
            self.change("custom_text")

    def commit(self, values):
        look = self.app.current_look()
        finish = {key: values.pop(key) for key in (*FINISH_RANGES, "scope", "glow_enabled") if key in values}
        if self.last_field != "glow_enabled" and not finish["glow"]:
            finish["glow_enabled"] = look.finish.glow_enabled
        if self.last_field == "glow" and not look.finish.glow and finish["glow"]:
            finish["glow_enabled"] = True
            self.syncing = True
            self.variables["glow_enabled"].set(True)
            self.syncing = False
        if self.last_field == "glow_enabled" and finish["glow_enabled"] and not finish["glow"]:
            finish["glow"] = 58
            self.syncing = True
            self.variables["glow"].set(58)
            self.syncing = False
        if "width" in values:
            entry = values.pop("width").strip()
            try:
                pixels = 0 if entry.lower() == "auto" else float(entry)
                if entry.lower() != "auto" and not .01 <= pixels <= 8:
                    raise ValueError
            except ValueError as error:
                raise ValueError("Set line width to Auto or enter 0.01 to 8 pixels.") from error
            finish["width"] = round(pixels*100)
        graphic = {key: values.pop(key) for key in asdict(look.graphics).keys() & values.keys()}
        if self.words is not None:
            words = self.words.get("1.0", "end-1c")
            if words != look.graphics.custom_text and words.strip() and graphic["label_source"] != "Custom":
                graphic["label_source"] = "Custom"
                self.syncing = True
                self.variables["label_source"].set("Custom")
                self.syncing = False
            graphic["custom_text"] = words
        if self.mode == CONTOURS and finish["density"] != look.finish.density:
            values["outline_art"] = replace(look.outline_art, density=100)
        for prefix, field in (("dither_", "dither_art"), ("patch_", "patch_art"), ("scene_", "scene_art"),
                              ("vector_", "vector_art"), ("stable_", "temporal"), ("iso_", "isolation"), ("trail_", "trail_art")):
            fields = {key[len(prefix):]: values.pop(key) for key in tuple(values) if key.startswith(prefix)}
            if fields:
                values[field] = replace(getattr(look, field), **fields)
        self.app.apply_controls(graphics=replace(look.graphics, **graphic),
                                finish=replace(look.finish, **finish), **values)

    def synchronize(self, look):
        title = "Nexus · Live controls"
        if self.app.active_target == SUBJECT:
            title += f" · Layer {self.app.layer_index+1}"
        self.title(title)
        values = self.values(look)
        selected = self.tabs.tab(self.tabs.select(), "text") if self.tabs.select() else None
        if self.mode != look.mode:
            self.cancel_pending()
            self.clear_tabs()
            self.mode = look.mode
            self.add_variables(values)
            self.build_tabs(look)
            if (self.mode != DITHER and selected in ("Appearance", "Lighting")
                    or selected in ("Stability", "Isolation", "Global dither")):
                for tab in self.tabs.tabs():
                    if self.tabs.tab(tab, "text") == selected:
                        self.tabs.select(tab)
                        break
        self.sync_values(values)
        self.update_detector_summary(self.app.detector_summary.get())
        if self.look_panel is not None:
            self.look_panel.synchronize(look)
        if self.words is not None:
            self.words.delete("1.0", "end")
            self.words.insert("1.0", look.graphics.custom_text)
            self.words.edit_modified(False)

    def flush(self):
        pending_text = (self.words is not None
                        and self.words.get("1.0", "end-1c") != self.app.current_look().graphics.custom_text)
        valid = self.apply() if pending_text else super().flush()
        return valid and (self.look_panel is None or self.look_panel.flush())

    def close(self):
        self.cancel_pending()
        self.clear_tabs()
        self.app.graphics_panel = None
        self.destroy()


class TrackingPanel(ControlsWindow):
    DETECTION_FIELDS = ("detector", "threshold", "interval", "spacing", "min_size", "max_size",
                        "color_band", "hue", "hue_range", "saturation", "color_value", "confidence")
    LOOK_FIELDS = ("detail", "tracking_speed", "min_boxes", "max_boxes")

    def __init__(self, app, look):
        super().__init__(app, "Nexus · Detector settings", "650x460", (565, 435))
        self.kind = None
        self.synchronize(look)

    def build_detector(self, tab):
        self.select(tab, 0, "Detector", "detector", DETECTORS)
        self.slider(tab, 1, "Threshold", "threshold", 1, 254)
        self.slider(tab, 2, "Confidence %", "confidence", 15, 95)
        self.select(tab, 3, "Color band", "color_band", COLOR_BANDS)
        self.slider(tab, 4, "Custom hue (°)", "hue", 0, 359)
        self.slider(tab, 5, "Hue tolerance (°)", "hue_range", 1, 90)
        self.slider(tab, 6, "Minimum saturation", "saturation", 0, 255)
        self.slider(tab, 7, "Brightness cutoff", "color_value", 0, 255)
        self.slider(tab, 8, "Scan every N frames", "interval", 1, 120)
        self.slider(tab, 9, "Tracking response", "tracking_speed", 0, 100)
        self.slider(tab, 10, "Min boxes", "min_boxes", 0, 100)
        self.slider(tab, 11, "Max boxes", "max_boxes", 1, 100)
        self.slider(tab, 12, "Spacing (% of short edge)", "spacing", 0, 30)
        self.title_row(tab, 13, "Min region area (× 0.01%)")
        self.number(tab, 13, "min_size", 1, 3000, 1)
        self.title_row(tab, 14, "Max region area (× 0.01%)")
        self.number(tab, 14, "max_size", 1, 9500, 1)
        self.slider(tab, 15, "Feature detail", "detail", 2, 24)
        self.help = self.note(tab, 16, "")
        self.detail_rows = {row: tuple(tab.grid_slaves(row=row)) for row in (1, 2, 3, 4, 5, 6, 7, 10, 13, 14, 15)}
        self.update_detector_fields()

    def update_detector_fields(self):
        name = self.variables["detector"].get()
        band = self.variables["color_band"].get()
        hue = name == "Color regions" and band != "Black (K)"
        color = name in COLOR_DETECTORS
        features = name == "Features"
        shown = {
            1: not color and name not in SEMANTIC_DETECTORS, 2: name in SEMANTIC_DETECTORS,
            3: name == "Color regions", 4: hue and band == "Custom hue", 5: hue,
            6: hue or name == "Foliage (color estimate)", 7: color,
            10: features, 13: not features, 14: not features, 15: features,
        }
        for row, active in shown.items():
            for widget in self.detail_rows[row]:
                widget.grid() if active else widget.grid_remove()
        guide = {
            "Features": "Threshold sets corner strength. Minimum boxes is a goal when detail is available.",
            "Color regions": ("Black (K) uses a maximum brightness cutoff. Other bands use a minimum brightness and saturation."),
            "Foliage (color estimate)": "Follows green and yellow-green regions such as foliage. Similar colors can also be detected.",
            "Faces": "Works best with visible, roughly front-facing faces.",
            "Eyes": "Looks for visible eyes within detected faces.",
            "Smiles": "Looks for mouth regions within detected faces.",
            "Hands": "Detects visible palms. Occluded or edge-on hands may be missed.",
            "Feet": "Uses visible ankles, heels and toes from full-body poses. Try a higher scan interval for faster playback.",
            "People": "Detects people using body position and scale. Try a higher scan interval for faster playback.",
        }
        self.help.configure(text=guide.get(name, "Motion uses change between frames. Bright and dark blobs use luminance."))

    def values(self, look):
        if self.kind == SUBJECT:
            return {"subject_tracker": look.subject_tracker, **asdict(look.subject_motion)}
        if self.kind != AUTO:
            return {}
        return {**{key: getattr(look.graphics, key) for key in self.DETECTION_FIELDS},
                **{key: getattr(look, key) for key in self.LOOK_FIELDS}}

    def change(self, field):
        if self.syncing:
            return
        if self.kind == AUTO and field in ("detector", "color_band"):
            if field == "detector":
                name = self.variables["detector"].get()
                defaults = {"Features": 32, "Motion blobs": 13, "Bright blobs": 160, "Dark blobs": 64}
                self.syncing = True
                if name in defaults:
                    self.variables["threshold"].set(defaults[name])
                elif name in POSE_DETECTORS and self.variables["interval"].get() < 10:
                    self.variables["interval"].set(10)
                self.syncing = False
            self.update_detector_fields()
        super().change(field)

    def commit(self, values):
        if self.kind == SUBJECT:
            engine = values.pop("subject_tracker")
            options = replace(self.app.current_look().subject_motion, **values)
            self.app.apply_controls(subject_tracker=engine, subject_motion=options)
            return
        if self.kind != AUTO:
            return
        if self.last_field == "max_boxes" and values["min_boxes"] > values["max_boxes"]:
            values["min_boxes"] = values["max_boxes"]
            self.syncing = True
            self.variables["min_boxes"].set(values["min_boxes"])
            self.syncing = False
        detection = {key: values.pop(key) for key in self.DETECTION_FIELDS}
        self.app.apply_controls(graphics=replace(self.app.current_look().graphics, **detection), **values)

    def synchronize(self, look):
        target = self.app.active_target
        if self.kind != target:
            self.cancel_pending()
            for child in self.content.winfo_children():
                child.destroy()
            self.variables.clear()
            self.kind = target
            self.add_variables(self.values(look))
            tab = self.content
            tab.columnconfigure(1, weight=1)
            if target == AUTO:
                self.build_detector(tab)
            elif target == SUBJECT:
                self.select(tab, 0, "Subject tracker", "subject_tracker", ("CSRT", "KCF"))
                for row, (key, caption) in enumerate((("search", "Search range %"), ("max_step", "Max travel per frame %"),
                                                       ("smoothing", "Movement smoothing %"),
                                                       ("similarity", "Recovery match %"), ("hold", "Hold when lost (frames)")), 1):
                    self.slider(tab, row, caption, key, *SUBJECT_RANGES[key])
                self.toggle(tab, 6, "Reacquire lost subject", "recover")
                self.note(tab, 7, "Range and travel are relative to the box size. Zero travel removes the limit. "
                                  "Increase range for fast movement. Raise recovery match if the box jumps to similar objects. "
                                  "A higher smoothing value trades response speed for stability.")
            else:
                self.note(tab, 0, "Surface tracking follows texture inside a four-corner patch. "
                                  "Click the corners clockwise from top left. Right-click to undo a point.")
        self.sync_values(self.values(look))
        if target == AUTO:
            self.update_detector_fields()

    def close(self):
        self.cancel_pending()
        self.app.tracking_panel = None
        self.destroy()
