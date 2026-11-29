"""Soft Dots' sampled halftone using antialiased glyphs instead of circles."""

from functools import lru_cache

import cv2
import numpy as np

from ascii_art import glyph_indexes, palette_lut, tone_mask
from creative_settings import ASCII_PALETTES, GLYPHS
from dots_effect import DotsRenderer, ScreenGrid, blend, screen_weights
from graphic_looks import alphabet


TILE_W, TILE_H = 18, 26
SIZE_STEPS = 28


@lru_cache(maxsize=10)
def stamp_atlas(chars, fill_x, fill_y):
    src = alphabet(chars)
    stamps = np.zeros((len(chars), SIZE_STEPS+1, TILE_H, TILE_W), np.uint8)
    for step in range(1, SIZE_STEPS+1):
        width = max(1, round(TILE_W * fill_x * step / SIZE_STEPS))
        height = max(1, round(TILE_H * fill_y * step / SIZE_STEPS))
        x, y = (TILE_W-width)//2, (TILE_H-height)//2
        for i, glyph in enumerate(src):
            ys, xs = np.nonzero(glyph)
            if not len(xs):
                continue
            # Keep the natural width of narrower characters while centering the ink.
            patch = glyph[ys.min():ys.max()+1, xs.min():xs.max()+1]
            w = max(1, round(width*patch.shape[1]/glyph.shape[1]))
            h = max(1, round(height*patch.shape[0]/glyph.shape[0]))
            left, top = x+(width-w)//2, y+(height-h)//2
            stamps[i, step, top:top+h, left:left+w] = cv2.resize(
                patch, (w, h), interpolation=cv2.INTER_AREA if w < patch.shape[1] else cv2.INTER_LINEAR)
    return stamps


class SoftAsciiRenderer:
    def __init__(self, look):
        self.look = look
        self.base = DotsRenderer(look.dots)
        self.shape = None
        cfg, options = look.soft_ascii, look.ascii_art
        chars = cfg.glyph if cfg.glyph_mode == "Fixed glyph" else (GLYPHS[options.glyphs] or look.graphics.ascii_ramp)
        if cfg.glyph_mode == "Tone ramp":
            if options.order == "Ink density":
                order = np.argsort(alphabet(chars).sum(axis=(1, 2)), kind="stable")
                chars = "".join(chars[i] for i in order)
            elif options.order == "Reverse":
                chars = chars[::-1]
        self.chars = chars
        self.ghost = cfg.glyph

    def prepare(self, shape):
        height, width = shape
        cfg = self.look.soft_ascii
        grid = ScreenGrid(width, height, self.look.dots, (cfg.pitch_x, cfg.pitch_y), max_cells=46000)
        self.grid = grid
        fill_x = min(1., (cfg.fill/100) * (cfg.stretch_x/100) * grid.base_pitch[0] / grid.pitch_x)
        fill_y = min(1., (cfg.fill/100) * (cfg.stretch_y/100) * grid.base_pitch[1] / grid.pitch_y)
        self.atlas = stamp_atlas(self.chars+self.ghost, round(fill_x, 4), round(fill_y, 4))
        self.canvas = max(width, round(grid.cols*grid.pitch_x)), max(height, round(grid.rows*grid.pitch_y))
        self.shape = shape

    def frame(self, source):
        height, width = source.shape[:2]
        if self.shape != (height, width):
            self.prepare((height, width))
        grid, look = self.grid, self.look
        settings, cfg, ascii_options = look.dots, look.soft_ascii, look.ascii_art
        result = self.base.backdrop(source, grid.scale)
        if settings.dot_opacity and (settings.coverage or settings.show_grid) and ascii_options.ink:
            self.composite(result, source, settings, cfg, ascii_options)
        return self.base.finish(self.base.color(result), grid.scale)

    def composite(self, result, source, settings, cfg, options):
        grid, graphics = self.grid, self.look.graphics
        samples = grid.sample(source)
        luma = cv2.cvtColor(samples, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255
        weight = screen_weights(luma, settings, cfg.full_tone) * grid.visible.reshape(luma.shape)
        present = weight > 0
        tone = np.float32(tone_mask(luma, options))
        size = np.uint8(np.minimum(SIZE_STEPS, np.rint(weight ** (cfg.size_curve/100) * SIZE_STEPS)))
        alpha = .86 * weight ** (cfg.ink_curve/100) * present
        alpha *= tone
        if cfg.glyph_mode == "Fixed glyph":
            ids = np.zeros(luma.shape, np.intp)
        else:
            algorithm = options.algorithm
            if algorithm == "Legacy":
                algorithm = "Bayer 4×4" if graphics.ascii_dither else "Off"
            ids = glyph_indexes(weight, algorithm, len(self.chars)-1, options.dither/100)
        if settings.show_grid:
            ghosted = (alpha <= 0) | (ids == 0 if self.chars.startswith(" ") else False)
            ids = np.where(ghosted, len(self.chars), ids)
            size = np.where(ghosted, 11, size)
            alpha = np.where(ghosted, .16, alpha)
        elif not np.any(alpha > 0):
            return
        alpha *= (settings.dot_opacity/100) * (options.ink/100)
        # Composite opacity on output pixels rather than multiplying the full oversampled atlas.
        size = np.where(alpha > 0, size, 0)
        marks = self.atlas[ids, size]
        screen = marks.transpose(0, 2, 1, 3).reshape(grid.rows*TILE_H, grid.cols*TILE_W)
        height, width = result.shape[:2]
        mask = cv2.resize(screen, self.canvas, interpolation=cv2.INTER_AREA)[:height, :width]
        if graphics.ascii_color == "Gradient map":
            stops = ASCII_PALETTES.get(options.palette, (options.shadows, options.mids, options.highlights))
            colors = palette_lut(stops)[np.uint8(luma*255)]
        elif graphics.ascii_color == "Source color":
            colors = samples
            if cfg.lift:
                lift = (cfg.lift/100) * weight[:, :, None] ** 1.8
                colors = np.uint8(np.rint(colors + (255-colors)*lift))
        else:
            tint = tuple(bytes.fromhex(self.look.tint[1:])[::-1])
            solid = (237, 245, 249) if graphics.ascii_color == "Monochrome" else tint
            colors = np.broadcast_to(np.uint8(solid), samples.shape)
        if settings.dot_blend == "Normal":
            # The common path uses native image blending instead of gathering many RGB pixels.
            color = cv2.resize(colors, self.canvas, interpolation=cv2.INTER_NEAREST_EXACT)[:height, :width]
            coverage = cv2.resize(alpha, self.canvas, interpolation=cv2.INTER_NEAREST_EXACT)[:height, :width]
            coverage = cv2.multiply(coverage, mask, scale=1/255, dtype=cv2.CV_32F)
            cv2.blendLinear(result, color, 1-coverage, coverage, dst=result)
            return
        y, x = np.divmod(np.flatnonzero(mask), width)
        if not len(x):
            return
        row, col = grid.row[y], grid.col[x]
        ink = colors[row, col].astype(np.float32)
        base = result[y, x].astype(np.float32)
        color = blend(base, ink, settings.dot_blend)
        coverage = mask[y, x].astype(np.float32) * (alpha[row, col]/255)
        result[y, x] = np.uint8(np.rint(base + (color-base) * coverage[:, None]))
