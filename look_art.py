"""Saveable style options for tracked patches and scene looks."""

from dataclasses import dataclass

from creative_settings import check_colors, check_options, check_ranges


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
