"""Composable scene graphics and a source-sampled ASCII renderer."""

from functools import lru_cache
from math import hypot
import os
from pathlib import Path
import re

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from dither import BAYER
from graphics_settings import ASCII, VECTORS, Graphics, TEXT_FIELDS
from look_art import VectorArt
from nexus_paths import motion_trail, animated_path, ellipse, keep_path, rectangle, stroke


FONTS = {"Plain": "segoeui.ttf", "Chip": "segoeuib.ttf", "Outline": "segoeui.ttf",
         "Serif italic": "georgiai.ttf", "Mono": "consola.ttf"}
FAMILIES = {
    "Segoe UI": ("segoeui.ttf", "segoeuii.ttf", "segoeuib.ttf", "segoeuiz.ttf"),
    "Georgia": ("georgia.ttf", "georgiai.ttf", "georgiab.ttf", "georgiaz.ttf"),
    "Cambria": ("cambria.ttc", "cambriai.ttf", "cambriab.ttf", "cambriaz.ttf"),
    "Palatino": ("pala.ttf", "palai.ttf", "palab.ttf", "palabi.ttf"),
    "Bahnschrift": ("bahnschrift.ttf",)*4,
    "Consolas": ("consola.ttf", "consolai.ttf", "consolab.ttf", "consolaz.ttf"),
    "Impact": ("impact.ttf",)*4,
}
DEFAULT_TEXT = Graphics()
DEFAULT_VECTOR = VectorArt()


@lru_cache(maxsize=32)
def font(style, pixels, family="Auto", bold=False, italic=False):
    if family == "Auto" and (bold or italic):
        family = {"Mono": "Consolas", "Serif italic": "Georgia"}.get(style, "Segoe UI")
        bold = bold or style == "Chip"
        italic = italic or style == "Serif italic"
    filename = FONTS[style] if family == "Auto" else FAMILIES[family][int(bold)*2+int(italic)]
    path = Path(os.environ.get("SystemRoot", "C:/Windows")) / "Fonts" / filename
    try:
        return ImageFont.truetype(str(path), pixels)
    except OSError:
        return ImageFont.load_default(size=pixels)


@lru_cache(maxsize=32)
def snippets(text, split):
    if split == "Words":
        items = text.split()
    elif split == "Paragraphs":
        items = (" ".join(part.split()) for part in re.split(r"\n\s*\n", text))
    elif split == "Phrases":
        items = re.split(r"[\n,;.!?…]+", text)
    else:
        items = text.splitlines()
    return tuple(item.strip()[:85] for item in items if item.strip())[:3000]


def visible_label(track, config):
    return (track[0]*37) % 100 < config.label_density


def assigned_labels(tracks, config):
    if config.label_source != "Custom":
        return {}
    chunks = snippets(config.custom_text, config.text_split)
    if not chunks:
        return {}
    if config.text_order == "Track ID":
        return {track[0]: chunks[(track[0]-1) % len(chunks)] for track in tracks}
    direction = -1 if config.text_order == "Bottom to top" else 1
    ordered = sorted((track for track in tracks if visible_label(track, config)),
                     key=lambda track: (direction*float(track[1][1]), float(track[1][0]), track[0]))
    return {track[0]: chunk for track, chunk in zip(ordered, chunks)}


def has_custom_typography(config):
    return any(getattr(config, key) != getattr(DEFAULT_TEXT, key) for key in TEXT_FIELDS)


def typography_color(config, tint):
    return tuple(bytes.fromhex(config.label_color[1:])[::-1]) if config.label_color else tint


def typography_mask(text, style, pixels, config):
    transform = {"Uppercase": str.upper, "Lowercase": str.lower, "Title case": str.title}.get(config.label_case)
    if transform:
        text = transform(text)
    return label_mask(text, style, pixels, config.label_font, config.label_bold,
                      config.label_italic, round(config.label_spacing*pixels/18))


