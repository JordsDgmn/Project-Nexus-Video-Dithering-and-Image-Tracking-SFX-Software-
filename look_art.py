"""Saveable style options for tracked patches and scene looks."""

from dataclasses import dataclass

from creative_settings import STROKE_PROFILES, check_colors, check_options, check_ranges


VECTOR_GEOMETRY = ("Automatic", "Straight", "Curved", "Dashed", "Step")
VECTOR_HEADS = ("End", "None", "Start", "Both ends", "Repeating")
VECTOR_TIPS = ("Open", "Chevron", "Barbed")
VECTOR_RANGES = {
    "profile_amount": (0, 100), "spacing": (2, 85), "fill": (10, 95),
    "head_count": (2, 8), "head_position": (10, 100), "head_size": (5, 50), "head_width": (20, 120),
}
CRT_SELECTIONS = ("Whole frame", "Highlights", "Midtones", "Shadows", "Outlines", "Tracked details")
CRT_DEPTH_CUES = ("Off", "Ground perspective", "Center focus", "Local detail")
CRT_MASK_FIELDS = ("selection", "selection_level", "selection_range", "selection_feather", "track_area",
                   "depth_cue", "depth", "depth_range")
CRT_GRADIENTS = ("Off", "Custom", "Neon", "Heat", "Steel", "Sepia", "Spectrum")
CRT_GRADIENT_SOURCES = ("Phosphor drive", "Source luminance")
CRT_PALETTES = ("Solar phosphor", "Source color", "Amber", "Green", "Ice blue")
CRT_RANGES = {
    "threshold": (0, 95), "contrast": (50, 220), "exposure": (25, 225), "backdrop": (0, 100),
    "persistence": (0, 100), "streak": (0, 100), "length": (0, 100), "angle": (-180, 180),
    "bloom": (0, 100), "radius": (1, 48), "scanlines": (0, 100), "pitch": (2, 12),
    "rgb_split": (0, 24), "mask": (0, 100), "grain": (0, 100), "specks": (0, 100),
    "vignette": (0, 100), "jitter": (0, 30),
    "selection_level": (0, 100), "selection_range": (1, 100), "selection_feather": (0, 100),
    "depth": (0, 100), "depth_range": (2, 100), "track_area": (20, 300), "spill": (0, 100),
    "gradient_amount": (0, 100), "gradient_midpoint": (5, 95), "trail_duration": (0, 1500),
}
ETHEREAL_MATTES = ("Body silhouette", "Soft aura")
ETHEREAL_BLENDS = ("Screen", "Add", "Tint")
ETHEREAL_RANGES = {
    "spread": (40, 180), "feather": (1, 60), "radius": (1, 90), "intensity": (0, 100),
    "rim": (0, 100), "inner": (0, 100), "spill": (0, 100), "backdrop": (0, 100),
    "highlight": (0, 100), "pulse": (0, 100), "rate": (0, 240), "particles": (0, 100),
}


@dataclass(frozen=True)
class VectorArt:
    geometry: str = "Automatic"
    profile: str = "Even"
    profile_amount: int = 72
    spacing: int = 13
    fill: int = 55
    heads: str = "End"
    tip_style: str = "Open"
    reverse: bool = False
    head_count: int = 3
    head_position: int = 100
    head_size: int = 25
    head_width: int = 53

    def validate(self):
        check_options(self, {"geometry": VECTOR_GEOMETRY, "profile": STROKE_PROFILES,
                             "heads": VECTOR_HEADS, "tip_style": VECTOR_TIPS})
        check_ranges(self, VECTOR_RANGES)
        if type(self.reverse) is not bool:
            raise ValueError("Reverse arrowheads must be on or off.")


@dataclass(frozen=True)
class CRTArt:
    palette: str = "Solar phosphor"
    threshold: int = 43
    contrast: int = 125
    exposure: int = 155
    backdrop: int = 16
    persistence: int = 75
    streak: int = 77
    length: int = 46
    angle: int = 0
    bloom: int = 71
    radius: int = 14
    scanlines: int = 51
    pitch: int = 3
    rgb_split: int = 4
    mask: int = 16
    grain: int = 12
    specks: int = 30
    vignette: int = 46
    jitter: int = 2
    selection: str = "Whole frame"
    selection_level: int = 65
    selection_range: int = 22
    selection_feather: int = 20
    depth_cue: str = "Off"
    depth: int = 50
    depth_range: int = 38
    track_area: int = 115
    spill: int = 70
    trail_duration: int = 0
    gradient: str = "Off"
    gradient_source: str = "Phosphor drive"
    gradient_amount: int = 100
    gradient_midpoint: int = 50
    gradient_low: str = "#00010B"
    gradient_mid: str = "#5446FB"
    gradient_high: str = "#F8FFD2"

    @property
    def selective(self):
        return self.selection != "Whole frame" or self.depth_cue != "Off"

    def mask_key(self):
        return tuple(getattr(self, item) for item in CRT_MASK_FIELDS)

    def validate(self):
        check_options(self, {"palette": CRT_PALETTES, "selection": CRT_SELECTIONS, "depth_cue": CRT_DEPTH_CUES,
                             "gradient": CRT_GRADIENTS, "gradient_source": CRT_GRADIENT_SOURCES})
        check_ranges(self, CRT_RANGES)
        check_colors((self.gradient_low, self.gradient_mid, self.gradient_high))


