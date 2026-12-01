"""Shared luminance and highlight bloom for desktop looks."""

import cv2
import numpy as np


def change_mask(image, source):
    difference = cv2.absdiff(image, source)
    return cv2.max(cv2.max(difference[:, :, 0], difference[:, :, 1]), difference[:, :, 2])


def finish_frame(image, source, settings, frame_short=None):
    if not settings.lighting:
        return image
    local = settings.scope != "Whole frame"
    if local and image is source:
        return image

    if settings.luminance:
        gain = 2 ** (settings.luminance / 50)
        lit = cv2.convertScaleAbs(image, alpha=gain)
        if local:
            mask = change_mask(image, source)
            weight = (np.minimum(mask, 24).astype(np.float32) / 24)[:, :, None]
            image = np.uint8(np.rint(image + (lit.astype(np.float32) - image) * weight))
        else:
            image = lit
    if not settings.bloom:
        return image

    h, w = image.shape[:2]
    scale = min(1., 512 / max(w, h))
    size = max(1, round(w * scale)), max(1, round(h * scale))

    def reduce(pixels):
        return cv2.resize(pixels, size, interpolation=cv2.INTER_AREA) if scale < 1 else pixels

    reduced = reduce(image)
    gray = cv2.cvtColor(reduced, cv2.COLOR_BGR2GRAY).astype(np.float32)
    peak = reduced.max(axis=2).astype(np.float32)
    if local:
        reference = reduce(source)
        mask = change_mask(reduced, reference)
        coverage = np.minimum(mask, 24).astype(np.float32) / 24
        # Recover the brightness of thin strokes after area downsampling.
        peak = np.minimum(255, peak + mask.astype(np.float32)*.75)
    cutoff = settings.glow_threshold * 2.55
    bright = np.maximum(np.maximum(gray, peak*.78) - cutoff, 0) / (255 - cutoff)
    if local:
        bright *= coverage
    bloom = np.uint8(np.rint(reduced * bright[:, :, None]))
    sigma = max(.35, settings.glow_radius * (frame_short or min(h, w)) * scale / 540)
    bloom = cv2.GaussianBlur(bloom, (0, 0), sigma, borderType=cv2.BORDER_REPLICATE)
    if scale < 1:
        bloom = cv2.resize(bloom, (w, h), interpolation=cv2.INTER_LINEAR)
    return cv2.addWeighted(image, 1, bloom, settings.bloom / 58, 0)