@lru_cache(maxsize=768)
def label_mask(text, style, pixels, family="Auto", bold=False, italic=False, spacing=0):
    face = font(style, pixels, family, bold, italic)
    stroke = 1 if style == "Outline" else 0
    bounds = face.getbbox(text, stroke_width=stroke)
    left, top, right, bottom = bounds
    w, h = max(1, right-left), max(1, bottom-top)
    if spacing:
        w = max(w, round(sum(face.getlength(char)+spacing for char in text)-spacing) + abs(left) + 4)
    padding = 3 if style == "Chip" else 2
    blank = Image.new("L", (w+2*padding, h+2*padding))
    canvas = ImageDraw.Draw(blank)
    at = (padding-left, padding-top)
    if spacing:
        x, y = at
        for char in text:
            canvas.text((x, y), char, font=face, fill=255, stroke_width=stroke)
            x += face.getlength(char) + spacing
    else:
        canvas.text(at, text, font=face, fill=255, stroke_width=stroke)
    shadow = blank.filter(ImageFilter.MaxFilter(3))
    return np.asarray(blank), np.asarray(shadow)


def mix_mask(region, mask, color, opacity=1.):
    weight = mask[:, :, None].astype(np.float32) * (opacity / 255)
    region[:] = region * (1 - weight) + np.asarray(color) * weight


def put_label(image, text, style, pixels, point, tint, occupied, config=DEFAULT_TEXT):
    opacity = config.label_opacity/100
    if not text or not opacity:
        return
    mask, shadow = typography_mask(text, style, pixels, config)
    tint = typography_color(config, tint)
    height, width = image.shape[:2]
    h, w = mask.shape
    if h > height or w > width:
        return
    alignment = w if config.label_align == "Right" else w//2 if config.label_align == "Center" else 0
    x = max(0, min(point[0]-alignment, width-w))
    y = max(0, min(point[1], height-h))
    for left, top, right, bottom in occupied:
        if x < right and x+w > left and y < bottom and y+h > top:
            return
    occupied.append((x, y, x+w, y+h))
    roi = image[y:y+h, x:x+w]
    if style == "Chip":
        chip = np.full_like(roi, tint)
        mix_mask(chip, mask, (15, 21, 23))
        cv2.addWeighted(chip, opacity, roi, 1-opacity, 0, dst=roi)
    else:
        if style in ("Outline", "Mono"):
            mix_mask(roi, shadow, (12, 19, 23), opacity)
        mix_mask(roi, mask, tint, opacity)


def connect(tracks, density, distance):
    if not density or distance <= 0 or len(tracks) < 2:
        return ()
    centers = np.float32([track.position for track in tracks])
    pairs = []
    for i, center in enumerate(centers):
        distances = np.linalg.norm(centers[i+1:] - center, axis=1)
        pairs.extend((float(value), i, i+1+j) for j, value in enumerate(distances)
                     if 0 < value <= distance)
    counts = [0] * len(tracks)
    result = []
    for _, i, j in sorted(pairs):
        if counts[i] < density and counts[j] < density:
            counts[i] += 1
            counts[j] += 1
            result.append((i, j))
    return result


def integer(point):
    return tuple(np.rint(point).astype(int))


def draw_link(image, start, end, color, style, weight, phase, pixels=0, opacity=1.):
    def path(points):
        if pixels or opacity != 1:
            stroke(image, points, color, pixels or weight, opacity)
        else:
            cv2.polylines(image, [np.rint(points).astype(np.int32)], False, color, weight, cv2.LINE_AA)

    if style == "Straight":
        path((start, end))
    elif style == "Step":
        points = np.int32([integer(start), integer((end[0], start[1])), integer(end)])
        path(points)
    elif style == "Curved":
        t = np.linspace(0, 1, 11, dtype=np.float32)[:, None]
        control = (start + end) / 2 + (end-start)[::-1] * (.19, -.19)
        points = (1-t)**2 * start + 2*t*(1-t)*control + t**2*end
        path(points)
    else:
        length = max(1., float(np.linalg.norm(end-start)))
        spacing = 9 + weight * 3
        for step in range(phase % spacing, int(length), spacing):
            a = start + (end-start) * (step / length)
            b = start + (end-start) * min(1, (step + spacing*.48) / length)
            path((a, b))


