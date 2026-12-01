"""Editable CCTV insets, external video sources, and HUD text."""

from pathlib import Path
import math
import re

import cv2
import numpy as np

from dots_effect import blend
from graphic_looks import has_custom_typography, label_mask, typography_color, typography_mask
from nexus_paths import keep_path, rectangle, stroke


class CollageMedia:
    def __init__(self):
        self.readers = {}
        self.anchors = {}

    def close(self):
        for capture, _, _, _ in self.readers.values():
            capture.release()
        self.readers.clear()

    def limit(self, paths):
        for path in set(self.readers) - paths:
            capture, _, _, _ = self.readers.pop(path)
            capture.release()

    def frame(self, path, seconds):
        if path not in self.readers:
            if not Path(path).is_file():
                raise ValueError(f"Could not find CCTV tile video: {Path(path).name}")
            cap = cv2.VideoCapture(path)
            if not cap.isOpened():
                cap.release()
                raise ValueError(f"Could not open CCTV tile video: {Path(path).name}")
            self.readers[path] = (cap, cap.get(cv2.CAP_PROP_FPS) or 30, -1, None)
        cap, fps, last, cached = self.readers[path]
        length = round(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        target = max(0, math.floor(seconds*fps + 1e-7))
        if length:
            target %= length
        if target == last:
            return cached
        if target != last + 1:
            cap.set(cv2.CAP_PROP_POS_FRAMES, target)
        ok, clip = cap.read()
        if not ok:
            raise ValueError(f"Could not read CCTV tile video: {Path(path).name}")
        self.readers[path] = cap, fps, target, clip
        return clip


def format_text(template, index, fps, count, identity=None):
    elapsed = int(index / max(1, fps))
    values = {"time": f"{elapsed//60:02d}:{elapsed%60:02d}", "frame": f"{index:05d}",
              "count": f"{count:02d}", "id": f"{identity:03d}" if identity is not None else "—"}
    return re.sub(r"\{(time|frame|count|id)\}", lambda found: values[found[1]], template)


def caption(image, text, x, y, align, size, tint, opacity=100, typography=None):
    if not text or not opacity:
        return
    if typography is None:
        mask, shadow = label_mask(text, "Mono", max(7, size))
    else:
        size = max(7, min(96, round(size*typography.label_size/100)))
        mask, shadow = typography_mask(text, typography.label_style, size, typography)
        tint = typography_color(typography, tint)
        opacity = opacity * typography.label_opacity/100
    h, w = image.shape[:2]
    mh, mw = mask.shape
    if align == "Right":
        x -= mw
    elif align == "Center":
        x -= mw // 2
    x = max(0, min(x, w-mw))
    y = max(0, min(y-mh//2, h-mh))
    sw, sh = min(mw, w-x), min(mh, h-y)
    if sw <= 0 or sh <= 0:
        return
    roi = image[y:y+sh, x:x+sw]
    for layer, color, gain in ((shadow, (11, 16, 19), .77), (mask, tint, 1.)):
        alpha = layer[:sh, :sw, None].astype(np.float32) * (opacity*gain/25500)
        roi[:] = np.uint8(np.rint(roi + (np.float32(color)-roi)*alpha))


def track_for(tile, tracks, media, width, height):
    if not tracks:
        return None
    assigned = {track[0]: track for track in tracks}
    known = media.anchors.get(tile.anchor)
    if known in assigned:
        return assigned[known]
    reserved = set(media.anchors.values())
    eligible = [track for track in tracks if track[0] not in reserved] or tracks
    aim_x = width * (.30 if tile.x > 50 else .68)
    aim_y = height * tile.y/100
    track = min(eligible, key=lambda item: math.hypot((item[1][0]-aim_x)*.66, item[1][1]-aim_y))
    media.anchors[tile.anchor] = track[0]
    return track


def place_tile(image, pixels, tile, center, shape, tint, zoom, finish, identity):
    height, width = image.shape[:2]
    tw, th = shape
    ph, pw = pixels.shape[:2]
    ratio = tw / th
    cw, ch = min(pw, ph*ratio), min(ph, pw/ratio)
    cw = max(1, round(cw * min(1, 1/zoom)))
    ch = max(1, round(ch * min(1, 1/zoom)))
    x, y = (pw-cw)//2, (ph-ch)//2
    tile_image = cv2.resize(pixels[y:y+ch, x:x+cw], shape, interpolation=cv2.INTER_LINEAR)
    if tile.mirror:
        tile_image = cv2.flip(tile_image, 1)
    if tile.gray:
        gray = cv2.cvtColor(tile_image, cv2.COLOR_BGR2GRAY)
        tile_image = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
    matrix = cv2.getRotationMatrix2D(((tw-1)/2, (th-1)/2), -tile.rotation, 1)
    matrix[:, 2] += np.array(center)-((tw-1)/2, (th-1)/2)
    corners = np.float32(((0, 0), (tw-1, 0), (tw-1, th-1), (0, th-1)))
    quad = cv2.transform(corners[None], matrix)[0]
    left, top = np.maximum(0, np.floor(quad.min(axis=0)).astype(int)-1)
    right, bottom = np.minimum((width, height), np.ceil(quad.max(axis=0)).astype(int)+2)
    if right <= left or bottom <= top:
        return quad
    matrix[:, 2] -= (left, top)
    output = int(right-left), int(bottom-top)
    layer = cv2.warpAffine(tile_image, matrix, output, borderMode=cv2.BORDER_REPLICATE)
    alpha = cv2.warpAffine(np.full((th, tw), 255, np.uint8), matrix, output).astype(np.float32)
    roi = image[top:bottom, left:right]
    mixed = blend(roi, layer, tile.blend)
    roi[:] = np.uint8(np.rint(roi + (mixed.astype(np.float32)-roi)*(alpha[:, :, None] * tile.opacity/25500)))
    if tile.border and keep_path(identity+521, finish.density):
        edge = tuple(round(component * tile.opacity/100) for component in tint)
        if finish.width:
            stroke(image, quad, edge, finish.pixels(1), closed=True)
        else:
            cv2.polylines(image, [np.rint(quad).astype(np.int32)], True, edge, 1, cv2.LINE_AA)
    return quad


def render_collage(image, source, tracks, look, index, fps, media, tint):
    options = look.collage_art
    height, width = image.shape[:2]
    short = min(height, width)
    text_size = max(8, round(short*.020))
    typography = look.graphics if has_custom_typography(look.graphics) else None
    finish = look.finish
    if options.frame and keep_path(633, finish.density):
        gap = max(4, round(short*.026))
        if finish.width:
            rectangle(image, (gap, gap), (width-gap-1, height-gap-1), tint, finish.pixels(1))
        else:
            cv2.rectangle(image, (gap, gap), (width-gap-1, height-gap-1), tint, 1, cv2.LINE_AA)
    active = [tile for tile in options.tiles if tile.opacity] if look.crops else ()
    media.limit({tile.path for tile in active if tile.source == "Video file"})
    for tile_index, tile in enumerate(active):
        tracked = track_for(tile, tracks, media, width, height) if tile.source == "Tracked crop" else None
        identity = None
        pixels = source
        if tile.source == "Video file":
            pixels = media.frame(tile.path, index / max(1, fps))
        elif tracked is not None:
            identity, point, radius, _, _ = tracked
            x, y = np.rint(point).astype(int)
            reach = max(10, round(radius*1.6*100/tile.zoom))
            patch = source[max(0, y-reach):min(height, y+reach), max(0, x-reach):min(width, x+reach)]
            if patch.size:
                pixels = patch
        tw = max(2, round(short*tile.size/100))
        th = max(2, round(tw*.78*tile.aspect/100))
        center = round(width*tile.x/100), round(height*tile.y/100)
        zoom = 1 if tracked is not None else tile.zoom/100
        quad = place_tile(image, pixels, tile, center, (tw, th), tint, zoom, finish, tile_index)
        if tracked is not None and tile.leader and keep_path(tile_index+821, finish.density):
            start = tuple(np.rint(point).astype(int))
            nearest = tuple(np.rint(min(quad, key=lambda q: np.linalg.norm(q-point))).astype(int))
            if finish.width:
                stroke(image, (start, nearest), tint, finish.pixels(1))
            else:
                cv2.line(image, start, nearest, tint, 1, cv2.LINE_AA)
        caption(image, format_text(tile.title, index, fps, len(tracks), identity),
                round(quad[:, 0].min()), round(quad[:, 1].min())-8, "Left", text_size, tint, tile.opacity, typography)
    if look.labels:
        for text in options.captions:
            caption(image, format_text(text.text, index, fps, len(tracks)),
                    round(width*text.x/100), round(height*text.y/100), text.align,
                    round(text_size*text.size/100), tint, text.opacity, typography)
