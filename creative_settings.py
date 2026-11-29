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
    "background": (0, 100),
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

    def validate(self):
        check_options(self, {"detector": OUTLINE_DETECTORS, "cues": DEPTH_CUES, "style": OUTLINE_STYLES})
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