def draw_shape(image, center, size, tint, shape, weight, explicit=False):
    x, y = center
    w, h = size
    if explicit:
        if shape == "Rectangle":
            rectangle(image, (x-w, y-h), (x+w, y+h), tint, weight)
        elif shape == "Circle":
            ellipse(image, center, size, tint, weight)
        elif shape == "Crosshair":
            arm = max(w, h)
            stroke(image, ((x-arm, y), (x+arm, y)), tint, weight)
            stroke(image, ((x, y-arm), (x, y+arm)), tint, weight)
        else:
            for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                a, b = x+sx*w, y+sy*h
                stroke(image, ((a-sx*max(2, w//2), b), (a, b), (a, b-sy*max(2, h//2))), tint, weight)
        return
    if shape == "Rectangle":
        cv2.rectangle(image, (x-w, y-h), (x+w, y+h), tint, weight, cv2.LINE_AA)
    elif shape == "Circle":
        cv2.ellipse(image, center, (w, h), 0, 0, 360, tint, weight, cv2.LINE_AA)
    elif shape == "Crosshair":
        cv2.drawMarker(image, center, tint, cv2.MARKER_CROSS, max(w, h)*2, weight, cv2.LINE_AA)
    else:
        for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            a, b = x+sx*w, y+sy*h
            cv2.line(image, (a, b), (a-sx*max(2, w//2), b), tint, weight, cv2.LINE_AA)
            cv2.line(image, (a, b), (a, b-sy*max(2, h//2)), tint, weight, cv2.LINE_AA)


@lru_cache(maxsize=24)
def alphabet(ramp):
    face = font("Mono", 12)
    cells = []
    for char in ramp:
        tile = Image.new("L", (9, 15))
        draw = ImageDraw.Draw(tile)
        box = face.getbbox(char)
        at = ((9 - (box[2]-box[0])) // 2 - box[0], 1)
        draw.text(at, char, font=face, fill=255)
        cells.append(np.array(tile))
    return np.stack(cells)


def ascii_frame(frame, config, tint):
    height, width = frame.shape[:2]
    size = max(4, config.ascii_size * min(height, width) / 540)
    columns, rows = max(1, round(width/(size * .61))), max(1, round(height/size))
    samples = cv2.resize(frame, (columns, rows), interpolation=cv2.INTER_AREA)
    level = cv2.cvtColor(samples, cv2.COLOR_BGR2GRAY).astype(np.float32)
    level *= (len(config.ascii_ramp)-1) / 255
    if config.ascii_dither:
        offsets = BAYER[np.arange(rows)[:, None] % 4, np.arange(columns) % 4]
        level += .5 - offsets.astype(np.float32)/255
    indexes = np.clip(np.rint(level), 0, len(config.ascii_ramp)-1).astype(np.intp)
    stamps = alphabet(config.ascii_ramp)[indexes]
    mask = cv2.resize(stamps.transpose(0, 2, 1, 3).reshape(rows*15, columns*9),
                      (width, height), interpolation=cv2.INTER_AREA)
    if config.ascii_color == "Source color":
        colors = cv2.resize(cv2.addWeighted(samples, .67, np.full_like(samples, 255), .33, 0),
                            (width, height), interpolation=cv2.INTER_NEAREST)
    else:
        colors = (237, 245, 249) if config.ascii_color == "Monochrome" else tint
    backing = frame.copy() if config.ascii_backdrop == "Original" else np.zeros_like(frame)
    mix_mask(backing, mask, colors)
    return backing


def paint_graphics(frame, tracks, look, index, fps=30, rendered_ascii=None):
    config = look.graphics
    tint = tuple(bytes.fromhex(look.tint[1:])[::-1])
    height, width = frame.shape[:2]
    weight = max(1, round(config.stroke * min(height, width)/600))
    if rendered_ascii is not None:
        image = rendered_ascii
    elif look.mode == ASCII:
        image = ascii_frame(frame, config, tint)
    else:
        image = frame.copy()
    finish = look.finish
    path_width = finish.pixels(weight * config.vector_width / 100)
    animate = (config.path_motion != "Static" or config.branches or config.vector_width != 100
               or config.vertices != 6 or config.path_bend != 27)
    t = index / max(1, fps) * look.animation_speed / 100 * config.path_speed / 100 * 5
    if look.links:
        limit = hypot(height, width) * config.link_range/100
        phase = round(index * look.animation_speed / 100)
        for a, b in connect(tracks, config.link_density, limit):
            identity = tracks[a].id*7 + tracks[b].id
            if not keep_path(tracks[a].id*179 + tracks[b].id, finish.density):
                continue
            if animate:
                animated_path(image, tracks[a].position, tracks[b].position, tint, path_width, config, t,
                              identity, density=finish.density, fixed_width=bool(finish.width))
            else:
                draw_link(image, tracks[a].position, tracks[b].position, tint, config.line_style,
                          weight, phase, finish.pixels(0))

    styled_vector = look.vector_art != DEFAULT_VECTOR
    text = assigned_labels(tracks, config)
    ordered = config.label_source == "Custom" and config.text_order != "Track ID"
    occupied = []
    font_size = min(80, max(8, round(min(height, width) * .024 * config.label_size / 100)))
    for track in tracks:
        center = integer(track.position)
        half = tuple(max(3, round(value * config.box_scale / 200)) for value in track.extent)
        if look.mode == VECTORS and len(track.trail) > 2 and config.vector_gain:
            delta = (track.trail[-1] - track.trail[-3]) * (config.vector_gain / 45)
            if keep_path(track.id*11+1, finish.density) and np.linalg.norm(delta) > 1.5:
                if styled_vector:
                    animated_path(image, track.position, track.position + delta, tint, path_width,
                                  config, t, track.id, density=finish.density, fixed_width=bool(finish.width),
                                  design=look.vector_art)
                elif animate:
                    animated_path(image, track.position, track.position + delta, tint, path_width,
                                  config, t, track.id, arrow=True, density=finish.density,
                                  fixed_width=bool(finish.width))
                elif finish.width:
                    tip = track.position + delta
                    arm = delta*.25 / np.sqrt(2)
                    perpendicular = arm[::-1] * (-1, 1)
                    stroke(image, (track.position, tip), tint, path_width)
                    stroke(image, (tip-arm+perpendicular, tip, tip-arm-perpendicular), tint, path_width)
                else:
                    cv2.arrowedLine(image, center, integer(track.position + delta), tint,
                                    weight, cv2.LINE_AA, tipLength=.25)
            if look.trails and keep_path(track.id*11+2, finish.density):
                stroke(image, motion_trail(track.trail, fps, look.trail_art), tint, path_width)
        if config.marks in ("Boxes + text", "Boxes") and keep_path(track.id*11+3, finish.density):
            draw_shape(image, center, half, tint, config.shape, finish.pixels(weight), bool(finish.width))
        if look.labels and config.marks in ("Boxes + text", "Text") and visible_label(track, config):
            if config.label_source == "Coordinates":
                caption = f"{center[0]} / {center[1]}"
            elif config.label_source == "Custom" and (ordered or text):
                caption = text.get(track.id, "")
            else:
                caption = f"{track.id:03d}"
            anchor = (center[0]+4, center[1]-font_size) if config.marks == "Text" else (
                center[0]-half[0], center[1]-half[1]-font_size-2)
            if ordered:
                anchor = center[0]+4, center[1]-font_size
            put_label(image, caption, config.label_style, font_size, anchor, tint, occupied, config)

    return image if look.opacity == 100 else cv2.addWeighted(image, look.opacity/100, frame, 1-look.opacity/100, 0)
