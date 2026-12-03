"""Effect-specific tabs and field help for Nexus Live controls."""

from dataclasses import asdict, replace
from pathlib import Path
from secrets import randbelow
import tkinter as tk
from tkinter import colorchooser, filedialog, ttk

from creative_settings import (
    ALIGNMENTS, ASCII_ALGORITHMS, ASCII_PALETTES, ASCII_RANGES, ASCII_SAMPLES, CAPTION_RANGES,
    COLLAGE, CONTOURS, CRT, ETHEREAL, SOFT_ASCII, SOFT_ASCII_RANGES, DEPTH_CUES, GLYPHS, GLYPH_MODES, GLYPH_ORDER,
    MAX_TILES, OUTLINE_DETECTORS,
    OUTLINE_RANGES, OUTLINE_STYLES, OUTLINE_MOTION, OUTLINE_LIGHT, STROKE_PROFILES, TILE_BLENDS, TILE_RANGES, TILE_SOURCES, TONES, VideoTile,
    TORUS, TORUS_ANCHORS, TORUS_LAYOUTS, TORUS_PALETTES, TORUS_RANGES, TorusArt,
)
from dots_effect import BACKDROPS, BLENDS, BLURS, DOT_RANGES, FILTERS, GRADES, GRADIENTS, DotsSettings
from graphics_settings import ASCII, ASCII_BACKDROPS, ASCII_COLORS
from look_art import (CRT_DEPTH_CUES, CRT_GRADIENTS, CRT_GRADIENT_SOURCES, CRT_PALETTES, CRT_RANGES,
                      CRT_SELECTIONS, ETHEREAL_BLENDS, ETHEREAL_MATTES, ETHEREAL_RANGES)


MODES = (ASCII, SOFT_ASCII, CONTOURS, COLLAGE, TORUS, CRT, ETHEREAL)
TITLES = {ASCII: "ASCII studio", SOFT_ASCII: "Soft ASCII settings", CONTOURS: "Outline settings", COLLAGE: "CCTV Studio", TORUS: "Torus settings", CRT: "CRT settings", ETHEREAL: "Aura settings"}
ASCII_FIELDS = ("ascii_size", "ascii_ramp", "ascii_color", "ascii_backdrop", "ascii_dither")
SOFT_GRAPHICS = ("ascii_ramp", "ascii_color")
SOFT_BACKDROPS = tuple("Glyphs only" if mode == "Dots only" else mode for mode in BACKDROPS)


