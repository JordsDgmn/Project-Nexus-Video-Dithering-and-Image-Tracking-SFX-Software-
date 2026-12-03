"""Configurable looks and planar tracking for Nexus."""

from dataclasses import asdict, dataclass, field, replace
import json
from pathlib import Path
import re

import cv2
import numpy as np

from creative_settings import (
    COLLAGE, CONTOURS, CRT, ETHEREAL, SOFT_ASCII, TORUS, AsciiArt, CollageArt, FinishArt, IsolationArt, OutlineArt, SoftAscii, SubjectMotion, TemporalArt, TorusArt, TrailArt, read_collage,
)
from look_art import CRTArt, DitherArt, EtherealArt, GlobalDitherArt, PatchArt, SceneArt, VectorArt
from tracked_dither import TrackedDither
from dots_effect import DOTS, DotsSettings, blend
from graphics_settings import ASCII, CLEAN, NETWORK, VECTORS, WORDS, Graphics
from nexus_finish import finish_frame
from nexus_temporal import adaptive_weight
from nexus_paths import keep_path, stroke
from scene_effects import ARCHIVE, CCTV, POETIC, SCENE_MODES, THERMAL, WEB


AUTO = "Automatic scene"
SUBJECT = "Subject box"
SURFACE = "Surface corners"
OUTLINE = "Tracking outline"
DITHER = "Ordered dither"
MOSAIC = "Pixel mosaic"
SIGNAL = "Signal grid"
ARTWORK = "Image overlay"
FULL_FRAME_MODES = (DOTS, *SCENE_MODES)
MODES = (*FULL_FRAME_MODES, OUTLINE, DITHER, MOSAIC, SIGNAL, ARTWORK)
QUALITY = {"Full size": 1.0, "Compact · 75%": .75, "Small · 50%": .5}