@dataclass(frozen=True)
class EtherealArt:
    matte: str = "Body silhouette"
    blend: str = "Screen"
    spread: int = 104
    feather: int = 7
    radius: int = 31
    intensity: int = 73
    rim: int = 78
    inner: int = 37
    spill: int = 60
    backdrop: int = 25
    highlight: int = 45
    pulse: int = 24
    rate: int = 38
    particles: int = 12
    secondary: str = "#AE97FF"

    def validate(self):
        check_options(self, {"matte": ETHEREAL_MATTES, "blend": ETHEREAL_BLENDS})
        check_ranges(self, ETHEREAL_RANGES)
        check_colors((self.secondary,))


SCREENS = ("Bayer 2×2", "Bayer 4×4", "Bayer 8×8", "Diagonal", "Clustered dots")
DITHER_COLORS = ("Tint", "Monochrome", "Source color", "Duotone")
DITHER_RANGES = {
    "cell": (0, 32), "levels": (2, 8), "screen_strength": (0, 100),
    "brightness": (-100, 100), "contrast": (-100, 100), "shadow": (0, 90),
}
SAMPLERS = ("Area average", "Nearest pixel", "Smooth")
OUTLINE_SHAPES = ("Continuous", "Corner brackets", "Dashed")
PATCH_BLENDS = ("Normal", "Screen", "Multiply", "Add", "Overlay", "Difference")
PATCH_RANGES = {
    "pixel_aspect": (25, 400), "tint_mix": (0, 100),
    "edge_threshold": (1, 125), "edge_strength": (0, 100), "grid_strength": (0, 100),
    "art_scale": (10, 200), "art_rotation": (-180, 180), "art_x": (-100, 100), "art_y": (-100, 100),
}
SCENE_SHAPES = ("Auto", "Rectangle", "Corners", "Circle", "Crosshair")
SCENE_LINKS = ("Auto", "Straight", "Curved", "Dashed", "Step")
SCENE_RANGES = {
    "grade": (0, 100), "box_scale": (25, 300), "link_reach": (5, 100),
    "label_scale": (50, 200), "link_opacity": (0, 100),
}


@dataclass(frozen=True)
class DitherArt:
    screen: str = "Bayer 4×4"
    cell: int = 0
    levels: int = 2
    screen_strength: int = 100
    brightness: int = 0
    contrast: int = 0
    shadow: int = 9
    invert: bool = False
    color: str = "Tint"
    dark_color: str = "#141129"
    light_color: str = "#B3FFF3"

    def validate(self):
        check_options(self, {"screen": SCREENS, "color": DITHER_COLORS})
        check_ranges(self, DITHER_RANGES)
        check_colors((self.dark_color, self.light_color))
        if type(self.invert) is not bool:
            raise ValueError("Invert tones must be on or off.")


@dataclass(frozen=True)
class GlobalDitherArt(DitherArt):
    enabled: bool = False
    opacity: int = 35
    cell: int = 2
    tint: str = "#FFFFFF"

    def validate(self):
        super().validate()
        check_ranges(self, {"opacity": (0, 100), "cell": (1, 32)})
        check_colors((self.tint,))
        if type(self.enabled) is not bool:
            raise ValueError("Global dither must be on or off.")


@dataclass(frozen=True)
class PatchArt:
    sampler: str = "Area average"
    pixel_aspect: int = 100
    tint_mix: int = 16
    edge_threshold: int = 35
    edge_strength: int = 100
    grid_strength: int = 100
    horizontal: bool = True
    vertical: bool = True
    scanlines: bool = True
    outline_shape: str = "Continuous"
    lost_notice: bool = True
    art_blend: str = "Normal"
    art_scale: int = 100
    art_rotation: int = 0
    art_x: int = 0
    art_y: int = 0
    art_mirror: bool = False

    def validate(self):
        check_options(self, {"sampler": SAMPLERS, "outline_shape": OUTLINE_SHAPES, "art_blend": PATCH_BLENDS})
        check_ranges(self, PATCH_RANGES)
        if any(type(getattr(self, key)) is not bool for key in ("horizontal", "vertical", "scanlines",
                                                               "lost_notice", "art_mirror")):
            raise ValueError("Look switches must be on or off.")


@dataclass(frozen=True)
class SceneArt:
    grade: int = 100
    box_shape: str = "Auto"
    box_scale: int = 100
    link_style: str = "Auto"
    link_reach: int = 100
    link_opacity: int = 100
    label_scale: int = 100
    anchor_marks: bool = True

    def validate(self):
        check_options(self, {"box_shape": SCENE_SHAPES, "link_style": SCENE_LINKS})
        check_ranges(self, SCENE_RANGES)
        if type(self.anchor_marks) is not bool:
            raise ValueError("Anchor marks must be on or off.")
