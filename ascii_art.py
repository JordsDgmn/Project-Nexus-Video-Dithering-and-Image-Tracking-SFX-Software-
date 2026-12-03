"""Tone-selective ASCII, ordered/error diffusion, and animated glyphs."""

from functools import lru_cache

import cv2
import numpy as np

from creative_settings import ASCII_PALETTES, GLYPHS, AsciiArt
from graphic_looks import alphabet, ascii_frame, mix_mask


@lru_cache(maxsize=3)
def bayer(size):
    matrix = np.array(((0, 2), (3, 1)), dtype=np.float32)
    while len(matrix) < size:
        matrix = np.block([[matrix*4, matrix*4+2], [matrix*4+3, matrix*4+1]])
    return (matrix + .5) / (size*size) - .5


@lru_cache(maxsize=10)
def grid_noise(rows, columns):
    return np.random.default_rng(57031).random((rows, columns), dtype=np.float32)


def diffuse(level, last, algorithm, amount):
    if algorithm == "Atkinson":
        kernel = ((1, 0, 1/8), (2, 0, 1/8), (-1, 1, 1/8), (0, 1, 1/8), (1, 1, 1/8), (0, 2, 1/8))
    else:
        kernel = ((1, 0, 7/16), (-1, 1, 3/16), (0, 1, 5/16), (1, 1, 1/16))
    work = level.tolist()
    height, width = level.shape
    output = []
    for y, row in enumerate(work):
        sign = -1 if y % 2 else 1
        indexes = range(width-1, -1, -1) if sign < 0 else range(width)
        result = [0] * width
        for x in indexes:
            value = min(last, max(0., row[x]))
            quantized = round(value)
            result[x] = quantized
            error = (value - quantized) * amount
            for dx, dy, weight in kernel:
                xx = x + sign*dx
                yy = y + dy
                if 0 <= xx < width and yy < height:
                    work[yy][xx] += error * weight
        output.append(result)
    return np.asarray(output, dtype=np.intp)


def glyph_indexes(level, algorithm, last, amount):
    values = level * last
    rows, columns = level.shape
    if amount and algorithm in ("Atkinson", "Floyd–Steinberg"):
        return diffuse(values, last, algorithm, amount)
    if algorithm.startswith("Bayer"):
        order = int(algorithm[6])
        offsets = bayer(order)[np.arange(rows)[:, None] % order, np.arange(columns) % order]
        values = values - offsets * amount
    elif algorithm == "Random":
        values = values + (grid_noise(rows, columns) - .5) * amount
    return np.clip(np.rint(values), 0, last).astype(np.intp)


def tone_mask(luma, options):
    if options.tone == "All tones":
        return np.ones_like(luma)
    defaults = {"Shadows": (0, 36), "Midtones": (28, 74), "Highlights": (64, 100)}
    low, high = (p / 100 for p in defaults.get(options.tone, (options.low, options.high)))
    feather = options.feather / 100
    if not feather:
        return (luma >= low) & (luma <= high)
    lower = np.clip((luma-low+feather)/feather, 0, 1) if low else 1
    upper = np.clip((high+feather-luma)/feather, 0, 1) if high < 1 else 1
    return lower * upper


@lru_cache(maxsize=24)
def palette_lut(colors):
    bgr = [tuple(bytes.fromhex(value[1:])[::-1]) for value in colors]
    return np.uint8(np.column_stack([np.interp(np.arange(256), (0, 128, 255),
                                              [color[i] for color in bgr]) for i in range(3)]))


