"""Ordered screens and palette mapping for a tracked patch."""

from functools import lru_cache

import cv2
import numpy as np

from ascii_art import bayer
from dither import BAYER


def bgr(color):
    return np.array(tuple(bytes.fromhex(color[1:])[::-1]), dtype=np.uint16)


@lru_cache(maxsize=4)
def threshold_map(height, width, cell, screen, strength):
    if screen == "Bayer 4×4":
        weights = BAYER
    elif screen.startswith("Bayer"):
        weights = np.floor((bayer(int(screen[6])) + .5) * 256)
    elif screen == "Diagonal":
        weights = np.float32([[((x+y*3) % 8 + .5)*32 for x in range(8)] for y in range(8)])
    else:
        # Rank the cells by distance to the dot center.
        y, x = np.indices((8, 8), dtype=np.float32)
        radius = (x-3.5)**2 + (y-3.5)**2
        weights = ((np.argsort(np.argsort(radius, axis=None, kind="stable")).reshape(8, 8)+.5)*4)
    if strength != 100:
        weights = 127.5 + (weights.astype(np.float32)-127.5) * strength/100
    rows = (np.arange(height) // cell) % len(weights)
    cols = (np.arange(width) // cell) % len(weights[0])
    return np.uint8(weights[rows[:, None], cols])


@lru_cache(maxsize=12)
def tone_table(contrast, brightness, invert):
    level = np.arange(256, dtype=np.float32)
    gain = 2 ** (contrast / 100)
    level = np.uint8(np.clip((level-127.5)*gain + 127.5 + brightness*2.55, 0, 255))
    return 255-level if invert else level


@lru_cache(maxsize=12)
def global_renderer(options):
    return TrackedDither(options, 6, bgr(options.tint))


def apply_global_dither(frame, options, sample=None):
    if not options.enabled or not options.opacity:
        return frame
    styled = global_renderer(options).frame(frame if sample is None else sample)
    alpha = options.opacity/100
    return styled if alpha == 1 else cv2.addWeighted(styled, alpha, frame, 1-alpha, 0)


class TrackedDither:
    def __init__(self, options, detail, tint):
        self.options = options
        self.cell = options.cell or max(1, detail // 2)
        floor = int(255*options.shadow/100)
        self.light = np.arange(256, dtype=np.float32) if options.color == "Duotone" else np.linspace(floor, 255, 256)
        values = np.arange(256, dtype=np.uint16)
        if options.color == "Tint":
            self.palette = ((np.uint16(self.light)[:, None] * tint) // 255).astype(np.uint8)
        elif options.color == "Duotone":
            dark, white = bgr(options.dark_color), bgr(options.light_color)
            self.palette = ((dark*(255-values[:, None]) + white*values[:, None]) // 255).astype(np.uint8)
        else:
            self.palette = np.repeat(np.uint8(self.light)[:, None], 3, axis=1)
        self.light = np.uint8(self.light)
        self.tone = None
        if options.contrast or options.brightness or options.invert:
            self.tone = tone_table(options.contrast, options.brightness, options.invert)

    def frame(self, patch):
        options = self.options
        gray = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY)
        if self.tone is not None:
            gray = cv2.LUT(gray, self.tone)
        threshold = threshold_map(*gray.shape, self.cell, options.screen, options.screen_strength)
        if options.levels == 2:
            values = cv2.compare(gray, threshold, cv2.CMP_GT)
        else:
            steps = options.levels-1
            values = (np.minimum(steps, (gray.astype(np.uint16)*steps + 255-threshold)//255)*255//steps).astype(np.uint8)
        if options.color == "Source color":
            light = cv2.LUT(values, self.light)
            return cv2.multiply(patch, cv2.merge((light, light, light)), scale=1/255)
        return self.palette[values]
