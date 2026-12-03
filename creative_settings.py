"""Saved settings for the specialized Nexus looks."""

from dataclasses import dataclass, field
import re


COLLAGE = "CCTV Studio"
CONTOURS = "Outline detection"
SOFT_ASCII = "Soft ASCII"
ASCII_ALGORITHMS = ("Legacy", "Off", "Bayer 2×2", "Bayer 4×4", "Bayer 8×8", "Random", "Floyd–Steinberg", "Atkinson")
ASCII_SAMPLES = ("Luminance", "Edges", "Local contrast", "Luma + edges", "Structure")
GLYPHS = {"Classic": " .:-=+*#%@", "Terminal": " .0123456789ABCDEF", "Dense": " .+:=!*%#@",
          "Binary": " 01", "Slashes": " ./\\|-+#", "Custom": ""}
GLYPH_ORDER = ("As typed", "Ink density", "Reverse")
TONES = ("All tones", "Shadows", "Midtones", "Highlights", "Custom range")
ASCII_PALETTES = {"Cyan": ("#0B3046", "#37B4DC", "#D5FCFF"), "Amber": ("#402145", "#F96E32", "#FFF4AC"),
                  "Phosphor": ("#103929", "#5ABE69", "#E9FFA7"), "Spectrum": ("#503268", "#44D9A0", "#FFCE63")}
OUTLINE_DETECTORS = ("Canny", "Sobel", "Laplacian", "Silhouette")
DEPTH_CUES = ("Focus and size", "Center subject", "Ground perspective")
OUTLINE_STYLES = ("Sharp", "Wavy", "Angular", "Erratic", "Dots", "Dashed", "Dither", "ASCII", "Echo")
TILE_SOURCES = ("Tracked crop", "Full source", "Video file")
TILE_BLENDS = ("Normal", "Screen", "Multiply", "Add", "Overlay", "Difference")
ALIGNMENTS = ("Left", "Center", "Right")


def check_options(config, options):
    for name, choices in options.items():
        if getattr(config, name) not in choices:
            raise ValueError(f"Unknown {name.replace('_', ' ')}.")


def check_ranges(config, ranges):
    for name, (low, high) in ranges.items():
        value = getattr(config, name)
        if type(value) is not int or not low <= value <= high:
            raise ValueError(f"{name.replace('_', ' ').capitalize()} must be {low} to {high}.")