def render_ascii(frame, look, index, fps):
    config, options = look.graphics, look.ascii_art
    tint = tuple(bytes.fromhex(look.tint[1:])[::-1])
    if options == AsciiArt() and config.ascii_color != "Gradient map":
        return ascii_frame(frame, config, tint)
    height, width = frame.shape[:2]
    size = max(4, config.ascii_size * min(height, width) / 540)
    columns, rows = max(1, round(width/(size*.62))), max(1, round(height/size))
    ratio = min(1, (45000/(columns*rows))**.5)
    columns, rows = max(1, round(columns*ratio)), max(1, round(rows*ratio))
    sampled = cv2.resize(frame, (columns, rows), interpolation=cv2.INTER_AREA)
    luma = cv2.cvtColor(sampled, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255
    level = luma.copy()
    if options.sampling in ("Edges", "Luma + edges", "Structure"):
        dx = cv2.Sobel(luma, cv2.CV_32F, 1, 0, ksize=3) / 4
        dy = cv2.Sobel(luma, cv2.CV_32F, 0, 1, ksize=3) / 4
        edges = np.clip(cv2.magnitude(dx, dy) * 2.1, 0, 1)
        level = .58*luma + .42*edges if options.sampling in ("Luma + edges", "Structure") else edges
    elif options.sampling == "Local contrast":
        level = np.minimum(1, abs(luma - cv2.GaussianBlur(luma, (0, 0), 1.5)) * 4.3)
    level = np.clip((level-.5)*(1+options.contrast/100) + .5 + options.brightness/100, 0, 1)
    level = level ** (100/options.gamma)
    ramp = GLYPHS[options.glyphs] or config.ascii_ramp
    stamps = alphabet(ramp)
    if options.order == "Ink density":
        stamps = stamps[np.argsort(stamps.sum(axis=(1, 2)), kind="stable")]
    elif options.order == "Reverse":
        stamps = stamps[::-1]
    algorithm = options.algorithm
    if algorithm == "Legacy":
        algorithm = "Bayer 4×4" if config.ascii_dither else "Off"
    indexes = glyph_indexes(level, algorithm, len(stamps)-1, options.dither/100)
    ink = np.float32(tone_mask(luma, options)) * (options.ink/100)
    previous_glyphs = glyph_mix = None
    if options.matrix:
        t = index / max(1, fps) * look.animation_speed / 100
        rate = look.trail_art.rate or options.matrix_rate
        yy, xx = np.indices((rows, columns), dtype=np.int64)
        selected = grid_noise(rows, columns) < options.matrix/100
        phase = (np.arange(columns)*.61803 + t*.39*(.55+(.17*np.arange(columns))%1) - yy/max(1, rows)) % 1
        trail = np.clip(1 - phase / (options.matrix_trail/100), 0, 1)
        ticks = t*rate + grid_noise(rows, columns)*4
        clock = np.int64(np.floor(ticks))
        seed = xx*1664525 + yy*2246822519

        def digits(tick):
            key = (seed+tick*3266489917) & 0xffffffff
            return (((key ^ (key >> 15))*2654435761) % (len(stamps)-1))+1

        active = selected & (trail > 0)
        if look.trail_art.smooth:
            previous_glyphs = stamps[np.where(active, digits(clock-1), indexes)]
            progress = np.clip((ticks-clock)*100/look.trail_art.smooth, 0, 1)
            glyph_mix = (progress*progress*(3-2*progress)).astype(np.float32)
        indexes = np.where(active, digits(clock), indexes)
        ink *= np.where(selected, .60+.40*trail, 1).astype(np.float32)
    glyphs = stamps[indexes]
    if previous_glyphs is not None:
        glyphs = previous_glyphs + (glyphs.astype(np.float32)-previous_glyphs)*glyph_mix[:, :, None, None]
    if options.sampling == "Structure":
        direction = (np.rint((np.arctan2(dy, dx) + np.pi/2) / (np.pi/4)).astype(np.int32) % 4)
        directional = alphabet("-\\|/")[direction]
        glyphs = np.where((edges > .36)[:, :, None, None], directional, glyphs)
    stamps = np.uint8(glyphs * ink[:, :, None, None])
    mask = cv2.resize(stamps.transpose(0, 2, 1, 3).reshape(rows*15, columns*9),
                      (width, height), interpolation=cv2.INTER_AREA)
    if config.ascii_color == "Source color":
        colors = cv2.addWeighted(sampled, .75, np.full_like(sampled, 255), .25, 0)
    elif config.ascii_color == "Gradient map":
        colors = palette_lut(ASCII_PALETTES.get(options.palette, (options.shadows, options.mids, options.highlights)))[
            np.uint8(luma * 255)]
    else:
        colors = (237, 245, 249) if config.ascii_color == "Monochrome" else tint
    if isinstance(colors, np.ndarray):
        colors = cv2.resize(colors, (width, height), interpolation=cv2.INTER_NEAREST)
    base = np.zeros_like(frame) if config.ascii_backdrop == "Black" else cv2.convertScaleAbs(
        frame, alpha=1-options.backdrop_dim/100)
    mix_mask(base, mask, colors)
    return base