class CreativePanel(ttk.Frame):
    def __init__(self, parent, app, look):
        super().__init__(parent)
        self.app, self.mode = app, look.mode
        self.vars = {}
        self.pending = None
        self.syncing = False
        self.feedback = tk.StringVar(value="Updates the preview while it plays or pauses.")
        self.help = tk.StringVar()
        self.book = ttk.Notebook(self)
        self.book.pack(fill="both", expand=True, padx=12, pady=(12, 5))
        self.intros = {}
        if self.mode == ASCII:
            self.add_values(asdict(look.ascii_art))
            self.add_values({key: getattr(look.graphics, key) for key in ASCII_FIELDS})
            self.ascii_tabs()
        elif self.mode == SOFT_ASCII:
            self.add_values(self.soft_values(look))
            self.soft_tabs()
        elif self.mode == CONTOURS:
            self.add_values({key: value for key, value in asdict(look.outline_art).items()
                             if key not in ("stroke", "density")})
            self.outline_tabs()
        elif self.mode == TORUS:
            self.add_values(asdict(look.torus))
            self.torus_tabs()
        elif self.mode == CRT:
            self.add_values(asdict(look.crt))
            self.crt_tabs()
        elif self.mode == ETHEREAL:
            self.add_values(asdict(look.ethereal))
            self.ethereal_tabs()
        else:
            self.collage = look.collage_art
            self.tile_index = self.caption_index = 0
            self.add_values({"object_text": self.collage.object_text, "frame": self.collage.frame})
            self.add_values(asdict(VideoTile()), "tile_")
            self.add_values(asdict(self.collage.captions[0]), "text_")
            self.collage_tabs()
            self.sync_collage()
        self.book.bind("<<NotebookTabChanged>>", self.tab_help)
        self.tab_help()
        footer = ttk.Frame(self, padding=(13, 4))
        footer.pack(fill="x")
        ttk.Label(footer, textvariable=self.help, wraplength=555, justify="left").pack(fill="x", pady=(0, 5))
        ttk.Label(footer, textvariable=self.feedback, wraplength=540).pack(fill="x")

    def add_values(self, values, prefix=""):
        for key, value in values.items():
            kind = tk.BooleanVar if type(value) is bool else tk.IntVar if type(value) is int else tk.StringVar
            variable = kind(self, value)
            self.vars[prefix+key] = variable
            variable.trace_add("write", self.schedule)

    def page(self, name, intro):
        tab = ttk.Frame(self.book, padding=(11, 8))
        tab.columnconfigure(1, weight=1)
        self.book.add(tab, text=name)
        self.intros[str(tab)] = intro
        return tab

    def tab_help(self, _=None):
        self.help.set(self.intros.get(self.book.select(), ""))

    def bind_help(self, widgets, hint):
        for widget in widgets:
            for event in ("<FocusIn>", "<Enter>"):
                widget.bind(event, lambda _, s=hint: self.help.set(s), add="+")

    def field(self, tab, row, key, title, hint, *, limits=None, choices=None, color=False):
        label = ttk.Label(tab, text=title, width=24)
        label.grid(row=row, column=0, sticky="w", pady=3, padx=(0, 5))
        variable = self.vars[key]
        widgets = [label]
        if limits:
            low, high = limits
            bar = tk.Scale(tab, from_=low, to=high, resolution=1, orient="horizontal",
                           variable=variable, showvalue=False, highlightthickness=0,
                           borderwidth=0, sliderlength=13, width=14)
            bar.grid(row=row, column=1, sticky="ew", pady=1)
            typed = ttk.Spinbox(tab, from_=low, to=high, textvariable=variable, width=6)
            typed.grid(row=row, column=2, sticky="e", padx=(8, 0))
            widgets.extend((bar, typed))
        elif choices:
            entry = ttk.Combobox(tab, state="readonly", textvariable=variable, values=choices)
            entry.grid(row=row, column=1, columnspan=2, sticky="ew")
            widgets.append(entry)
        elif isinstance(variable, tk.BooleanVar):
            check = ttk.Checkbutton(tab, variable=variable)
            check.grid(row=row, column=1, sticky="w")
            widgets.append(check)
        else:
            entry = ttk.Entry(tab, textvariable=variable)
            entry.grid(row=row, column=1, columnspan=1 if color else 2, sticky="ew")
            widgets.append(entry)
            if color:
                pick = ttk.Button(tab, text="Choose…", command=lambda: self.pick_color(key))
                pick.grid(row=row, column=2, padx=(7, 0))
                widgets.append(pick)
        self.bind_help(widgets, hint)

    def scales(self, tab, records, ranges, start=0, prefix=""):
        for row, (key, title, hint) in enumerate(records, start):
            self.field(tab, row, prefix+key, title, hint, limits=ranges[key])

    def ascii_tabs(self):
        page = self.page("Glyphs & dither", "Choose how each block of source pixels becomes a glyph.")
        self.field(page, 0, "algorithm", "Dither algorithm",
                   "Bayer gives repeating screens. Random uses fixed noise. Floyd–Steinberg and Atkinson spread error to neighboring cells.",
                   choices=ASCII_ALGORITHMS)
        self.field(page, 1, "sampling", "Sample by",
                   "Luminance uses brightness. Edges emphasize transitions. Structure also draws glyphs along dominant edges.",
                   choices=ASCII_SAMPLES)
        self.field(page, 2, "ascii_size", "Glyph size", "Changes cell spacing and glyph size together.", limits=(5, 40))
        self.field(page, 3, "glyphs", "Glyph set", "Choose a built-in alphabet or use the editable custom ramp.",
                   choices=tuple(GLYPHS))
        self.field(page, 4, "ascii_ramp", "Custom glyph ramp", "A space leaves a cell empty. Use 2–64 printable ASCII glyphs.")
        self.field(page, 5, "order", "Glyph order", "Ink density measures painted pixels and sorts from sparse to solid.",
                   choices=GLYPH_ORDER)
        self.field(page, 6, "dither", "Dither strength %", "Controls how strongly the chosen algorithm changes cell values.",
                   limits=ASCII_RANGES["dither"])
        self.field(page, 7, "ascii_dither", "Legacy ordered dither", "Used only by the Legacy algorithm.")

        page = self.page("Tone", "Limit where the glyphs appear and control how dense their ink becomes.")
        self.field(page, 0, "tone", "Tonal region", "The mask is measured from original footage brightness.",
                   choices=TONES)
        self.scales(page, (
            ("low", "Custom range start %", "Custom range only. Sets the darkest included source tone."),
            ("high", "Custom range end %", "Custom range only. Sets the brightest included source tone."),
            ("feather", "Tone feather %", "Softens the edges of the selected tone range."),
            ("brightness", "Brightness", "Offsets the value used to choose glyphs."),
            ("contrast", "Contrast", "Expands or compresses glyph choices around the middle."),
            ("gamma", "Gamma %", "Above 100 gives more ink in darker cells."),
            ("ink", "Ink opacity %", "Blends the glyphs into the backdrop."),
        ), ASCII_RANGES, start=1)

        page = self.page("Color", "Choose Gradient map to recolor each glyph using the original cell brightness.")
        self.field(page, 0, "ascii_color", "Glyph color", "Source samples the clip. Accent uses the Nexus tint.",
                   choices=ASCII_COLORS)
        self.field(page, 1, "palette", "Gradient palette", "Pick a ready-made palette or choose Custom to edit the stops.",
                   choices=(*ASCII_PALETTES, "Custom"))
        for row, (key, title) in enumerate((("shadows", "Shadow color"), ("mids", "Midtone color"),
                                            ("highlights", "Highlight color")), 2):
            self.field(page, row, key, title, "A color stop used by the Custom gradient map.", color=True)
        self.field(page, 5, "ascii_backdrop", "Backdrop", "Original keeps footage visible beneath the glyphs.",
                   choices=ASCII_BACKDROPS)
        self.field(page, 6, "backdrop_dim", "Dim footage %", "Darkens the Original backdrop to make the glyphs legible.",
                   limits=ASCII_RANGES["backdrop_dim"])

        page = self.page("Matrix motion", "Glyphs can cycle in falling columns while the source still controls their tone and color.")
        self.scales(page, (
            ("matrix", "Animated cells %", "Controls the percentage of glyph cells that participate. Zero freezes the glyphs."),
            ("matrix_rate", "Glyph changes per sec", "Controls how often moving cells choose new symbols."),
            ("matrix_trail", "Trail length %", "Longer trails keep more rows active in each falling column."),
        ), ASCII_RANGES)

    @staticmethod
    def soft_values(look):
        dots = asdict(look.dots)
        if dots["backdrop"] == "Dots only":
            dots["backdrop"] = "Glyphs only"
        return (asdict(look.soft_ascii) | asdict(look.ascii_art)
                | {key: getattr(look.graphics, key) for key in SOFT_GRAPHICS}
                | {f"d_{key}": value for key, value in dots.items()})

    def soft_tabs(self):
        page = self.page("Grid", "The reference grid matches Soft Dots. Spacing and glyph shape can be tuned separately.")
        self.scales(page, (
            ("size", "Reference grid size", "Larger values space the samples farther apart. The reference size comes from Soft Dots."),
            ("coverage", "Coverage %", "Selects a repeatable fraction of locations. It stays steady as the footage moves."),
        ), DOT_RANGES, prefix="d_")
        self.scales(page, (
            ("pitch_x", "Horizontal spacing %", "Sets column spacing relative to the reference grid."),
            ("pitch_y", "Vertical spacing %", "Sets row spacing relative to the reference grid."),
            ("fill", "Glyph size %", "Scales the glyph inside the cell without moving any sample locations."),
            ("stretch_x", "Glyph width %", "Stretches the glyph horizontally. Marks fit within their cells."),
            ("stretch_y", "Glyph height %", "Stretches the glyph vertically. Marks fit within their cells."),
        ), SOFT_ASCII_RANGES, start=2)
        self.field(page, 7, "d_show_grid", "Show faint grid", "Adds a faint fixed glyph to otherwise empty locations.")

        page = self.page("Glyphs", "Choose one mark for every cell, or let brightness select a character from a ramp.")
        self.field(page, 0, "glyph_mode", "Glyph choice", "Fixed glyph uses one character. Tone ramp uses denser marks as weight rises.",
                   choices=GLYPH_MODES)
        self.field(page, 1, "glyph", "Fixed / grid glyph", "Enter one visible ASCII character, such as +, x, or /.")
        self.field(page, 2, "glyphs", "Ramp alphabet", "Used by Tone ramp. Choose Custom to type your own alphabet.",
                   choices=tuple(GLYPHS))
        self.field(page, 3, "ascii_ramp", "Custom ramp", "Use 2–64 printable ASCII glyphs. A space leaves a cell empty.")
        self.field(page, 4, "order", "Glyph order", "Ink density sorts by actual ink coverage.",
                   choices=GLYPH_ORDER)
        self.field(page, 5, "algorithm", "Dither algorithm", "Used in Tone ramp. Changes character assignment while the luma gate stays intact.",
                   choices=ASCII_ALGORITHMS[1:])
        self.field(page, 6, "dither", "Dither strength %", "Sets the influence of the dither algorithm on glyph choice.",
                   limits=ASCII_RANGES["dither"])

        page = self.page("Tone", "The gate uses Soft Dots brightness and contrast before assigning glyphs.")
        self.scales(page, (
            ("hide_shadows", "Hide shadows %", "Glyphs begin appearing above this adjusted brightness."),
            ("brightness", "Brightness", "Offsets the brightness used by the gate and the glyph ramp."),
            ("contrast", "Contrast", "Expands or compresses the values around the middle."),
            ("dot_opacity", "Glyph opacity %", "Controls blending of visible glyphs into the backdrop."),
        ), DOT_RANGES, prefix="d_")
        self.scales(page, (
            ("full_tone", "Full strength at %", "At or above this adjusted brightness, glyphs reach maximum size and strength."),
            ("size_curve", "Size response %", "Higher values shrink glyphs in the softer part of the threshold. Zero gives eligible cells full size."),
            ("ink_curve", "Opacity response %", "Higher values fade glyphs faster as they approach the shadow threshold."),
        ), SOFT_ASCII_RANGES, start=4)
        self.field(page, 7, "d_invert_mapping", "Invert brightness", "Maps darker tones to stronger glyphs.")

        page = self.page("Tone bands", "Filter by original source brightness separately from the Soft Dots threshold.")
        self.field(page, 0, "tone", "Tonal region", "Choose a source region or set a custom floor and ceiling.",
                   choices=TONES)
        self.scales(page, (
            ("low", "Custom floor %", "Sets the darkest source tone allowed in Custom range."),
            ("high", "Custom ceiling %", "Sets the brightest source tone allowed in Custom range."),
            ("feather", "Region feather %", "Blends the band edges. Affects glyph opacity."),
        ), ASCII_RANGES, start=1)

        page = self.page("Backdrop", "Use the same softened footage as Soft Dots, the sharp source, a color, or glyphs over black.")
        self.field(page, 0, "d_backdrop", "Backdrop", "The backdrop sits underneath all glyphs.", choices=SOFT_BACKDROPS)
        self.field(page, 1, "d_backdrop_color", "Solid color", "Used by the Solid color backdrop.", color=True)
        self.scales(page, (
            ("softness", "Backdrop softness (px)", "Blurs the footage before drawing the glyphs."),
            ("backdrop_opacity", "Backdrop opacity %", "Darkens the underlying footage without changing the glyph gate."),
        ), DOT_RANGES, start=2, prefix="d_")
        self.field(page, 4, "d_blur", "Final blur", "Optional blur applied to the completed picture, including glyphs.",
                   choices=BLURS)
        self.scales(page, (
            ("blur_amount", "Final blur amount", "Sets the strength of the optional finishing blur."),
            ("blur_angle", "Motion blur angle °", "Sets direction when Final blur is Motion."),
        ), DOT_RANGES, start=5, prefix="d_")

        page = self.page("Glyph color", "Sample the original colors or map each glyph through a separate palette.")
        self.field(page, 0, "ascii_color", "Ink color", "Source samples the original clip. Accent uses the Nexus tint.",
                   choices=ASCII_COLORS)
        self.field(page, 1, "d_dot_blend", "Glyph blend", "Controls how each glyph mixes with its backdrop.",
                   choices=BLENDS)
        self.field(page, 2, "lift", "Source color lift %", "Lightens the source ink where the adjusted tone is strongest.",
                   limits=SOFT_ASCII_RANGES["lift"])
        self.field(page, 3, "palette", "Gradient palette", "Choose Gradient map above to use this palette.",
                   choices=(*ASCII_PALETTES, "Custom"))
        for row, (key, title) in enumerate((("shadows", "Shadow color"), ("mids", "Midtone color"),
                                            ("highlights", "Highlight color")), 4):
            self.field(page, row, key, title, "A stop in the Custom glyph gradient.", color=True)

        page = self.page("Finish color", "These Soft Dots controls grade the whole picture after compositing the glyphs.")
        self.field(page, 0, "d_grade", "Color preset", "Applies a finished color treatment.", choices=GRADES)
        self.field(page, 1, "d_photo_filter", "Photo filter", "Adds a warming, cooling, or colored filter.",
                   choices=tuple(FILTERS))
        self.field(page, 2, "d_filter_strength", "Photo filter strength %", "Sets the strength of the selected photo filter.",
                   limits=DOT_RANGES["filter_strength"])
        self.field(page, 3, "d_tint", "Finishing tint", "Tints the completed artwork.", color=True)
        self.field(page, 4, "d_tint_blend", "Tint blend", "Controls the way the full-frame tint is combined.",
                   choices=BLENDS)
        self.scales(page, (
            ("tint_opacity", "Tint opacity %", "Sets how much finishing tint is applied."),
            ("saturation", "Saturation %", "Changes color strength across the finished composite."),
            ("vibrance", "Vibrance", "Boosts or lowers weaker colors more than strong colors."),
            ("hue", "Hue", "Rotates the finished colors."),
            ("grayscale", "Grayscale %", "Blends the completed artwork toward gray."),
        ), DOT_RANGES, start=5, prefix="d_")
        self.field(page, 10, "d_gradient", "Finish gradient", "Maps the whole composite through a Soft Dots gradient.",
                   choices=tuple(GRADIENTS))
        self.field(page, 11, "d_invert_image", "Invert final image", "Inverts the colors after finishing.")

    def outline_tabs(self):
        page = self.page("Detection", "Start with the detector and raise the threshold if small textures clutter the frame.")
        self.field(page, 0, "detector", "Detector",
                   "Canny finds thin edges. Sobel finds gradients. Laplacian emphasizes detail. Silhouette outlines local contrast and color.",
                   choices=OUTLINE_DETECTORS)
        self.scales(page, (
            ("threshold", "Edge threshold", "Raise this to reject lower-contrast edges."),
            ("blur", "Pre-smoothing", "Reduces noise and small textures before detecting edges."),
            ("length", "Minimum contour length", "Raises the minimum length of a contour relative to the frame."),
            ("count", "Maximum contours", "Caps the number of strongest surviving contours."),
        ), OUTLINE_RANGES, start=1)

        page = self.page("Depth", "Select a band of estimated depth. Narrow the range before moving the near-to-far slider.")
        self.field(page, 0, "cues", "Depth cues",
                   "Focus and size favors large, sharp contours. Center subject favors the center. Ground perspective treats low contours as nearer.",
                   choices=DEPTH_CUES)
        self.scales(page, (
            ("depth", "Near → far", "0 selects estimated foreground. 100 selects estimated background."),
            ("depth_range", "Depth range %", "Controls how far around the selected depth to keep contours. 100 includes the full range."),
        ), OUTLINE_RANGES)

        page = self.page("Line style", "Choose how the filtered contours are drawn. Use speed zero to hold the animation.")
        self.field(page, 0, "style", "Contour style", "Dither breaks contours with a screen. ASCII places changing glyphs along them.",
                   choices=OUTLINE_STYLES)
        self.scales(page, (
            ("alpha", "Outline ink %", "Blends the outline into the backdrop before the overall effect opacity."),
            ("amplitude", "Motion distance", "Changes displacement in Wavy, Erratic, and Echo."),
            ("spacing", "Pattern spacing", "Sets spacing for dashes, dots and glyphs. It also affects Angular and Dither."),
            ("speed", "Animation speed %", "Controls the animation rate within the overall animation speed."),
            ("background", "Dim footage %", "Darkens the underlying footage to show the lines more clearly."),
        ), OUTLINE_RANGES, start=1)
        self.field(page, 6, "glyphs", "Outline glyphs", "Characters to cycle through in the ASCII contour style.")
        ttk.Label(page, text="Set width and density on the Appearance tab.").grid(
            row=7, column=0, columnspan=3, sticky="w", pady=9)

        stroke_page = self.page("Stroke finish", "Choose the stroke profile independently of the contour style.")
        self.field(stroke_page, 0, "profile", "Stroke profile", "Solid contour styles can use taper, rails, dots and variable width.",
                   choices=STROKE_PROFILES)
        self.scales(stroke_page, (
            ("profile_amount", "Profile strength %", "Controls the taper, width variation, rail separation or streak fade."),
            ("smooth", "Path smoothing", "Softens small angular changes in each outline."),
            ("dash_fill", "Dash coverage %", "Changes fill in Dashed or Slit strokes."),
            ("echoes", "Echo copies", "Sets the number of parallel copies in the Echo contour style.")
        ), OUTLINE_RANGES, start=1)

        motion = self.page("Path animation", "Move or reveal the outline independently of the base contour style.")
        self.field(motion, 0, "motion", "Path animation", "Trace on draws along the contour. Ripple and Jitter displace it.",
                   choices=OUTLINE_MOTION)
        self.scales(motion, (
            ("motion_amount", "Movement amount %", "Adjusts distance for path movement or the length revealed by Trace on."),
            ("motion_scale", "Ripples along path", "Sets the wave count in Ripple and Jitter."),
        ), OUTLINE_RANGES, start=1)

        light = self.page("Light animation", "Animate light along the drawn contours. Add a soft halo in Lighting.")
        self.field(light, 0, "light_motion", "Light pattern", "Pulse brightens the entire path. Chase and Spark travel along it.",
                   choices=OUTLINE_LIGHT)
        self.scales(light, (
            ("light_amount", "Light variation %", "Sets the difference between the bright and dim parts."),
            ("light_rate", "Light speed %", "Scales the light animation independently of path speed."),
            ("light_scale", "Light repeats", "Controls how many light bands move along each stroke."),
        ), OUTLINE_RANGES, start=1)
        self.field(light, 4, "light_color", "Sweep color", "Secondary color used by Color sweep.", color=True)

    def crt_tabs(self):
        phosphor = self.page("Phosphor", "Shape the brightness and color of the tube.")
        self.field(phosphor, 0, "palette", "Phosphor palette", "Solar phosphor gives violet and orange halos with hot white peaks.",
                   choices=CRT_PALETTES)
        self.scales(phosphor, (
            ("threshold", "Light cutoff %", "Higher values isolate the brightest parts of the image."),
            ("contrast", "Phosphor contrast %", "Shapes how quickly lights rise from the cutoff."),
            ("exposure", "Phosphor exposure %", "Increases the intensity of the hot highlights."),
            ("backdrop", "Source visibility %", "Mixes the source footage under the tube effect."),
            ("bloom", "Bloom strength %", "Adds a halo to bright or persistent phosphor."),
            ("radius", "Bloom radius", "Spreads the halo outward."),
        ), CRT_RANGES, start=1)

        grade = self.page("Gradient map", "Remap the CRT colors using an editable gradient.")
        self.field(grade, 0, "gradient", "Gradient map", "Custom uses the three color stops below.", choices=CRT_GRADIENTS)
        self.field(grade, 1, "gradient_source", "Map from", "Phosphor drive includes the bloom and trail brightness.",
                   choices=CRT_GRADIENT_SOURCES)
        self.scales(grade, (
            ("gradient_amount", "Gradient blend %", "Mixes the map with the underlying phosphor palette."),
            ("gradient_midpoint", "Midpoint %", "Moves the middle stop towards shadows or highlights."),
        ), CRT_RANGES, start=2)
        for row, (key, caption) in enumerate((("gradient_low", "Shadow color"), ("gradient_mid", "Midtone color"),
                                               ("gradient_high", "Highlight color")), 4):
            self.field(grade, row, key, caption, "Choose a stop for the Custom gradient.", color=True)

        select = self.page("Selection", "Choose a tonal band, an outline, a set of tracks, or an approximate depth band.")
        self.field(select, 0, "selection", "Apply CRT to", "Tracked details uses the detector selected in Live controls → Detector.",
                   choices=CRT_SELECTIONS)
        self.scales(select, (
            ("selection_level", "Light / edge threshold %", "Sets the luminance cutoff or edge strength. Midtones use this as the center."),
            ("selection_range", "Selection range %", "Controls the width of Midtones and how thick the outline selection is."),
            ("selection_feather", "Selection feather %", "Softens the selected boundary."),
            ("track_area", "Tracked region area %", "Scales the CRT patch around each tracked target."),
        ), CRT_RANGES, start=1)
        self.field(select, 5, "depth_cue", "Depth estimate", "Adds an approximate depth mask to the selection.",
                   choices=CRT_DEPTH_CUES)
        self.scales(select, (
            ("depth", "Depth position %", "Zero selects nearer areas. 100 selects farther areas."),
            ("depth_range", "Depth range %", "Controls how much of the frame is accepted around that depth."),
        ), CRT_RANGES, start=6)

        trail = self.page("Trails", "Separate time-based trails from directional smear within a frame.")
        self.scales(trail, (
            ("persistence", "Phosphor persistence %", "Controls how long highlights stay visible."),
            ("trail_duration", "Trail duration (ms)", "Zero uses the original eleven previous frames. Longer values extend the history."),
            ("streak", "Streak strength %", "Blends a directional smear from highlights and trails."),
            ("length", "Streak length", "Changes the distance each streak reaches."),
            ("angle", "Streak angle (°)", "Takes the smear from horizontal to diagonal or vertical."),
            ("spill", "Trail outside selection %", "Lets selected lights and smears extend beyond the live mask."),
        ), CRT_RANGES)

        ttk.Label(trail, text="Trail frequency and smoothing are under Appearance.", wraplength=460).grid(
            row=6, column=0, columnspan=3, sticky="w", pady=8)

        tube = self.page("Tube", "Dial in the scan grid, RGB separation, and noise.")
        self.scales(tube, (
            ("scanlines", "Scanline strength %", "Darkens scanline rows. Set to zero to remove them."),
            ("pitch", "Scanline spacing", "Changes the gap between scanlines."),
            ("rgb_split", "RGB separation", "Offsets the red and blue channels in opposite directions."),
            ("mask", "Phosphor mask %", "Adds a subtle repeating RGB column pattern."),
            ("grain", "Grain %", "Adds fine moving luminance noise."),
            ("specks", "Color specks %", "Adds sparse colored sparks across the tube."),
            ("vignette", "Edge darkening %", "Dims the edges of the image."),
            ("jitter", "Horizontal jitter", "Adds a slight horizontal wobble."),
        ), CRT_RANGES)

    def ethereal_tabs(self):
        shape = self.page("Tracking & matte", "Use Detector settings for People or Faces. Body silhouette uses the local pose matte on People.")
        self.field(shape, 0, "matte", "Matte shape", "Soft aura uses a feathered region around the tracker. Faces use this shape.",
                   choices=ETHEREAL_MATTES)
        self.scales(shape, (
            ("spread", "Matte scale %", "Expands or shrinks the glow region about the tracked center."),
            ("feather", "Matte feather", "Softens the tracked edge."),
            ("backdrop", "Dim surroundings %", "Darkens the area outside the tracked subjects."),
        ), ETHEREAL_RANGES, start=1)
        ttk.Button(shape, text="Detector settings…", command=self.app.open_tracking).grid(
            row=4, column=1, sticky="w", pady=8)

        glow = self.page("Glow & color", "Set the inner light and rim separately from the outer halo. Effect tint is the main color.")
        self.field(glow, 0, "blend", "Light blend", "Screen glows gently, Add gives hotter highlights, and Tint washes in color.",
                   choices=ETHEREAL_BLENDS)
        self.scales(glow, (
            ("intensity", "Overall intensity %", "Controls the strength of the aura."),
            ("rim", "Rim light %", "Lights the edge of the tracked silhouette or oval."),
            ("inner", "Inner light %", "Adds color within the tracked region."),
            ("spill", "Outer halo %", "Sets the amount of colored light outside the edge."),
            ("radius", "Halo radius", "Changes how far the outer glow extends."),
            ("highlight", "Follow source light %", "Weights inner light toward the subject’s existing highlights."),
        ), ETHEREAL_RANGES, start=1)
        self.field(glow, 7, "secondary", "Outer halo color", "The color of light spilling around the subject.", color=True)

        motion = self.page("Light motion", "Add soft breathing and particles that move with the subject.")
        self.scales(motion, (
            ("pulse", "Breathing amount %", "Sets the difference between the bright and dim phases."),
            ("rate", "Breathing speed", "How quickly the light rises and falls."),
            ("particles", "Orbiting particles %", "Adds drifting points around each subject."),
        ), ETHEREAL_RANGES)

    def torus_tabs(self):
        shape = self.page("Shape", "Adjust the ring's form, orientation, and placement.")
        self.scales(shape, (
            ("size", "Ring size %", "Scales the ring relative to the short side of the image."),
            ("tube", "Tube radius %", "Thickens the tube around the opening."),
            ("lobes", "Lobes", "Number of repeating bulges around the ring."),
            ("deform", "Deformation %", "Changes how far the lobes and ripples bend the ring."),
            ("twist", "Twists per strand", "Winds each filament around the tube. The sign sets its direction."),
            ("flatten", "Depth scale %", "Flattens or thickens the ring along its depth axis."),
            ("tilt", "Tilt (°)", "Tips the ring toward an edge-on view."),
            ("rotation", "Rotation (°)", "Turns the ring in the image plane."),
            ("x", "Center X %", "Positions the ring from left to right."),
            ("y", "Center Y %", "Positions the ring from top to bottom."),
        ), TORUS_RANGES)
        tracking = self.page("Tracking", "Attach the ring to points in the video. Choose the point detector in Live controls → Detector.")
        self.field(tracking, 0, "anchor_mode", "Attach to", "Track points anchors the torus to the footage. Free ring runs independently.",
                   choices=TORUS_ANCHORS)
        self.scales(tracking, (
            ("anchors", "Maximum anchors", "Uses this many persistent points from the detector."),
            ("follow", "Center follow %", "Moves the ring's center toward the tracked points."),
            ("track_pull", "Filament pull %", "Bends nearby filaments toward the tracked points."),
            ("tethers", "Tether visibility %", "Shows links from the torus to the anchor points. Zero hides them."),
        ), TORUS_RANGES, start=1)

        group = self.page("Variation", "Use a fixed seed to reproduce the same filament layout.")
        self.field(group, 0, "layout", "Layout", "Choose evenly spaced filaments, bundles, or random spacing.",
                   choices=TORUS_LAYOUTS)
        self.scales(group, (
            ("strands", "Strands", "Sets how many filaments the ring contains before the global density control."),
            ("groups", "Bundles", "Sets how many groups the Clusters layout creates."),
            ("grouping", "Bundle strength %", "Pulls filaments closer to each bundle's center in Clusters."),
            ("scatter", "Scatter %", "Spreads filaments and motes farther from the tube."),
            ("particles", "Floating particles", "Sets the number of points around the ring."),
            ("particle_size", "Particle size %", "Below 100% the motes shrink to faint subpixel points. Filaments and count stay the same."),
            ("seed", "Random seed", "Reuse this number to get the same variation."),
        ), TORUS_RANGES, start=1)
        ttk.Button(group, text="Shuffle seed", command=lambda: self.vars["seed"].set(randbelow(1000000))).grid(
            row=8, column=1, sticky="w", pady=8)

        motion = self.page("Motion & color", "Adjust the movement, palette, and brightness of the source footage.")
        self.field(motion, 0, "palette", "Palette", "Custom uses the Effect tint on the Appearance tab.",
                   choices=tuple(TORUS_PALETTES))
        self.scales(motion, (
            ("spin", "Spin speed %", "Sets screen rotation speed. Negative reverses it and zero stops it."),
            ("flow", "Flow speed %", "Moves filaments and ripples. Zero holds them in place."),
            ("breathe", "Breathing %", "Animates the tube radius and tilt."),
            ("backdrop", "Backdrop brightness %", "Zero gives a black backdrop. 100 retains the source image brightness."),
        ), TORUS_RANGES, start=1)
        ttk.Label(motion, text="Set filament width and density on Appearance and bloom on Lighting.",
                  wraplength=520).grid(row=5, column=0, columnspan=3, sticky="w", pady=9)

    def collage_tabs(self):
        page = self.page("Overlay videos", "Pick a tile to edit. Tiles stack back to front in list order.")
        actions = ttk.Frame(page)
        actions.grid(row=0, column=0, columnspan=3, sticky="ew", pady=(0, 5))
        edit = ttk.Frame(actions)
        arrange = ttk.Frame(actions)
        edit.pack(fill="x")
        arrange.pack(fill="x", pady=(4, 0))
        self.tiles = ttk.Combobox(edit, state="readonly", width=13)
        self.tiles.pack(side="left", padx=(0, 5))
        self.tiles.bind("<<ComboboxSelected>>", self.choose_tile)
        for parent, controls in (
            (edit, (("Add", lambda: self.edit_tiles("add")), ("Duplicate", lambda: self.edit_tiles("duplicate")),
                    ("Remove", lambda: self.edit_tiles("remove")))),
            (arrange, (("Send back", lambda: self.edit_tiles("back")), ("Bring forward", lambda: self.edit_tiles("forward")),
                       ("Place on preview", self.request_place))),
        ):
            for title, command in controls:
                ttk.Button(parent, text=title, command=command).pack(side="left", padx=(0, 4))
        self.field(page, 1, "tile_source", "Video source",
                   "Tracked crop follows one region. Full source duplicates the clip. Video file uses another local clip.",
                   choices=TILE_SOURCES)
        source = ttk.Frame(page)
        source.grid(row=2, column=0, columnspan=3, sticky="ew", pady=4)
        ttk.Button(source, text="Choose tile video…", command=self.pick_video).pack(side="left")
        self.filename = ttk.Label(source, width=36)
        self.filename.pack(side="left", padx=8)
        self.field(page, 3, "tile_blend", "Blend mode", "Controls how the tile mixes with the footage and lower tiles.",
                   choices=TILE_BLENDS)
        self.scales(page, (
            ("x", "Horizontal position %", "Moves the tile center from left to right."),
            ("y", "Vertical position %", "Moves the tile center from top to bottom."),
            ("size", "Tile size %", "Tile width as a percentage of the frame’s short edge."),
            ("aspect", "Stretch height %", "Changes tile height, independently of width."),
            ("rotation", "Rotation °", "Rotates the tile around its center."),
            ("opacity", "Tile opacity %", "Zero hides this tile. Intermediate values reveal the background."),
        ), TILE_RANGES, start=4, prefix="tile_")

        page = self.page("Tile details", "These controls apply to the tile selected under Overlay videos.")
        self.scales(page, (
            ("zoom", "Source zoom %", "Changes the crop inside the tile. Over 100 zooms in on full and imported clips."),
            ("anchor", "Tracking anchor", "Tiles using the same anchor show the same tracked region."),
        ), TILE_RANGES, prefix="tile_")
        self.field(page, 2, "tile_title", "Tile label", "Use {id} for track ID. Leave blank to hide tile text.")
        for row, (key, title, hint) in enumerate((
            ("tile_gray", "Grayscale", "Desaturates the tile."),
            ("tile_mirror", "Mirror horizontally", "Flips the tile left to right."),
            ("tile_border", "Draw tile border", "Outlines the rotated tile."),
            ("tile_leader", "Link tile to track", "Draws a line from the tracked region to the tile."),
        ), 3):
            self.field(page, row, key, title, hint)

        page = self.page("Text & HUD", "Edit a corner caption or the default text on each tracking box.")
        self.captions = ttk.Combobox(page, state="readonly",
                                    values=("Top left", "Top right", "Bottom left", "Bottom right"))
        self.captions.grid(row=0, column=1, columnspan=2, sticky="ew", pady=3)
        ttk.Label(page, text="Caption slot").grid(row=0, column=0, sticky="w")
        self.captions.bind("<<ComboboxSelected>>", self.choose_caption)
        self.field(page, 1, "text_text", "Caption text", "Tokens {time}, {frame}, and {count} update with the clip.")
        self.field(page, 2, "text_align", "Text alignment", "Positions the left, middle or right edge at the anchor.",
                   choices=ALIGNMENTS)
        self.scales(page, (
            ("x", "Horizontal anchor %", "Moves this caption anchor across the frame."),
            ("y", "Vertical anchor %", "Moves this caption anchor up or down."),
            ("size", "Caption size %", "Adjusts this caption relative to the default text size."),
            ("opacity", "Caption opacity %", "Fades this caption independently."),
        ), CAPTION_RANGES, start=3, prefix="text_")
        self.field(page, 7, "object_text", "Track label", "Use {id} to insert each track’s ID. Leave blank to hide these labels.")
        self.field(page, 8, "frame", "Viewfinder frame", "Toggles the outside border around the footage.")

    def pick_color(self, key):
        try:
            _, color = colorchooser.askcolor(self.vars[key].get(), parent=self)
        except tk.TclError:
            _, color = colorchooser.askcolor(parent=self)
        if color:
            self.vars[key].set(color)

    def pick_video(self):
        filename = filedialog.askopenfilename(parent=self, title="Choose overlay video",
                                              filetypes=[("Video", "*.mp4 *.mov *.mkv *.avi *.webm *.m4v"),
                                                         ("All files", "*.*")])
        if filename:
            self.vars["tile_path"].set(filename)
            self.vars["tile_source"].set("Video file")
            self.filename.configure(text=Path(filename).name)

    def tile_label(self):
        return f"Tile {self.tile_index+1}" if self.collage.tiles else "No tiles"

    def sync_collage(self):
        self.syncing = True
        self.tiles.configure(values=tuple(f"Tile {i+1}" for i in range(len(self.collage.tiles))))
        self.tile_index = min(self.tile_index, max(0, len(self.collage.tiles)-1))
        self.tiles.set(self.tile_label())
        tile = self.collage.tiles[self.tile_index] if self.collage.tiles else VideoTile()
        for prefix, entry in (("tile_", tile), ("text_", self.collage.captions[self.caption_index])):
            for key, value in asdict(entry).items():
                self.vars[prefix+key].set(value)
        self.vars["object_text"].set(self.collage.object_text)
        self.vars["frame"].set(self.collage.frame)
        self.filename.configure(text=Path(tile.path).name if tile.path else "Source footage")
        self.captions.current(self.caption_index)
        self.syncing = False

    def choose_tile(self, _):
        index = self.tiles.current()
        if not self.flush():
            self.tiles.set(self.tile_label())
            return
        if index >= 0:
            self.tile_index = index
            self.sync_collage()

    def choose_caption(self, _):
        index = self.captions.current()
        if not self.flush():
            self.captions.current(self.caption_index)
            return
        self.caption_index = index
        self.sync_collage()

    def edit_tiles(self, action):
        if not self.flush():
            return
        tiles = list(self.collage.tiles)
        at = self.tile_index
        if action in ("add", "duplicate"):
            if len(tiles) >= MAX_TILES:
                self.feedback.set("Use up to eight tiles.")
                return
            tile = tiles[at] if tiles and action == "duplicate" else VideoTile(source="Full source", anchor=len(tiles)+1)
            position = max(4, min(96, tile.x + (8 if tile.x < 84 else -12)))
            tiles.append(replace(tile, x=position, y=max(4, tile.y-8)))
            self.tile_index = len(tiles)-1
        elif not tiles:
            return
        elif action == "remove":
            tiles.pop(at)
        else:
            target = at + (1 if action == "forward" else -1)
            if not 0 <= target < len(tiles):
                return
            tiles[at], tiles[target] = tiles[target], tiles[at]
            self.tile_index = target
        self.collage = replace(self.collage, tiles=tuple(tiles))
        self.sync_collage()
        self.flush()

    def request_place(self):
        if self.collage.tiles and self.app.clip is not None:
            self.app.placing_tile = True
            self.feedback.set("Click the video preview to place this tile.")
        else:
            self.feedback.set("Open a video and add a tile first.")

    def place(self, x, y):
        self.vars["tile_x"].set(x)
        self.vars["tile_y"].set(y)
        self.flush()

    def schedule(self, *_):
        if not self.syncing and self.pending is None:
            self.pending = self.after(65, self.flush)

    def cancel_pending(self):
        if self.pending is not None:
            self.after_cancel(self.pending)
            self.pending = None

    def synchronize(self, look):
        self.cancel_pending()
        self.syncing = True
        if self.mode == COLLAGE:
            self.collage = look.collage_art
            self.sync_collage()
        else:
            values = (self.soft_values(look) if self.mode == SOFT_ASCII else
                      asdict({ASCII: look.ascii_art, TORUS: look.torus, CONTOURS: look.outline_art,
                              CRT: look.crt, ETHEREAL: look.ethereal}[self.mode]))
            for key, variable in self.vars.items():
                variable.set(values[key] if key in values else getattr(look.graphics, key))
        self.syncing = False

    def flush(self):
        self.cancel_pending()
        try:
            values = {key: variable.get() for key, variable in self.vars.items()}
            look = self.app.current_look()
            if self.mode == COLLAGE:
                tiles = list(self.collage.tiles)
                if tiles:
                    tiles[self.tile_index] = VideoTile(**{k[5:]: v for k, v in values.items() if k.startswith("tile_")})
                captions = list(self.collage.captions)
                captions[self.caption_index] = replace(captions[self.caption_index],
                                                       **{k[5:]: v for k, v in values.items() if k.startswith("text_")})
                value = replace(self.collage, tiles=tuple(tiles), captions=tuple(captions),
                                frame=values["frame"], object_text=values["object_text"]).validate()
                self.app.apply_creative(collage_art=value)
                self.collage = value
            elif self.mode == SOFT_ASCII:
                dots = {key[2:]: values.pop(key) for key in tuple(values) if key.startswith("d_")}
                if dots["backdrop"] == "Glyphs only":
                    dots["backdrop"] = "Dots only"
                soft = replace(look.soft_ascii, **{key: values.pop(key) for key in asdict(look.soft_ascii)})
                graphics = replace(look.graphics, **{key: values.pop(key) for key in SOFT_GRAPHICS})
                self.app.apply_creative(dots=DotsSettings(**dots), soft_ascii=soft, graphics=graphics,
                                        ascii_art=replace(look.ascii_art, **values))
            elif self.mode == ASCII:
                graphics = replace(look.graphics, **{k: values.pop(k) for k in ASCII_FIELDS})
                self.app.apply_creative(graphics=graphics, ascii_art=replace(look.ascii_art, **values))
            elif self.mode == TORUS:
                self.app.apply_creative(torus=TorusArt(**values))
            elif self.mode == CRT:
                self.app.apply_creative(crt=replace(look.crt, **values))
            elif self.mode == ETHEREAL:
                self.app.apply_creative(ethereal=replace(look.ethereal, **values))
            else:
                self.app.apply_creative(outline_art=replace(look.outline_art, **values))
        except (tk.TclError, ValueError) as error:
            self.feedback.set(str(error))
            return False
        self.feedback.set("Preview updated. Save a preset to reuse these settings.")
        return True

    def close(self):
        self.cancel_pending()
        self.app.placing_tile = False
        self.destroy()