def check_colors(colors):
    if any(not isinstance(color, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", color) for color in colors):
        raise ValueError("Use six-digit colors, such as #78EDBE.")


TORUS = "Organic torus"
CRT = "CRT streaks"
ETHEREAL = "Ethereal subject glow"
TEMPORAL_RANGES = {
    "strength": (0, 95), "response": (0, 100), "hold": (0, 36),
    "outline_interval": (1, 12), "confirm": (1, 4),
}


@dataclass(frozen=True)
class TemporalArt:
    enabled: bool = False
    strength: int = 69
    response: int = 72
    hold: int = 7
    outline_interval: int = 3
    confirm: int = 2
    analyze: bool = False

    def validate(self):
        check_ranges(self, TEMPORAL_RANGES)
        if type(self.enabled) is not bool or type(self.analyze) is not bool:
            raise ValueError("Stabilization and footage analysis must be on or off.")


ISOLATION_SCOPES = ("Whole frame", "Subject only", "Background only")
ISOLATION_OUTPUTS = ("Composite", "Subject cutout", "Background cutout", "Matte view")
ISOLATION_RANGES = {"edge": (-30, 30), "feather": (0, 20), "refine": (0, 100), "bias": (-20, 20)}


@dataclass(frozen=True)
class IsolationArt:
    scope: str = "Whole frame"
    output: str = "Composite"
    edge: int = 0
    feather: int = 0
    refine: int = 65
    bias: int = 0
    fill: str = "#000000"

    def validate(self):
        check_options(self, {"output": ISOLATION_OUTPUTS, "scope": ISOLATION_SCOPES})
        check_ranges(self, ISOLATION_RANGES)
        check_colors((self.fill,))

    @property
    def active(self):
        return self.scoped or self.output != "Composite"

    @property
    def scoped(self):
        return self.scope != "Whole frame"


TRAIL_RANGES = {"rate": (0, 60), "smooth": (0, 100)}


@dataclass(frozen=True)
class TrailArt:
    rate: int = 0
    smooth: int = 0

    def validate(self):
        check_ranges(self, TRAIL_RANGES)


STROKE_PROFILES = ("Even", "Slit", "Tapered", "Variable width", "Comet", "Twin rail", "Dotted")
OUTLINE_MOTION = ("As drawn", "Ripple", "Breath", "Drift", "Jitter", "Trace on")
OUTLINE_LIGHT = ("Steady", "Pulse", "Chase", "Flicker", "Spark", "Color sweep")
LIGHT_SCOPES = ("Effect only", "Shapes & vectors", "Whole frame")
SUBJECT_RANGES = {
    "search": (10, 300), "max_step": (0, 200), "smoothing": (0, 95),
    "similarity": (20, 98), "hold": (0, 30),
}


@dataclass(frozen=True)
class SubjectMotion:
    search: int = 100
    max_step: int = 46
    smoothing: int = 18
    similarity: int = 62
    hold: int = 3
    recover: bool = True

    def validate(self):
        check_ranges(self, SUBJECT_RANGES)
        if type(self.recover) is not bool:
            raise ValueError("Reacquisition must be on or off.")

FINISH_RANGES = {
    "density": (0, 100), "luminance": (-100, 100), "glow": (0, 100),
    "glow_radius": (1, 60), "glow_threshold": (0, 99),
}


@dataclass(frozen=True)
class FinishArt:
    width: int = 0
    density: int = 100
    luminance: int = 0
    glow: int = 0
    glow_radius: int = 14
    glow_threshold: int = 48
    scope: str = "Effect only"
    glow_enabled: bool = True

    def validate(self):
        check_ranges(self, {"width": (0, 800), **FINISH_RANGES})
        check_options(self, {"scope": LIGHT_SCOPES})
        if type(self.glow_enabled) is not bool:
            raise ValueError("Glow must be on or off.")

    @property
    def styled_lines(self):
        return self.width != 0 or self.density != 100

    @property
    def lighting(self):
        return self.bloom != 0 or self.luminance != 0

    @property
    def bloom(self):
        return self.glow if self.glow_enabled else 0

    def pixels(self, default):
        return self.width / 100 if self.width else default


TORUS_LAYOUTS = ("Even", "Clusters", "Random")
TORUS_ANCHORS = ("Track points", "Free ring")
TORUS_PALETTES = {
    "Custom": (), "Sea glass": ("#2D5BAA", "#4ACCB9", "#DEEDE4"),
    "Ember": ("#7420A0", "#E64E7C", "#FFB77E"), "Iridescent": ("#6767FE", "#FF8AC8", "#88F8ED"),
    "Ice": ("#345277", "#88AFC9", "#F4FDFF"),
}
TORUS_RANGES = {
    "size": (15, 100), "tube": (8, 75), "lobes": (0, 12), "deform": (0, 100),
    "twist": (-8, 8), "flatten": (20, 150), "seed": (0, 999999),
    "strands": (3, 100), "groups": (1, 16), "grouping": (0, 100),
    "scatter": (0, 100), "particles": (0, 350), "particle_size": (1, 300), "tilt": (-85, 85),
    "rotation": (-180, 180), "spin": (-150, 150), "flow": (-200, 200),
    "breathe": (0, 100), "backdrop": (0, 100), "x": (0, 100), "y": (0, 100),
    "anchors": (1, 24), "follow": (0, 100), "track_pull": (0, 100), "tethers": (0, 100),
}


@dataclass(frozen=True)
class TorusArt:
    size: int = 74
    tube: int = 37
    lobes: int = 3
    deform: int = 33
    twist: int = 1
    flatten: int = 93
    seed: int = 78
    strands: int = 48
    groups: int = 7
    grouping: int = 68
    scatter: int = 34
    particles: int = 85
    particle_size: int = 100
    layout: str = "Clusters"
    tilt: int = 48
    rotation: int = -19
    spin: int = 20
    flow: int = 28
    breathe: int = 18
    backdrop: int = 21
    palette: str = "Sea glass"
    x: int = 50
    y: int = 50
    anchor_mode: str = "Track points"
    anchors: int = 9
    follow: int = 76
    track_pull: int = 48
    tethers: int = 58

    def validate(self):
        check_ranges(self, TORUS_RANGES)
        check_options(self, {"layout": TORUS_LAYOUTS, "palette": TORUS_PALETTES, "anchor_mode": TORUS_ANCHORS})


ASCII_RANGES = {
    "brightness": (-100, 100), "contrast": (-100, 160), "gamma": (25, 250), "dither": (0, 200),
    "low": (0, 100), "high": (0, 100), "feather": (0, 35), "ink": (0, 100), "backdrop_dim": (0, 100),
    "matrix": (0, 100), "matrix_rate": (1, 30), "matrix_trail": (5, 100),
}


@dataclass(frozen=True)
class AsciiArt:
    algorithm: str = "Legacy"
    sampling: str = "Luminance"
    brightness: int = 0
    contrast: int = 0
    gamma: int = 100
    dither: int = 100
    glyphs: str = "Custom"
    order: str = "As typed"
    tone: str = "All tones"
    low: int = 24
    high: int = 78
    feather: int = 10
    ink: int = 100
    backdrop_dim: int = 0
    palette: str = "Phosphor"
    shadows: str = "#19374F"
    mids: str = "#57ACBA"
    highlights: str = "#FFEDB2"
    matrix: int = 0
    matrix_rate: int = 10
    matrix_trail: int = 30

    def validate(self):
        check_options(self, {"algorithm": ASCII_ALGORITHMS, "sampling": ASCII_SAMPLES, "glyphs": GLYPHS,
                             "order": GLYPH_ORDER, "tone": TONES, "palette": (*ASCII_PALETTES, "Custom")})
        check_ranges(self, ASCII_RANGES)
        check_colors((self.shadows, self.mids, self.highlights))
        if self.low > self.high:
            raise ValueError("Tone start must be at or below tone end.")
        return self


SOFT_ASCII_RANGES = {
    "pitch_x": (35, 260), "pitch_y": (35, 260), "fill": (8, 100),
    "stretch_x": (35, 220), "stretch_y": (35, 220), "full_tone": (1, 100),
    "size_curve": (0, 250), "ink_curve": (0, 250), "lift": (0, 100),
}
GLYPH_MODES = ("Tone ramp", "Fixed glyph")


@dataclass(frozen=True)
class SoftAscii:
    pitch_x: int = 100
    pitch_y: int = 100
    fill: int = 94
    stretch_x: int = 100
    stretch_y: int = 100
    full_tone: int = 100
    size_curve: int = 76
    ink_curve: int = 78
    lift: int = 31
    glyph_mode: str = "Tone ramp"
    glyph: str = "+"

    def validate(self):
        check_ranges(self, SOFT_ASCII_RANGES)
        check_options(self, {"glyph_mode": GLYPH_MODES})
        if not isinstance(self.glyph, str) or len(self.glyph) != 1 or not 33 <= ord(self.glyph) <= 126:
            raise ValueError("Enter one visible ASCII character for Fixed glyph.")
        return self


OUTLINE_RANGES = {
    "threshold": (1, 100), "blur": (0, 12), "length": (1, 100), "count": (1, 180),
    "depth": (0, 100), "depth_range": (3, 100), "stroke": (10, 400), "alpha": (0, 100),
    "amplitude": (0, 80), "spacing": (2, 90), "speed": (0, 250), "density": (1, 100),
    "background": (0, 100), "smooth": (0, 5), "profile_amount": (0, 100),
    "motion_amount": (0, 100), "motion_scale": (1, 12), "light_amount": (0, 100),
    "light_rate": (0, 250), "light_scale": (1, 12), "echoes": (0, 5), "dash_fill": (10, 95),
}


@dataclass(frozen=True)
class OutlineArt:
    detector: str = "Canny"
    threshold: int = 31
    blur: int = 3
    length: int = 12
    count: int = 48
    depth: int = 50
    depth_range: int = 42
    cues: str = "Focus and size"
    style: str = "Wavy"
    stroke: int = 85
    alpha: int = 88
    amplitude: int = 15
    spacing: int = 18
    speed: int = 100
    density: int = 100
    background: int = 30
    glyphs: str = ".:+=*#"
    profile: str = "Even"
    profile_amount: int = 65
    smooth: int = 0
    motion: str = "As drawn"
    motion_amount: int = 45
    motion_scale: int = 3
    light_motion: str = "Steady"
    light_amount: int = 60
    light_rate: int = 100
    light_scale: int = 3
    light_color: str = "#E5B6FF"
    echoes: int = 2
    dash_fill: int = 52

    def validate(self):
        check_options(self, {"detector": OUTLINE_DETECTORS, "cues": DEPTH_CUES, "style": OUTLINE_STYLES,
                             "profile": STROKE_PROFILES, "motion": OUTLINE_MOTION, "light_motion": OUTLINE_LIGHT})
        check_colors((self.light_color,))
        check_ranges(self, OUTLINE_RANGES)
        if not isinstance(self.glyphs, str) or not 1 <= len(self.glyphs) <= 32 or not self.glyphs.isascii() or not self.glyphs.isprintable():
            raise ValueError("Use 1 to 32 printable ASCII glyphs.")
        return self


TILE_RANGES = {
    "x": (0, 100), "y": (0, 100), "size": (4, 150), "aspect": (25, 300), "rotation": (-180, 180),
    "opacity": (0, 100), "zoom": (50, 400), "anchor": (1, 8),
}
CAPTION_RANGES = {"x": (0, 100), "y": (0, 100), "size": (40, 300), "opacity": (0, 100)}
MAX_TILES = 8


@dataclass(frozen=True)
class VideoTile:
    source: str = "Tracked crop"
    path: str = ""
    x: int = 82
    y: int = 29
    size: int = 29
    aspect: int = 100
    rotation: int = 0
    opacity: int = 100
    zoom: int = 100
    anchor: int = 1
    blend: str = "Normal"
    gray: bool = True
    mirror: bool = False
    border: bool = True
    leader: bool = True
    title: str = "DETAIL / {id}"

    def validate(self):
        check_options(self, {"source": TILE_SOURCES, "blend": TILE_BLENDS})
        check_ranges(self, TILE_RANGES)
        if not isinstance(self.path, str) or not isinstance(self.title, str) or len(self.title) > 150:
            raise ValueError("Use a local video path and a tile label up to 150 characters.")
        if self.source == "Video file" and not self.path:
            raise ValueError("Choose a video file for the tile.")
        if any(type(value) is not bool for value in (self.gray, self.mirror, self.border, self.leader)):
            raise ValueError("Tile switches must be on or off.")
        return self


@dataclass(frozen=True)
class Caption:
    text: str = ""
    x: int = 6
    y: int = 8
    size: int = 100
    opacity: int = 100
    align: str = "Left"

    def validate(self):
        check_options(self, {"align": ALIGNMENTS})
        check_ranges(self, CAPTION_RANGES)
        if not isinstance(self.text, str) or len(self.text) > 150:
            raise ValueError("Use up to 150 characters for a caption.")
        return self


@dataclass(frozen=True)
class CollageArt:
    tiles: tuple = field(default_factory=lambda: (VideoTile(), VideoTile(x=18, y=72, anchor=2)))
    captions: tuple = field(default_factory=lambda: (
        Caption("CAM 01 / TRACK"), Caption("{time}  F{frame}", 94, 8, align="Right"),
        Caption("REGIONS {count}", 6, 93), Caption("", 94, 93, align="Right"),
    ))
    object_text: str = "OBJECT {id}"
    frame: bool = True

    def validate(self):
        if (not isinstance(self.tiles, tuple) or len(self.tiles) > MAX_TILES
                or any(not isinstance(tile, VideoTile) for tile in self.tiles)):
            raise ValueError("Use up to eight video tiles.")
        if (not isinstance(self.captions, tuple) or len(self.captions) != 4
                or any(not isinstance(caption, Caption) for caption in self.captions)):
            raise ValueError("CCTV Studio uses four editable captions.")
        for item in (*self.tiles, *self.captions):
            item.validate()
        if not isinstance(self.object_text, str) or len(self.object_text) > 150 or type(self.frame) is not bool:
            raise ValueError("Use a track label up to 150 characters and an on/off frame switch.")
        return self


def read_collage(values):
    if not isinstance(values, dict):
        raise ValueError("Invalid CCTV Studio settings.")
    values = values.copy()
    for key, kind in (("tiles", VideoTile), ("captions", Caption)):
        if key in values:
            if not isinstance(values[key], (tuple, list)):
                raise ValueError("Invalid CCTV layer list.")
            values[key] = tuple(kind(**record) for record in values[key])
    return CollageArt(**values).validate()