@dataclass(frozen=True)
class Look:
    mode: str = OUTLINE
    opacity: int = 100
    detail: int = 6
    tint: str = "#78EDBE"
    quality: str = "Full size"
    artwork: str = ""
    tracking_speed: int = 65
    animation_speed: int = 100
    min_boxes: int = 12
    max_boxes: int = 40
    links: bool = True
    labels: bool = True
    trails: bool = True
    crops: bool = True
    dots: DotsSettings = field(default_factory=DotsSettings)
    graphics: Graphics = field(default_factory=Graphics)
    ascii_art: AsciiArt = field(default_factory=AsciiArt)
    soft_ascii: SoftAscii = field(default_factory=SoftAscii)
    outline_art: OutlineArt = field(default_factory=OutlineArt)
    collage_art: CollageArt = field(default_factory=CollageArt)
    finish: FinishArt = field(default_factory=FinishArt)
    torus: TorusArt = field(default_factory=TorusArt)
    dither_art: DitherArt = field(default_factory=DitherArt)
    patch_art: PatchArt = field(default_factory=PatchArt)
    scene_art: SceneArt = field(default_factory=SceneArt)
    subject_tracker: str = "CSRT"
    subject_motion: SubjectMotion = field(default_factory=SubjectMotion)
    vector_art: VectorArt = field(default_factory=VectorArt)
    crt: CRTArt = field(default_factory=CRTArt)
    ethereal: EtherealArt = field(default_factory=EtherealArt)
    temporal: TemporalArt = field(default_factory=TemporalArt)
    global_dither: GlobalDitherArt = field(default_factory=GlobalDitherArt)
    isolation: IsolationArt = field(default_factory=IsolationArt)
    trail_art: TrailArt = field(default_factory=TrailArt)

    def validate(self):
        if self.mode not in MODES or self.quality not in QUALITY:
            raise ValueError("Unknown effect or export size.")
        if type(self.opacity) is not int or not 0 <= self.opacity <= 100:
            raise ValueError("Opacity must be an integer from 0 to 100.")
        if type(self.detail) is not int or not 2 <= self.detail <= 24:
            raise ValueError("Detail size must be an integer from 2 to 24.")
        if not isinstance(self.tint, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", self.tint):
            raise ValueError("Choose a six-digit tint color.")
        if self.subject_tracker not in ("CSRT", "KCF"):
            raise ValueError("Choose CSRT or KCF for subject tracking.")
        if not isinstance(self.artwork, str):
            raise ValueError("Invalid overlay image path.")
        for key, low, high in (
                ("tracking_speed", 0, 100), ("animation_speed", 0, 250),
                ("min_boxes", 0, 100), ("max_boxes", 1, 100)):
            value = getattr(self, key)
            if type(value) is not int or not low <= value <= high:
                raise ValueError(f"{key.replace('_', ' ').capitalize()} must be {low} to {high}.")
        if self.min_boxes > self.max_boxes:
            raise ValueError("Minimum boxes must be less than or equal to maximum boxes.")
        if any(type(getattr(self, field)) is not bool for field in ("links", "labels", "trails", "crops")):
            raise ValueError("Layer switches must be on or off.")
        if not isinstance(self.dots, DotsSettings):
            raise ValueError("Invalid soft dots settings.")
        self.dots.validate()
        if not isinstance(self.graphics, Graphics):
            raise ValueError("Invalid tracking graphics settings.")
        self.graphics.validate()
        for value, kind in ((self.ascii_art, AsciiArt), (self.soft_ascii, SoftAscii),
                            (self.outline_art, OutlineArt), (self.collage_art, CollageArt),
                            (self.finish, FinishArt), (self.torus, TorusArt), (self.dither_art, DitherArt),
                            (self.patch_art, PatchArt), (self.scene_art, SceneArt), (self.subject_motion, SubjectMotion),
                            (self.vector_art, VectorArt), (self.crt, CRTArt), (self.ethereal, EtherealArt),
                            (self.temporal, TemporalArt), (self.global_dither, GlobalDitherArt),
                            (self.isolation, IsolationArt), (self.trail_art, TrailArt)):
            if not isinstance(value, kind):
                raise ValueError("Invalid creative look settings.")
            value.validate()
        if self.mode == SOFT_ASCII and self.soft_ascii.full_tone < self.dots.hide_shadows:
            raise ValueError("Full strength must be at or above Hide shadows.")
        return self


SCENE_LOOKS = {
    CLEAN: Look(CLEAN, 95, 6, "#E9FFF4", min_boxes=4, max_boxes=16, links=False,
                graphics=Graphics(marks="Boxes", box_scale=80)),
    NETWORK: Look(NETWORK, 84, 9, "#BEEFF4", min_boxes=4, max_boxes=24,
                  graphics=Graphics(marks="None", line_style="Curved", link_density=2, link_range=36)),
    VECTORS: Look(VECTORS, 96, 9, "#A6FCD1", min_boxes=4, max_boxes=24, links=False,
                  graphics=Graphics(marks="None", vector_gain=135)),
    WORDS: Look(WORDS, 100, 5, "#F9F0D8", min_boxes=4, max_boxes=18, links=False,
                graphics=Graphics(marks="Text", label_style="Serif italic", label_source="Custom",
                                  label_density=75, label_size=110)),
    ASCII: Look(ASCII, 100, 8, "#9CF9CE", min_boxes=0, max_boxes=20, links=False, labels=False,
                graphics=Graphics(marks="None"), ascii_art=AsciiArt(algorithm="Bayer 4×4")),
    SOFT_ASCII: Look(SOFT_ASCII, 100, 8, "#9CF9CE", min_boxes=0, links=False, labels=False,
                     graphics=Graphics(marks="None"), ascii_art=AsciiArt(algorithm="Off")),
    TORUS: Look(TORUS, tint="#83F5DC", min_boxes=0, links=False, labels=False,
                finish=FinishArt(glow=64, glow_threshold=18, glow_radius=8)),
    CRT: Look(CRT, tint="#FFB458", min_boxes=0, links=False, labels=False),
    ETHEREAL: Look(ETHEREAL, tint="#C3F4FF", min_boxes=0, max_boxes=6, links=False, labels=False,
                   graphics=Graphics(detector="People", interval=8, max_size=9500, confidence=45),
                   temporal=TemporalArt(enabled=True, hold=12)),
    CONTOURS: Look(CONTOURS, 100, 8, "#A3F7E9", min_boxes=0, links=False, labels=False,
                   temporal=TemporalArt(enabled=True)),
    COLLAGE: Look(COLLAGE, 100, 9, "#B8CFED", max_boxes=27),
    CCTV: Look(CCTV, 100, 9, "#B8CFED", max_boxes=27),
    WEB: Look(WEB, 100, 20, "#66E8EF", max_boxes=49),
    ARCHIVE: Look(ARCHIVE, 100, 13, "#FFF3C9", max_boxes=35),
    THERMAL: Look(THERMAL, 100, 12, "#A0F5FF", max_boxes=33),
    POETIC: Look(POETIC, 100, 9, "#EEF8D9", max_boxes=27),
}
DOTS_LOOK = Look(DOTS)
FULL_FRAME_LOOKS = {DOTS: DOTS_LOOK, **SCENE_LOOKS}
PRESETS = {
    "Soft Dots · Reference": DOTS_LOOK,
    "Soft ASCII · Bright halftone": replace(SCENE_LOOKS[SOFT_ASCII], dots=DotsSettings(
        size=13, hide_shadows=87, brightness=57, contrast=100)),
    **SCENE_LOOKS,
    "CRT · Selective lights": replace(SCENE_LOOKS[CRT], temporal=TemporalArt(enabled=True),
        crt=CRTArt(selection="Highlights", selection_level=63, selection_feather=28, spill=65)),
    "CRT · Tracked highlights": replace(SCENE_LOOKS[CRT], max_boxes=16, temporal=TemporalArt(enabled=True),
        crt=CRTArt(selection="Tracked details", track_area=85, selection_feather=30, spill=42)),
    "CRT · Neon gradient": replace(SCENE_LOOKS[CRT], crt=CRTArt(
        gradient="Neon", gradient_amount=88, gradient_midpoint=62, selection="Highlights")),
    "CRT · Ice tube": replace(SCENE_LOOKS[CRT], crt=CRTArt(palette="Ice blue", streak=54, scanlines=74)),
    "Ethereal · Face aura": replace(SCENE_LOOKS[ETHEREAL], tint="#FFC4E8",
        graphics=Graphics(detector="Faces", interval=5, max_size=9500, confidence=38),
        ethereal=EtherealArt(matte="Soft aura", secondary="#B28BFF", spread=119, rim=35, inner=48)),
    "Vectors · Comet rails": replace(SCENE_LOOKS[VECTORS], vector_art=VectorArt(
        profile="Comet", geometry="Curved", heads="Repeating", head_count=3, head_size=17),
        finish=FinishArt(width=145, glow=55, glow_threshold=18)),
    "Outline · Electric chase": replace(SCENE_LOOKS[CONTOURS], outline_art=OutlineArt(
        style="Sharp", motion="Ripple", motion_amount=18, profile="Variable width", light_motion="Chase"),
        finish=FinishArt(width=125, glow=58, glow_threshold=15)),
    "Torus · Ember ribbons": replace(SCENE_LOOKS[TORUS], torus=TorusArt(
        palette="Ember", seed=411, twist=-2, groups=5, lobes=5, deform=58, strands=52, backdrop=0)),
    "Torus · Ice halo": replace(SCENE_LOOKS[TORUS], torus=TorusArt(
        palette="Ice", seed=915, twist=0, layout="Even", tilt=23, tube=25, strands=38, backdrop=0)),
    "Pulsing network": Look(NETWORK, 86, 9, "#BEEFF4", min_boxes=4, max_boxes=27,
                            graphics=Graphics(marks="None", line_style="Curved", path_motion="Pulse",
                                              vector_width=54, vertices=10, link_density=3, link_range=45)),
    "Branching vectors": Look(VECTORS, 94, 9, "#A6FCD1", min_boxes=4, max_boxes=25, links=False,
                              graphics=Graphics(marks="None", vector_gain=175, vector_width=48,
                                                path_motion="Sway", branches=3, vertices=10)),
    "Signal sweeps": Look(NETWORK, 94, 9, "#FFDC9F", min_boxes=4, max_boxes=29,
                          graphics=Graphics(marks="Boxes", shape="Corners", path_motion="Traveling dash", vertices=14,
                                            vector_width=58, branches=1, link_density=2, link_range=40)),
    "Motion blobs": Look(CLEAN, 95, 6, "#E9FFF4", min_boxes=0, max_boxes=18, links=False,
                          graphics=Graphics(detector="Motion blobs", threshold=13, interval=3,
                                            min_size=2, marks="Boxes", box_scale=115)),
    "Tracking guide": Look(),
    "Mint halftone": Look(DITHER, 92, 4, "#8AFFCA"),
    "Duotone newsprint": Look(DITHER, 90, 6, dither_art=DitherArt(
        screen="Clustered dots", cell=2, levels=3, color="Duotone", dark_color="#241634", light_color="#FDE9AE")),
    "Amber signal": Look(SIGNAL, 83, 12, "#FFC05C"),
    "Violet mosaic": Look(MOSAIC, 85, 12, "#C99AFF"),
}


def load_preset(path):
    with path.open(encoding="utf-8-sig") as stream:
        return decode_preset_look(json.load(stream))


def decode_preset_look(data):
    if not isinstance(data, dict) or data.get("version") != 1 or not isinstance(data.get("look"), dict):
        raise ValueError("This is not a supported Nexus preset.")
    try:
        fields = dict(data["look"])
        if "dots" in fields:
            if not isinstance(fields["dots"], dict):
                raise ValueError("Invalid soft dots settings.")
            fields["dots"] = DotsSettings(**fields["dots"])
        if "graphics" in fields:
            if not isinstance(fields["graphics"], dict):
                raise ValueError("Invalid tracking graphics settings.")
            fields["graphics"] = Graphics(**fields["graphics"])
        for key, kind in (("ascii_art", AsciiArt), ("soft_ascii", SoftAscii), ("outline_art", OutlineArt),
                          ("finish", FinishArt), ("torus", TorusArt), ("dither_art", DitherArt),
                          ("patch_art", PatchArt), ("scene_art", SceneArt), ("subject_motion", SubjectMotion),
                          ("vector_art", VectorArt), ("crt", CRTArt), ("ethereal", EtherealArt),
                          ("temporal", TemporalArt), ("global_dither", GlobalDitherArt), ("isolation", IsolationArt),
                          ("trail_art", TrailArt)):
            if key in fields:
                if not isinstance(fields[key], dict):
                    raise ValueError("Invalid creative look settings.")
                fields[key] = kind(**fields[key])
        if "collage_art" in fields:
            fields["collage_art"] = read_collage(fields["collage_art"])
        if fields.get("mode") in SCENE_MODES and "max_boxes" not in fields:
            detail = fields.get("detail", Look().detail)
            if type(detail) is int and 2 <= detail <= 24:
                fields["max_boxes"] = 9 + detail * 2
        look = Look(**fields).validate()
    except TypeError as error:
        raise ValueError("Preset contains unknown settings.") from error
    return look


def save_preset(path, look):
    look.validate()
    with path.open("x", encoding="utf-8") as stream:
        json.dump({"version": 1, "look": asdict(look)}, stream, indent=2)
        stream.write("\n")


def load_artwork(path):
    if not path:
        raise ValueError("Choose an image for Image overlay.")
    image = cv2.imdecode(np.fromfile(Path(path), dtype=np.uint8), cv2.IMREAD_UNCHANGED)
    if image is None or min(image.shape[:2]) < 2:
        raise ValueError("Could not read the overlay image.")
    if image.dtype == np.uint16:
        image = (image >> 8).astype(np.uint8)
    if image.ndim == 2:
        image = cv2.cvtColor(image, cv2.COLOR_GRAY2BGRA)
    elif image.shape[2] == 3:
        image = cv2.cvtColor(image, cv2.COLOR_BGR2BGRA)
    elif image.shape[2] != 4:
        raise ValueError("Use a PNG or JPG overlay.")
    return image


def box_corners(box):
    x, y, w, h = box
    return np.float32(((x, y), (x + w, y), (x + w, y + h), (x, y + h)))


def valid_quad(quad):
    return (quad.shape == (4, 2) and np.isfinite(quad).all()
            and cv2.isContourConvex(quad) and cv2.contourArea(quad, oriented=True) >= 25)


def surface_frames(capture, corners, max_tracking_edge=960, temporal=None, guide=None):
    """Track a planar patch using optical flow and a robust perspective fit."""
    ok, frame = capture.read()
    if not ok:
        raise ValueError("Could not decode the first video frame.")
    height, width = frame.shape[:2]
    distances = np.linalg.norm(np.float32(corners) - np.roll(corners, 1, axis=0), axis=1)
    scale = min(1., max(max_tracking_edge / max(height, width), 42 / max(1., distances.min())))
    size = (max(1, round(width * scale)), max(1, round(height * scale)))
    factors = np.float32((size[0] / width, size[1] / height))
    origin = np.float32(corners) * factors
    if not valid_quad(origin):
        raise ValueError("Choose four distinct corners clockwise, starting at top left.")

    def gray(current):
        if size != (width, height):
            current = cv2.resize(current, size, interpolation=cv2.INTER_AREA)
        return cv2.cvtColor(current, cv2.COLOR_BGR2GRAY)

    def features(image, polygon, existing=None):
        mask = np.zeros(image.shape, dtype=np.uint8)
        cv2.fillConvexPoly(mask, np.rint(polygon).astype(np.int32), 255)
        if existing is not None:
            for x, y in np.rint(existing.reshape(-1, 2)).astype(np.int32):
                cv2.circle(mask, (int(x), int(y)), 6, 0, -1)
        return cv2.goodFeaturesToTrack(image, maxCorners=140, qualityLevel=.012,
                                       minDistance=6, mask=mask)

    previous = gray(frame)
    points = features(previous, origin)
    if points is None or len(points) < 8:
        raise ValueError("This surface needs more visible texture. Choose a larger textured area.")
    reference = points.copy()
    stable, missed = origin.copy(), 0
    yield frame, origin / factors
    index = 0

    while True:
        ok, frame = capture.read()
        if not ok:
            break
        index += 1
        quad = None
        if guide is not None and guide.cut_at(index):
            points = None
            if temporal is not None:
                missed = temporal.hold
        if points is not None:
            current = gray(frame)
            estimate = guide.predict(index, points, size) if guide is not None else None
            flags = cv2.OPTFLOW_USE_INITIAL_FLOW if estimate is not None else 0
            moved, forward, _ = cv2.calcOpticalFlowPyrLK(previous, current, points, estimate, flags=flags)
            if moved is not None:
                backward, status, _ = cv2.calcOpticalFlowPyrLK(current, previous, moved, None)
                if backward is not None:
                    consistent = np.linalg.norm((backward - points).reshape(-1, 2), axis=1) < 1.6
                    good = consistent & forward.ravel().astype(bool) & status.ravel().astype(bool)
                    if np.count_nonzero(good) >= 6:
                        matrix, inliers = cv2.findHomography(reference[good], moved[good], cv2.RANSAC, 2.5)
                        if (matrix is not None and np.count_nonzero(inliers) >= 6
                                and abs(np.linalg.det(matrix)) > 1e-5):
                            candidate = cv2.perspectiveTransform(origin[None], matrix)[0]
                            if (valid_quad(candidate) and np.abs(candidate).max() < 4 * max(size)
                                    and cv2.contourArea(candidate) < 4 * size[0] * size[1]):
                                quad = candidate
                                keep = inliers.ravel().astype(bool)
                                points, reference = moved[good][keep], reference[good][keep]
                                if len(points) < 35:
                                    extra = features(current, quad, points)
                                    if extra is not None:
                                        back = cv2.perspectiveTransform(extra, np.linalg.inv(matrix))
                                        finite = np.isfinite(back).all(axis=(1, 2))
                                        points = np.concatenate((points, extra[finite]))
                                        reference = np.concatenate((reference, back[finite]))
            previous = current
            if quad is None:
                points = None
        if temporal is not None and temporal.enabled:
            if quad is None:
                missed += 1
                if guide is not None and missed <= temporal.hold:
                    stable = guide.predict(index, stable, size)
            else:
                gap = np.linalg.norm(quad-stable,axis=1).mean()
                stable += (quad-stable)*adaptive_weight(temporal,gap,max(3.,.015*min(size)))
                missed = 0
            quad = stable if missed <= temporal.hold else None
        yield frame, None if quad is None else quad / factors


class Effect:
    def __init__(self, look):
        self.look = look.validate()
        self.tint = np.frombuffer(bytes.fromhex(look.tint[1:])[::-1], dtype=np.uint8)
        self.art = None
        self.patch_size = None
        self.dither = TrackedDither(look.dither_art, look.detail, self.tint) if look.mode == DITHER else None
        if look.mode == ARTWORK:
            art = load_artwork(look.artwork)
            scale = min(1., 1440 / max(art.shape[:2]))
            pixels = art.astype(np.float32) / 255
            if look.patch_art.art_mirror:
                pixels = cv2.flip(pixels, 1)
            if look.patch_art.art_blend == "Normal":
                pixels[:, :, :3] *= pixels[:, :, 3:4]
            self.art = cv2.resize(pixels, None, fx=scale, fy=scale,
                                  interpolation=cv2.INTER_AREA) if scale < 1 else pixels

    def apply(self, frame, quad, planar, sample=None):
        settings = self.look.finish
        if not settings.lighting:
            self.paint(frame, quad, planar, sample)
        elif settings.scope == "Whole frame":
            self.paint(frame, quad, planar, sample)
            frame[:] = finish_frame(frame, frame, settings)
        elif quad is None or not self.look.opacity:
            self.paint(frame, quad, planar)
        else:
            # Only the tracked patch and its halo need a reference copy.
            height, width = frame.shape[:2]
            short = min(height, width)
            x, y, w, h = cv2.boundingRect(quad)
            margin = max(14, round(3 * settings.glow_radius * short / 540))
            left, top = max(0, x-margin), max(0, y-margin)
            right, bottom = min(width, x+w+margin), min(height, y+h+margin)
            if right > left and bottom > top:
                roi = frame[top:bottom, left:right]
                source = roi.copy()
                source_sample = sample[top:bottom,left:right] if sample is not None else None
                self.paint(roi, quad-np.float32((left, top)), planar, source_sample)
                roi[:] = finish_frame(roi, source, settings, frame_short=short)

    def paint(self, frame, quad, planar, sample=None):
        mode = self.look.mode
        if quad is None:
            if mode == OUTLINE and self.look.patch_art.lost_notice:
                cv2.putText(frame, "TARGET LOST", (8, 24), cv2.FONT_HERSHEY_SIMPLEX,
                            .6, (55, 85, 255), 2, cv2.LINE_AA)
            return
        if not self.look.opacity:
            return
        x, y, w, h = cv2.boundingRect(quad)
        height, width = frame.shape[:2]
        left, top, right, bottom = max(0, x), max(0, y), min(width, x + w), min(height, y + h)
        if left >= right or top >= bottom:
            return
        region = frame[top:bottom, left:right]
        local = quad - np.float32((left, top))
        pixels = np.rint(local).astype(np.int32)
        opacity = self.look.opacity / 100
        detail = self.look.detail
        finish = self.look.finish
        if mode == OUTLINE and (finish.styled_lines or self.look.patch_art.outline_shape != "Continuous"):
            width = finish.pixels(max(1, detail // 3))
            tint = tuple(map(int, self.tint))
            shape = self.look.patch_art.outline_shape
            if finish.density == 100 and shape == "Continuous":
                stroke(frame, quad, tint, width, opacity, closed=True)
            else:
                for edge in range(4):
                    if keep_path(edge + 17, finish.density):
                        start, end = quad[edge], quad[(edge + 1) % 4]
                        delta = end-start
                        if shape == "Corner brackets":
                            stroke(frame, (start, start+delta*.24), tint, width, opacity)
                            stroke(frame, (end-delta*.24, end), tint, width, opacity)
                        elif shape == "Dashed":
                            for t in np.arange(0, 1, .16):
                                stroke(frame, (start+delta*t, start+delta*min(1., t+.08)), tint, width, opacity)
                        else:
                            stroke(frame, (start, end), tint, width, opacity)
            return
        if mode == OUTLINE and opacity == 1:
            cv2.polylines(region, [pixels], True, tuple(map(int, self.tint)),
                          max(1, detail // 3), cv2.LINE_AA)
            return

        if mode == OUTLINE:
            styled = region.copy()
            cv2.polylines(styled, [pixels], True, tuple(map(int, self.tint)),
                          max(1, detail // 3), cv2.LINE_AA)
            cv2.addWeighted(styled, opacity, region, 1 - opacity, 0, dst=region)
            return
        if mode == ARTWORK:
            art_h, art_w = self.art.shape[:2]
            source = box_corners((0, 0, art_w - 1, art_h - 1))
            options = self.look.patch_art
            transform = cv2.getPerspectiveTransform(source, local)
            if (options.art_scale, options.art_rotation, options.art_x, options.art_y) != (100, 0, 0, 0):
                affine = cv2.getRotationMatrix2D(((art_w-1)/2, (art_h-1)/2), -options.art_rotation,
                                                 options.art_scale/100)
                affine[:, 2] += (art_w*options.art_x/100, art_h*options.art_y/100)
                transform = transform @ np.vstack((affine, (0., 0., 1.)))
            warped = cv2.warpPerspective(self.art, transform, (right - left, bottom - top))
            alpha = warped[:, :, 3:4] * opacity
            if options.art_blend == "Normal":
                region[:] = np.clip(warped[:, :, :3] * (opacity * 255) + region * (1 - alpha), 0, 255)
            else:
                mixed = blend(region, np.uint8(np.rint(warped[:, :, :3]*255)), options.art_blend)
                region[:] = np.uint8(np.rint(region + (mixed.astype(np.float32)-region)*alpha))
            return

        # Rectify only the selected patch for perspective-stable texture coordinates.
        patch_source = region if sample is None else sample[top:bottom,left:right]
        if planar:
            if self.patch_size is None:
                a, b, c, d = local
                patch_w = max(2, min(width, round(max(np.linalg.norm(b - a), np.linalg.norm(c - d)))))
                patch_h = max(2, min(height, round(max(np.linalg.norm(d - a), np.linalg.norm(c - b)))))
                self.patch_size = patch_w, patch_h
            patch_w, patch_h = self.patch_size
            rectangle = box_corners((0, 0, patch_w - 1, patch_h - 1))
            forward = cv2.getPerspectiveTransform(local, rectangle)
            patch = cv2.warpPerspective(patch_source, forward, (patch_w, patch_h),
                                        borderMode=cv2.BORDER_REPLICATE)
        else:
            patch = patch_source.copy() if patch_source is region and mode == SIGNAL and finish.styled_lines else patch_source
        styled = self.texture(patch)
        inverse = cv2.getPerspectiveTransform(rectangle, local) if planar else None
        if inverse is not None:
            styled = cv2.warpPerspective(styled, inverse,
                                          (right - left, bottom - top))
            mask = np.zeros(region.shape[:2], dtype=np.uint8)
            cv2.fillConvexPoly(mask, pixels, 255)
            mixed = cv2.addWeighted(styled, opacity, region, 1 - opacity, 0)
            cv2.copyTo(mixed, mask, region)
        else:
            cv2.addWeighted(styled, opacity, region, 1 - opacity, 0, dst=region)
        if mode == SIGNAL and finish.styled_lines and finish.density:
            self.signal_paths(region, patch, inverse, opacity)

    def signal_paths(self, region, patch, inverse, opacity):
        finish = self.look.finish
        height, width = patch.shape[:2]
        detail = self.look.detail
        line_width = finish.pixels(1)

        def draw(points, color):
            points = np.asarray(points, dtype=np.float32)
            if inverse is not None:
                points = cv2.perspectiveTransform(points[None], inverse)[0]
            stroke(region, points, color, line_width, opacity)

        soft = cv2.GaussianBlur(cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY), (3, 3), 0)
        options = self.look.patch_art
        edges, _ = cv2.findContours(cv2.Canny(soft, options.edge_threshold, round(options.edge_threshold*100/35)),
                                    cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        for i, edge in enumerate(edges):
            if options.edge_strength and len(edge) > 2 and keep_path(i + 400, finish.density):
                draw(edge[:, 0], tuple(round(int(c)*options.edge_strength/100) for c in self.tint))
        for i, y in enumerate(range(0, height, detail)):
            if options.horizontal and options.grid_strength and keep_path(i + 20, finish.density):
                draw(((0, y), (width-1, y)), tuple(int(c * .0037 * options.grid_strength) for c in self.tint))
        for i, x in enumerate(range(0, width, detail)):
            if options.vertical and options.grid_strength and keep_path(i + 181, finish.density):
                draw(((x, 0), (x, height-1)), tuple(int(c * .0028 * options.grid_strength) for c in self.tint))

    def texture(self, patch):
        height, width = patch.shape[:2]
        detail = self.look.detail
        options = self.look.patch_art
        if self.dither is not None:
            return self.dither.frame(patch)
        if self.look.mode == MOSAIC:
            sampler = {"Area average": cv2.INTER_AREA, "Nearest pixel": cv2.INTER_NEAREST, "Smooth": cv2.INTER_CUBIC}
            small = cv2.resize(patch, (max(1, round(width*100/(detail*options.pixel_aspect))) if options.pixel_aspect != 100
                                       else max(1, width // detail), max(1, height // detail)),
                               interpolation=sampler[options.sampler])
            tiled = cv2.resize(small, (width, height), interpolation=cv2.INTER_NEAREST)
            if not options.tint_mix:
                return tiled
            color = np.broadcast_to(self.tint, tiled.shape).copy()
            tint_mix = options.tint_mix/100
            return cv2.addWeighted(tiled, 1-tint_mix, color, tint_mix, 0)
        gray = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY)
        if self.look.finish.styled_lines:
            level = gray // 3
            if options.scanlines:
                level[2::4] //= 2
        else:
            soft = cv2.GaussianBlur(gray, (3, 3), 0)
            edges = cv2.Canny(soft, options.edge_threshold, round(options.edge_threshold * 100/35))
            level = np.maximum(gray // 3, cv2.convertScaleAbs(edges, alpha=options.edge_strength/100))
            if options.horizontal:
                level[::detail, :] = np.maximum(level[::detail, :], round(95 * options.grid_strength/100))
            if options.vertical:
                level[:, ::detail] = np.maximum(level[:, ::detail], round(72 * options.grid_strength/100))
            if options.scanlines:
                level[2::4] //= 2
        return ((level[:, :, None].astype(np.uint16) * self.tint) // 255).astype(np.uint8)
